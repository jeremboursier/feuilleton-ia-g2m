"""Outils de lecture du canon (exposés à l'auteur) et paquet de contexte borné."""
from __future__ import annotations

import json

from . import db
from .schemas import Draft, strict_json_schema


def get_character(con, story_id: str, name: str) -> dict:
    for c in db.characters(con, story_id):
        if c["name"].lower() == name.lower() or name.lower() in c["name"].lower():
            return {k: c[k] for k in ("name", "role", "importance", "description", "voice", "visual_traits", "created_by")}
    return {"erreur": f"personnage inconnu : {name}"}


def get_facts(con, story_id: str, subject: str | None = None) -> list[dict]:
    return db.facts(con, story_id, subject=subject, limit=30)


def get_open_threads(con, story_id: str) -> list[dict]:
    return db.open_threads(con, story_id)


def get_relationships(con, story_id: str, character: str) -> list[dict]:
    rows = con.execute(
        """SELECT a.name AS a, b.name AS b, r.type, r.strength, r.reason FROM relationships r
           JOIN characters a ON a.id = r.a_id JOIN characters b ON b.id = r.b_id
           WHERE r.story_id = ? AND (lower(a.name) = lower(?) OR lower(b.name) = lower(?))""",
        (story_id, character, character),
    ).fetchall()
    return [dict(r) for r in rows]


def _desc(text: str) -> str:
    return text


AUTHOR_TOOLS = [
    {"name": "get_character", "description": "Fiche complète d'un personnage (caractère, voix, traits visuels).",
     "input_schema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"],
                      "additionalProperties": False}},
    {"name": "get_facts", "description": "Faits établis de l'histoire, numérotés. Filtre optionnel par sujet.",
     "input_schema": {"type": "object", "properties": {"subject": {"type": "string"}}, "required": [],
                      "additionalProperties": False}},
    {"name": "get_open_threads", "description": "Fils ouverts (promesses) avec leur chapitre d'échéance.",
     "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False}},
    {"name": "get_relationships", "description": "Relations d'un personnage avec les autres (force de -2 à +2).",
     "input_schema": {"type": "object", "properties": {"character": {"type": "string"}}, "required": ["character"],
                      "additionalProperties": False}},
    {"name": "submit_chapter", "strict": True,
     "description": "Soumet le chapitre terminé. À appeler une seule fois, quand le chapitre est complet.",
     "input_schema": strict_json_schema(Draft)},
]


def run_tool(con, story_id: str, name: str, args: dict) -> str:
    if name == "get_character":
        out = get_character(con, story_id, args.get("name", ""))
    elif name == "get_facts":
        out = get_facts(con, story_id, args.get("subject") or None)
    elif name == "get_open_threads":
        out = get_open_threads(con, story_id)
    elif name == "get_relationships":
        out = get_relationships(con, story_id, args.get("character", ""))
    else:
        out = {"erreur": f"outil inconnu : {name}"}
    return json.dumps(out, ensure_ascii=False)


# ------------------------------------------------------------------ paquet de contexte
def build_context(con, story_id: str, number: int, choice: dict | None, feedback: str | None, profile: dict) -> dict:
    s = db.story(con, story_id)
    hero = db.unj(s["hero"], {})
    chars = db.characters(con, story_id)
    prev = con.execute(
        "SELECT number, summary, options FROM chapters WHERE story_id = ? AND number < ? AND summary IS NOT NULL ORDER BY number DESC LIMIT 3",
        (story_id, number),
    ).fetchall()
    resume = " ".join(f"(Ch. {r['number']}) {r['summary']}" for r in reversed(prev)) or "Aucun : c'est le premier chapitre."
    choice_text = ""
    if choice:
        if "libre" in choice:
            choice_text = f"Idée libre de l'enfant : « {choice['libre']} »"
        elif "option" in choice:
            last = prev[0] if prev else None
            opts = db.unj(last["options"], []) if last else []
            match = next((o["texte"] for o in opts if o["id"] == choice["option"]), f"option {choice['option']}")
            choice_text = f"Option {choice['option']} : « {match} »"
    return {
        "story_id": story_id,
        "number": number,
        "hero": hero,
        "hero_name": hero.get("prenom", ""),
        "univers": s["univers"],
        "style": s["style_graphique"],
        "params": db.unj(s["params"], {}),
        "beat": db.beat_for(con, s, number),
        "resume": resume,
        "characters": chars,
        "facts": db.facts(con, story_id, limit=30),
        "threads_due": db.open_threads(con, story_id, due_before=number + 1),
        "vocab": db.vocab(con, story_id, 200),
        "choice": choice,
        "choice_text": choice_text or "Aucun : premier chapitre, pars de la fiche du héros et de son univers.",
        "feedback": feedback or "aucun",
        "profile": profile,
    }
