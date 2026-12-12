"""Illustrateur (planches + scènes avec références) et contrôleur d'image (vision)."""
from __future__ import annotations

from pathlib import Path

from .. import db, prompts
from ..config import settings
from ..llm import CallCtx, LLMError, anthropic_parse, gemini_image, image_block, log_mock
from ..schemas import Draft, ImageCheck
from . import mock

CHECK_SYSTEM = "Tu contrôles la cohérence visuelle d'illustrations jeunesse. Réponds au format JSON demandé."


def _img_dir(story_id: str) -> Path:
    d = settings.outputs / "images" / story_id
    d.mkdir(parents=True, exist_ok=True)
    return d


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
