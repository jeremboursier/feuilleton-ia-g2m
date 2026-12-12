"""Mesures de niveau calculées par code : gratuites, déterministes, testées.

Limite assumée : pas de vraie lemmatisation ni de contrôle des sons pour un CP.
"""
from __future__ import annotations

import re

from ..schemas import Draft, MetricResult

_WORD = re.compile(r"[a-zàâäéèêëîïôöùûüÿçœæ]+(?:-[a-zàâäéèêëîïôöùûüÿçœæ]+)*", re.IGNORECASE)
_VOWELS = re.compile(r"[aeiouyàâäéèêëîïôöùûüÿœæ]+", re.IGNORECASE)


def words(text: str) -> list[str]:
    """Découpe en mots : « l'arbre » → [l, arbre] ; « grand-mère » reste un mot ; « Miaou ! » → [miaou]."""
    text = text.replace("’", "'").replace("'", " ")
    return [w.lower() for w in _WORD.findall(text)]


def norm_word(w: str) -> str:
    w = w.lower()
    if len(w) > 3 and w[-1] in "sx" and not w.endswith(("ss", "ous", "is")):
        w = w[:-1]
    return w


def syllables(w: str) -> int:
    """Approximation : groupes de voyelles, e muet final retiré."""
    w = w.lower()
    if len(w) > 3 and re.search(r"(e|es|ent)$", w) and not w.endswith(("ée", "ées")):
        w = re.sub(r"(e|es|ent)$", "", w)
    return max(1, len(_VOWELS.findall(w)))


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?…])\s+", text) if words(s)]


def child_words(draft: Draft) -> list[str]:
    return [w for line in draft.child_lines() for w in words(line)]


def compute(draft: Draft, profile: dict, hero: str, known_vocab: set[str]) -> list[MetricResult]:
    res: list[MetricResult] = []
    child = draft.child_lines()
    all_words = [w for s in draft.segments for w in words(s.texte)]
    cw = [w for line in child for w in words(line)]
    max_rep = int(profile.get("max_mots_replique", 8))

    # 1. Longueur des répliques de l'enfant
    lens = [(len(words(line)), line) for line in child]
    worst = max(lens, default=(0, ""))
    res.append(MetricResult(
        nom="mots_par_replique", ok=bool(child) and worst[0] <= max_rep,
        valeur=f"max {worst[0]} mots" if child else "aucune réplique enfant", cible=f"≤ {max_rep}",
        consigne=(f"Raccourcis la réplique « {worst[1]} » à {max_rep} mots maximum." if child
                  else "Donne au héros plusieurs répliques courtes lues par l'enfant (voix enfant)."),
    ))

    # 2. Mots nouveaux dans les répliques enfant
    max_new = int(profile.get("nouveaux_mots_max", 5))
    new = sorted({norm_word(w) for w in cw if len(w) > 2} - known_vocab - {norm_word(hero)}) if known_vocab else []
    res.append(MetricResult(
        nom="mots_nouveaux", ok=len(new) <= max_new, valeur=f"{len(new)} ({', '.join(new[:8])})" if new else "0",
        cible=f"≤ {max_new}",
        consigne=f"Dans les répliques de l'enfant, garde au plus {max_new} mots nouveaux ; remplace : {', '.join(new[max_new:max_new+6])}.",
    ))

    # 3. Mots longs dans les répliques enfant (≥ 3 syllabes), CP/CE1 surtout
    long_limit = 1 if profile.get("niveau") in ("CP", "CE1") else 3
    long_by_line = [[w for w in words(line) if syllables(w) >= 3] for line in child]
    bad = [lw for lw in long_by_line if len(lw) > long_limit]
    res.append(MetricResult(
        nom="mots_longs", ok=not bad, valeur=f"{sum(map(len, long_by_line))} mots longs",
        cible=f"≤ {long_limit} par réplique",
        consigne=f"Remplace ces mots longs dans les répliques de l'enfant : {', '.join(sorted({w for b in bad for w in b})[:6])}.",
    ))

    # 4. Part lue par l'enfant
    target = float(profile.get("part_enfant_cible", 0.2))
    part = len(cw) / max(1, len(all_words))
    res.append(MetricResult(
        nom="part_enfant", ok=abs(part - target) <= 0.07, valeur=f"{part:.0%}", cible=f"{target:.0%} ± 7 pts",
        consigne=("Ajoute des répliques courtes au héros." if part < target else "Réduis la part lue par l'enfant.")
                 + f" Vise {target:.0%} des mots.",
    ))

    # 5. Longueur totale
    lmax = int(profile.get("longueur_mots", 600))
    res.append(MetricResult(
        nom="longueur", ok=0.7 * lmax <= len(all_words) <= 1.2 * lmax, valeur=f"{len(all_words)} mots",
        cible=f"{int(0.7*lmax)}–{int(1.2*lmax)}",
        consigne=f"Ajuste la longueur du chapitre à environ {lmax} mots.",
    ))

    # 6. Phrases du récit (lu par le parent)
    max_ph = int(profile.get("max_mots_phrase", 15)) + 8  # le parent lit, on tolère plus
    long_sent = [s for seg in draft.segments if seg.voix == "parent" for s in sentences(seg.texte) if len(words(s)) > max_ph]
    res.append(MetricResult(
        nom="phrases_recit", ok=len(long_sent) <= 1, valeur=f"{len(long_sent)} phrase(s) > {max_ph} mots",
        cible="≤ 1", consigne="Coupe les phrases trop longues du récit.",
    ))

    # 7. Accroche
    na = len(words(draft.accroche))
    res.append(MetricResult(nom="accroche", ok=0 < na <= 12, valeur=f"{na} mots", cible="1–12",
                            consigne="Écris une accroche de 12 mots maximum pour la page 1."))

    # 8. Options
    opts = [o.texte.strip() for o in draft.options]
    ok_opts = len(opts) == 2 and opts[0].lower() != opts[1].lower() and all(0 < len(words(o)) <= 12 for o in opts)
    res.append(MetricResult(nom="options", ok=ok_opts, valeur=f"{len(opts)} option(s)", cible="2 distinctes, ≤ 12 mots",
                            consigne="Propose exactement deux options distinctes de 12 mots maximum."))

    # 9. Héros présent
    present = hero.lower() in " ".join(draft.personnages_presents).lower()
    res.append(MetricResult(nom="heros_present", ok=present, valeur="oui" if present else "non", cible="oui",
                            consigne=f"{hero} doit être présent et agir dans le chapitre."))
    return res
