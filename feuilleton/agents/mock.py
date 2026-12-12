"""Mode simulé (MOCK=true ou aucune clé) : faux agents déterministes pour tester tout le pipeline sans API.

Ce n'est PAS la qualité réelle : le texte est un gabarit. Le juge simulé applique des règles simples
(contradictions évidentes, choix absent, option ennuyeuse) pour que la boucle et le test de sabotage
soient vérifiables hors ligne. Les images simulées sont des cartons « IMAGE SIMULÉE ».
"""
from __future__ import annotations

import hashlib
import io
import re
import textwrap

from ..config import PKG
from ..schemas import (CanonAnswer, CanonUpdate, Contradiction, Draft, FactIn, ImageCheck, JudgeAnswer,
                       JudgeVerdict, Option, RelIn, Review, Scene, Segment, ThreadIn, TraitCheck)

PLACES = {"medieval": "château", "espace": "vaisseau", "ninja": "dojo", "aventure": "grotte"}


def _cast(c: dict):
    hero = c["hero_name"]
    others = [ch for ch in c["characters"] if ch["name"] != hero and ch["importance"] == "principal"]
    animal = next((ch for ch in others if re.search(r"chat|chien|animal", ch["role"], re.I)), None)
    friend = next((ch for ch in others if ch is not animal), None)
    return hero, friend, animal


def choice_phrase(c: dict) -> str:
    ch = c.get("choice") or {}
    m = re.search(r"« (.+?) »", c.get("choice_text", ""))
    txt = (m.group(1) if m else "").rstrip(" .")
    if not txt:
        return "partir à l'aventure"
    if "libre" in ch:
        return txt
    return txt[0].lower() + txt[1:]


def author(c: dict, previous: Draft | None, review: Review | None) -> Draft:
    hero, friend, animal = _cast(c)
    fixed = review is not None
    F = friend["name"] if friend else "le fidèle compagnon"
    place = PLACES.get(c["univers"], "passage")
    choice = choice_phrase(c)
    seg: list[Segment] = []

    def P(t, who=""):
        seg.append(Segment(voix="parent", personnage=who, texte=t))

    def E(t):
        seg.append(Segment(voix="enfant", personnage=hero, texte=t))

    P(f"{hero} s'arrête un instant et écoute. Tout est calme, presque trop calme. {F} avance juste derrière, "
      f"les yeux grands ouverts, en serrant son sac.")
    E("Tu entends ce bruit ?")
    P(f"{F} hoche la tête. Quelque part, tout près, quelque chose gratte doucement contre la pierre.")
    if animal:
        P(animal["voice"] or "…", animal["name"])
        P(f"{animal['name']} dresse les oreilles et file devant, la queue bien droite.")
    P(f"Alors {hero} se souvient de la décision : {choice}. C'est le moment d'avoir du courage, "
      f"même avec les genoux qui tremblent un peu.")
    E("On y va. Ensemble !")
    P(f"Le passage sent la pierre mouillée et la vieille poussière. Chaque pas résonne longtemps, comme si le {place} "
      f"lui-même écoutait. {hero} compte les marches à voix basse : une, deux, trois… jusqu'à vingt.")
    E("Vingt marches !")
    P("Pas à pas, le petit groupe avance. Le chemin tourne, descend, puis remonte. Sur les murs, des ombres dansent "
      f"comme des géants maladroits. {F} pouffe de rire pour se donner du courage.")
    if friend:
        P(f"{friend['voice'] or ''} Même pas peur… enfin, un peu.".strip(), friend["name"])
    if fixed:
        E("Regarde ! Une clé !")
    else:
        E("Regarde, il y a une grande clé rouillée cachée sous l'escalier en colimaçon !")
    P(f"Au sol, à moitié cachée, brille une vieille clé dorée. {hero} la ramasse avec précaution et la glisse dans "
      "sa poche. Elle est froide et lourde, comme un vrai secret.")
    E("C'est à qui, ça ?")
    P("Plus loin, une petite porte en bois garde encore des traces de peinture rouge. Quelqu'un est passé ici il n'y a "
      "pas longtemps : il reste des empreintes fraîches dans la poussière.")
    threads = c.get("threads_due") or []
    if fixed and threads:
        for t in threads:
            P(f"Et soudain, tout s'éclaire : le mystère « {t['description']} » commence à livrer son secret. "
              "Le passage mène tout droit à une salle oubliée de tous.")
        E("Je le savais !")
    P("Mais au moment de faire un pas de plus, un grondement sourd fait trembler le sol. Les lanternes vacillent. "
      "Devant eux, deux chemins s'ouvrent : à gauche, une lueur bleue clignote ; à droite, on entend un petit cri, "
      "comme un appel à l'aide.")
    E("Lequel on prend ?")
    P(f"{F} regarde {hero}. Tout le monde retient son souffle. Et maintenant, c'est à toi de choisir…")

    present = [hero] + ([F] if friend else []) + ([animal["name"]] if animal else [])
    return Draft(
        accroche=f"{hero} entend un bruit étrange… et une clé brille !",
        segments=seg,
        scenes_a_illustrer=[
            Scene(n=1, description=f"{hero} et ses amis avancent dans un passage sombre du {place}, lanterne à la main",
                  personnages=present),
            Scene(n=2, description=f"{hero} tient une vieille clé dorée devant deux chemins, une lueur bleue à gauche",
                  personnages=[hero] + ([animal["name"]] if animal else [])),
        ],
        options=[Option(id=1, texte="Suivre la lueur bleue"), Option(id=2, texte="Aller vers le petit cri")],
        personnages_presents=present,
        fils_repris=[t["description"] for t in threads] if fixed else [],
        enigme="Je suis petite, dorée, et j'ouvre les secrets. Qui suis-je ?",
        enigme_reponse="Une clé",
        resume=f"{hero} et {F} suivent le choix de l'enfant ({choice}). Ils trouvent une clé dorée et arrivent "
               "devant deux chemins : une lueur bleue et un petit cri.",
    )


