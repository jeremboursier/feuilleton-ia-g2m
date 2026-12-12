"""Appels aux modèles. Chaque appel (réussi ou non) est journalisé dans ai_calls avec son coût.

Règles d'API Claude respectées ici (sinon erreur 400) : pas de temperature/top_p/top_k,
pas de pré-remplissage assistant, pas de tool_choice forcé. On teste toujours stop_reason.
"""
from __future__ import annotations

import base64
import mimetypes
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from . import db
from .config import CACHE_READ_FACTOR, image_price, price_for, settings


@dataclass
class CallCtx:
    con: Any
    story_id: str | None = None
    chapter_id: int | None = None
    iteration_n: int | None = None


class LLMError(RuntimeError):
    pass


def _cost(model: str, inp: int, out: int, cached: int = 0) -> float:
    pin, pout = price_for(model)
    return (inp * pin + cached * pin * CACHE_READ_FACTOR + out * pout) / 1_000_000


def _log(ctx: CallCtx, agent: str, provider: str, model: str, t0: float, **kw) -> float:
    cost = kw.pop("cost_usd", None)
    if cost is None:
        cost = _cost(model, kw.get("input_tokens", 0), kw.get("output_tokens", 0), kw.get("cached_tokens", 0))
    db.log_ai_call(ctx.con, story_id=ctx.story_id, chapter_id=ctx.chapter_id, iteration_n=ctx.iteration_n,
                   agent=agent, provider=provider, model=model, cost_usd=cost,
                   duration_ms=int((time.time() - t0) * 1000), **kw)
    return cost


# ------------------------------------------------------------------ Anthropic
_anthropic = None


def anthropic_client():
    global _anthropic
    if _anthropic is None:
        import anthropic

        _anthropic = anthropic.Anthropic(api_key=settings.anthropic_key, max_retries=3)
    return _anthropic


def _anthropic_usage(resp) -> dict:
    u = resp.usage
    cached = getattr(u, "cache_read_input_tokens", 0) or 0
    created = getattr(u, "cache_creation_input_tokens", 0) or 0
    return {"input_tokens": (u.input_tokens or 0) + created, "output_tokens": u.output_tokens or 0, "cached_tokens": cached}


def anthropic_create(ctx: CallCtx, agent: str, **params):
    """messages.create journalisé. Renvoie la réponse brute (tool use géré par l'appelant)."""
    model = params["model"]
    t0 = time.time()
    try:
        resp = anthropic_client().messages.create(**params)
    except Exception as e:  # erreurs typées du SDK : on journalise puis on remonte
        _log(ctx, agent, "anthropic", model, t0, ok=False, error=f"{type(e).__name__}: {e}"[:500])
        raise LLMError(f"{agent}: {e}") from e
    _log(ctx, agent, "anthropic", model, t0, **_anthropic_usage(resp))
    if resp.stop_reason == "refusal":
        raise LLMError(f"{agent}: refus du modèle")
    return resp


def anthropic_parse(ctx: CallCtx, agent: str, model: str, output_format: type[BaseModel], system: str,
                    content: list | str, max_tokens: int = 8000) -> BaseModel:
    """Sortie structurée validée (client.messages.parse)."""
    t0 = time.time()
    try:
        resp = anthropic_client().messages.parse(
            model=model, max_tokens=max_tokens, system=system,
            messages=[{"role": "user", "content": content}], output_format=output_format,
        )
    except Exception as e:
        _log(ctx, agent, "anthropic", model, t0, ok=False, error=f"{type(e).__name__}: {e}"[:500])
        raise LLMError(f"{agent}: {e}") from e
    _log(ctx, agent, "anthropic", model, t0, **_anthropic_usage(resp))
    if resp.stop_reason in ("max_tokens", "refusal") or resp.parsed_output is None:
        raise LLMError(f"{agent}: sortie inutilisable (stop_reason={resp.stop_reason})")
    return resp.parsed_output


