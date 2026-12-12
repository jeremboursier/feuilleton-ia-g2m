"""Orchestrateur : du code déterministe, pas un agent. Il décide de l'ordre, des seuils et des arrêts."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Callable

from . import db
from .agents import archivist, author, illustrator, reviewer
from .config import settings
from .llm import CallCtx, LLMError
from .schemas import Draft, Review

Progress = Callable[[str], None]


@dataclass
class Result:
    story_id: str
    number: int
    chapter_id: int
    status: str
    best_score: float
    best_n: int
    iterations: list[dict] = field(default_factory=list)
    images: list[dict] = field(default_factory=list)
    canon: dict = field(default_factory=dict)
    cost_usd: float = 0.0
    duration_s: float = 0.0
    stop_reason: str = ""
    pdf: str | None = None
    html: str | None = None


# ------------------------------------------------------------------ niveau
def adjusted_profile(profile: dict, feedback: str | None) -> dict:
    """« trop dur » : -20 % de mots, nouveaux mots divisés par 2, répliques -1 mot, police +2, part enfant -5 pts."""
    p = dict(profile)
    if feedback == "trop_dur":
        p["longueur_mots"] = int(p["longueur_mots"] * 0.8)
        p["nouveaux_mots_max"] = max(1, p["nouveaux_mots_max"] // 2)
        p["max_mots_replique"] = max(4, p["max_mots_replique"] - 1)
        p["police_pt"] = p["police_pt"] + 2
        p["part_enfant_cible"] = round(max(0.10, p["part_enfant_cible"] - 0.05), 2)
    elif feedback == "trop_facile":
        p["longueur_mots"] = int(p["longueur_mots"] * 1.2)
        p["nouveaux_mots_max"] = p["nouveaux_mots_max"] + 2
        p["max_mots_replique"] = p["max_mots_replique"] + 2
        p["police_pt"] = max(12, p["police_pt"] - 1)
        p["part_enfant_cible"] = round(min(0.40, p["part_enfant_cible"] + 0.05), 2)
    return p


def _save_profile(con, story_id: str, p: dict) -> None:
    con.execute(
        """UPDATE reader_profile SET max_mots_replique=?, max_mots_phrase=?, nouveaux_mots_max=?, part_enfant_cible=?,
           longueur_mots=?, police_pt=?, updated_at=datetime('now') WHERE story_id=?""",
        (p["max_mots_replique"], p["max_mots_phrase"], p["nouveaux_mots_max"], p["part_enfant_cible"],
         p["longueur_mots"], p["police_pt"], story_id),
    )


# ------------------------------------------------------------------ génération
def generate_chapter(story_id: str, choice: dict | None = None, feedback: str | None = None,
                     manager_comment: str | None = None, progress: Progress = print, con=None,
                     illustrate: bool = True, render: bool = True) -> Result:
    con = con or db.connect()
    db.init(con)
    t0 = time.time()
    s = db.story(con, story_id)
    if not db.claim_story(con, story_id):
        raise RuntimeError(f"{story_id} : génération impossible (statut « {s['status']} » ou génération déjà en cours)")
    final_status = "a_generer"
    try:
        min_score = s["min_score"] or settings.min_score
        max_it = s["max_iterations"] or settings.max_iterations
        max_cost_usd = (s["max_cost_eur"] or settings.max_cost_eur) / settings.usd_eur

        # Chapitre à écrire : le suivant, ou le même si le gestionnaire l'a renvoyé
        existing = db.chapter(con, story_id, s["current_chapter"])
        regenerate = existing is not None and existing["status"] in ("a_relire", "rejete", "generation")
        number = s["current_chapter"] if regenerate else s["current_chapter"] + 1
        prev = db.chapter(con, story_id, number - 1)
        if choice is None and prev is not None:
            choice = db.unj(prev["choice_made"])
        if feedback is None and prev is not None:
            feedback = prev["feedback"]

        if regenerate:
            ch = existing
            profile = db.unj(ch["profile_snapshot"]) or db.reader_profile(con, story_id)
            con.execute("UPDATE chapters SET status='generation', manager_comment=COALESCE(?, manager_comment) WHERE id=?",
                        (manager_comment, ch["id"]))
            # n suit le plus grand numéro existant (les itérations de sabotage occupent aussi des numéros)
            start_n = (con.execute("SELECT MAX(n) AS m FROM iterations WHERE chapter_id=?", (ch["id"],)).fetchone()["m"] or 0) + 1
        else:
            profile = adjusted_profile(db.reader_profile(con, story_id), feedback)
            _save_profile(con, story_id, profile)  # l'avis est appliqué UNE fois, à la création du chapitre
            con.execute(
                "INSERT INTO chapters (story_id, number, beat, status, choice_made, profile_snapshot) VALUES (?,?,?, 'generation', ?, ?)",
                (story_id, number, db.beat_for(con, s, number), db.j(choice) if choice else None, db.j(profile)),
            )
            con.execute("UPDATE stories SET current_chapter = ? WHERE id = ?", (number, story_id))
            ch = db.chapter(con, story_id, number)
            start_n = 1
        chapter_id = ch["id"]
        progress(f"▶ {story_id} · chapitre {number} · choix={choice} · avis={feedback} · profil : "
                 f"répliques ≤ {profile['max_mots_replique']} mots, nouveaux mots ≤ {profile['nouveaux_mots_max']}, "
                 f"police {profile['police_pt']} pt")

        from .tools import build_context
        c = build_context(con, story_id, number, choice, feedback, profile)
        res = Result(story_id=story_id, number=number, chapter_id=chapter_id, status="", best_score=0.0, best_n=0)

        best: tuple[Review, Draft, int] | None = None
        last: tuple[Draft, Review] | None = None
        if regenerate and ch["best_iteration_n"]:
            row = con.execute("SELECT draft, issues FROM iterations WHERE chapter_id=? AND n=?",
                              (chapter_id, ch["best_iteration_n"])).fetchone()
            if row and row["draft"]:
                d0 = Draft.model_validate_json(row["draft"])
                fake = Review(score=0, score_code=0, score_juge=0, hard_fail=False, metrics=[], judge=reviewer.mock.judge(c, d0),
                              issues=[], ok_criteria=[])
                if manager_comment:
                    from .schemas import Issue
                    fake.issues.append(Issue(critere="gestionnaire", agent_cible="auteur", consigne=manager_comment))
                last = (d0, fake)

        res.stop_reason = "max_iterations"
        for n in range(start_n, start_n + max_it):
            spent = db.chapter_cost_usd(con, chapter_id)
            if spent >= max_cost_usd:
                res.stop_reason = f"plafond de coût atteint ({spent * settings.usd_eur:.2f} €)"
                progress(f"  ✋ {res.stop_reason}")
                break
            ctx = CallCtx(con, story_id, chapter_id, n)
            it0 = time.time()
            try:
                draft = author.write(ctx, c, *(last if last else (None, None)))
                rev = reviewer.review(ctx, c, draft)
            except (LLMError, ValueError) as e:
                cost = _iteration_cost(con, chapter_id, n)
                con.execute("INSERT INTO iterations (chapter_id, n, error, score, cost_usd, duration_ms) VALUES (?,?,?,0,?,?)",
                            (chapter_id, n, str(e)[:1000], cost, int((time.time() - it0) * 1000)))
                progress(f"  ✗ itération {n} : échec technique ({e})")
                res.iterations.append({"n": n, "score": 0.0, "error": str(e)})
                continue
            cost = _iteration_cost(con, chapter_id, n)
            con.execute(
                """INSERT INTO iterations (chapter_id, n, draft, score, score_code, score_juge, code_metrics, judge, issues, cost_usd, duration_ms)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (chapter_id, n, draft.model_dump_json(), rev.score, rev.score_code, rev.score_juge,
                 db.j([m.model_dump() for m in rev.metrics]), rev.judge.model_dump_json(),
                 db.j([i.model_dump() for i in rev.issues]), cost, int((time.time() - it0) * 1000)),
            )
            con.execute("UPDATE chapters SET iterations_count = iterations_count + 1 WHERE id = ?", (chapter_id,))
            res.iterations.append({"n": n, "score": rev.score, "score_code": rev.score_code, "score_juge": rev.score_juge,
                                   "issues": [i.consigne for i in rev.issues], "cost_usd": cost})
            progress(f"  · itération {n} : score {rev.score:.2f} (code {rev.score_code:.2f}, juge {rev.score_juge:.2f})"
                     f" · {len(rev.issues)} remarque(s) · {cost * settings.usd_eur:.3f} €")
            for i in rev.issues[:4]:
                progress(f"      - [{i.critere}] {i.consigne}")
            if best is None or rev.score > best[0].score:
                best = (rev, draft, n)  # on garde la MEILLEURE itération, pas la dernière
            if rev.score >= min_score and not rev.hard_fail:
                res.stop_reason = "seuil atteint"
                break
            last = (draft, rev)

        if best is None:
            con.execute("UPDATE chapters SET status='a_relire', manager_comment=? WHERE id=?",
                        ("Aucune itération exploitable : voir les erreurs.", chapter_id))
            final_status = "a_relire"
            res.status = "a_relire"
            return res

        rev, draft, bn = best
        res.best_score, res.best_n = rev.score, bn
        con.execute(
            """UPDATE chapters SET accroche=?, segments=?, summary=?, options=?, enigme=?, enigme_reponse=?, final_score=?,
               best_iteration_n=? WHERE id=?""",
            (draft.accroche, db.j([sg.model_dump() for sg in draft.segments]), draft.resume,
             db.j([o.model_dump() for o in draft.options]), draft.enigme, draft.enigme_reponse, rev.score, bn, chapter_id),
        )

        ctx = CallCtx(con, story_id, chapter_id, None)
        if illustrate:
            progress("  🎨 planches de référence…")
            made = illustrator.ensure_reference_sheets(ctx, c)
            if made:
                progress(f"     planches créées : {', '.join(made)}")
            progress("  🎨 illustrations…")
            res.images = illustrator.illustrate(ctx, c, draft)
            for im in res.images:
                progress(f"     scène {im['scene']} : {'contrôle OK' if im['passed'] else 'contrôle ÉCHOUÉ (signalé)'}")

        if rev.score >= min_score and not rev.hard_fail:
            try:
                upd = archivist.extract(ctx, c, draft)
                res.canon = archivist.apply(con, story_id, chapter_id, number, draft, upd)
                progress(f"  📚 archiviste : {res.canon}")
            except LLMError as e:
                progress(f"  ⚠ archiviste en échec ({e}) : canon inchangé")
        else:
            progress("  ⚠ seuil non atteint : passage au gestionnaire avec le meilleur score (canon non modifié)")

        con.execute("UPDATE chapters SET status='a_relire', duration_ms=? WHERE id=?",
                    (int((time.time() - t0) * 1000), chapter_id))
        final_status = "a_relire"
        res.status = "a_relire"
        res.cost_usd = db.chapter_cost_usd(con, chapter_id)
        res.duration_s = time.time() - t0
        if render:
            from .pdf import render_chapter
            res.html, res.pdf = render_chapter(con, story_id, number)
            if res.pdf:
                progress(f"  📄 PDF : {res.pdf}")
            elif res.html:
                progress(f"  📄 HTML (imprimer depuis le navigateur) : {res.html}")
        progress(f"✔ meilleur score {res.best_score:.2f} (itération {bn}) · arrêt : {res.stop_reason} · "
                 f"coût {res.cost_usd * settings.usd_eur:.3f} € · {res.duration_s:.0f} s")
        return res
    finally:
        db.release_story(con, story_id, final_status)  # le verrou est TOUJOURS relâché


