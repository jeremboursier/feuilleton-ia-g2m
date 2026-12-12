"""Accès à la base SQLite locale. Une connexion par appel de `connect()`."""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import PKG, settings

LOCK_TTL = timedelta(minutes=10)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = Path(path or settings.db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=30, isolation_level=None)  # autocommit, transactions explicites
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")      # le backoffice lit pendant que le pipeline écrit
    con.execute("PRAGMA busy_timeout = 30000")
    return con


def init(con: sqlite3.Connection) -> None:
    con.executescript((PKG / "schema.sql").read_text(encoding="utf-8"))


@contextmanager
def tx(con: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise


def j(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False)


def unj(v: str | None, default: Any = None) -> Any:
    if v is None or v == "":
        return default
    return json.loads(v)


def norm_fact(subject: str, statement: str) -> str:
    return re.sub(r"\s+", " ", f"{subject}|{statement}".strip().lower())


# ------------------------------------------------------------------ lectures
def story(con, story_id: str) -> sqlite3.Row:
    row = con.execute("SELECT * FROM stories WHERE id = ?", (story_id,)).fetchone()
    if row is None:
        raise KeyError(f"histoire inconnue : {story_id}")
    return row


def reader_profile(con, story_id: str) -> dict:
    row = con.execute("SELECT * FROM reader_profile WHERE story_id = ?", (story_id,)).fetchone()
    return dict(row) if row else {}


def chapter(con, story_id: str, number: int) -> sqlite3.Row | None:
    return con.execute(
        "SELECT * FROM chapters WHERE story_id = ? AND number = ?", (story_id, number)
    ).fetchone()


def characters(con, story_id: str) -> list[dict]:
    rows = con.execute("SELECT * FROM characters WHERE story_id = ? ORDER BY id", (story_id,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["visual_traits"] = unj(d["visual_traits"], [])
        out.append(d)
    return out


def facts(con, story_id: str, subject: str | None = None, limit: int = 30) -> list[dict]:
    q = "SELECT id, subject, statement, chapter_no FROM facts WHERE story_id = ? AND status = 'actif'"
    args: list[Any] = [story_id]
    if subject:
        q += " AND (lower(subject) LIKE ? OR lower(statement) LIKE ?)"
        args += [f"%{subject.lower()}%"] * 2
    q += " ORDER BY id LIMIT ?"
    args.append(limit)
    return [dict(r) for r in con.execute(q, args).fetchall()]


def open_threads(con, story_id: str, due_before: int | None = None) -> list[dict]:
    q = "SELECT id, description, opened_in_chapter, due_chapter FROM open_threads WHERE story_id = ? AND status = 'ouvert'"
    args: list[Any] = [story_id]
    if due_before is not None:
        q += " AND (due_chapter IS NULL OR due_chapter <= ?)"
        args.append(due_before)
    q += " ORDER BY COALESCE(due_chapter, 999)"
    return [dict(r) for r in con.execute(q, args).fetchall()]


def vocab(con, story_id: str, limit: int = 300) -> list[str]:
    rows = con.execute(
        "SELECT word FROM vocab_seen WHERE story_id = ? ORDER BY times_seen DESC, word LIMIT ?",
        (story_id, limit),
    ).fetchall()
    return [r["word"] for r in rows]


def all_vocab(con, story_id: str) -> set[str]:
    return {r["word"] for r in con.execute("SELECT word FROM vocab_seen WHERE story_id = ?", (story_id,))}


def chapter_cost_usd(con, chapter_id: int) -> float:
    r = con.execute("SELECT COALESCE(SUM(cost_usd),0) AS c FROM ai_calls WHERE chapter_id = ?", (chapter_id,)).fetchone()
    return float(r["c"])


def beat_for(con, story_row, number: int) -> str:
    if not story_row["template_id"]:
        return ""
    t = con.execute("SELECT beats FROM story_templates WHERE id = ?", (story_row["template_id"],)).fetchone()
    for b in unj(t["beats"], []) if t else []:
        if b.get("n") == number:
            return b.get("temps_fort", "")
    return ""


# ------------------------------------------------------------------ verrou
def claim_story(con, story_id: str) -> bool:
    """Prend le verrou de génération de façon atomique. False si une génération tourne déjà."""
    stale = (datetime.now(timezone.utc) - LOCK_TTL).strftime("%Y-%m-%d %H:%M:%S")
    cur = con.execute(
        """UPDATE stories SET status = 'generation', locked_at = ?
            WHERE id = ? AND (status = 'a_generer' OR (status = 'generation' AND locked_at < ?))""",
        (now_iso(), story_id, stale),
    )
    return cur.rowcount == 1


def release_story(con, story_id: str, status: str) -> None:
    con.execute("UPDATE stories SET status = ?, locked_at = NULL WHERE id = ?", (status, story_id))


# ------------------------------------------------------------------ journal des appels IA
def log_ai_call(con, **kw) -> None:
    cols = ["story_id", "chapter_id", "iteration_n", "agent", "provider", "model", "input_tokens",
            "output_tokens", "cached_tokens", "images_out", "cost_usd", "duration_ms", "ok", "error"]
    vals = [kw.get(c) for c in cols]
    vals[cols.index("ok")] = 1 if kw.get("ok", True) else 0
    for c in ("input_tokens", "output_tokens", "cached_tokens", "images_out"):
        vals[cols.index(c)] = vals[cols.index(c)] or 0
    vals[cols.index("cost_usd")] = vals[cols.index("cost_usd")] or 0.0
    con.execute(f"INSERT INTO ai_calls ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)
