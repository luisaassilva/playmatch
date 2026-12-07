"""Exporta os artefatos atuais para web/data, para a página funcionar sem a API (modo demonstração).

A página tenta a API primeiro; se ela não responder, usa estes arquivos e faz a mesma combinação
de vizinhos no navegador. Votos não são registrados nesse modo.

Uso: python -m playmatch.export_web [--artifacts artifacts/current] [--out web/data]
"""
import argparse
import json
import math
from pathlib import Path

import pandas as pd

from .config import ARTIFACTS_DIR, ROOT
from .data import read_games


def _clean(v):
    return None if isinstance(v, float) and math.isnan(v) else v


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--artifacts", default=str(ARTIFACTS_DIR / "current"))
    ap.add_argument("--out", default=str(ROOT / "web" / "data"))
    a = ap.parse_args(argv)
    src, out = Path(a.artifacts), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    m = json.loads((src / "model.json").read_text(encoding="utf-8"))
    model = {
        "version": m["version"], "created_at": m["created_at"], "selected_model": m["selected_model"],
        "min_hours": m["params"]["min_hours"],
        "confidence_thresholds": {"alta": m["params"]["conf_high"], "média": m["params"]["conf_medium"]},
        "data": m["data"], "metrics": m["metrics"], "gate": m["gate"], "limitations": m["limitations"],
    }
    games = read_games(src / "games.parquet")
    nb = pd.read_parquet(src / "neighbors.parquet").sort_values(["game", "score"], ascending=[True, False])
    neighbors = {
        str(int(g)): [[int(r.neighbor), round(float(r.score), 5), int(r.common), round(float(r.pct), 5),
                       1 if r.source == "content" else 0] for r in part.itertuples()]
        for g, part in nb.groupby("game", sort=False)
    }
    payload = {
        "model": model,
        "games": [{"app_id": int(r.app_id), "title": r.title, "price": _clean(r.price), "genres": list(r.genres),
                   "players": int(r.players)} for r in games.itertuples()],
        "neighbors": neighbors,
    }
    (out / "playmatch.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                                        encoding="utf-8")
    print(f"{len(payload['games'])} jogos e {len(nb)} vizinhos exportados para {out / 'playmatch.json'}")


if __name__ == "__main__":
    main()
