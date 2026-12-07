"""Combinação dos vizinhos pré-calculados, filtros, explicações e confiança.

Usado tanto pela API (consulta online) quanto pela avaliação offline, para que o que é
avaliado seja exatamente o que é servido.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd


class NeighborIndex:
    def __init__(self, neighbors: pd.DataFrame):
        self.rows: dict[int, pd.DataFrame] = {}
        self.arrays: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        for g, part in neighbors.groupby("game", sort=False):
            part = part.sort_values("score", ascending=False, kind="stable").reset_index(drop=True)
            self.rows[int(g)] = part
            self.arrays[int(g)] = (part["neighbor"].to_numpy(np.int64), part["score"].to_numpy(np.float64))

    def __contains__(self, g) -> bool:
        return int(g) in self.arrays


def rank(index: NeighborIndex, inputs: list[int], exclude: set | None = None) -> list[tuple[int, float, int]]:
    """Soma os scores dos vizinhos de cada jogo informado.

    Devolve (jogo, score total, jogo informado que mais contribuiu), ordenado por score e app_id.
    """
    exclude = set(exclude or ()) | set(inputs)
    total: dict[int, float] = {}
    best: dict[int, tuple[float, int]] = {}
    for g in inputs:
        if g not in index:
            continue
        nb, sc = index.arrays[g]
        for j, s in zip(nb.tolist(), sc.tolist()):
            if j in exclude:
                continue
            total[j] = total.get(j, 0.0) + s
            if s > best.get(j, (-1.0, 0))[0]:
                best[j] = (s, g)
    ordered = sorted(total.items(), key=lambda kv: (-kv[1], kv[0]))
    return [(j, s, best[j][1]) for j, s in ordered]


def top_k(index: NeighborIndex, inputs: list[int], k: int = 10) -> list[int]:
    return [j for j, _, _ in rank(index, inputs)[:k]]


@dataclass
class ServeConfig:
    min_hours: float
    conf_high: int
    conf_medium: int


def confidence(common: int, source: str, cfg: ServeConfig) -> str:
    """Faixas pelo número de jogadores em comum; recomendação só por conteúdo é sempre baixa (RF02)."""
    if source == "content" or common < cfg.conf_medium:
        return "baixa"
    if common >= cfg.conf_high:
        return "alta"
    return "média"


def explanation(row: pd.Series, title_a: str, title_b: str, cfg: ServeConfig) -> str:
    if row["source"] == "content" or int(row["common"]) == 0:
        return (f"Parecido com {title_a} em tags, gêneros e descrição. "
                f"Ainda há poucos dados de jogadores para sugerir pelo comportamento.")
    pct = 100.0 * float(row["pct"])
    return (f"{pct:.0f}% de quem jogou mais de {cfg.min_hours:g} h de {title_a} também jogou {title_b} "
            f"({int(row['common'])} jogadores em comum).")


def recommend(index: NeighborIndex, games: pd.DataFrame, inputs: list[int], cfg: ServeConfig, k: int = 10,
              price_min: float | None = None, price_max: float | None = None,
              different_genre: bool = False) -> tuple[list[dict], str | None]:
    """Recomendação completa para a API (RF03, RF05, RF06, RF02)."""
    meta = games.set_index("app_id")
    input_genres: set[str] = set()
    for g in inputs:
        if g in meta.index:
            input_genres.update(meta.at[g, "genres"])
    price_filter = price_min is not None or price_max is not None

    out = []
    for j, total, src in rank(index, inputs):
        if j not in meta.index:
            continue
        m = meta.loc[j]
        price = m["price"]
        if price_filter:
            if price is None or (isinstance(price, float) and math.isnan(price)):
                continue
            if price_min is not None and price < price_min:
                continue
            if price_max is not None and price > price_max:
                continue
        if different_genre and input_genres.intersection(m["genres"]):
            continue
        part = index.rows[src]
        row = part[part["neighbor"] == j].iloc[0]
        title_a = str(meta.at[src, "title"]) if src in meta.index else str(src)
        out.append({
            "app_id": int(j),
            "title": str(m["title"]),
            "price": None if price is None or (isinstance(price, float) and math.isnan(price)) else float(price),
            "genres": list(m["genres"]),
            "tags": list(m["tags"])[:6],
            "score": round(float(total), 4),
            "because_of": int(src),
            "common_players": int(row["common"]),
            "confidence": confidence(int(row["common"]), row["source"], cfg),
            "explanation": explanation(row, title_a, str(m["title"]), cfg),
        })
        if len(out) == k:
            break
    warning = None
    if len(out) < k:
        if price_filter or different_genre:
            warning = (f"Só {len(out)} recomendações atendem aos filtros escolhidos. "
                       f"Tente ampliar a faixa de preço ou desligar o filtro de gênero.")
        else:
            warning = f"Só {len(out)} jogos relacionados aos escolhidos foram encontrados na base atual."
    return out, warning
