"""Converte o dataset do Kaggle em Parquet agregado (rodado uma única vez).

Baixe antes com:
    kaggle datasets download -d antonkozyriev/game-recommendations-on-steam -p data/raw --unzip
Depois:
    python -m playmatch.prepare_kaggle --raw data/raw --out data/kaggle
"""
import argparse
from pathlib import Path

from .data import load_kaggle, save_games


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--out", default="data/kaggle")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    inter, games = load_kaggle(Path(a.raw))
    inter.to_parquet(out / "interactions.parquet", index=False)
    save_games(games, out / "games.parquet")
    print(f"{len(inter):,} interações e {len(games):,} jogos gravados em {out}")


if __name__ == "__main__":
    main()
