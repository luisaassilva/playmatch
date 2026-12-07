"""Parâmetros do PlayMatch. Valores padrão; a busca em grade pode sobrescrever alguns."""
from dataclasses import dataclass, field, asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
ARTIFACTS_DIR = ROOT / "artifacts"

# Gêneros usados pelo filtro "gênero diferente" (subconjunto das tags da Steam).
GENRES = [
    "Action", "Adventure", "RPG", "Strategy", "Simulation", "Sports", "Racing",
    "Puzzle", "Platformer", "Shooter", "Survival", "Horror", "Fighting",
    "Roguelike", "Sandbox", "Card Game", "Visual Novel", "MMORPG",
]


@dataclass
class Params:
    # Limpeza
    min_hours: float = 2.0          # horas mínimas para contar como "jogou" (hiperparâmetro)
    min_players_per_game: int = 5   # jogos com menos jogadores são removidos do colaborativo
    # Item-item
    shrink: float = 10.0            # encolhimento do PMI para coocorrências pequenas
    min_common: int = 3             # mínimo de jogadores em comum para um par existir
    n_neighbors: int = 50           # vizinhos pré-calculados por jogo (RF12)
    # Híbrido
    hybrid_k: float = 30.0          # w = n / (n + k): peso do colaborativo cresce com n jogadores
    # Confiança (jogadores em comum entre os jogos)
    conf_high: int = 100
    conf_medium: int = 20
    # ALS
    als_factors: int = 32
    als_regularization: float = 0.1
    als_iterations: int = 15
    # Avaliação
    seed: int = 42
    test_users: int = 2000
    val_users: int = 1000
    min_user_games: int = 5
    holdout_frac: float = 0.2
    k: int = 10
    bootstrap: int = 1000
    extra: dict = field(default_factory=dict)

    def to_dict(self):
        return asdict(self)
