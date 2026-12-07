"""Modelos do PlayMatch. Todos produzem uma *tabela de vizinhos* com o mesmo formato:

    game, neighbor, score (0..1, normalizado por jogo), common (jogadores em comum),
    pct (common / jogadores de `game`), source ("collab" ou "content")

Assim a mesma função de recomendação serve a API e a avaliação.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

from .config import Params
from .data import Matrix

NEIGHBOR_COLUMNS = ["game", "neighbor", "score", "common", "pct", "source"]


def _topn_rows(S: np.ndarray, n: int):
    """Índices dos n maiores valores positivos de cada linha, em ordem decrescente."""
    n = min(n, S.shape[1])
    idx = np.argpartition(-S, n - 1, axis=1)[:, :n]
    vals = np.take_along_axis(S, idx, axis=1)
    order = np.argsort(-vals, axis=1, kind="stable")
    return np.take_along_axis(idx, order, axis=1), np.take_along_axis(vals, order, axis=1)


def _normalize_scores(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    mx = df.groupby("game")["score"].transform("max")
    df["score"] = np.where(mx > 0, df["score"] / mx, 0.0)
    return df


def pair_common(M: Matrix, gi: np.ndarray, gj: np.ndarray, chunk: int = 200_000) -> np.ndarray:
    """Número de jogadores (acima do limiar) em comum para cada par de índices (gi, gj)."""
    BT = M.B.T.tocsr()
    out = np.zeros(len(gi), dtype=np.int64)
    for s in range(0, len(gi), chunk):
        a, b = gi[s:s + chunk], gj[s:s + chunk]
        out[s:s + chunk] = np.asarray(BT[a].multiply(BT[b]).sum(axis=1)).ravel()
    return out


# ------------------------------------------------------------ item-item com PMI
def itemitem_pmi(M: Matrix, params: Params, normalize_popularity: bool = True, chunk: int = 256) -> pd.DataFrame:
    """Filtragem colaborativa item-item.

    score(A, B) = PMI(A, B) · c / (c + shrink),  PMI = log( c · N / (n_A · n_B) )
    em que c = jogadores em comum, n = jogadores de cada jogo e N = total de usuários.
    Com normalize_popularity=False usa a coocorrência bruta (ablação TM09).
    """
    B = M.B.tocsc()
    BT = B.T.tocsr()
    n = M.players.astype(np.float64)
    N = float(B.shape[0])
    rows = []
    for s in range(0, B.shape[1], chunk):
        e = min(s + chunk, B.shape[1])
        co = (BT[s:e] @ B).toarray().astype(np.float64)
        co[np.arange(e - s), np.arange(s, e)] = 0.0
        valid = co >= params.min_common
        if normalize_popularity:
            denom = np.maximum(n[s:e, None] * n[None, :], 1.0)
            pmi = np.log(np.where(valid, co, 1.0) * N / denom)
            weight = np.divide(co, co + params.shrink, out=np.zeros_like(co), where=valid)
            S = np.where(valid, pmi * weight, 0.0)
        else:
            S = np.where(valid, co, 0.0)
        S[~np.isfinite(S)] = 0.0
        idx, vals = _topn_rows(S, params.n_neighbors)
        for r in range(e - s):
            keep = vals[r] > 0
            if not keep.any():
                continue
            j = idx[r][keep]
            c = co[r, j]
            rows.append(pd.DataFrame({
                "game": M.items[s + r], "neighbor": M.items[j], "score": vals[r][keep],
                "common": c.astype(np.int64), "pct": c / max(n[s + r], 1.0), "source": "collab",
            }))
    df = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=NEIGHBOR_COLUMNS)
    return _normalize_scores(df)


# ------------------------------------------------------------ ALS (implicit)
def als_neighbors(M: Matrix, params: Params, alpha: float = 10.0, chunk: int = 512) -> pd.DataFrame | None:
    """ALS para feedback implícito; vizinhos pela similaridade de cosseno dos fatores dos itens."""
    try:
        from implicit.als import AlternatingLeastSquares
    except ImportError:
        return None
    model = AlternatingLeastSquares(factors=params.als_factors, regularization=params.als_regularization,
                                    iterations=params.als_iterations, random_state=params.seed,
                                    use_gpu=False)
    model.fit((M.X * alpha).astype(np.float32).tocsr(), show_progress=False)
    F = model.item_factors
    F = F.to_numpy() if hasattr(F, "to_numpy") else np.asarray(F)
    F = normalize(F)
    rows = []
    for s in range(0, F.shape[0], chunk):
        e = min(s + chunk, F.shape[0])
        S = F[s:e] @ F.T
        S[np.arange(e - s), np.arange(s, e)] = -1.0
        idx, vals = _topn_rows(S, params.n_neighbors)
        for r in range(e - s):
            keep = vals[r] > 0
            rows.append(pd.DataFrame({"game": M.items[s + r], "neighbor": M.items[idx[r][keep]],
                                      "score": vals[r][keep], "source": "collab"}))
    df = pd.concat(rows, ignore_index=True)
    pos = M.item_index
    gi = df["game"].map(pos).to_numpy()
    gj = df["neighbor"].map(pos).to_numpy()
    df["common"] = pair_common(M, gi, gj)
    df["pct"] = df["common"] / np.maximum(M.players[gi], 1)
    return _normalize_scores(df[NEIGHBOR_COLUMNS])


# ------------------------------------------------------------ conteúdo (TF-IDF)
def content_text(games: pd.DataFrame) -> pd.Series:
    def one(r):
        tags = " ".join(t.replace(" ", "_") for t in r["tags"])
        genres = " ".join(g.replace(" ", "_") for g in r["genres"])
        return f"{tags} {tags} {genres} {r['description']}"
    return games.apply(one, axis=1)


def tfidf_neighbors(games: pd.DataFrame, params: Params, chunk: int = 512) -> pd.DataFrame:
    """Recomendação por conteúdo: TF-IDF sobre tags, gêneros e descrição + cosseno (partida a frio)."""
    vec = TfidfVectorizer(sublinear_tf=True, max_features=50_000, token_pattern=r"(?u)\b[\w-]{2,}\b")
    T = vec.fit_transform(content_text(games))      # linhas já normalizadas (L2)
    ids = games["app_id"].to_numpy()
    rows = []
    for s in range(0, T.shape[0], chunk):
        e = min(s + chunk, T.shape[0])
        S = (T[s:e] @ T.T).toarray()
        S[np.arange(e - s), np.arange(s, e)] = 0.0
        idx, vals = _topn_rows(S, params.n_neighbors)
        for r in range(e - s):
            keep = vals[r] > 0
            rows.append(pd.DataFrame({"game": ids[s + r], "neighbor": ids[idx[r][keep]], "score": vals[r][keep],
                                      "common": 0, "pct": 0.0, "source": "content"}))
    df = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=NEIGHBOR_COLUMNS)
    return _normalize_scores(df)


# ------------------------------------------------------------ híbrido ponderado
def hybrid_weight(n_players, k: float):
    """Peso do colaborativo: cresce de forma monotônica com o número de jogadores (TM12)."""
    n = np.asarray(n_players, dtype=np.float64)
    return n / (n + k)


def hybrid(collab: pd.DataFrame, content: pd.DataFrame, players: pd.Series, params: Params) -> pd.DataFrame:
    """score = w · colaborativo + (1 − w) · conteúdo, com w = n / (n + k)."""
    c = collab[["game", "neighbor", "score", "common", "pct"]].rename(columns={"score": "s_collab"})
    t = content[["game", "neighbor", "score"]].rename(columns={"score": "s_content"})
    df = c.merge(t, on=["game", "neighbor"], how="outer")
    df[["s_collab", "s_content", "pct"]] = df[["s_collab", "s_content", "pct"]].fillna(0.0)
    df["common"] = df["common"].fillna(0).astype(np.int64)
    w = hybrid_weight(df["game"].map(players).fillna(0).to_numpy(), params.hybrid_k)
    a, b = w * df["s_collab"].to_numpy(), (1 - w) * df["s_content"].to_numpy()
    df["score"] = a + b
    df["source"] = np.where(a >= b, "collab", "content")
    df = df.sort_values(["game", "score"], ascending=[True, False], kind="stable")
    df = df.groupby("game", sort=False).head(params.n_neighbors)
    return _normalize_scores(df[NEIGHBOR_COLUMNS].reset_index(drop=True))