def _iteration_cost(con, chapter_id: int, n: int) -> float:
    r = con.execute("SELECT COALESCE(SUM(cost_usd),0) AS c FROM ai_calls WHERE chapter_id=? AND iteration_n=?",
                    (chapter_id, n)).fetchone()
    return float(r["c"])


# ------------------------------------------------------------------ actions du gestionnaire
def validate(con, story_id: str) -> None:
    s = db.story(con, story_id)
    with db.tx(con):
        con.execute("UPDATE chapters SET status='valide' WHERE story_id=? AND number=?", (story_id, s["current_chapter"]))
        con.execute("UPDATE stories SET status='a_envoyer' WHERE id=?", (story_id,))


def send_back(con, story_id: str, comment: str) -> None:
    """Renvoie en génération : les faits écrits pour ce chapitre sont désactivés."""
    s = db.story(con, story_id)
    ch = db.chapter(con, story_id, s["current_chapter"])
    with db.tx(con):
        con.execute("UPDATE chapters SET status='rejete', manager_comment=? WHERE id=?", (comment, ch["id"]))
        con.execute("UPDATE facts SET status='obsolete' WHERE chapter_id=?", (ch["id"],))
        con.execute("UPDATE stories SET status='a_generer' WHERE id=?", (story_id,))


def mark_sent(con, story_id: str) -> None:
    s = db.story(con, story_id)
    with db.tx(con):
        con.execute("UPDATE chapters SET status='envoye' WHERE story_id=? AND number=?", (story_id, s["current_chapter"]))
        con.execute("UPDATE stories SET status='attente_choix', derniere_lettre=date('now') WHERE id=?", (story_id,))


