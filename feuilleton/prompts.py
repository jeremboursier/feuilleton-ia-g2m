"""Chargement des prompts (dossier prompts/) avec remplacement de {{variables}}."""
from __future__ import annotations

import json
import re

from .config import ROOT

PROMPTS_DIR = ROOT / "prompts"


def render(_tpl: str, **vars) -> str:
    text = (PROMPTS_DIR / f"{_tpl}.md").read_text(encoding="utf-8")

    def sub(m):
        v = vars.get(m.group(1), "")
        return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)

    return re.sub(r"\{\{(\w+)\}\}", sub, text)


def fmt_characters(chars: list[dict]) -> str:
    return "\n".join(
        f"- {c['name']} ({c['role']}, {c['importance']}) : {c['description']}"
        + (f" Voix : « {c['voice']} »." if c.get("voice") else "")
        + (f" Traits : {', '.join(c['visual_traits'])}." if c.get("visual_traits") else "")
        + (" [inventé par l'enfant]" if c.get("created_by") == "enfant" else "")
        for c in chars
    ) or "(aucun)"


def fmt_facts(facts: list[dict]) -> str:
    return "\n".join(f"n° {f['id']} : {f['statement']} (ch. {f.get('chapter_no') or '?'})" for f in facts) or "(aucun)"


def fmt_threads(threads: list[dict]) -> str:
    return "\n".join(f"- {t['description']} (échéance ch. {t.get('due_chapter') or '?'})" for t in threads) or "(aucun)"
