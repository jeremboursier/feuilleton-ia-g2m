"""Score hybride : mesures par code (35 %) + juge LLM d'une autre famille (65 %), avec plafonds durs."""
from __future__ import annotations

from ..schemas import Issue, JudgeVerdict, MetricResult, Review

W_CODE, W_JUDGE = 0.35, 0.65
JUDGE_WEIGHTS = {"envie": 2, "choix": 1, "canon": 2, "caractere": 1, "options": 1, "age": 1, "fils": 1}
LABELS = {
    "envie": "envie de lire la suite", "choix": "suit le choix de l'enfant", "canon": "cohérence avec le canon",
    "caractere": "personnages fidèles", "options": "deux options désirables", "age": "adapté à l'âge",
    "fils": "fils ouverts repris",
}


def combine(metrics: list[MetricResult], verdict: JudgeVerdict) -> Review:
    score_code = sum(m.ok for m in metrics) / max(1, len(metrics))
    total_w = sum(JUDGE_WEIGHTS.values())
    score_juge = sum(w for k, w in JUDGE_WEIGHTS.items() if getattr(verdict, k).ok) / total_w
    score = W_CODE * score_code + W_JUDGE * score_juge

    hard_fail = False
    if not verdict.age.ok:
        score, hard_fail = 0.0, True
    if not verdict.canon.ok or verdict.canon.contradictions:
        score = min(score, 0.50)
    if not verdict.choix.ok:
        score = min(score, 0.50)
    # Critère 4 du brief : si l'enfant ne peut pas lire une de ses répliques, le chapitre n'est pas prêt
    if any(m.nom == "mots_par_replique" and not m.ok for m in metrics):
        score = min(score, 0.70)
    # Chapitre beaucoup trop court (< 60 % de la cible) : pas prêt, on réécrit
    for m in metrics:
        if m.nom == "longueur" and not m.ok:
            try:
                n, lo = int(m.valeur.split()[0]), int(m.cible.split("–")[0])
            except (ValueError, IndexError):
                continue
            if n < (0.6 / 0.7) * lo:
                score = min(score, 0.70)

    issues: list[Issue] = []
    ok_criteria: list[str] = []
    for m in metrics:
        if m.ok:
            ok_criteria.append(m.nom)
        else:
            issues.append(Issue(critere=m.nom, mesure=f"{m.valeur} (cible {m.cible})", consigne=m.consigne))
    for k in JUDGE_WEIGHTS:
        ans = getattr(verdict, k)
        if ans.ok and not (k == "canon" and verdict.canon.contradictions):
            ok_criteria.append(LABELS[k])
            continue
        if k == "canon":
            for c in verdict.canon.contradictions:
                issues.append(Issue(critere="canon", mesure=f"contredit le fait n° {c.fait}",
                                    consigne=f"Supprime ou corrige « {c.phrase} » : contredit le fait n° {c.fait}."))
            if not verdict.canon.contradictions:
                issues.append(Issue(critere="canon", consigne=verdict.canon.raison))
        else:
            issues.append(Issue(critere=LABELS[k], consigne=ans.raison))
    return Review(score=round(score, 3), score_code=round(score_code, 3), score_juge=round(score_juge, 3),
                  hard_fail=hard_fail, metrics=metrics, judge=verdict, issues=issues, ok_criteria=ok_criteria)
