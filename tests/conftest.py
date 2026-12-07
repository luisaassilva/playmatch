import os
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

from playmatch.data import normalize_games  # noqa: E402


@pytest.fixture
def tiny():
    """Base mínima com resultados que dá para calcular à mão.

    Jogos: 1 (Action), 2 (RPG), 3 (Action, Puzzle), 4 (Strategy), 5 (sem jogadores: partida a frio).
    """
    games = normalize_games(pd.DataFrame({
        "app_id": [1, 2, 3, 4, 5],
        "title": ["Alpha", "Beta", "Gamma", "Delta", "Épsilon Novo"],
        "price": [0.0, 9.99, 19.99, None, 4.99],
        "tags": [["Action", "Fast"], ["RPG", "Story"], ["Action", "Puzzle"], ["Strategy"], ["RPG", "Story"]],
        "description": ["", "", "", "", ""],
    }))
    rows = []
    # 10 usuários jogam 1 e 2 (público em comum entre gêneros diferentes)
    for u in range(10):
        rows += [(f"a{u}", 1, 10.0), (f"a{u}", 2, 5.0)]
    # 4 usuários jogam 1 e 3
    for u in range(4):
        rows += [(f"b{u}", 1, 3.0), (f"b{u}", 3, 3.0)]
    # 6 usuários jogam só 4; 2 usuários jogam 3 e 4
    for u in range(6):
        rows += [(f"c{u}", 4, 8.0)]
    for u in range(2):
        rows += [(f"d{u}", 3, 4.0), (f"d{u}", 4, 4.0)]
    inter = pd.DataFrame(rows, columns=["user", "app_id", "hours"])
    inter["date"] = pd.Timestamp("2024-01-01")
    inter["source"] = "test"
    return inter, games


@pytest.fixture(scope="session")
def sample_artifacts(tmp_path_factory):
    """Treina na base sintética (rápido: sem busca em grade e sem ALS) e devolve a pasta de artefatos."""
    from playmatch.train import main
    out = tmp_path_factory.mktemp("cand")
    code = main(["--source", "sample", "--out", str(out), "--production", str(out / "nada"),
                 "--no-grid", "--no-als", "--test-users", "300", "--val-users", "150", "--version", "vtest"])
    assert code == 0
    return out
