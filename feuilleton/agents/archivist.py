"""Archiviste : après validation, écrit dans la base ce qui est devenu vrai (faits, fils, personnages, mots lus)."""
from __future__ import annotations

from .. import db, prompts
from ..config import settings
from ..llm import CallCtx, anthropic_parse, log_mock, ollama_json
from ..schemas import CanonUpdate, Draft
from ..scoring.metrics import norm_word, words
from . import mock

SYSTEM = "Tu tiens la mémoire d'un feuilleton pour enfant. Tu n'inventes rien. Réponds au format JSON demandé."


def extract(ctx: CallCtx, c: dict, draft: Draft) -> CanonUpdate:
    if settings.archivist_provider == "mock":
        log_mock(ctx, "archiviste")
        return mock.archivist(c, draft)
    prompt = prompts.render(
        "archiviste", next=str(c["number"] + 1), number=str(c["number"]), text=draft.full_text(),
        facts=prompts.fmt_facts(db.facts(ctx.con, c["story_id"], limit=200)),
        names=", ".join(ch["name"] for ch in c["characters"]),
        threads=prompts.fmt_threads(db.open_threads(ctx.con, c["story_id"])),
    )
    if settings.archivist_provider == "ollama":
        return ollama_json(ctx, "archiviste", settings.local_author_model, CanonUpdate, SYSTEM, prompt, temperature=0.1)
    return anthropic_parse(ctx, "archiviste", settings.archivist_model, CanonUpdate, SYSTEM, prompt, 4000)


def apply(con, story_id: str, chapter_id: int, number: int, draft: Draft, upd: CanonUpdate) -> dict:
    """Écritures idempotentes (contraintes UNIQUE + INSERT OR IGNORE) : rejouable sans doublon."""
    stats = {"faits": 0, "obsoletes": 0, "personnages": 0, "fils_ouverts": 0, "fils_fermes": 0, "mots": 0}
    with db.tx(con):
        for f in upd.facts:
            cur = con.execute(
                "INSERT OR IGNORE INTO facts (story_id, subject, statement, chapter_id, chapter_no, norm) VALUES (?,?,?,?,?,?)",
                (story_id, f.subject, f.statement, chapter_id, number, db.norm_fact(f.subject, f.statement)),
            )
            stats["faits"] += cur.rowcount
        for fid in upd.obsolete_fact_ids:
            stats["obsoletes"] += con.execute(
                "UPDATE facts SET status = 'obsolete' WHERE id = ? AND story_id = ?", (fid, story_id)).rowcount
        for ch in upd.new_characters:
            stats["personnages"] += con.execute(
                """INSERT OR IGNORE INTO characters (story_id, name, role, importance, description, voice, visual_traits, created_by, first_chapter)
                   VALUES (?, ?, ?, 'secondaire', ?, ?, ?, 'ia', ?)""",
                (story_id, ch.name, ch.role, ch.description, ch.voice, db.j(ch.visual_traits), number)).rowcount
        for w in upd.new_world_elements:
            con.execute(
                "INSERT OR IGNORE INTO world_elements (story_id, kind, name, description, first_chapter) VALUES (?,?,?,?,?)",
                (story_id, w.kind, w.name, w.description, number))
        for t in upd.threads_opened:
            stats["fils_ouverts"] += con.execute(
                "INSERT OR IGNORE INTO open_threads (story_id, description, opened_in_chapter, due_chapter) VALUES (?,?,?,?)",
                (story_id, t.description, number, max(number + 1, min(12, t.due_chapter)))).rowcount
        closed = set(upd.threads_closed) | set(draft.fils_repris)
        for desc in closed:
            stats["fils_fermes"] += con.execute(
                "UPDATE open_threads SET status = 'ferme', closed_in_chapter = ? WHERE story_id = ? AND description = ? AND status = 'ouvert'",
                (number, story_id, desc)).rowcount
        ids = {r["name"].lower(): r["id"] for r in con.execute("SELECT id, name FROM characters WHERE story_id = ?", (story_id,))}
        for r in upd.relationship_changes:
            a, b = ids.get(r.a.lower()), ids.get(r.b.lower())
            if not a or not b or a == b:
                continue
            delta = max(-1, min(1, r.delta))
            con.execute(
                """INSERT INTO relationships (story_id, a_id, b_id, strength, since_chapter, reason) VALUES (?,?,?,?,?,?)
                   ON CONFLICT(story_id, a_id, b_id) DO UPDATE SET strength = max(-2, min(2, strength + excluded.strength)),
                   reason = excluded.reason""",
                (story_id, a, b, delta, number, r.raison))
        for name in draft.personnages_presents:
            if name.lower() in ids:
                con.execute("INSERT OR IGNORE INTO chapter_characters (chapter_id, character_id) VALUES (?, ?)",
                            (chapter_id, ids[name.lower()]))
        for w in {norm_word(x) for line in draft.child_lines() for x in words(line)}:
            con.execute(
                """INSERT INTO vocab_seen (story_id, word, first_chapter) VALUES (?, ?, ?)
                   ON CONFLICT(story_id, word) DO UPDATE SET times_seen = times_seen + 1""",
                (story_id, w, number))
            stats["mots"] += 1
    return stats
