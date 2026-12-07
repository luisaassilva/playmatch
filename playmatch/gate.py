"""Gate de qualidade (RF04, RNF03, RNF06)."""
from __future__ import annotations


def decide(candidate: dict, baselines: dict[str, dict], production: dict | None) -> tuple[bool, list[str]]:
    """Aprova se:
      (a) nDCG@10 da candidata > nDCG@10 de cada baseline (RNF03);
      (b) nDCG@10 da candidata >= nDCG@10 da versão em produção (RF04);
      (c) cobertura e novidade > as do baseline de popularidade (RNF06).
    Devolve (aprovado, motivos de reprovação ou de aprovação).
    """
    reasons = []
    ok = True
    c = candidate["ndcg@10"]
    for name, b in baselines.items():
        if not c > b["ndcg@10"]:
            ok = False
            reasons.append(f"nDCG@10 {c:.4f} não supera o baseline '{name}' ({b['ndcg@10']:.4f}).")
    if production is not None and "ndcg@10" in production:
        if c < production["ndcg@10"]:
            ok = False
            reasons.append(f"nDCG@10 {c:.4f} é inferior ao da versão em produção ({production['ndcg@10']:.4f}).")
    pop = baselines.get("popularidade")
    if pop is not None:
        for m in ("coverage", "novelty"):
            if not candidate[m] > pop[m]:
                ok = False
                reasons.append(f"{m} {candidate[m]:.4f} não supera o baseline de popularidade ({pop[m]:.4f}).")
    if ok:
        reasons.append("Supera os baselines, não é inferior à versão em produção e reduz o viés de popularidade.")
    return ok, reasons
