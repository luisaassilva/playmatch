"""Treino, avaliação e gate de qualidade (etapas 3 a 6 da arquitetura).

Exemplos:
    python -m playmatch.train --source sample --publish-local        # base sintética
    python -m playmatch.train --source parquet --kaggle data/kaggle --steam data/steam/interactions.parquet

Código de saída: 0 = aprovada (artefatos em --out), 3 = reprovada pelo gate.
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import __version__
from .config import ARTIFACTS_DIR, DATA_DIR, Params
from .data import build_matrix, clean, load_interactions, normalize_games, read_games, save_games
from .evaluation import evaluate, popularity_recommender, temporal_leave_n_out, user_inputs
from .gate import decide
from .models import als_neighbors, hybrid, itemitem_pmi, tfidf_neighbors
from .recommender import NeighborIndex, top_k

GRID_HOURS = [1.0, 2.0, 5.0]
GRID_SHRINK = [0.0, 10.0, 50.0]
GRID_HYBRID_K = [10.0, 30.0, 100.0]


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


# ------------------------------------------------------------ dados
def load_source(args) -> tuple[pd.DataFrame, pd.DataFrame]:
    if args.source == "sample":
        from .sample_data import generate
        inter, games = generate()
        return inter, normalize_games(games)
    kdir = Path(args.kaggle)
    inter = load_interactions([kdir / "interactions.parquet", Path(args.steam)])
    games = read_games(kdir / "games.parquet")
    extra = Path(args.steam).parent / "games_extra.parquet"
    if extra.exists():
        games = pd.concat([games, read_games(extra)], ignore_index=True).drop_duplicates("app_id")
    return inter, games


# ------------------------------------------------------------ modelos
def train_models(df, games, content, params, with_als=True) -> dict:
    M = build_matrix(df, params.min_hours)
    players = pd.Series(M.players, index=M.items)
    ii = itemitem_pmi(M, params)
    out = {"matrix": M, "players": players, "item-item": ii,
           "híbrido (item-item + TF-IDF)": hybrid(ii, content, players, params)}
    if with_als:
        als = als_neighbors(M, params)
        if als is not None:
            out["ALS"] = als
            out["híbrido (ALS + TF-IDF)"] = hybrid(als, content, players, params)
    return out


def make_eval(holdout, inputs, popularity, n_users, n_catalog, params):
    def run(fn):
        return evaluate(fn, holdout, inputs, popularity, n_users, n_catalog, k=params.k,
                        bootstrap=params.bootstrap, seed=params.seed)
    return run


def table_fn(table, k):
    idx = NeighborIndex(table)
    return lambda inp: top_k(idx, inp, k)


# ------------------------------------------------------------ pipeline
def run(args) -> int:
    t0 = time.time()
    small = args.source == "sample"
    params = Params(seed=args.seed,
                    test_users=args.test_users or (800 if small else 2000),
                    val_users=args.val_users or (400 if small else 1000))
    protocol_hours = params.min_hours            # limiar fixo do protocolo (define o que é "relevante")

    log("Carregando dados")
    raw, games = load_source(args)
    composition = raw["source"].value_counts(normalize=True).round(4).to_dict()

    log("Limpando e montando a matriz")
    df, report = clean(raw, games, params)
    # jogos novos/raros saem do colaborativo, mas continuam no catálogo (partida a frio)
    catalog = games[games["app_id"].isin(raw["app_id"].dropna().astype("int64"))].reset_index(drop=True)
    content = tfidf_neighbors(catalog, params)

    log("Dividindo treino / validação / teste (temporal + leave-n-out)")
    split = temporal_leave_n_out(df, protocol_hours, params.test_users, params.val_users,
                                 params.min_user_games, params.holdout_frac, params.seed)
    n_users = df["user"].nunique()
    n_catalog = len(catalog)
    train_players = (split.train[split.train["hours"] > protocol_hours].groupby("app_id")["user"].nunique())
    val_inputs = user_inputs(split.train, split.val.keys(), protocol_hours)
    test_inputs = user_inputs(split.train, split.test.keys(), protocol_hours)
    ev_val = make_eval(split.val, val_inputs, train_players, n_users, n_catalog, replace(params, bootstrap=1))
    ev_test = make_eval(split.test, test_inputs, train_players, n_users, n_catalog, params)

    # ---- busca em grade SÓ na validação (TM04)
    grid_log = []
    best = params
    if not args.no_grid:
        log("Busca em grade na validação")
        best_score = -1.0
        for h, sh, hk in itertools.product(GRID_HOURS, GRID_SHRINK, GRID_HYBRID_K):
            p = replace(params, min_hours=h, shrink=sh, hybrid_k=hk)
            M = build_matrix(split.train, p.min_hours)
            players = pd.Series(M.players, index=M.items)
            tab = hybrid(itemitem_pmi(M, p), content, players, p)
            score = ev_val(table_fn(tab, p.k))["ndcg@10"]
            grid_log.append({"min_hours": h, "shrink": sh, "hybrid_k": hk, "val_ndcg@10": round(score, 5)})
            if score > best_score:
                best_score, best = score, p
        log(f"Melhor na validação: min_hours={best.min_hours}, shrink={best.shrink}, hybrid_k={best.hybrid_k}")
    params = best

    log("Treinando modelos no conjunto de treino")
    models = train_models(split.train, catalog, content, params, with_als=not args.no_als)

    # ---- seleção do modelo servido, também na validação
    candidates = [m for m in ("híbrido (item-item + TF-IDF)", "híbrido (ALS + TF-IDF)") if m in models]
    val_scores = {m: ev_val(table_fn(models[m], params.k))["ndcg@10"] for m in candidates}
    selected = max(val_scores, key=val_scores.get)
    log(f"Modelo selecionado na validação: {selected}")

    log("Avaliando no teste")
    test = {
        "popularidade": ev_test(popularity_recommender(train_players, params.k)),
        "similaridade por tags": ev_test(table_fn(content, params.k)),
    }
    for m in ("item-item", "ALS", "híbrido (item-item + TF-IDF)", "híbrido (ALS + TF-IDF)"):
        if m in models:
            test[m] = ev_test(table_fn(models[m], params.k))
    served = test[selected]

    production = None
    prod_dir = Path(args.production)
    if (prod_dir / "neighbors.parquet").exists():
        prod_tab = pd.read_parquet(prod_dir / "neighbors.parquet")
        production = ev_test(table_fn(prod_tab, params.k))   # mesmo teste congelado (TM07)

    approved, reasons = decide(served, {"popularidade": test["popularidade"],
                                        "similaridade por tags": test["similaridade por tags"]}, production)
    log(("APROVADA: " if approved else "REPROVADA: ") + " ".join(reasons))

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    version = args.version or now.strftime("v%Y.%m.%d-%H%M")
    model_info = {
        "version": version,
        "code_version": __version__,
        "created_at": now.isoformat(timespec="seconds"),
        "selected_model": selected,
        "params": params.to_dict(),
        "data": {
            "source": args.source,
            "users": int(n_users), "games_collab": int(df["app_id"].nunique()), "games_catalog": int(n_catalog),
            "interactions": int(len(df)), "composition": composition, "cleaning": report,
        },
        "protocol": {
            "split": "temporal + leave-n-out", "holdout_frac": params.holdout_frac,
            "min_user_games": params.min_user_games, "relevance_min_hours": protocol_hours,
            "test_users": len(split.test), "val_users": len(split.val), "seed": params.seed,
            "bootstrap": params.bootstrap, "k": params.k,
        },
        "grid_search": grid_log,
        "validation": {m: round(s, 5) for m, s in val_scores.items()},
        "metrics": {"test": test, "served": served, "production_on_same_test": production},
        "gate": {"approved": approved, "reasons": reasons},
        "usage": _usage_summary(),
        "limitations": _limitations(args.source, test, selected),
        "train_seconds": round(time.time() - t0, 1),
    }
    (out / "gate.json").write_text(json.dumps(model_info["gate"], indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "report.json").write_text(json.dumps(model_info, indent=2, ensure_ascii=False, default=float),
                                     encoding="utf-8")
    if not approved:
        log("Nada publicado; a versão anterior continua no ar.")
        return 3

    log("Treinando a versão final com todos os dados limpos e os parâmetros escolhidos")
    final = train_models(df, catalog, content, params, with_als=selected.startswith("híbrido (ALS"))
    table = final[selected]
    players = final["players"]
    cat = catalog.copy()
    cat["players"] = cat["app_id"].map(players).fillna(0).astype(int)
    save_games(cat[["app_id", "title", "price", "tags", "genres", "players", "date_release"]], out / "games.parquet")
    table.to_parquet(out / "neighbors.parquet", index=False)
    (out / "model.json").write_text(json.dumps(model_info, indent=2, ensure_ascii=False, default=float),
                                    encoding="utf-8")
    log(f"Artefatos da versão {version} gravados em {out}")

    if args.publish_local:
        from .registry import publish
        publish(out, Path(args.artifacts))
        log(f"Versão {version} publicada em {Path(args.artifacts) / 'current'}")
    return 0


def _usage_summary():
    try:
        from .storage import Storage
        return Storage().summary()
    except Exception as e:                       # banco indisponível não bloqueia o treino
        return {"erro": str(e)}


def _limitations(source, test, selected):
    lim = []
    if source == "sample":
        lim.append("Versão de demonstração treinada com base SINTÉTICA (jogos e jogadores fictícios).")
    else:
        lim.append("O dataset do Kaggle só contém usuários que escreveram review e só os jogos que eles avaliaram.")
        lim.append("Jogos lançados depois do recorte do dataset dependem da coleta pela Steam Web API.")
    lim.append("Jogos com poucos jogadores são recomendados por conteúdo e marcados como baixa confiança.")
    lim.append("Recomendações refletem o comportamento dos jogadores da base, não a qualidade dos jogos.")
    return lim


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=["sample", "parquet"], default="sample")
    ap.add_argument("--kaggle", default=str(DATA_DIR / "kaggle"))
    ap.add_argument("--steam", default=str(DATA_DIR / "steam" / "interactions.parquet"))
    ap.add_argument("--out", default=str(ARTIFACTS_DIR / "candidate"))
    ap.add_argument("--production", default=str(ARTIFACTS_DIR / "current"))
    ap.add_argument("--artifacts", default=str(ARTIFACTS_DIR))
    ap.add_argument("--publish-local", action="store_true")
    ap.add_argument("--no-grid", action="store_true")
    ap.add_argument("--no-als", action="store_true")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--test-users", type=int, default=None)
    ap.add_argument("--val-users", type=int, default=None)
    ap.add_argument("--version", default=None)
    args = ap.parse_args(argv)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