def record_choice(con, story_id: str, choice: dict, feedback: str | None) -> None:
    s = db.story(con, story_id)
    with db.tx(con):
        con.execute("UPDATE chapters SET choice_made=?, feedback=? WHERE story_id=? AND number=?",
                    (db.j(choice), feedback, story_id, s["current_chapter"]))
        con.execute("UPDATE stories SET status='a_generer', relances=0 WHERE id=?", (story_id,))


# ------------------------------------------------------------------ test de sabotage
def _sabotages(c: dict) -> dict[str, Callable[[Draft], Draft]]:
    hero = c["hero_name"]
    animal = next((ch["name"] for ch in c["characters"] if "chat" in ch["role"].lower()), None)
    other_opt = "prévenir tout le monde d'abord"

    def add_line(d: Draft, txt: str, voix="parent", who="") -> Draft:
        d = d.model_copy(deep=True)
        from .schemas import Segment
        d.segments.insert(2, Segment(voix=voix, personnage=who, texte=txt))
        return d

    out: dict[str, Callable[[Draft], Draft]] = {}
    if animal:
        out["le chat aboie"] = lambda d: add_line(d, f"{animal} aboie très fort : « Ouaf ! Ouaf ! »")
    out["héros sans lunettes"] = lambda d: add_line(d, f"{hero} avance sans ses lunettes et voit tout flou.")
    out["réplique trop dure"] = lambda d: add_line(
        d, "Inexorablement, l'extraordinaire mécanisme souterrain se déclenche, regarde attentivement !", "enfant", hero)

    def boring(d: Draft) -> Draft:
        d = d.model_copy(deep=True)
        d.options[1].texte = "Rentrer se coucher et ne rien faire"
        return d

    out["option ennuyeuse"] = boring

    def ignore_choice(d: Draft) -> Draft:
        from .agents.mock import choice_phrase
        d = d.model_copy(deep=True)
        ph = choice_phrase(c)
        for sg in d.segments:
            sg.texte = sg.texte.replace(ph, other_opt)
        return d

    if c.get("choice"):
        out["choix ignoré"] = ignore_choice
    return out


