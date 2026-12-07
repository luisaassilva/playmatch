"""Registro de versões do modelo (RF14, RNF07).

Cada versão aprovada fica em artifacts/registry.json com data, volume de dados, parâmetros,
métricas e decisão do gate. Em produção, cada versão também vira uma GitHub Release
(ver .github/workflows/train.yml), o que permite restaurar versões antigas.

Uso local:
    python -m playmatch.registry list
    python -m playmatch.registry restore <versao>
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from .config import ARTIFACTS_DIR

ARTIFACT_FILES = ["neighbors.parquet", "games.parquet", "model.json"]


def registry_path(base: Path = ARTIFACTS_DIR) -> Path:
    return Path(base) / "registry.json"


def load(base: Path = ARTIFACTS_DIR) -> dict:
    p = registry_path(base)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"current": None, "versions": []}


def save(reg: dict, base: Path = ARTIFACTS_DIR):
    registry_path(base).write_text(json.dumps(reg, indent=2, ensure_ascii=False), encoding="utf-8")


def publish(candidate_dir: Path, base: Path = ARTIFACTS_DIR) -> str:
    """Copia a candidata aprovada para artifacts/current e guarda uma cópia em artifacts/versions/<v>."""
    candidate_dir, base = Path(candidate_dir), Path(base)
    model = json.loads((candidate_dir / "model.json").read_text(encoding="utf-8"))
    version = model["version"]
    for f in ARTIFACT_FILES:
        if not (candidate_dir / f).exists():
            raise FileNotFoundError(f"Artefato ausente: {f}. Publicação cancelada; versão anterior mantida.")
    vdir = base / "versions" / version
    vdir.mkdir(parents=True, exist_ok=True)
    tmp = base / "current.tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    for f in ARTIFACT_FILES:
        shutil.copy2(candidate_dir / f, vdir / f)
        shutil.copy2(candidate_dir / f, tmp / f)
    cur = base / "current"
    if cur.exists():
        shutil.rmtree(cur)
    tmp.rename(cur)                                   # troca no fim, de uma vez
    reg = load(base)
    reg["versions"] = [v for v in reg["versions"] if v["version"] != version] + [{
        "version": version, "created_at": model["created_at"], "data": model["data"],
        "params": model["params"], "metrics": model["metrics"], "gate": model["gate"],
    }]
    reg["current"] = version
    save(reg, base)
    return version


def restore(version: str, base: Path = ARTIFACTS_DIR):
    base = Path(base)
    vdir = base / "versions" / version
    if not vdir.exists():
        raise FileNotFoundError(f"Versão {version} não encontrada em {vdir}.")
    cur = base / "current"
    if cur.exists():
        shutil.rmtree(cur)
    shutil.copytree(vdir, cur)
    reg = load(base)
    reg["current"] = version
    save(reg, base)


def main(argv):
    if len(argv) >= 1 and argv[0] == "list":
        reg = load()
        for v in reg["versions"]:
            mark = "*" if v["version"] == reg["current"] else " "
            print(f"{mark} {v['version']}  {v['created_at']}  nDCG@10={v['metrics']['served']['ndcg@10']:.4f}")
    elif len(argv) == 2 and argv[0] == "restore":
        restore(argv[1])
        print(f"Versão {argv[1]} restaurada em artifacts/current.")
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
