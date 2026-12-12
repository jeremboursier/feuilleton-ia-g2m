"""Relecteur : mesures par code + juge LLM d'une autre famille (Gemini), combinés en score."""
from __future__ import annotations

from .. import db, prompts
from ..config import settings
from ..llm import CallCtx, anthropic_parse, gemini_json, log_mock, ollama_json
from ..schemas import Draft, JudgeVerdict, Review
from ..scoring import metrics, score
from . import mock

JUDGE_SYSTEM = "Tu es un relecteur exigeant de littérature jeunesse. Tu réponds uniquement au format JSON demandé."


def judge(ctx: CallCtx, c: dict, draft: Draft) -> JudgeVerdict:
    provider = settings.judge_provider
    if provider == "mock":
        log_mock(ctx, "relecteur")
        return mock.judge(c, draft)
    prompt = prompts.render(
        "juge", age=str(c["hero"].get("age", "")), classe=c["hero"].get("classe", ""), choice_text=c["choice_text"],
        facts=prompts.fmt_facts(c["facts"]), characters=prompts.fmt_characters(c["characters"]),
        threads=prompts.fmt_threads(c["threads_due"]), accroche=draft.accroche, text=draft.full_text(),
        options=" / ".join(o.texte for o in draft.options),
    )
    if provider == "ollama":  # juge local d'une autre famille que l'auteur (Mistral vs Gemma)
        return ollama_json(ctx, "relecteur", settings.local_judge_model, JudgeVerdict, JUDGE_SYSTEM, prompt, temperature=0.1)
    if provider == "gemini":
        return gemini_json(ctx, "relecteur", settings.judge_model, JudgeVerdict, JUDGE_SYSTEM, prompt)
    # Repli sans clé Gemini : Claude Haiku (même famille que l'auteur, signalé dans la doc)
    return anthropic_parse(ctx, "relecteur", settings.checker_model, JudgeVerdict, JUDGE_SYSTEM, prompt)


def review(ctx: CallCtx, c: dict, draft: Draft) -> Review:
    known = db.all_vocab(ctx.con, c["story_id"])
    m = metrics.compute(draft, c["profile"], c["hero_name"], known)
    verdict = judge(ctx, c, draft)
    return score.combine(m, verdict)
