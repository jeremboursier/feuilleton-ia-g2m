"""Backoffice du gestionnaire (bonus du brief). Lancer : streamlit run backoffice/app.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from feuilleton import db, pipeline, seed  # noqa: E402
from feuilleton.config import settings  # noqa: E402

st.set_page_config(page_title="Feuilleton IA · backoffice", layout="wide")
con = db.connect()
db.init(con)
if con.execute("SELECT COUNT(*) AS n FROM stories").fetchone()["n"] == 0:
    seed.seed_all(con)

EUR = settings.usd_eur
STATUS = {"a_generer": "Lettre à générer", "generation": "Génération en cours", "a_relire": "Lettre à relire",
          "a_envoyer": "Lettre à envoyer", "attente_choix": "En attente du choix", "a_relancer": "À relancer",
          "en_pause": "En pause", "terminee": "Terminée"}
WAIT = {"agents": "🤖 les agents", "gestionnaire": "🧑‍💼 le gestionnaire", "famille": "👨‍👩‍👧 la famille", "rien": "—"}

st.sidebar.title("Feuilleton IA")
st.sidebar.caption(f"auteur : {settings.author_provider} · juge : {settings.judge_provider} · images : {settings.image_provider}")
page = st.sidebar.radio("Vue", ["Toutes les histoires", "Une histoire", "Coûts"])

# ------------------------------------------------------------------ 1. toutes les histoires
if page == "Toutes les histoires":
    st.header("Où en est chaque histoire, et ce qu'elle attend")
    rows = [dict(r) for r in con.execute("SELECT * FROM story_status ORDER BY waiting_on, id")]
    counts = {}
    for r in rows:
        counts[r["waiting_on"]] = counts.get(r["waiting_on"], 0) + 1
    cols = st.columns(4)
    for col, key in zip(cols, ["agents", "gestionnaire", "famille", "rien"]):
        col.metric(f"Attend {WAIT[key]}", counts.get(key, 0))
    st.dataframe(
        [{"Histoire": r["id"], "Enfant": r["enfant"], "Univers": r["univers"],
          "Chapitre": f"{r['current_chapter']} / {r['nb_chapitres']}", "Statut": STATUS.get(r["status"], r["status"]),
          "Attend": WAIT.get(r["waiting_on"], r["waiting_on"]), "Dernière lettre": r["derniere_lettre"] or "aucune",
          "Relances": r["relances"], "Coût cumulé (€)": round(r["cout_cumule_usd"] * EUR, 3)} for r in rows],
        width="stretch", hide_index=True,
    )

# ------------------------------------------------------------------ 2. une histoire
elif page == "Une histoire":
    ids = [r["id"] for r in con.execute("SELECT id FROM stories ORDER BY id")]
    sid = st.sidebar.selectbox("Histoire", ids, index=ids.index("leo") if "leo" in ids else 0)
    s = db.story(con, sid)
    hero = db.unj(s["hero"], {})
    st.header(f"{hero.get('prenom', sid)} · {s['univers']} · chapitre {s['current_chapter']}")
    st.write(f"Statut : **{STATUS.get(s['status'], s['status'])}**")

    a1, a2, a3, a4 = st.columns(4)
    if s["status"] == "a_generer" and a1.button("▶ Générer le chapitre suivant", type="primary"):
        log = st.empty()
        lines: list[str] = []

        def prog(msg: str) -> None:
            lines.append(msg)
            log.code("\n".join(lines[-25:]))

        with st.spinner("Les agents travaillent…"):
            try:
                pipeline.generate_chapter(sid, con=con, progress=prog)
            except Exception as e:  # affiché, jamais avalé
                st.error(str(e))
        st.rerun()
    if s["status"] == "a_relire" and a1.button("✔ Valider", type="primary"):
        pipeline.validate(con, sid); st.rerun()
    if s["status"] == "a_relire":
        comment = a2.text_input("Commentaire pour renvoyer en génération")
        if a2.button("↩ Renvoyer en génération") and comment:
            pipeline.send_back(con, sid, comment); st.rerun()
    if s["status"] == "a_envoyer" and a1.button("✉ Marquer comme envoyée"):
        pipeline.mark_sent(con, sid); st.rerun()
    if s["status"] in ("attente_choix", "a_relancer", "en_pause"):
        with a3.form("coupon"):
            st.write("Coupon reçu")
            opt = st.radio("Choix", ["Option 1", "Option 2", "Idée libre"])
            libre = st.text_input("Idée libre")
            avis = st.radio("Avis", ["trop_facile", "parfait", "trop_dur"], index=1)
            if st.form_submit_button("Enregistrer le choix"):
                choice = {"libre": libre} if opt == "Idée libre" else {"option": 1 if opt == "Option 1" else 2}
                pipeline.record_choice(con, sid, choice, avis); st.rerun()

    chapters = con.execute("SELECT * FROM chapters WHERE story_id=? AND segments IS NOT NULL ORDER BY number DESC", (sid,)).fetchall()
    if not chapters:
        st.info("Aucun chapitre généré pour cette histoire.")
    for ch in chapters:
        cost = con.execute("SELECT * FROM chapter_costs WHERE chapter_id=?", (ch["id"],)).fetchone()
        with st.expander(f"Chapitre {ch['number']} · {ch['status']} · score {ch['final_score'] or 0:.2f} · "
                         f"{cost['iterations']} itération(s) · {cost['cost_usd'] * EUR:.3f} €", expanded=True):
            m = st.columns(5)
            m[0].metric("Score final", f"{ch['final_score'] or 0:.2f}")
            m[1].metric("Itérations", cost["iterations"])
            m[2].metric("Appels IA", cost["ai_calls"])
            m[3].metric("Coût", f"{cost['cost_usd'] * EUR:.3f} €")
            m[4].metric("Durée", f"{(ch['duration_ms'] or 0) / 1000:.0f} s")
            its = con.execute("SELECT * FROM iterations WHERE chapter_id=? ORDER BY n", (ch["id"],)).fetchall()
            real = [i for i in its if not i["sabotage"]]
            if real:
                st.subheader("La boucle")
                st.line_chart({"score": [i["score"] or 0 for i in real]})
                for i in real:
                    issues = db.unj(i["issues"], [])
                    st.markdown(f"**Itération {i['n']}** · score {i['score'] or 0:.2f} (code {i['score_code'] or 0:.2f}, "
                                f"juge {i['score_juge'] or 0:.2f}) · {i['cost_usd'] * EUR:.3f} €"
                                + (f" · ⚠ {i['error']}" if i["error"] else ""))
                    for it in issues:
                        st.markdown(f"- `{it['critere']}` {it['consigne']}")
            sab = [i for i in its if i["sabotage"]]
            if sab:
                st.subheader("Test de sabotage")
                st.dataframe([{"Sabotage": i["sabotage"], "Score": i["score"],
                               "Raison": (db.unj(i["issues"], [{}]) or [{}])[0].get("consigne", "")} for i in sab],
                             width="stretch", hide_index=True)
            st.subheader("Texte")
            st.markdown(f"### {ch['accroche']}")
            for sg in db.unj(ch["segments"], []):
                if sg["voix"] == "enfant":
                    st.markdown(f"> ⭐ **{sg['texte']}**")
                elif sg["personnage"]:
                    st.markdown(f"*{sg['personnage']}* : « {sg['texte']} »")
                else:
                    st.write(sg["texte"])
            st.write("**Options :** " + " / ".join(o["texte"] for o in db.unj(ch["options"], [])))
            imgs = con.execute("SELECT * FROM illustrations WHERE chapter_id=? AND selected=1 ORDER BY scene", (ch["id"],)).fetchall()
            planches = con.execute("SELECT * FROM illustrations WHERE story_id=? AND kind='planche'", (sid,)).fetchall()
            if imgs or planches:
                st.subheader("Illustrations et contrôle du héros")
                cols = st.columns(max(1, len(planches) + len(imgs)))
                k = 0
                for p in planches:
                    if p["image_path"] and Path(p["image_path"]).exists():
                        cols[k].image(p["image_path"], caption=f"Planche : {', '.join(json.loads(p['characters']))}")
                    k += 1
                for im in imgs:
                    if im["image_path"] and Path(im["image_path"]).exists():
                        cols[k].image(im["image_path"], caption=f"Scène {im['scene']} · {'✔' if im['passed'] else '✗'}")
                        chk = db.unj(im["check_result"], {})
                        for t in chk.get("traits", []):
                            cols[k].write(f"{'✅' if t['ok'] else '❌'} {t['trait']}")
                    k += 1
            if ch["pdf_path"] and Path(ch["pdf_path"]).exists():
                st.download_button("📄 Télécharger la lettre PDF", Path(ch["pdf_path"]).read_bytes(),
                                   file_name=Path(ch["pdf_path"]).name, key=f"pdf{ch['id']}")
            elif ch["html_path"]:
                st.caption(f"Lettre HTML (imprimer depuis le navigateur) : {ch['html_path']}")

    st.subheader("Mémoire de l'histoire")
    c1, c2 = st.columns(2)
    c1.write("**Faits du canon**")
    c1.dataframe([dict(r) for r in con.execute(
        "SELECT id AS 'n°', subject AS sujet, statement AS fait, chapter_no AS ch, status FROM facts WHERE story_id=? ORDER BY id DESC", (sid,))],
        width="stretch", hide_index=True)
    c2.write("**Fils ouverts**")
    c2.dataframe([dict(r) for r in con.execute(
        "SELECT description, opened_in_chapter AS ouvert, due_chapter AS echeance, status, closed_in_chapter AS ferme FROM open_threads WHERE story_id=?", (sid,))],
        width="stretch", hide_index=True)

# ------------------------------------------------------------------ 3. coûts
else:
    st.header("Coût des générations")
    rows = [dict(r) for r in con.execute("SELECT * FROM chapter_costs WHERE ai_calls > 0 ORDER BY story_id, number")]
    st.dataframe([{**r, "cost_eur": round(r["cost_usd"] * EUR, 4)} for r in rows], width="stretch", hide_index=True)
    st.subheader("Par agent")
    st.dataframe([dict(r) for r in con.execute(
        """SELECT agent, model, COUNT(*) AS appels, SUM(input_tokens) AS tokens_entree, SUM(output_tokens) AS tokens_sortie,
           SUM(images_out) AS images, ROUND(SUM(cost_usd), 4) AS cout_usd, SUM(1 - ok) AS echecs
           FROM ai_calls GROUP BY agent, model ORDER BY cout_usd DESC""")], width="stretch", hide_index=True)
