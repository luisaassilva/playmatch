"""Coleta com a Steam Web API simulada (TI23, TI24, TI25, TI26)."""
import pandas as pd
import pytest

from playmatch.anonymize import MissingSaltError, hash_steamid
from playmatch.collect_steam import SteamClient, collect

SALT = b"sal-de-teste"
PUBLIC = {"111": [10, 20], "222": [20, 30], "444": [10]}
PRIVATE = {"333"}
FRIENDS = {"111": ["222", "333"], "222": ["444"], "333": [], "444": []}


class FakeResp:
    def __init__(self, data, status=200):
        self._d, self.status_code = data, status

    def json(self):
        return self._d

    def raise_for_status(self):
        pass


class FakeSession:
    def __init__(self, limit_after=None):
        self.n, self.limit_after = 0, limit_after

    def get(self, url, params=None, timeout=None):
        self.n += 1
        if self.limit_after is not None and self.n > self.limit_after:
            return FakeResp({}, 429)
        if "GetPlayerSummaries" in url:
            ids = params["steamids"].split(",")
            return FakeResp({"response": {"players": [
                {"steamid": i, "communityvisibilitystate": 1 if i in PRIVATE else 3} for i in ids]}})
        if "GetOwnedGames" in url:
            return FakeResp({"response": {"games": [{"appid": a, "playtime_forever": 300} for a in PUBLIC[params["steamid"]]]}})
        if "GetFriendList" in url:
            return FakeResp({"friendslist": {"friends": [{"steamid": f} for f in FRIENDS[params["steamid"]]]}})
        if "appdetails" in url:
            a = str(params["appids"])
            return FakeResp({a: {"success": True, "data": {"name": f"Jogo {a}", "is_free": True,
                                                           "genres": [{"description": "Action"}]}}})
        raise AssertionError(url)


def test_hash_is_stable_and_salted(monkeypatch):                                # TI25
    assert hash_steamid("111", SALT) == hash_steamid("111", SALT)
    assert hash_steamid("111", SALT) != hash_steamid("111", b"outro")
    monkeypatch.delenv("PLAYMATCH_SALT", raising=False)
    with pytest.raises(MissingSaltError):
        hash_steamid("111")


def test_collect_public_only_and_anonymized(tmp_path):                          # TI24, TI25, TI26
    stats = collect(SteamClient("k", 1000, FakeSession()), ["111"], SALT, tmp_path, known_games={10, 20})
    df = pd.read_parquet(tmp_path / "interactions.parquet")
    assert stats["perfis_publicos"] == 3 and stats["perfis_privados"] == 1
    assert set(df["user"]) == {hash_steamid(s, SALT) for s in PUBLIC}
    assert (df["hours"] == 5.0).all()
    # nenhum SteamID em claro em nenhum arquivo gravado
    for f in tmp_path.iterdir():
        content = f.read_bytes()
        for sid in ["111", "222", "333", "444"]:
            assert f'"{sid}"'.encode() not in content and f"\x00{sid}\x00".encode() not in content
        assert b"steamid" not in content.lower()
    extra = pd.read_parquet(tmp_path / "games_extra.parquet")
    assert list(extra["app_id"]) == [30]                         # dados da loja só do jogo novo


def test_rate_limit_stops_and_resumes_without_duplicates(tmp_path):            # TI23
    s1 = collect(SteamClient("k", 1000, FakeSession(limit_after=3)), ["111"], SALT, tmp_path, {10, 20, 30})
    assert s1["parou_por_limite"]
    n1 = len(pd.read_parquet(tmp_path / "interactions.parquet"))
    collect(SteamClient("k", 1000, FakeSession()), ["111"], SALT, tmp_path, {10, 20, 30})
    df = pd.read_parquet(tmp_path / "interactions.parquet")
    assert not df.duplicated(["user", "app_id"]).any()
    assert len(df) == 5 and n1 < 5


def test_budget_respected(tmp_path):
    c = SteamClient("k", 2, FakeSession())
    stats = collect(c, ["111"], SALT, tmp_path, {10, 20, 30})
    assert c.calls <= 2 and stats["parou_por_limite"]
