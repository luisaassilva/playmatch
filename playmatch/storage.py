"""Armazenamento de feedback e métricas de uso (RF07, RF15, RNF02).

Usa PostgreSQL (Supabase) quando DATABASE_URL está definida; caso contrário, SQLite local.
Nada que identifique o visitante é gravado: sem IP, sem cookie, sem user agent.
"""
from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from .config import DATA_DIR

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS feedback (
        vote_id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        model_version TEXT,
        app_id BIGINT NOT NULL,
        query_games TEXT,
        useful BOOLEAN NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS request_log (
        created_at TEXT NOT NULL,
        path TEXT NOT NULL,
        status INTEGER NOT NULL,
        duration_ms REAL NOT NULL)""",
]


class Storage:
    def __init__(self, url: str | None = None):
        self.url = url if url is not None else os.environ.get("DATABASE_URL", "")
        self.pg = self.url.startswith("postgres")
        self._lock = threading.Lock()
        if self.pg:
            import psycopg
            self._conn = psycopg.connect(self.url, autocommit=True)
            self.ph = "%s"
        else:
            path = Path(self.url) if self.url else DATA_DIR / "playmatch.db"
            path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(path), check_same_thread=False)
            self.ph = "?"
        for s in SCHEMA:
            self._exec(s)

    def _exec(self, sql, args=(), fetch=False):
        with self._lock:
            cur = self._conn.cursor()
            cur.execute(sql, args)
            rows = cur.fetchall() if fetch else None
            if not self.pg:
                self._conn.commit()
            return rows

    @staticmethod
    def now():
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def save_vote(self, vote_id: str, model_version: str, app_id: int, query_games: list[int], useful: bool):
        """Um voto por recomendação exibida: votar de novo troca o valor, sem duplicar (TU12)."""
        p = self.ph
        q = ",".join(str(int(g)) for g in query_games)
        self._exec(
            f"INSERT INTO feedback (vote_id, created_at, model_version, app_id, query_games, useful) "
            f"VALUES ({p},{p},{p},{p},{p},{p}) "
            f"ON CONFLICT (vote_id) DO UPDATE SET useful = excluded.useful, created_at = excluded.created_at",
            (vote_id, self.now(), model_version, int(app_id), q, bool(useful)))

    def log_request(self, path: str, status: int, duration_ms: float):
        p = self.ph
        self._exec(f"INSERT INTO request_log (created_at, path, status, duration_ms) VALUES ({p},{p},{p},{p})",
                   (self.now(), path, int(status), float(duration_ms)))

    def summary(self, model_version: str | None = None) -> dict:
        """Resumo usado na avaliação das próximas versões (RF15)."""
        p = self.ph
        if model_version:
            rows = self._exec(f"SELECT useful FROM feedback WHERE model_version = {p}", (model_version,), fetch=True)
        else:
            rows = self._exec("SELECT useful FROM feedback", fetch=True)
        votes = [bool(r[0]) for r in rows]
        lat = self._exec("SELECT duration_ms, status FROM request_log WHERE path = '/recommend'", fetch=True)
        durations = sorted(r[0] for r in lat)
        errors = sum(1 for r in lat if r[1] >= 500)
        p95 = durations[int(0.95 * (len(durations) - 1))] if durations else None
        return {
            "votos": len(votes),
            "taxa_util": (sum(votes) / len(votes)) if votes else None,
            "consultas": len(durations),
            "p95_ms": p95,
            "taxa_erro": (errors / len(durations)) if durations else None,
        }
