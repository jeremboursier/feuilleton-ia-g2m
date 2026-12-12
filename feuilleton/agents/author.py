"""Agent auteur : écrit le chapitre (Claude Sonnet 5.5, boucle d'outils bornée)."""
from __future__ import annotations

import json

from pydantic import ValidationError

from .. import prompts
from ..config import settings
from ..llm import CallCtx, LLMError, anthropic_create, log_mock, ollama_json
from ..schemas import Draft, Review
from ..tools import AUTHOR_TOOLS, run_tool
from . import mock


def _context_prompt(c: dict) -> str:
    p = c["profile"]
    return prompts.render(
        "auteur_contexte", number=str(c["number"]), hero_name=c["hero_name"], hero=c["hero"], univers=c["univers"],
        style=c["style"], fantaisie=str(c["params"].get("fantaisie", 2)), beat=c["beat"] or "libre",
        resume=c["resume"], characters=prompts.fmt_characters(c["characters"]), facts=prompts.fmt_facts(c["facts"]),
        threads=prompts.fmt_threads(c["threads_due"]), niveau=p.get("niveau", ""),
        max_mots_replique=str(p.get("max_mots_replique")), nouveaux_mots_max=str(p.get("nouveaux_mots_max")),
        part_enfant_pct=str(round(100 * float(p.get("part_enfant_cible", 0.2)))), longueur_mots=str(p.get("longueur_mots")),
        vocab=", ".join(c["vocab"][:200]) or "(non renseigné)", choice_text=c["choice_text"], feedback=c["feedback"],
    )


def _rewrite_prompt(previous: Draft, review: Review) -> str:
    issues = "\n".join(f"- [{i.critere}] {i.consigne}" + (f" ({i.mesure})" if i.mesure else "") for i in review.issues)
    return prompts.render("auteur_reecriture", score=f"{review.score:.2f}", issues=issues,
                          ok=", ".join(review.ok_criteria) or "(rien)",
                          previous=previous.model_dump_json(indent=1))


def write(ctx: CallCtx, c: dict, previous: Draft | None = None, review: Review | None = None) -> Draft:
    if settings.author_provider == "mock":
        log_mock(ctx, "auteur")
        return mock.author(c, previous, review)

    system = prompts.render("auteur_system")
    if settings.author_provider == "ollama":
        return _write_local(ctx, c, system, previous, review)
    user_content = [{"type": "text", "text": _context_prompt(c)}]
    if previous is not None and review is not None:
        user_content.append({"type": "text", "text": _rewrite_prompt(previous, review)})
    messages: list[dict] = [{"role": "user", "content": user_content}]

    max_turns = settings.max_tool_turns
    for turn in range(max_turns + 2):
        resp = anthropic_create(
            ctx, "auteur", model=settings.author_model, max_tokens=16000,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            tools=AUTHOR_TOOLS, tool_choice={"type": "auto"}, messages=messages,
            output_config={"effort": "medium"},
        )
        if resp.stop_reason == "max_tokens":
            raise LLMError("auteur : réponse tronquée (max_tokens)")
        tool_uses = [b for b in resp.content if b.type == "tool_use"]
        messages.append({"role": "assistant", "content": resp.content})
        if not tool_uses:
            messages.append({"role": "user", "content": "Appelle maintenant submit_chapter avec le chapitre complet."})
            continue
        results = []
        for tu in tool_uses:
            if tu.name == "submit_chapter":
                try:
                    return Draft.model_validate(tu.input)
                except ValidationError as e:
                    results.append({"type": "tool_result", "tool_use_id": tu.id, "is_error": True,
                                    "content": f"Chapitre invalide, corrige et resoumets : {e}"[:2000]})
            else:
                results.append({"type": "tool_result", "tool_use_id": tu.id,
                                "content": run_tool(ctx.con, c["story_id"], tu.name, dict(tu.input))})
        if turn + 1 >= max_turns:
            results.append({"type": "text", "text": "Limite d'outils atteinte : appelle submit_chapter maintenant."})
        messages.append({"role": "user", "content": results})
    raise LLMError("auteur : aucun chapitre soumis dans la limite de tours")


LOCAL_OUTPUT = """SORTIE
Tu n'as pas d'outils : tout le canon utile est dans le message. Réponds UNIQUEMENT avec l'objet JSON du chapitre
complet, au format imposé. Phrases très courtes. Les répliques "enfant" : quelques mots simples, jamais plus que la
limite indiquée. Exactement 2 options et 2 scènes à illustrer."""


def _write_local(ctx: CallCtx, c: dict, system: str, previous: Draft | None, review: Review | None) -> Draft:
    """Modèle local (Ollama) : pas de boucle d'outils, une seule réponse JSON contrainte par le schéma Draft."""
    system = system.split("OUTILS")[0].rstrip() + "\n\n" + LOCAL_OUTPUT
    prompt = _context_prompt(c)
    if previous is not None and review is not None:
        prompt += "\n\n" + _rewrite_prompt(previous, review)
    return clean_local(ollama_json(ctx, "auteur", settings.local_author_model, Draft, system, prompt, temperature=0.8))


def clean_local(d: Draft) -> Draft:
    """Défauts typiques des petits modèles : « narration » comme nom de personnage, guillemets en double."""
    for seg in d.segments:
        if seg.personnage.strip().lower() in ("narration", "narrateur", "narratrice", "récit"):
            seg.personnage = ""
        t = seg.texte.strip()
        if seg.personnage and t.startswith("«") and t.endswith("»") and t.count("«") == 1:
            seg.texte = t[1:-1].strip()
    return d
