"""Protocolo de avaliação offline (RF13): divisão temporal + leave-n-out, métricas e bootstrap."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd


# ------------------------------------------------------------ métricas por usuário
def precision_at_k(recs: list, relevant: set, k: int = 10) -> float:
    return sum(1 for r in recs[:k] if r in relevant) / k


def recall_at_k(recs: list, relevant: set, k: int = 10) -> float:
    if not relevant:
        return 0.0
    return sum(1 for r in recs[:k] if r in relevant) / len(relevant)


def ndcg_at_k(recs: list, relevant: set, k: int = 10) -> float:
    dcg = sum(1.0 / math.log2(i + 2) for i, r in enumerate(recs[:k]) if r in relevant)
    idcg = sum(1.0 / math.log2(i + 2) for i in range(min(len(relevant), k)))
    return dcg / idcg if idcg > 0 else 0.0


# ------------------------------------------------------------ divisão
@dataclass
class Split:
    train: pd.DataFrame
    val: dict = field(default_factory=dict)     # user -> set(app_id) escondidos
    test: dict = field(default_factory=dict)


def temporal_leave_n_out(df: pd.DataFrame, min_hours: float, n_test: int, n_val: int, min_user_games: int,
                         holdout_frac: float, seed: int) -> Split:
    """Para usuários elegíveis (≥ min_user_games jogos acima do limiar), esconde os jogos mais
    recentes (20%, mínimo 1). Usuários de validação e de teste são disjuntos. Semente fixa (RNF07)."""
    rng = np.random.default_rng(seed)
    played = df[df["hours"] > min_hours]
    counts = played.groupby("user")["app_id"].size()
    eligible = np.sort(counts[counts >= min_user_games].index.to_numpy())
    rng.shuffle(eligible)
    test_users = eligible[:n_test]
    val_users = eligible[n_test:n_test + n_val]

    chosen = played[played["user"].isin(np.concatenate([test_users, val_users]))].copy()
    chosen["_r"] = rng.random(len(chosen))           # desempate quando não há data
    chosen = chosen.sort_values(["user", "date", "_r"], na_position="first", kind="stable")
    chosen["_pos"] = chosen.groupby("user").cumcount(ascending=False)  # 0 = mais recente
    n_user = chosen.groupby("user")["app_id"].transform("size")
    n_hide = np.maximum(1, np.ceil(holdout_frac * n_user)).astype(int)
    hidden = chosen[chosen["_pos"] < n_hide]

    key = pd.MultiIndex.from_frame(hidden[["user", "app_id"]])
    mask = pd.MultiIndex.from_frame(df[["user", "app_id"]]).isin(key)
    train = df[~mask].reset_index(drop=True)

    test_set = set(test_users.tolist())
    val, test = {}, {}
    for u, items in hidden.groupby("user")["app_id"]:
        (test if u in test_set else val)[u] = set(items.tolist())
    return Split(train=train, val=val, test=test)


def user_inputs(train: pd.DataFrame, users, min_hours: float, max_inputs: int = 5) -> dict:
    """Entrada simulada de cada usuário: até 5 jogos do treino com mais horas, como na consulta real."""
    t = train[train["user"].isin(set(users)) & (train["hours"] > min_hours)]
    t = t.sort_values(["user", "hours", "app_id"], ascending=[True, False, True], kind="stable")
    return {u: g["app_id"].head(max_inputs).tolist() for u, g in t.groupby("user")}


# ------------------------------------------------------------ avaliação de um modelo
def evaluate(recommend_fn: Callable[[list], list], holdout: dict, inputs: dict, popularity: pd.Series,
             n_users: int, n_catalog: int, k: int = 10, bootstrap: int = 1000, seed: int = 42) -> dict:
    """recommend_fn(inputs) -> lista ordenada de app_ids.

    popularity: jogadores por jogo no treino (para novidade). Novidade = média de −log2(pop / N).
    """
    P, R, N = [], [], []
    recommended = set()
    nov = []
    for u, rel in holdout.items():
        inp = inputs.get(u, [])
        if not inp:
            continue
        recs = recommend_fn(inp)[:k]
        P.append(precision_at_k(recs, rel, k))
        R.append(recall_at_k(recs, rel, k))
        N.append(ndcg_at_k(recs, rel, k))
        recommended.update(recs)
        for r in recs:
            pop = max(float(popularity.get(r, 0)), 1.0)
            nov.append(-math.log2(pop / max(n_users, 1)))
    N_arr = np.array(N)
    ci = bootstrap_ci(N_arr, bootstrap, seed) if len(N_arr) else (0.0, 0.0)
    return {
        "users": len(N),
        "precision@10": float(np.mean(P)) if P else 0.0,
        "recall@10": float(np.mean(R)) if R else 0.0,
        "ndcg@10": float(np.mean(N)) if N else 0.0,
        "ndcg@10_ci95": [ci[0], ci[1]],
        "coverage": len(recommended) / max(n_catalog, 1),
        "novelty": float(np.mean(nov)) if nov else 0.0,
    }


def bootstrap_ci(values: np.ndarray, n: int = 1000, seed: int = 42, alpha: float = 0.05) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(values), size=(n, len(values)))
    means = values[idx].mean(axis=1)
    return float(np.quantile(means, alpha / 2)), float(np.quantile(means, 1 - alpha / 2))


def popularity_recommender(popularity: pd.Series, k: int = 10) -> Callable[[list], list]:
    ranked = popularity.sort_values(ascending=False, kind="stable").index.tolist()

    def fn(inputs):
        s = set(inputs)
        return [g for g in ranked[: k + len(s)] if g not in s][:k]
    return fn
