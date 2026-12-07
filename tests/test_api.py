"""Testes da API com artefatos treinados na base sintética (TI01, TI03, TI04, TI12, TI22, TI30)."""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(sample_artifacts, tmp_path_factory, monkeypatch_module):
    db = tmp_path_factory.mktemp("db") / "test.db"
    monkeypatch_module.setenv("ARTIFACTS_DIR", str(sample_artifacts))
    monkeypatch_module.setenv("DATABASE_URL", str(db))
    monkeypatch_module.delenv("MODEL_RELEASE_BASE", raising=False)
    # nenhuma chamada externa durante a consulta (TI12)
    import requests
    import urllib.request

    def blocked(*a, **k):
        raise AssertionError("A API não pode chamar serviços externos durante a consulta.")
    monkeypatch_module.setattr(requests.Session, "request", blocked)
    monkeypatch_module.setattr(urllib.request, "urlopen", blocked)
    from api.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def monkeypatch_module():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


def a_game(client):
    for q in ("Neon", "Iron", "Lost", "Wild", "Silent"):
        items = [i for i in client.get("/games/search", params={"q": q}).json()["items"] if i["available"]]
        if items:
            return items[0]["app_id"]
    raise AssertionError("nenhum jogo encontrado")


def test_search_ignores_case_and_accents(client):
    a = client.get("/games/search", params={"q": "neon"}).json()["items"]
    b = client.get("/games/search", params={"q": "NÉON"}).json()["items"]
    assert a and a == b
    assert client.get("/games/search", params={"q": "zzzzqq"}).json()["items"] == []


def test_recommend_one_game(client):                                            # TI01
    g = a_game(client)
    r = client.post("/recommend", json={"games": [g]})
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) == 10
    ids = [i["app_id"] for i in items]
    assert g not in ids and len(set(ids)) == 10
    assert [i["score"] for i in items] == sorted((i["score"] for i in items), reverse=True)
    assert all(i["explanation"] and i["confidence"] in ("alta", "média", "baixa") for i in items)


@pytest.mark.parametrize("games,code", [([], 422), ([1, 2, 3, 4, 5, 6], 422), ([123456789], 404)])
def test_invalid_inputs(client, games, code):                                   # TI03
    r = client.post("/recommend", json={"games": games})
    assert r.status_code == code and r.json()["detail"]


def test_repeated_game_counts_once(client):
    g = a_game(client)
    r = client.post("/recommend", json={"games": [g, g, g, g, g, g]})
    assert r.status_code == 200


def test_filters(client):
    g = a_game(client)
    r = client.post("/recommend", json={"games": [g], "price_min": 0, "price_max": 10}).json()
    assert all(i["price"] is not None and 0 <= i["price"] <= 10 for i in r["items"])
    r = client.post("/recommend", json={"games": [g], "price_min": 50, "price_max": 10})
    assert r.status_code == 422


def test_cold_start_low_confidence(client, sample_artifacts):                   # TI04
    from playmatch.data import read_games
    games = read_games(sample_artifacts / "games.parquet")
    cold = games[games.players == 0].app_id.tolist()
    assert cold
    r = client.post("/recommend", json={"games": [int(cold[0])]}).json()
    assert r["items"] and all(i["confidence"] == "baixa" for i in r["items"])


def test_feedback_upsert(client):                                               # TI30
    g = a_game(client)
    body = {"vote_id": "voto-teste-123", "app_id": g, "query_games": [g], "useful": True}
    assert client.post("/feedback", json=body).json() == {"ok": True}
    body["useful"] = False
    assert client.post("/feedback", json=body).json() == {"ok": True}
    from api.main import STATE
    s = STATE.storage.summary()
    assert s["votos"] == 1 and s["taxa_util"] == 0.0


def test_model_endpoint(client, sample_artifacts):                              # TI22
    import json
    m = client.get("/model").json()
    saved = json.loads((sample_artifacts / "model.json").read_text(encoding="utf-8"))
    assert m["version"] == saved["version"] == "vtest"
    assert m["metrics"] == saved["metrics"] and m["limitations"]
