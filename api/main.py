"""API de recomendação do PlayMatch (etapa 7).

Só lê artefatos pré-calculados: não chama a Steam Web API nem treina nada durante a consulta (RNF04).

Variáveis de ambiente:
    ARTIFACTS_DIR       pasta com neighbors.parquet, games.parquet e model.json (padrão: artifacts/current)
    MODEL_RELEASE_BASE  URL base de uma GitHub Release; se definida, baixa os artefatos dela ao iniciar
                        ex.: https://github.com/<usuario>/playmatch/releases/latest/download
    ALLOWED_ORIGINS     domínios liberados no CORS, separados por vírgula (padrão: *)
    DATABASE_URL        PostgreSQL (Supabase) para votos e logs; sem ela, usa SQLite local
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import time
import unicodedata
import urllib.request
from contextlib import asynccontextmanager
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from playmatch.config import ARTIFACTS_DIR
from playmatch.data import read_games
from playmatch.recommender import NeighborIndex, ServeConfig, recommend
from playmatch.storage import Storage

log = logging.getLogger("playmatch")
FILES = ["neighbors.parquet", "games.parquet", "model.json"]


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


class State:
    model: dict
    games: pd.DataFrame
    index: NeighborIndex
    cfg: ServeConfig
    storage: Storage | None


STATE = State()


def resolve_artifacts() -> Path:
    base = os.environ.get("MODEL_RELEASE_BASE")
    if base:
        dest = Path(tempfile.gettempdir()) / "playmatch_artifacts"
        dest.mkdir(exist_ok=True)
        try:
            for f in FILES:
                urllib.request.urlretrieve(f"{base.rstrip('/')}/{f}", dest / f)
            return dest
        except Exception as e:  # sem release ainda: usa os artefatos que vêm no repositório
            log.warning("Não foi possível baixar a release (%s); usando artefatos locais.", e)
    return Path(os.environ.get("ARTIFACTS_DIR", ARTIFACTS_DIR / "current"))


def load_artifacts(path: Path):
    model = json.loads((path / "model.json").read_text(encoding="utf-8"))
    games = read_games(path / "games.parquet")
    games["title_norm"] = games["title"].map(_norm)
    neighbors = pd.read_parquet(path / "neighbors.parquet")
    p = model["params"]
    STATE.model = model
    STATE.games = games
    STATE.index = NeighborIndex(neighbors)
    STATE.cfg = ServeConfig(min_hours=p["min_hours"], conf_high=p["conf_high"], conf_medium=p["conf_medium"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_artifacts(resolve_artifacts())
    try:
        STATE.storage = Storage()
    except Exception as e:
        log.error("Banco indisponível (%s); votos e logs desativados.", e)
        STATE.storage = None
    yield


app = FastAPI(title="PlayMatch API", version="1.0.0", lifespan=lifespan,
              description="Recomendação de jogos de PC por afinidade de público.")
origins = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"], allow_headers=["*"])


@app.middleware("http")
async def timing(request: Request, call_next):
    """Registra caminho, status e tempo de resposta. Sem IP nem cabeçalhos (RF15, RNF02)."""
    t0 = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        ms = (time.perf_counter() - t0) * 1000
        if STATE.__dict__.get("storage") and request.url.path in ("/recommend", "/feedback"):
            try:
                STATE.storage.log_request(request.url.path, status, ms)
            except Exception:
                pass


# ------------------------------------------------------------ modelos de entrada
class RecommendIn(BaseModel):
    games: list[int] = Field(..., description="1 a 5 app_ids da Steam")
    price_min: float | None = Field(None, ge=0)
    price_max: float | None = Field(None, ge=0)
    different_genre: bool = False

    @field_validator("games")
    @classmethod
    def check_games(cls, v):
        v = list(dict.fromkeys(v))                 # repetido conta uma vez
        if not 1 <= len(v) <= 5:
            raise ValueError("Informe de 1 a 5 jogos diferentes.")
        return v


class FeedbackIn(BaseModel):
    vote_id: str = Field(..., min_length=8, max_length=64, description="id aleatório gerado pela página")
    app_id: int
    query_games: list[int] = Field(default_factory=list, max_length=5)
    useful: bool


# ------------------------------------------------------------ endpoints
@app.get("/health")
def health():
    return {"status": "ok", "model_version": STATE.model["version"]}


@app.get("/games/search")
def search(q: str, limit: int = 8):
    """Autocompletar: ignora maiúsculas e acentos; prioriza títulos que começam com o texto."""
    qn = _norm(q.strip())
    if len(qn) < 2:
        return {"items": []}
    g = STATE.games
    hit = g[g["title_norm"].str.contains(qn, regex=False)]
    hit = hit.assign(_starts=~hit["title_norm"].str.startswith(qn)).sort_values(
        ["_starts", "players", "title"], ascending=[True, False, True])
    items = [{"app_id": int(r.app_id), "title": r.title, "available": int(r.app_id) in STATE.index}
             for r in hit.head(max(1, min(limit, 20))).itertuples()]
    return {"items": items}


@app.post("/recommend")
def post_recommend(body: RecommendIn):
    if body.price_min is not None and body.price_max is not None and body.price_min > body.price_max:
        raise HTTPException(422, "O preço mínimo não pode ser maior que o máximo.")
    known = set(STATE.games["app_id"].tolist())
    missing = [g for g in body.games if g not in known]
    if missing:
        raise HTTPException(404, f"Jogo(s) não encontrado(s) na base: {missing}.")
    usable = [g for g in body.games if g in STATE.index]
    if not usable:
        raise HTTPException(422, "Ainda não há dados suficientes sobre os jogos informados.")
    items, warning = recommend(STATE.index, STATE.games, usable, STATE.cfg, k=10, price_min=body.price_min,
                               price_max=body.price_max, different_genre=body.different_genre)
    return {"model_version": STATE.model["version"], "items": items, "warning": warning}


@app.post("/feedback")
def post_feedback(body: FeedbackIn):
    if STATE.storage is None:
        raise HTTPException(503, "Registro de votos indisponível no momento.")
    STATE.storage.save_vote(body.vote_id, STATE.model["version"], body.app_id, body.query_games, body.useful)
    return {"ok": True}


@app.get("/model")
def model_info():
    """Dados da seção pública da página (RF08)."""
    m = STATE.model
    return {
        "version": m["version"], "created_at": m["created_at"], "selected_model": m["selected_model"],
        "min_hours": m["params"]["min_hours"],
        "confidence_thresholds": {"alta": m["params"]["conf_high"], "média": m["params"]["conf_medium"]},
        "data": m["data"], "metrics": m["metrics"], "gate": m["gate"], "limitations": m["limitations"],
    }


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("erro inesperado")
    return JSONResponse(status_code=500, content={"detail": "Erro interno. Tente novamente."})