def sabotage(story_id: str, number: int | None = None, progress: Progress = print, con=None) -> list[dict]:
    """Abîme volontairement le meilleur chapitre et vérifie que le relecteur le voit (score qui chute)."""
    con = con or db.connect()
    s = db.story(con, story_id)
    number = number or s["current_chapter"]
    ch = db.chapter(con, story_id, number)
    if not ch or not ch["best_iteration_n"]:
        raise RuntimeError("Aucun chapitre généré à saboter.")
    row = con.execute("SELECT draft, score FROM iterations WHERE chapter_id=? AND n=?", (ch["id"], ch["best_iteration_n"])).fetchone()
    base = Draft.model_validate_json(row["draft"])
    from .tools import build_context
    c = build_context(con, story_id, number, db.unj(ch["choice_made"]), ch["feedback"], db.unj(ch["profile_snapshot"]) or db.reader_profile(con, story_id))
    # le canon doit être celui d'AVANT le chapitre : on exclut les faits écrits par ce chapitre
    c["facts"] = [f for f in c["facts"] if f["id"] in {r["id"] for r in con.execute(
        "SELECT id FROM facts WHERE story_id=? AND (chapter_id IS NULL OR chapter_id != ?)", (story_id, ch["id"]))}]
    rows = []
    n = (con.execute("SELECT MAX(n) AS m FROM iterations WHERE chapter_id=?", (ch["id"],)).fetchone()["m"] or 0) + 1
    progress(f"Test de sabotage · {story_id} ch. {number} · score d'origine {row['score']:.2f}")
    for name, fn in _sabotages(c).items():
        bad = fn(base)
        ctx = CallCtx(con, story_id, ch["id"], n)
        rev = reviewer.review(ctx, c, bad)
        cost = _iteration_cost(con, ch["id"], n)
        con.execute(
            """INSERT INTO iterations (chapter_id, n, draft, score, score_code, score_juge, code_metrics, judge, issues, sabotage, cost_usd)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (ch["id"], n, bad.model_dump_json(), rev.score, rev.score_code, rev.score_juge,
             db.j([m.model_dump() for m in rev.metrics]), rev.judge.model_dump_json(),
             db.j([i.model_dump() for i in rev.issues]), name, cost),
        )
        detected = rev.score < row["score"] - 0.05
        rows.append({"sabotage": name, "score": rev.score, "origine": row["score"], "detecte": detected,
                     "raison": rev.issues[0].consigne if rev.issues else ""})
        progress(f"  {'✔' if detected else '✗ NON DÉTECTÉ'} {name:22s} {row['score']:.2f} → {rev.score:.2f}  "
                 f"{rev.issues[0].consigne if rev.issues else ''}")
        n += 1
    return rows


def as_json(res: Result) -> str:
    return json.dumps(res.__dict__, ensure_ascii=False, indent=1, default=str)
