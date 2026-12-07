"""Carga, limpeza e construção da matriz usuário × jogo (RF11).

Esquema interno das interações: user (str), app_id (int), hours (float), date (datetime), source (str).
Esquema interno dos jogos: app_id, title, price, tags (list), genres (list), description, date_release.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import sparse

from .config import GENRES, Params

INTERACTION_COLUMNS = ["user", "app_id", "hours", "date", "source"]


# ---------------------------------------------------------------- carga
def load_kaggle(raw_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Lê os arquivos do dataset 'Game Recommendations on Steam' (Kaggle, CC0)."""
    raw_dir = Path(raw_dir)
    rec = pd.read_csv(raw_dir / "recommendations.csv", usecols=["app_id", "hours", "user_id", "date"])
    inter = pd.DataFrame({
        "user": "k" + rec["user_id"].astype(str),   # usuários já anonimizados na origem
        "app_id": rec["app_id"].astype("int64"),
        "hours": rec["hours"].astype(float),
        "date": pd.to_datetime(rec["date"], errors="coerce"),
        "source": "kaggle",
    })
    g = pd.read_csv(raw_dir / "games.csv")
    meta = pd.read_json(raw_dir / "games_metadata.json", lines=True)
    g = g.merge(meta, on="app_id", how="left")
    games = normalize_games(pd.DataFrame({
        "app_id": g["app_id"],
        "title": g["title"],
        "price": g.get("price_final"),
        "tags": g.get("tags"),
        "description": g.get("description"),
        "date_release": g.get("date_release"),
    }))
    return inter, games


def normalize_games(games: pd.DataFrame) -> pd.DataFrame:
    games = games.copy()
    games["app_id"] = games["app_id"].astype("int64")
    games["title"] = games["title"].fillna("").astype(str)
    games["price"] = pd.to_numeric(games.get("price"), errors="coerce")
    games["tags"] = games["tags"].apply(lambda t: list(t) if isinstance(t, (list, tuple, np.ndarray)) else [])
    games["genres"] = games["tags"].apply(lambda ts: [t for t in ts if t in GENRES])
    if "description" not in games:
        games["description"] = ""
    games["description"] = games["description"].fillna("").astype(str)
    if "date_release" not in games:
        games["date_release"] = pd.NaT
    return games.drop_duplicates("app_id").reset_index(drop=True)


def load_interactions(paths: list[Path]) -> pd.DataFrame:
    frames = [pd.read_parquet(p) for p in paths if Path(p).exists()]
    if not frames:
        return pd.DataFrame(columns=INTERACTION_COLUMNS)
    return pd.concat(frames, ignore_index=True)[INTERACTION_COLUMNS]


def save_games(games: pd.DataFrame, path: Path):
    g = games.copy()
    g["tags"] = g["tags"].apply(json.dumps)
    g["genres"] = g["genres"].apply(json.dumps)
    g.to_parquet(path, index=False)


def read_games(path: Path) -> pd.DataFrame:
    g = pd.read_parquet(path)
    for c in ("tags", "genres"):
        g[c] = g[c].apply(lambda s: json.loads(s) if isinstance(s, str) else list(s))
    return g


# ---------------------------------------------------------------- limpeza
def clean(inter: pd.DataFrame, games: pd.DataFrame, params: Params) -> tuple[pd.DataFrame, dict]:
    """Remove registros inválidos, horas zeradas e jogos com pouquíssimos jogadores.

    Devolve o dataframe limpo e um relatório com quantos registros saíram por motivo (TM01).
    """
    report = {"entrada": int(len(inter))}
    df = inter.copy()

    df["hours"] = pd.to_numeric(df["hours"], errors="coerce")
    invalid = df["user"].isna() | df["app_id"].isna() | df["hours"].isna() | (df["hours"] < 0)
    report["invalidos"] = int(invalid.sum())
    df = df[~invalid]
    df["app_id"] = df["app_id"].astype("int64")
    df["user"] = df["user"].astype(str)

    unknown = ~df["app_id"].isin(games["app_id"])
    report["jogo_desconhecido"] = int(unknown.sum())
    df = df[~unknown]

    before = len(df)
    df = (df.sort_values("date")
            .groupby(["user", "app_id"], as_index=False)
            .agg(hours=("hours", "max"), date=("date", "last"), source=("source", "last")))
    report["duplicados"] = int(before - len(df))

    zero = df["hours"] <= 0
    report["horas_zeradas"] = int(zero.sum())
    df = df[~zero]

    players = df[df["hours"] > params.min_hours].groupby("app_id")["user"].nunique()
    keep = players[players >= params.min_players_per_game].index
    rare = ~df["app_id"].isin(keep)
    report["jogo_com_poucos_jogadores"] = int(rare.sum())
    df = df[~rare]

    report["saida"] = int(len(df))
    report["removidos_pct"] = round(100 * (1 - report["saida"] / max(report["entrada"], 1)), 2)
    return df[INTERACTION_COLUMNS].reset_index(drop=True), report


# ---------------------------------------------------------------- matriz
@dataclass
class Matrix:
    users: np.ndarray           # índice -> user
    items: np.ndarray           # índice -> app_id
    X: sparse.csr_matrix        # log(1 + horas)
    B: sparse.csr_matrix        # 1 se horas > min_hours ("jogou")
    min_hours: float

    @property
    def item_index(self) -> dict:
        return {a: i for i, a in enumerate(self.items)}

    @property
    def players(self) -> np.ndarray:
        return np.asarray(self.B.sum(axis=0)).ravel()


def build_matrix(df: pd.DataFrame, min_hours: float, items: np.ndarray | None = None) -> Matrix:
    users, u_idx = np.unique(df["user"].to_numpy(), return_inverse=True)
    if items is None:
        items = np.unique(df["app_id"].to_numpy())
    pos = {a: i for i, a in enumerate(items)}
    i_idx = df["app_id"].map(pos)
    ok = i_idx.notna().to_numpy()
    u_idx, i_idx = u_idx[ok], i_idx[ok].astype(int).to_numpy()
    hours = df["hours"].to_numpy()[ok]
    shape = (len(users), len(items))
    X = sparse.csr_matrix((np.log1p(hours), (u_idx, i_idx)), shape=shape)
    played = hours > min_hours
    B = sparse.csr_matrix((np.ones(played.sum(), dtype=np.float32), (u_idx[played], i_idx[played])), shape=shape)
    return Matrix(users=users, items=np.asarray(items), X=X, B=B, min_hours=min_hours)
