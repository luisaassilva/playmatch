"""Coleta diária e incremental pela Steam Web API (etapa 2; RF09, RF10, RNF02, RNF10).

- Parte de perfis-semente (segredo STEAM_SEED_IDS) e percorre listas de amigos públicas.
- Só grava perfis públicos. O SteamID vira hash com salt ANTES de qualquer gravação; os
  SteamIDs em claro existem apenas em memória durante a execução.
- Para ao atingir o orçamento diário de chamadas (padrão 50.000, metade do limite de 100.000/dia)
  e retoma na próxima execução sem duplicar registros (usuários já coletados ficam como hash).
- Para jogos que não estão no catálogo, busca preço, tags/gêneros e descrição na loja.

Variáveis: STEAM_API_KEY, PLAYMATCH_SALT, STEAM_SEED_IDS (separados por vírgula).
Uso: python -m playmatch.collect_steam --out data/steam --budget 50000
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

from .anonymize import get_salt, hash_steamid
from .data import INTERACTION_COLUMNS, normalize_games, read_games, save_games

API = "https://api.steampowered.com"
STORE = "https://store.steampowered.com/api/appdetails"


class RateLimited(Exception):
    pass


class SteamClient:
    def __init__(self, key: str, budget: int, session: requests.Session | None = None, pause: float = 0.0):
        self.key, self.budget, self.calls = key, budget, 0
        self.s = session or requests.Session()
        self.pause = pause

    def _get(self, url, params):
        if self.calls >= self.budget:
            raise RateLimited("orçamento diário atingido")
        self.calls += 1
        r = self.s.get(url, params=params, timeout=20)
        if r.status_code == 429:
            raise RateLimited("HTTP 429 (limite da Steam Web API)")
        if r.status_code in (401, 403):
            return None                    # perfil privado / sem permissão
        r.raise_for_status()
        if self.pause:
            time.sleep(self.pause)
        return r.json()

    def summaries(self, ids: list[str]) -> dict:
        j = self._get(f"{API}/ISteamUser/GetPlayerSummaries/v2/", {"key": self.key, "steamids": ",".join(ids)})
        return {p["steamid"]: p for p in (j or {}).get("response", {}).get("players", [])}

    def owned_games(self, steamid: str) -> list[dict]:
        j = self._get(f"{API}/IPlayerService/GetOwnedGames/v1/",
                      {"key": self.key, "steamid": steamid, "include_played_free_games": 1})
        return (j or {}).get("response", {}).get("games", [])

    def friends(self, steamid: str) -> list[str]:
        j = self._get(f"{API}/ISteamUser/GetFriendList/v1/", {"key": self.key, "steamid": steamid})
        return [f["steamid"] for f in (j or {}).get("friendslist", {}).get("friends", [])]

    def app_details(self, app_id: int) -> dict | None:
        j = self._get(STORE, {"appids": app_id, "cc": "br", "l": "english"})
        d = (j or {}).get(str(app_id), {})
        return d.get("data") if d.get("success") else None


def collect(client: SteamClient, seeds: list[str], salt: bytes, out_dir: Path, known_games: set[int],
            max_new_games: int = 200) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    inter_path = out_dir / "interactions.parquet"
    seen_path = out_dir / "seen_users.parquet"
    old = pd.read_parquet(inter_path) if inter_path.exists() else pd.DataFrame(columns=INTERACTION_COLUMNS)
    seen = set(pd.read_parquet(seen_path)["user"]) if seen_path.exists() else set()

    today = pd.Timestamp(datetime.now(timezone.utc).date())
    rows, new_seen, stats = [], set(), {"perfis_publicos": 0, "perfis_privados": 0, "parou_por_limite": False}
    queue, visited = deque(seeds), set()
    try:
        while queue:
            batch = []
            while queue and len(batch) < 100:
                sid = queue.popleft()
                if sid not in visited:
                    visited.add(sid)
                    batch.append(sid)
            if not batch:
                break
            summ = client.summaries(batch)
            for sid in batch:
                public = summ.get(sid, {}).get("communityvisibilitystate") == 3
                if not public:
                    stats["perfis_privados"] += 1          # nada é gravado sobre perfis privados
                    continue
                h = hash_steamid(sid, salt)
                if h not in seen and h not in new_seen:
                    games = client.owned_games(sid)
                    for g in games:
                        hours = g.get("playtime_forever", 0) / 60.0
                        rows.append((h, int(g["appid"]), round(hours, 2), today, "api"))
                    new_seen.add(h)
                    stats["perfis_publicos"] += 1
                queue.extend(f for f in client.friends(sid) if f not in visited)
    except RateLimited as e:
        stats["parou_por_limite"] = True
        stats["motivo"] = str(e)

    new = pd.DataFrame(rows, columns=INTERACTION_COLUMNS)
    if len(new):
        allrows = new if old.empty else pd.concat([old, new], ignore_index=True)
        allrows = allrows.drop_duplicates(["user", "app_id"], keep="last")
        allrows.to_parquet(inter_path, index=False)
    pd.DataFrame({"user": sorted(seen | new_seen)}).to_parquet(seen_path, index=False)

    # dados públicos da loja para jogos fora do catálogo
    extra_path = out_dir / "games_extra.parquet"
    extra = read_games(extra_path) if extra_path.exists() else None
    have = known_games | (set(extra["app_id"]) if extra is not None else set())
    missing = [a for a in new["app_id"].unique().tolist() if a not in have][:max_new_games]
    details = []
    try:
        for a in missing:
            d = client.app_details(a)
            if not d:
                continue
            price = d.get("price_overview", {}).get("final")
            details.append({
                "app_id": a, "title": d.get("name", ""),
                "price": 0.0 if d.get("is_free") else (price / 100 if price is not None else None),
                "tags": [g["description"] for g in d.get("genres", [])]
                        + [c["description"] for c in d.get("categories", [])],
                "description": d.get("short_description", ""),
                "date_release": pd.to_datetime(d.get("release_date", {}).get("date"), errors="coerce"),
            })
    except RateLimited:
        stats["parou_por_limite"] = True
    if details:
        g = normalize_games(pd.DataFrame(details))
        if extra is not None:
            g = pd.concat([extra, g], ignore_index=True).drop_duplicates("app_id", keep="last")
        save_games(g, extra_path)

    stats.update({"chamadas": client.calls, "novos_registros": len(new), "jogos_novos_na_loja": len(details)})
    return stats


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/steam")
    ap.add_argument("--catalog", default="data/kaggle/games.parquet")
    ap.add_argument("--budget", type=int, default=50_000)
    args = ap.parse_args(argv)
    key = os.environ.get("STEAM_API_KEY")
    seeds = [s.strip() for s in os.environ.get("STEAM_SEED_IDS", "").split(",") if s.strip()]
    if not key or not seeds:
        print("STEAM_API_KEY ou STEAM_SEED_IDS não definidos; coleta pulada.")
        return 0
    known = set(read_games(Path(args.catalog))["app_id"]) if Path(args.catalog).exists() else set()
    stats = collect(SteamClient(key, args.budget, pause=0.05), seeds, get_salt(), Path(args.out), known)
    print(stats)
    return 0


if __name__ == "__main__":
    sys.exit(main())
