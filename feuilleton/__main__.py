"""Ligne de commande.

  python -m feuilleton init [--reset]              crée la base locale et les histoires fictives du brief
  python -m feuilleton status                      où en est chaque histoire
  python -m feuilleton generate leo                génère le chapitre suivant (choix et avis du coupon enregistré)
  python -m feuilleton generate leo --choice 2 --feedback trop_dur
  python -m feuilleton generate ines --libre "on demande au robot du vaisseau"
  python -m feuilleton sabotage leo                test de sabotage sur le dernier chapitre
  python -m feuilleton demo                        démo complète : Léo option 1 + option 2 + sabotage, export runs/
  python -m feuilleton validate|sent leo           actions du gestionnaire
  python -m feuilleton sendback leo "Moustache doit être plus présent"
  python -m feuilleton choice leo --choice 1 --feedback parfait
  python -m feuilleton render leo [--number 4]     refait la lettre HTML/PDF
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime

from . import db, pipeline, seed
from .config import ROOT, settings


def _choice(a) -> dict | None:
    if getattr(a, "libre", None):
        return {"libre": a.libre}
    if getattr(a, "choice", None):
        return {"option": int(a.choice)}
    return None


def _providers() -> str:
    return (f"auteur={settings.author_provider} · juge={settings.judge_provider} · images={settings.image_provider} · "
            f"contrôleur={settings.checker_provider} · seuil={settings.min_score} · itérations max={settings.max_iterations}")


def cmd_status(con) -> None:
    rows = con.execute("SELECT * FROM story_status ORDER BY id").fetchall()
    print(f"{'histoire':14s} {'enfant':8s} {'univers':16s} {'ch.':>6s}  {'statut':14s} {'attend':12s} {'coût €':>7s}")
    for r in rows:
        print(f"{r['id']:14s} {r['enfant'] or '':8s} {r['univers']:16s} {r['current_chapter']:>3}/{r['nb_chapitres']:<2}  "
              f"{r['status']:14s} {r['waiting_on']:12s} {r['cout_cumule_usd'] * settings.usd_eur:7.3f}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="feuilleton", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init"); p.add_argument("--reset", action="store_true")
    sub.add_parser("status")
    p = sub.add_parser("generate"); p.add_argument("story"); p.add_argument("--choice"); p.add_argument("--libre")
    p.add_argument("--feedback", choices=["trop_facile", "parfait", "trop_dur"]); p.add_argument("--no-images", action="store_true")
    p = sub.add_parser("sabotage"); p.add_argument("story"); p.add_argument("--number", type=int)
    p = sub.add_parser("demo"); p.add_argument("--no-images", action="store_true")
    for name in ("validate", "sent"):
        p = sub.add_parser(name); p.add_argument("story")
    p = sub.add_parser("sendback"); p.add_argument("story"); p.add_argument("comment")
    p = sub.add_parser("choice"); p.add_argument("story"); p.add_argument("--choice"); p.add_argument("--libre")
    p.add_argument("--feedback", choices=["trop_facile", "parfait", "trop_dur"])
    p = sub.add_parser("render"); p.add_argument("story"); p.add_argument("--number", type=int)
    a = ap.parse_args(argv)

    con = db.connect()
    db.init(con)
    if a.cmd == "init":
        created = seed.seed_all(con, reset=a.reset)
        print(f"Base : {settings.db_path}\nHistoires créées : {', '.join(created) or '(déjà présentes)'}")
        cmd_status(con)
    elif a.cmd == "status":
        cmd_status(con)
    elif a.cmd == "generate":
        print(_providers())
        res = pipeline.generate_chapter(a.story, _choice(a), a.feedback, con=con, illustrate=not a.no_images)
        print(f"Itérations : {[(i['n'], i['score']) for i in res.iterations]}")
    elif a.cmd == "sabotage":
        pipeline.sabotage(a.story, a.number, con=con)
    elif a.cmd == "demo":
        print(_providers())
        seed.seed_all(con, reset=True)
        runs = []
        for sid in ("leo", "leo-option2"):
            res = pipeline.generate_chapter(sid, con=con, illustrate=not a.no_images)
            runs.append(json.loads(pipeline.as_json(res)))
        sab = pipeline.sabotage("leo", con=con)
        out = ROOT / "runs" / f"demo-{datetime.now():%Y%m%d-%H%M%S}.json"
        out.parent.mkdir(exist_ok=True)
        costs = [dict(r) for r in con.execute("SELECT * FROM chapter_costs WHERE story_id IN ('leo','leo-option2') AND number=4")]
        out.write_text(json.dumps({"providers": _providers(), "runs": runs, "sabotage": sab, "costs": costs},
                                  ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(f"\nDémo enregistrée : {out}")
        for cst in costs:
            print(f"  {cst['story_id']:12s} ch.{cst['number']} · {cst['iterations']} itérations · {cst['ai_calls']} appels IA · "
                  f"{cst['images']} images · {cst['cost_usd'] * settings.usd_eur:.3f} €")
    elif a.cmd == "validate":
        pipeline.validate(con, a.story); cmd_status(con)
    elif a.cmd == "sent":
        pipeline.mark_sent(con, a.story); cmd_status(con)
    elif a.cmd == "sendback":
        pipeline.send_back(con, a.story, a.comment); cmd_status(con)
    elif a.cmd == "choice":
        c = _choice(a)
        if not c:
            ap.error("--choice ou --libre requis")
        pipeline.record_choice(con, a.story, c, a.feedback); cmd_status(con)
    elif a.cmd == "render":
        from .pdf import render_chapter
        n = a.number or db.story(con, a.story)["current_chapter"]
        print(render_chapter(con, a.story, n))
    return 0


if __name__ == "__main__":
    sys.exit(main())
