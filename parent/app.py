"""Écran parent : la lettre de la semaine, le coupon de l'enfant, la fiche du héros, les lettres précédentes.

L'enfant ne voit pas d'écran : il lit la lettre imprimée. Le parent s'en sert pour imprimer la lettre et saisir le
coupon (choix + avis), ce qui déclenche le chapitre suivant. Lancer : streamlit run parent/app.py --server.port 8502
"""
from __future__ import annotations

import base64
import html
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from feuilleton import db, pipeline, seed  # noqa: E402
from feuilleton.config import PKG  # noqa: E402

st.set_page_config(page_title="Feuilleton · espace parent", page_icon="✉", layout="centered")
con = db.connect()
db.init(con)
if con.execute("SELECT COUNT(*) AS n FROM stories").fetchone()["n"] == 0:
    seed.seed_all(con)


def _font(name: str) -> str:
    p = PKG / "fonts" / name
    return base64.b64encode(p.read_bytes()).decode() if p.exists() else ""


st.markdown(f"""
<style>
@font-face {{ font-family: Andika; src: url(data:font/ttf;base64,{_font('Andika-Regular.ttf')}); }}
@font-face {{ font-family: Atkinson; src: url(data:font/ttf;base64,{_font('AtkinsonHyperlegible-Regular.ttf')}); }}
.lettre {{ font-family: Atkinson, sans-serif; font-size: 1.08rem; line-height: 1.6; }}
.lettre p {{ margin: .45rem 0; }}
.accroche {{ font-family: Andika, sans-serif; font-size: 2rem; font-weight: 700; text-align: center; margin: .5rem 0 1rem; }}
.enfant {{ font-family: Andika, sans-serif; font-size: 1.45rem; background: #fff6d8; border-left: 5px solid #e8a400;
          padding: .35rem .8rem; border-radius: 6px; margin: .55rem 0; color: #222; }}
.qui {{ font-weight: 700; }}
.legende {{ color: #666; font-size: .9rem; text-align: center; }}
.carte {{ border: 2px solid #222; border-radius: 10px; padding: .8rem 1rem; margin: .8rem 0; }}
</style>
""", unsafe_allow_html=True)

STATUT_PARENT = {
    "a_generer": "Le prochain chapitre est en cours d'écriture.",
    "generation": "Le prochain chapitre est en cours d'écriture.",
    "a_relire": "Le prochain chapitre est en cours de relecture.",
    "a_envoyer": "La lettre part bientôt.",
    "attente_choix": "La lettre est arrivée : à vous de lire, puis de renvoyer le coupon !",
    "a_relancer": "On attend toujours le coupon de cette lettre.",
    "en_pause": "L'histoire est en pause : renvoyez le coupon pour reprendre.",
    "terminee": "La saison est terminée. Bravo !",
}

stories = con.execute("SELECT id, hero FROM stories ORDER BY id").fetchall()
labels = {r["id"]: db.unj(r["hero"], {}).get("prenom", r["id"]) for r in stories}
labels = {k: v for k, v in labels.items() if not k.endswith("-option2")} or labels
sid = st.sidebar.selectbox("Mon enfant", list(labels), format_func=lambda k: labels[k],
                           index=list(labels).index("leo") if "leo" in labels else 0)
s = db.story(con, sid)
hero = db.unj(s["hero"], {})
prenom = hero.get("prenom", sid)

st.sidebar.markdown(f"### {prenom}, {hero.get('age', '?')} ans · {hero.get('classe', '')}")
st.sidebar.caption(f"Univers : {s['univers']}")
planche = next((c["ref_image_path"] for c in db.characters(con, sid)
                if c["name"] == prenom and c.get("ref_image_path") and Path(c["ref_image_path"]).exists()), None)
if planche:
    st.sidebar.image(planche, caption=f"{prenom}, tel qu'il apparaît dans les illustrations")
st.sidebar.write(f"**Apparence :** {hero.get('apparence', '')}")
st.sidebar.write(f"**Caractère :** {hero.get('caractere', '')}")

st.title(f"✉ Le feuilleton de {prenom}")
st.info(STATUT_PARENT.get(s["status"], s["status"]))

# Lettres que la famille a reçues (ou va recevoir) : chapitres validés ou envoyés, sinon le dernier généré
chapters = con.execute(
    "SELECT * FROM chapters WHERE story_id=? AND segments IS NOT NULL AND status IN ('valide','envoye') ORDER BY number DESC",
    (sid,)).fetchall()
if not chapters:
    chapters = con.execute(
        "SELECT * FROM chapters WHERE story_id=? AND segments IS NOT NULL AND status NOT IN ('rejete') ORDER BY number DESC",
        (sid,)).fetchall()
