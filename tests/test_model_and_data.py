"""Testes do modelo e dos dados (TM01, TM02, TM03, TM05, TM09, TM10, TM12, TM15, TM16, TM17, TM18)."""
import math

import numpy as np
import pandas as pd
import pytest

from playmatch.config import Params
from playmatch.data import build_matrix, clean
from playmatch.evaluation import (ndcg_at_k, precision_at_k, recall_at_k, temporal_leave_n_out,
                                  bootstrap_ci)
from playmatch.models import hybrid, hybrid_weight, itemitem_pmi, tfidf_neighbors
from playmatch.sample_data import generate

P = Params(min_hours=2.0, min_players_per_game=1, min_common=1, shrink=0.0)


def test_clean_removes_invalid_zero_and_duplicates(tiny):                     # TM01, TM02
    inter, games = tiny
    bad = pd.DataFrame([
        ("x", 1, -1.0, pd.Timestamp("2024-01-01"), "t"),      # horas negativas
        (None, 1, 5.0, pd.Timestamp("2024-01-01"), "t"),      # usuário nulo
        ("y", 999, 5.0, pd.Timestamp("2024-01-01"), "t"),     # jogo desconhecido
        ("a0", 1, 1.0, pd.Timestamp("2023-01-01"), "t"),      # duplicata (mantém o maior)
        ("z", 2, 0.0, pd.Timestamp("2024-01-01"), "t"),       # horas zeradas
    ], columns=inter.columns)
    df, rep = clean(pd.concat([inter, bad]), games, P)
    assert rep["invalidos"] == 2 and rep["jogo_desconhecido"] == 1
    assert rep["duplicados"] == 1 and rep["horas_zeradas"] == 1
    assert not df.duplicated(["user", "app_id"]).any()
    assert (df["hours"] > 0).all() and df.notna().all().all()
    assert df.loc[(df.user == "a0") & (df.app_id == 1), "hours"].item() == 10.0


def test_clean_removes_games_with_few_players(tiny):
    inter, games = tiny
    df, rep = clean(inter, games, Params(min_hours=2.0, min_players_per_game=7))
    assert set(df["app_id"]) == {1, 2, 4}            # jogo 3 tem só 6 jogadores
    assert rep["jogo_com_poucos_jogadores"] == 6


def test_matrix_log1p(tiny):                                                    # TM02
    inter, games = tiny
    M = build_matrix(inter, 2.0)
    assert M.X.shape == (22, 4) and M.X.nnz == len(inter)
    u = list(M.users).index("a0")
    assert M.X[u, M.item_index[1]] == pytest.approx(math.log1p(10.0))
    assert list(M.players) == [14, 10, 6, 8]


def test_pmi_by_hand_and_neighbor_table(tiny):                                  # TM18, TM16
    inter, games = tiny
    M = build_matrix(inter, 2.0)
    nb = itemitem_pmi(M, P)
    n1 = nb[nb.game == 1].reset_index(drop=True)
    assert list(n1.neighbor) == [2, 3]
    raw_12, raw_13 = math.log(10 * 22 / (14 * 10)), math.log(4 * 22 / (14 * 6))
    assert n1.score[0] == pytest.approx(1.0) and n1.score[1] == pytest.approx(raw_13 / raw_12)
    assert n1.common[0] == 10 and n1.pct[0] == pytest.approx(10 / 14)
    assert (nb.game != nb.neighbor).all()
    assert nb.groupby("game").size().max() <= P.n_neighbors
    assert nb[nb.game == 4].empty                    # PMI negativo com o jogo 3: par descartado


def test_explanation_pct_matches_matrix():                                      # TM16
    inter, games = generate(n_games=60, n_users=600, seed=1)
    p = Params(min_players_per_game=3)
    df, _ = clean(inter, games.assign(genres=[[]] * len(games)), p)
    M = build_matrix(df, p.min_hours)
    nb = itemitem_pmi(M, p).head(100)
    played = df[df.hours > p.min_hours]
    users = played.groupby("app_id")["user"].apply(set)
    for r in nb.itertuples():
        expected = len(users[r.game] & users[r.neighbor]) / len(users[r.game])
        assert r.pct == pytest.approx(expected)


def test_popularity_normalization_reduces_popular_items():                     # TM09
    inter, games = generate(n_games=80, n_users=1000, seed=3)
    from playmatch.data import normalize_games
    games = normalize_games(games)
    df, _ = clean(inter, games, Params())
    M = build_matrix(df, 2.0)
    top = set(pd.Series(M.players, index=M.items).nlargest(5).index)
    with_pmi = itemitem_pmi(M, Params())
    raw = itemitem_pmi(M, Params(), normalize_popularity=False)
    share = lambda t: t.groupby("game").head(10)["neighbor"].isin(top).mean()
    assert share(with_pmi) < share(raw)


def test_cold_start_uses_content(tiny):                                         # TM10
    inter, games = tiny
    M = build_matrix(inter, 2.0)
    content = tfidf_neighbors(games, P)
    hyb = hybrid(itemitem_pmi(M, P), content, pd.Series(M.players, index=M.items), P)
    cold = hyb[hyb.game == 5]
    assert not cold.empty and (cold.source == "content").all()
    assert cold.iloc[0].neighbor == 2                # mesmas tags (RPG, Story)


def test_hybrid_weight_monotonic():                                             # TM12
    w = hybrid_weight(np.arange(0, 5000, 7), 30.0)
    assert w[0] == 0 and np.all(np.diff(w) > 0) and w[-1] < 1


def test_metrics_by_hand():                                                     # TM05
    recs = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
    rel = {20, 90, 999}
    assert precision_at_k(recs, rel) == pytest.approx(0.2)
    assert recall_at_k(recs, rel) == pytest.approx(2 / 3)
    dcg = 1 / math.log2(3) + 1 / math.log2(10)
    idcg = 1 + 1 / math.log2(3) + 1 / math.log2(4)
    assert ndcg_at_k(recs, rel) == pytest.approx(dcg / idcg)
    lo, hi = bootstrap_ci(np.array([0.1, 0.2, 0.3, 0.4]), 500, 1)
    assert 0.1 <= lo <= hi <= 0.4


def test_split_no_leakage_and_reproducible():                                   # TM03, TM15
    inter, games = generate(n_games=60, n_users=800, seed=5)
    df = inter.dropna()
    df = df[df.hours > 0]
    s1 = temporal_leave_n_out(df, 2.0, 100, 50, 5, 0.2, seed=42)
    s2 = temporal_leave_n_out(df, 2.0, 100, 50, 5, 0.2, seed=42)
    assert s1.test == s2.test and s1.val == s2.val
    assert not set(s1.test) & set(s1.val)
    train_pairs = set(zip(s1.train.user, s1.train.app_id))
    for u, items in {**s1.test, **s1.val}.items():
        assert items and not any((u, a) in train_pairs for a in items)
        # escondidos são os mais recentes do usuário
        played = df[(df.user == u) & (df.hours > 2.0)]
        kept = played[~played.app_id.isin(items)]
        if len(kept):
            assert played[played.app_id.isin(items)].date.min() >= kept.date.max()


def test_model_inputs_have_no_personal_attributes():                            # TM17
    inter, _ = generate(n_games=30, n_users=100)
    assert set(inter.columns) == {"user", "app_id", "hours", "date", "source"}