def image_block(path: str | Path) -> dict:
    p = Path(path)
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    return {"type": "image", "source": {"type": "base64", "media_type": mime,
                                        "data": base64.standard_b64encode(p.read_bytes()).decode()}}


# ------------------------------------------------------------------ Gemini
_gemini = None


def gemini_client():
    global _gemini
    if _gemini is None:
        from google import genai

        _gemini = genai.Client(api_key=settings.gemini_key)
    return _gemini


def _gemini_usage(resp) -> dict:
    u = getattr(resp, "usage_metadata", None)
    if not u:
        return {}
    out = (u.candidates_token_count or 0) + (getattr(u, "thoughts_token_count", 0) or 0)
    return {"input_tokens": u.prompt_token_count or 0, "output_tokens": out,
            "cached_tokens": getattr(u, "cached_content_token_count", 0) or 0}


def gemini_json(ctx: CallCtx, agent: str, model: str, schema: type[BaseModel], system: str, prompt: str) -> BaseModel:
    from google.genai import types

    t0 = time.time()
    try:
        resp = gemini_client().models.generate_content(
            model=model, contents=prompt,
            config=types.GenerateContentConfig(system_instruction=system, response_mime_type="application/json",
                                               response_schema=schema),
        )
    except Exception as e:
        _log(ctx, agent, "gemini", model, t0, ok=False, error=f"{type(e).__name__}: {e}"[:500])
        raise LLMError(f"{agent}: {e}") from e
    _log(ctx, agent, "gemini", model, t0, **_gemini_usage(resp))
    parsed = getattr(resp, "parsed", None)
    if isinstance(parsed, schema):
        return parsed
    try:
        return schema.model_validate_json(resp.text or "")
    except Exception as e:
        raise LLMError(f"{agent}: JSON invalide du juge ({e})") from e


def gemini_image(ctx: CallCtx, agent: str, model: str, prompt: str, ref_paths: list[str]) -> bytes:
    """Génère une image avec des images de référence. Lève LLMError si aucune image n'est renvoyée."""
    from google.genai import types

    parts: list[Any] = []
    for p in ref_paths:
        pp = Path(p)
        parts.append(types.Part.from_bytes(data=pp.read_bytes(), mime_type=mimetypes.guess_type(pp.name)[0] or "image/png"))
    parts.append(prompt)
    t0 = time.time()
    last_err: Exception | None = None
    for attempt in range(3):  # 429 / surcharge : attente exponentielle
        try:
            resp = gemini_client().models.generate_content(
                model=model, contents=parts,
                config=types.GenerateContentConfig(response_modalities=["TEXT", "IMAGE"]),
            )
            break
        except Exception as e:
            last_err = e
            msg = str(e)
            if any(code in msg for code in ("429", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE")) and attempt < 2:
                time.sleep(2 ** (attempt + 2))
                continue
            _log(ctx, agent, "gemini", model, t0, ok=False, error=f"{type(e).__name__}: {e}"[:500])
            raise LLMError(f"{agent}: {e}") from e
    else:  # pragma: no cover
        raise LLMError(f"{agent}: {last_err}")
    data = None
    for cand in resp.candidates or []:
        for part in (cand.content.parts if cand.content else []) or []:
            if getattr(part, "inline_data", None) and part.inline_data.data:
                data = part.inline_data.data
                break
        if data:
            break
    usage = _gemini_usage(resp)
    if not data:
        _log(ctx, agent, "gemini", model, t0, ok=False, error="aucune image renvoyée", **usage)
        raise LLMError(f"{agent}: aucune image renvoyée (filtre ou refus)")
    _log(ctx, agent, "gemini", model, t0, images_out=1, cost_usd=image_price(model), **usage)
    return data if isinstance(data, bytes) else base64.b64decode(data)


def log_mock(ctx: CallCtx, agent: str, images: int = 0) -> None:
    db.log_ai_call(ctx.con, story_id=ctx.story_id, chapter_id=ctx.chapter_id, iteration_n=ctx.iteration_n,
                   agent=agent, provider="mock", model="mock", images_out=images, cost_usd=0.0, duration_ms=0)
