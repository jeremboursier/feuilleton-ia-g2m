"""Illustrateur (planches + scènes avec références) et contrôleur d'image (vision)."""
from __future__ import annotations

from pathlib import Path

from .. import db, prompts
from ..config import settings
from ..llm import (CallCtx, LLMError, anthropic_parse, drawthings_image, gemini_image, image_block, log_mock,
                   ollama_chat, ollama_json)
from ..schemas import Draft, ImageCheck
from . import mock

CHECK_SYSTEM = "Tu contrôles la cohérence visuelle d'illustrations jeunesse. Réponds au format JSON demandé."


def _img_dir(story_id: str) -> Path:
    d = settings.outputs / "images" / story_id
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------- Local (Draw Things) : prompts anglais figés
SD_NEGATIVE = ("text, letters, words, caption, watermark, signature, speech bubble, blurry, deformed, extra limbs, "
               "extra fingers, photo, realistic, 3d render, scary, violence")
SD_TRANSLATE = ("You write prompts for an image model (Stable Diffusion / Flux). Translate the French description into a "
                "short English prompt: comma-separated visual keywords, concrete colors, clothes, objects. Max 45 words. "
                "No names, no sentences, no quotes. Output only the prompt.")


def _sd_en(ctx: CallCtx, cache: Path | None, text: str) -> str:
    """Traduit en prompt anglais court (les encodeurs texte de SD comprennent mal le français). Cache disque :
    la description du héros et le style restent identiques d'une image et d'un chapitre à l'autre."""
    if cache and cache.exists():
        return cache.read_text(encoding="utf-8").strip()
    if settings.author_provider != "ollama":
        return text  # pas de modèle texte local : Flux (encodeur T5) comprend un peu le français
    try:
        en = ollama_chat(ctx, "traducteur_image", settings.local_author_model, SD_TRANSLATE, text, temperature=0.0)
    except LLMError:
        return text
    en = " ".join(en.replace("\n", " ").split()).strip(' "')
    if cache:
        cache.write_text(en, encoding="utf-8")
    return en


def _sd_style(ctx: CallCtx, c: dict) -> str:
    base = "children's picture book illustration, clean ink outlines, flat bright colors, soft shading, friendly, cute"
    extra = _sd_en(ctx, _img_dir(c["story_id"]) / "sd-style.txt", f"Style d'illustration : {c['style']}")
    return f"{base}, {extra}"


def _sd_char(ctx: CallCtx, c: dict, ch: dict) -> str:
    return _sd_en(ctx, _img_dir(c["story_id"]) / f"sd-perso-{ch['id']}.txt",
                  f"Personnage : {ch['role']}. {ch['description']} Traits visuels : {', '.join(ch['visual_traits'])}.")


def _local_sheet(ctx: CallCtx, c: dict, ch: dict, out: Path) -> str:
    prompt = (f"{_sd_char(ctx, c, ch)}, single character, full body, standing, front view, centered, "
              f"plain white background, no scenery, {_sd_style(ctx, c)}")
    out.write_bytes(drawthings_image(ctx, "planche", prompt, SD_NEGATIVE))
    return prompt


def _local_scene(ctx: CallCtx, c: dict, scene, present: list[dict], hero: dict | None, out: Path, attempt: int) -> str:
    """Description fixe du héros en tête, même style, même seed ; img2img depuis la planche en option."""
    chars = ", ".join(_sd_char(ctx, c, p) for p in ([hero] if hero in present else []) +
                      [p for p in present if p is not hero][:1])
    scene_en = _sd_en(ctx, None, f"Scène : {scene.description} Lieu, univers : {c['univers']}")
    prompt = f"{chars}, {scene_en}, wide shot, {_sd_style(ctx, c)}" if chars else f"{scene_en}, {_sd_style(ctx, c)}"
    # Par défaut txt2img : même seed + même description figée = héros reconnaissable ET vrai décor.
    # DT_IMG2IMG=true : part de la planche (héros quasi identique, mais décor pauvre, fond blanc qui persiste).
    init = None
    if settings.dt_img2img and hero and hero in present and hero.get("ref_image_path"):
        init = hero["ref_image_path"]
    out.write_bytes(drawthings_image(ctx, "illustrateur", prompt, SD_NEGATIVE, init_image=init,
                                     seed=settings.dt_seed + attempt - 1))
    return prompt


def _generate(ctx: CallCtx, agent: str, prompt: str, refs: list[str], out: Path, label: str) -> Path:
    if settings.image_provider == "mock":
        log_mock(ctx, agent, images=1)
        out.write_bytes(mock.image(label, prompt))
        return out
    out.write_bytes(gemini_image(ctx, agent, settings.image_model, prompt, refs))
    return out


