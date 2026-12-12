"""Mise en page : HTML (Jinja2) puis PDF (WeasyPrint si disponible, sinon impression depuis le navigateur)."""
from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import db
from .config import PKG, settings


def render_chapter(con, story_id: str, number: int) -> tuple[str | None, str | None]:
    s = db.story(con, story_id)
    ch = db.chapter(con, story_id, number)
    if not ch or not ch["segments"]:
        return None, None
    hero = db.unj(s["hero"], {}).get("prenom", "")
    profile = db.unj(ch["profile_snapshot"]) or db.reader_profile(con, story_id)
    imgs = con.execute(
        "SELECT scene, image_path FROM illustrations WHERE chapter_id=? AND selected=1 AND kind='scene' ORDER BY scene",
        (ch["id"],),
    ).fetchall()
    images = [{"scene": r["scene"], "uri": Path(r["image_path"]).resolve().as_uri()} for r in imgs
              if r["image_path"] and Path(r["image_path"]).exists()]
    segments = db.unj(ch["segments"], [])
    env = Environment(loader=FileSystemLoader(PKG / "templates"), autoescape=select_autoescape(["html", "j2"]))
    html = env.get_template("lettre.html.j2").render(
        hero=hero, number=number, accroche=ch["accroche"], segments=segments, options=db.unj(ch["options"], []),
        enigme=ch["enigme"], images=images, mid=max(1, len(segments) // 2), score=ch["final_score"],
        police_pt=profile.get("police_pt", 16), fonts=(PKG / "fonts").resolve().as_uri(),
    )
    out_dir = settings.outputs / "lettres" / story_id
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / f"chapitre-{number}.html"
    html_path.write_text(html, encoding="utf-8")
    pdf_path = out_dir / f"chapitre-{number}.pdf"
    try:
        from weasyprint import HTML

        HTML(string=html, base_url=str(out_dir)).write_pdf(pdf_path)
        pdf = str(pdf_path)
    except Exception:  # WeasyPrint absent ou sans Pango : le HTML s'imprime depuis Chrome (Ctrl+P)
        pdf = None
    con.execute("UPDATE chapters SET html_path=?, pdf_path=? WHERE id=?", (str(html_path), pdf, ch["id"]))
    return str(html_path), pdf
