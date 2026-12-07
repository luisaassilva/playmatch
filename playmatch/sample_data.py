"""Base SINTÉTICA para desenvolvimento, testes e demonstração.

Os jogos e jogadores são fictícios. Cada "público" joga um grupo de jogos de gêneros variados,
então a afinidade de público não coincide com a similaridade por tags, como na base real.
Alguns jogos recentes têm pouquíssimos jogadores, para exercitar a partida a frio.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import GENRES

ADJ = ["Crimson", "Hollow", "Neon", "Silent", "Iron", "Lost", "Frozen", "Golden", "Broken", "Wild", "Hidden",
       "Ashen", "Lunar", "Solar", "Rusty", "Velvet", "Electric", "Ancient", "Paper", "Shattered"]
NOUN = ["Harbor", "Kingdom", "Drift", "Frontier", "Tides", "Circuit", "Orchard", "Citadel", "Abyss", "Garden",
        "Express", "Colony", "Legends", "Signal", "Dungeon", "Skies", "Workshop", "Arena", "Voyage", "Hollow"]
SUFFIX = ["", "", "", " II", " Tactics", " Online", " Remastered", " Deluxe", " Origins", " Chronicles"]
DESC_TAGS = ["Singleplayer", "Multiplayer", "Co-op", "Pixel Graphics", "Open World", "Story Rich", "Atmospheric",
             "Difficult", "Relaxing", "Funny", "Sci-fi", "Fantasy", "Retro", "Crafting", "Building", "Turn-Based",
             "Fast-Paced", "Exploration", "Base Building", "Management", "Indie", "Casual", "Physics", "Stealth"]


def generate(n_games: int = 240, n_users: int = 3000, n_audiences: int = 8, n_cold: int = 12,
             seed: int = 7) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)

    titles, used = [], set()
    while len(titles) < n_games:
        t = f"{rng.choice(ADJ)} {rng.choice(NOUN)}{rng.choice(SUFFIX)}"
        if t not in used:
            used.add(t)
            titles.append(t)

    app_ids = np.arange(10_000, 10_000 + n_games * 10, 10)
    audience = rng.integers(0, n_audiences, n_games)          # público principal de cada jogo
    # cada público tem 2 gêneros "preferidos", mas joga de tudo
    aud_genres = [rng.choice(GENRES, 2, replace=False) for _ in range(n_audiences)]
    games = []
    for i in range(n_games):
        if rng.random() < 0.55:
            g1 = rng.choice(aud_genres[audience[i]])
        else:
            g1 = rng.choice(GENRES)
        genres = [g1] + ([rng.choice(GENRES)] if rng.random() < 0.35 else [])
        genres = list(dict.fromkeys(genres))
        extra = list(rng.choice(DESC_TAGS, rng.integers(2, 6), replace=False))
        tags = genres + extra
        price = float(rng.choice([0.0, 4.99, 9.99, 14.99, 19.99, 29.99, 39.99, 59.99]))
        if rng.random() < 0.03:
            price = np.nan                                     # jogo sem preço informado
        desc = (f"{titles[i]} is a {' and '.join(g.lower() for g in genres)} game with "
                f"{', '.join(t.lower() for t in extra)} elements.")
        games.append({"app_id": int(app_ids[i]), "title": titles[i], "price": price, "tags": tags,
                      "description": desc, "date_release": pd.Timestamp("2015-01-01")
                      + pd.Timedelta(days=int(rng.integers(0, 3650)))})
    games = pd.DataFrame(games)

    # popularidade com cauda longa
    pop = rng.pareto(2.5, n_games) + 1
    cold = rng.choice(n_games, n_cold, replace=False)
    pop[cold] = 0.0
    games.loc[cold, "date_release"] = pd.Timestamp("2026-11-01")

    rows = []
    start = pd.Timestamp("2023-01-01")
    for u in range(n_users):
        auds = rng.choice(n_audiences, rng.integers(1, 3), replace=False)
        weights = pop * np.where(np.isin(audience, auds), 40.0, 1.0)
        weights = weights / weights.sum()
        n = int(np.clip(rng.lognormal(2.3, 0.6), 3, 60))
        chosen = rng.choice(n_games, size=min(n, int((weights > 0).sum())), replace=False, p=weights)
        for gi in chosen:
            hours = float(np.round(rng.lognormal(2.0, 1.4), 1))
            if rng.random() < 0.08:
                hours = 0.0                                    # jogo de pacote nunca aberto
            rows.append((f"u{u:05d}", int(app_ids[gi]), hours,
                         start + pd.Timedelta(days=int(rng.integers(0, 1000)))))
    # poucos jogadores nos jogos novos (partida a frio)
    for gi in cold:
        for u in rng.choice(n_users, rng.integers(0, 3), replace=False):
            rows.append((f"u{u:05d}", int(app_ids[gi]), 3.0, pd.Timestamp("2026-11-20")))
    # alguns registros inválidos, para a limpeza ter o que remover
    rows.append(("u00000", int(app_ids[0]), -5.0, start))
    rows.append((None, int(app_ids[1]), 10.0, start))

    inter = pd.DataFrame(rows, columns=["user", "app_id", "hours", "date"])
    inter["source"] = "sample"
    return inter, games
