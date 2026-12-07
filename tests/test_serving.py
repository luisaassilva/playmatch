"""Combinação de vizinhos, filtros, confiança, gate e registro (TI02, TI05, TI07–TI09, TI14–TI19)."""
import json

import pandas as pd
import pytest

from playmatch.gate import decide
from playmatch.recommender import NeighborIndex, ServeConfig, confidence, rank, recommend
from playmatch import registry

CFG = ServeConfig(min_hours=2.0, conf_high=100, conf_medium=20)


def table(rows):
    return pd.DataFrame(rows, columns=["game", "neighbor", "score", "common", "pct", "source"])


@pytest.fixture
def idx_games():
    nb = table([
        (1, 10, 1.0, 150, 0.5, "collab"), (1, 11, 0.6, 30, 0.2, "collab"), (1, 12, 0.5, 5, 0.01, "collab"),
        (2, 11, 1.0, 120, 0.4, "collab"), (2, 13, 0.4, 0, 0.0, "content"), (2, 1, 0.9, 80, 0.3, "collab"),
    ])
    games = pd.DataFrame({
        "app_id": [1, 2, 10, 11, 12, 13],
        "title": ["A", "B", "J10", "J11", "J12", "J13"],
        "price": [10.0, 5.0, 0.0, 20.0, None, 15.0],
        "tags": [["Action"], ["RPG"], ["Action"], ["Puzzle"], ["Racing"], ["RPG"]],
        "genres": [["Action"], ["RPG"], ["Action"], ["Puzzle"], ["Racing"], ["RPG"]],
    })
    return NeighborIndex(nb), games


def test_combination_by_hand(idx_games):                                       # TI02
    idx, _ = idx_games
    r = rank(idx, [1, 2])
    assert [(j, round(s, 2)) for j, s, _ in r] == [(11, 1.6), (10, 1.0), (12, 0.5), (13, 0.4)]
    assert all(j not in (1, 2) for j, _, _ in r)                 # jogos informados ausentes
    assert dict((j, src) for j, _, src in r)[11] == 2            # contribuição maior veio de B


def test_confidence_boundaries():                                               # TI05
    assert confidence(100, "collab", CFG) == "alta"
    assert confidence(99, "collab", CFG) == "média"
    assert confidence(20, "collab", CFG) == "média"
    assert confidence(19, "collab", CFG) == "baixa"
    assert confidence(500, "content", CFG) == "baixa"


def test_price_filter(idx_games):                                               # TI07
    idx, games = idx_games
    items, warn = recommend(idx, games, [1, 2], CFG, price_min=0, price_max=15)
    assert [i["app_id"] for i in items] == [10, 13]              # gratuito = 0; sem preço sai
    assert warn and "filtros" in warn                            # TI09: menos de 10, com aviso


def test_different_genre_filter(idx_games):                                     # TI08
    idx, games = idx_games
    items, _ = recommend(idx, games, [1, 2], CFG, different_genre=True)
    assert all(not set(i["genres"]) & {"Action", "RPG"} for i in items)
    assert [i["app_id"] for i in items] == [11, 12]


def test_explanation_and_confidence_fields(idx_games):                         # TI06
    idx, games = idx_games
    items, _ = recommend(idx, games, [1], CFG)
    first = items[0]
    assert first["confidence"] == "alta"
    assert first["explanation"].startswith("50% de quem jogou mais de 2 h de A também jogou J10")
    low = [i for i in items if i["app_id"] == 12][0]
    assert low["confidence"] == "baixa"


# ------------------------------------------------------------ gate
BASE = {"popularidade": {"ndcg@10": 0.05, "coverage": 0.05, "novelty": 3.0},
        "similaridade por tags": {"ndcg@10": 0.03, "coverage": 0.9, "novelty": 5.0}}


def cand(ndcg, cov=0.5, nov=4.0):
    return {"ndcg@10": ndcg, "coverage": cov, "novelty": nov}


def test_gate_rejects_worse_than_production():                                  # TI14
    ok, why = decide(cand(0.10), BASE, {"ndcg@10": 0.12})
    assert not ok and "produção" in " ".join(why)


def test_gate_rejects_below_baseline():                                         # TI15
    ok, why = decide(cand(0.04), BASE, {"ndcg@10": 0.01})
    assert not ok and "popularidade" in " ".join(why)


def test_gate_rejects_popularity_bias():
    ok, _ = decide(cand(0.2, cov=0.01), BASE, None)
    assert not ok


def test_gate_approves_better():                                                # TI16
    ok, _ = decide(cand(0.12), BASE, {"ndcg@10": 0.12})
    assert ok


# ------------------------------------------------------------ registro de versões
def fake_candidate(d, version):
    d.mkdir(parents=True, exist_ok=True)
    (d / "neighbors.parquet").write_bytes(b"n" + version.encode())
    (d / "games.parquet").write_bytes(b"g")
    (d / "model.json").write_text(json.dumps({
        "version": version, "created_at": "2026-12-01", "data": {"users": 1}, "params": {"min_hours": 2},
        "metrics": {"served": {"ndcg@10": 0.1}}, "gate": {"approved": True}}))
    return d


def test_registry_publish_and_restore(tmp_path):                                # TI17, TI18
    base = tmp_path / "artifacts"
    registry.publish(fake_candidate(tmp_path / "c1", "v1"), base)
    registry.publish(fake_candidate(tmp_path / "c2", "v2"), base)
    reg = registry.load(base)
    assert reg["current"] == "v2" and [v["version"] for v in reg["versions"]] == ["v1", "v2"]
    assert all({"created_at", "data", "params", "metrics"} <= set(v) for v in reg["versions"])
    registry.restore("v1", base)
    assert (base / "current" / "neighbors.parquet").read_bytes() == b"nv1"
    assert registry.load(base)["current"] == "v1"


def test_registry_missing_artifact_keeps_previous(tmp_path):                    # TI19
    base = tmp_path / "artifacts"
    registry.publish(fake_candidate(tmp_path / "c1", "v1"), base)
    broken = fake_candidate(tmp_path / "c2", "v2")
    (broken / "neighbors.parquet").unlink()
    with pytest.raises(FileNotFoundError):
        registry.publish(broken, base)
    assert registry.load(base)["current"] == "v1"
    assert (base / "current" / "neighbors.parquet").read_bytes() == b"nv1"