if not chapters:
    st.write("Aucune lettre pour l'instant. La première arrive bientôt !")
    st.stop()

ch = chapters[0]
tab_lettre, tab_coupon, tab_avant = st.tabs(["📖 La lettre de la semaine", "✂ Le coupon", "📚 Les lettres précédentes"])


def render_letter(ch) -> None:
    imgs = [r["image_path"] for r in con.execute(
        "SELECT image_path FROM illustrations WHERE chapter_id=? AND selected=1 ORDER BY scene", (ch["id"],))
        if r["image_path"] and Path(r["image_path"]).exists()]
    segs = db.unj(ch["segments"], [])
    st.markdown(f"<div class='accroche'>{html.escape(ch['accroche'] or '')}</div>", unsafe_allow_html=True)
    st.markdown(f"<div class='legende'>Vous lisez le récit à voix haute. <b>{html.escape(prenom)}</b> lit les phrases "
                f"avec l'étoile ★.</div>", unsafe_allow_html=True)
    # une illustration au début, une au milieu
    cut = len(segs) // 2
    for k, part in enumerate((segs[:cut], segs[cut:])):
        if k < len(imgs):
            st.image(imgs[k])
        out = []
        for sg in part:
            t = html.escape(sg["texte"])
            if sg["voix"] == "enfant":
                out.append(f"<div class='enfant'>★ {t}</div>")
            elif sg["personnage"]:
                out.append(f"<p><span class='qui'>{html.escape(sg['personnage'])} :</span> « {t} »</p>")
            else:
                out.append(f"<p>{t}</p>")
        st.markdown(f"<div class='lettre'>{''.join(out)}</div>", unsafe_allow_html=True)
    if ch["enigme"]:
        st.markdown(f"<div class='carte'><b>Le message à décoder</b><br>{html.escape(ch['enigme'])}</div>",
                    unsafe_allow_html=True)
        with st.expander("Voir la réponse (pour le parent)"):
            st.write(ch["enigme_reponse"])


with tab_lettre:
    st.caption(f"Chapitre {ch['number']}")
    render_letter(ch)
    for key in ("pdf_path", "html_path"):
        p = ch[key]
        if p and Path(p).exists():
            st.download_button("🖨 Télécharger la lettre à imprimer" + (" (PDF)" if key == "pdf_path" else " (HTML)"),
                               Path(p).read_bytes(), file_name=Path(p).name, type="primary", key=f"dl{ch['id']}")
            break

with tab_coupon:
    opts = db.unj(ch["options"], [])
    st.subheader(f"Qu'est-ce que {prenom} a choisi ?")
    st.caption("Recopiez le coupon rempli par votre enfant. Son choix écrit la suite de l'histoire.")
    deja = db.unj(ch["choice_made"], None)
    if deja:
        txt = deja.get("libre") or next((o["texte"] for o in opts if o["id"] == deja.get("option")), "")
        st.success(f"Coupon déjà renvoyé : « {txt} » · avis : {ch['feedback'] or '—'}")
    if s["status"] in ("attente_choix", "a_relancer", "en_pause"):
        with st.form("coupon"):
            labels_opt = [o["texte"] for o in opts] + [f"Mon idée à moi ({prenom} l'écrit)"]
            pick = st.radio("Son choix", labels_opt, index=0)
            libre = st.text_input("Son idée, avec ses mots", placeholder="ex. : on demande au dragon de nous aider")
            avis = st.radio("Cette lettre était…", ["trop_facile", "parfait", "trop_dur"], index=1,
                            format_func=lambda a: {"trop_facile": "😴 trop facile", "parfait": "😀 parfaite",
                                                   "trop_dur": "😓 trop dure"}[a], horizontal=True)
            reponse = st.text_input("Sa réponse au message secret (facultatif)")
            if st.form_submit_button("✉ Renvoyer le coupon", type="primary"):
                if pick == labels_opt[-1]:
                    if not libre.strip():
                        st.error("Écrivez l'idée de votre enfant, ou choisissez une des deux options.")
                        st.stop()
                    choice = {"libre": libre.strip()}
                else:
                    choice = {"option": opts[labels_opt.index(pick)]["id"]}
                if reponse.strip():
                    choice["reponse_enigme"] = reponse.strip()
                pipeline.record_choice(con, sid, choice, avis)
                st.success("Merci ! Le prochain chapitre se prépare.")
                st.balloons()
                st.rerun()
    elif not deja:
        st.write("Le coupon sera disponible quand la lettre sera arrivée.")

with tab_avant:
    older = chapters[1:]
    if not older:
        st.write("C'est la première lettre de la saison.")
    for o in older:
        with st.expander(f"Chapitre {o['number']} · {o['accroche']}"):
            st.write(o["summary"] or "")
            render_letter(o)