def ensure_reference_sheets(ctx: CallCtx, c: dict) -> list[dict]:
    """Génère la planche des personnages principaux qui n'en ont pas. Une fois par saison, jamais régénérée."""
    con = ctx.con
    done = []
    for ch in db.characters(con, c["story_id"]):
        if ch["importance"] != "principal" or (ch["ref_image_path"] and Path(ch["ref_image_path"]).exists()):
            continue
        prompt = prompts.render("planche", style=c["style"], name=ch["name"], role=ch["role"],
                                description=ch["description"], traits=", ".join(ch["visual_traits"]))
        out = _img_dir(c["story_id"]) / f"planche-{ch['id']}.png"
        try:
            if settings.image_provider == "drawthings":
                prompt = _local_sheet(ctx, c, ch, out)
            else:
                _generate(ctx, "planche", prompt, [], out, f"Planche : {ch['name']}")
        except LLMError:
            continue  # le chapitre continue sans planche, signalé par l'absence d'image
        con.execute("UPDATE characters SET ref_image_path = ? WHERE id = ?", (str(out), ch["id"]))
        con.execute(
            "INSERT INTO illustrations (story_id, kind, prompt, characters, image_path, selected) VALUES (?, 'planche', ?, ?, ?, 1)",
            (c["story_id"], prompt, db.j([ch["name"]]), str(out)),
        )
        done.append(ch["name"])
    return done


def check(ctx: CallCtx, character: dict, image_path: Path) -> ImageCheck:
    traits = character["visual_traits"]
    if settings.checker_provider == "mock" or not character.get("ref_image_path"):
        log_mock(ctx, "controleur_image")
        return mock.image_check(traits)
    if settings.checker_provider == "ollama":
        txt = prompts.render("controleur", name=character["name"], traits="\n".join(f"- {t}" for t in traits))
        txt = "Image 1 : planche de référence. Image 2 : illustration à contrôler.\n" + txt
        return ollama_json(ctx, "controleur_image", settings.local_checker_model, ImageCheck, CHECK_SYSTEM, txt,
                           images=[character["ref_image_path"], str(image_path)], temperature=0.0)
    content = [image_block(character["ref_image_path"]), image_block(image_path),
               {"type": "text", "text": prompts.render("controleur", name=character["name"],
                                                       traits="\n".join(f"- {t}" for t in traits))}]
    return anthropic_parse(ctx, "controleur_image", settings.checker_model, ImageCheck, CHECK_SYSTEM, content, 2000)


def passed(chk: ImageCheck, traits: list[str]) -> bool:
    signature = traits[0] if traits else None
    sig_ok = all(t.ok for t in chk.traits if t.trait == signature) if signature else True
    return sig_ok and chk.reconnaissable and not chk.texte_parasite


def illustrate(ctx: CallCtx, c: dict, draft: Draft) -> list[dict]:
    """Illustre les scènes du texte retenu. Une relance ciblée max par image."""
    con = ctx.con
    chars = {ch["name"].lower(): ch for ch in db.characters(con, c["story_id"])}
    hero = chars.get(c["hero_name"].lower())
    results = []
    for scene in draft.scenes_a_illustrer[: settings.images_per_chapter]:
        present = [chars[n.lower()] for n in scene.personnages if n.lower() in chars]
        refs = [p["ref_image_path"] for p in present if p.get("ref_image_path")][:14]
        char_lines = "\n".join(f"- {p['name']} : {', '.join(p['visual_traits'])} (référence n° {i + 1})"
                               for i, p in enumerate(present))
        correction, best = "", None
        for attempt in range(1, settings.max_image_retries + 2):
            prompt = prompts.render("illustrateur", style=c["style"], age=str(c["hero"].get("age", "")),
                                    scene=scene.description, univers=c["univers"], characters=char_lines,
                                    correction=correction)
            out = _img_dir(c["story_id"]) / f"ch{c['number']}-scene{scene.n}-a{attempt}.png"
            try:
                if settings.image_provider == "drawthings":
                    prompt = _local_scene(ctx, c, scene, present, hero, out, attempt)
                else:
                    _generate(ctx, "illustrateur", prompt, refs, out, f"Scène {scene.n} : {scene.description}")
            except LLMError as e:
                con.execute(
                    "INSERT INTO illustrations (chapter_id, story_id, scene, attempt, prompt, characters, check_result, passed) VALUES (?,?,?,?,?,?,?,0)",
                    (ctx.chapter_id, c["story_id"], scene.n, attempt, prompt, db.j(scene.personnages), db.j({"erreur": str(e)})),
                )
                continue
            target = hero if hero and hero in present else (present[0] if present else None)
            chk = check(ctx, target, out) if target else None
            ok = passed(chk, target["visual_traits"]) if chk else True
            con.execute(
                "INSERT INTO illustrations (chapter_id, story_id, scene, attempt, prompt, characters, image_path, check_result, passed) VALUES (?,?,?,?,?,?,?,?,?)",
                (ctx.chapter_id, c["story_id"], scene.n, attempt, prompt, db.j(scene.personnages), str(out),
                 chk.model_dump_json() if chk else None, 1 if ok else 0),
            )
            iid = con.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
            score_img = sum(t.ok for t in chk.traits) if chk else 0
            if best is None or ok or score_img > best[1]:
                best = (iid, score_img, ok, str(out))
            if ok:
                break
            missing = [t.trait for t in chk.traits if not t.ok] if chk else []
            correction = f"CORRECTION : {target['name']} doit avoir : {', '.join(missing) or 'le même visage que la référence'}."
        if best:
            con.execute("UPDATE illustrations SET selected = 1 WHERE id = ?", (best[0],))
            results.append({"scene": scene.n, "path": best[3], "passed": best[2], "description": scene.description})
    return results