def _sentences_with(text: str, pattern: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?…])\s+|\n", text) if re.search(pattern, s, re.I)]


def judge(c: dict, d: Draft) -> JudgeVerdict:
    text = d.full_text()
    low = text.lower()
    contradictions: list[Contradiction] = []
    for f in c["facts"]:
        st, subj = f["statement"].lower(), f["subject"]
        if re.search(r"\bchat\b|miaule", st):
            for s in _sentences_with(text, r"aboie|ouaf|wouf"):
                if subj.lower() in s.lower() or subj.lower() in low:
                    contradictions.append(Contradiction(fait=f["id"], phrase=s.strip()))
                    break
        if re.search(r"\bchien\b|aboie", st):
            for s in _sentences_with(text, r"miaule|miaou"):
                if subj.lower() in s.lower():
                    contradictions.append(Contradiction(fait=f["id"], phrase=s.strip()))
                    break
        if "lunettes" in st:
            for s in _sentences_with(text, r"sans (ses )?lunettes|perdu ses lunettes"):
                contradictions.append(Contradiction(fait=f["id"], phrase=s.strip()))
                break
    choice = choice_phrase(c).lower()
    choix_ok = (not c.get("choice")) or choice in low
    boring = [o.texte for o in d.options if re.search(r"rien faire|dormir|se coucher|abandonner|rentrer", o.texte, re.I)]
    due = [t["description"] for t in c.get("threads_due") or []]
    fils_ok = all(t in d.fils_repris for t in due)
    last_parent = next((s.texte for s in reversed(d.segments) if s.voix == "parent"), "")
    envie_ok = last_parent.rstrip().endswith(("…", "?", "!"))
    age_ok = not re.search(r"\bsang\b|\btuer\b|\bmort\b", low)
    return JudgeVerdict(
        envie=JudgeAnswer(ok=envie_ok, raison="Fin suspendue sur un choix." if envie_ok else "La fin ne crée pas d'attente."),
        choix=JudgeAnswer(ok=choix_ok, raison="Le choix est réalisé." if choix_ok
                          else f"Le chapitre ne réalise pas le choix « {choice} »."),
        canon=CanonAnswer(ok=not contradictions, raison="Aucune contradiction." if not contradictions
                          else "Contradiction avec le canon.", contradictions=contradictions),
        caractere=JudgeAnswer(ok=True, raison="Personnages fidèles à leurs fiches (juge simulé)."),
        options=JudgeAnswer(ok=not boring, raison="Deux options désirables." if not boring
                            else f"Option évidemment mauvaise : « {boring[0]} »."),
        age=JudgeAnswer(ok=age_ok, raison="Adapté à l'âge." if age_ok else "Contenu violent."),
        fils=JudgeAnswer(ok=fils_ok, raison="Fils repris." if fils_ok
                         else f"Fil arrivé à échéance non repris : « {', '.join(t for t in due if t not in d.fils_repris)} »."),
    )


def archivist(c: dict, d: Draft) -> CanonUpdate:
    hero, friend, _ = _cast(c)
    n = c["number"]
    facts = [FactIn(subject=hero, statement=f"Au chapitre {n}, {hero} a choisi : {choice_phrase(c)}.")]
    if "clé dorée" in d.full_text():
        facts.append(FactIn(subject="la clé dorée", statement=f"{hero} garde une vieille clé dorée dans sa poche."))
    rel = [RelIn(a=hero, b=friend["name"], delta=1, raison="ont affronté le passage ensemble")] if friend else []
    return CanonUpdate(facts=facts, obsolete_fact_ids=[], new_characters=[], new_world_elements=[],
                       threads_opened=[ThreadIn(description="Qui a poussé le petit cri ?", due_chapter=n + 2)],
                       threads_closed=list(d.fils_repris), relationship_changes=rel)


def image_check(traits: list[str]) -> ImageCheck:
    return ImageCheck(traits=[TraitCheck(trait=t, ok=True) for t in traits], style_ok=True, texte_parasite=False,
                      reconnaissable=True, remarque="Contrôle simulé : aucune vérification réelle.")


def image(label: str, prompt: str) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    h = hashlib.md5(label.encode()).digest()
    bg = (180 + h[0] % 60, 180 + h[1] % 60, 180 + h[2] % 60)
    img = Image.new("RGB", (1024, 640), bg)
    dr = ImageDraw.Draw(img)
    try:
        big = ImageFont.truetype(str(PKG / "fonts" / "AtkinsonHyperlegible-Bold.ttf"), 40)
        small = ImageFont.truetype(str(PKG / "fonts" / "AtkinsonHyperlegible-Regular.ttf"), 26)
    except OSError:
        big = small = ImageFont.load_default()
    dr.rectangle([20, 20, 1004, 620], outline=(60, 60, 60), width=4)
    dr.text((50, 50), "IMAGE SIMULÉE (mode sans clé)", fill=(40, 40, 40), font=big)
    y = 130
    for line in textwrap.wrap(label, 60)[:8]:
        dr.text((50, y), line, fill=(30, 30, 30), font=small)
        y += 36
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()
