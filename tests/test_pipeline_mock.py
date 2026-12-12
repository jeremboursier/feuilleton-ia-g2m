"""Pipeline complet en mode simulé : boucle, verrou, deux branches, archiviste, sabotage, actions du gestionnaire."""
import importlib
import os


def _env(tmp_path):
    os.environ.update({"MOCK": "true", "DB_PATH": str(tmp_path / "t.db"), "OUTPUTS_DIR": str(tmp_path / "out"),
                       "ANTHROPIC_BASE_URL": ""})
    import feuilleton.config as cfg
    importlib.reload(cfg)
    import feuilleton.db as dbm
    import feuilleton.pipeline as pl
    import feuilleton.llm as llm
    for m in (dbm, llm):
        importlib.reload(m)
    for name in ("author", "reviewer", "illustrator", "archivist"):
        importlib.reload(importlib.import_module(f"feuilleton.agents.{name}"))
    importlib.reload(pl)
    from feuilleton import seed
    con = dbm.connect()
    dbm.init(con)
    seed.seed_all(con, reset=True)
    return con, dbm, pl


def test_full_flow(tmp_path):
    con, dbm, pl = _env(tmp_path)
    r1 = pl.generate_chapter("leo", con=con, progress=lambda m: None)
    r2 = pl.generate_chapter("leo-option2", con=con, progress=lambda m: None)
    assert r1.number == r2.number == 4
    assert len(r1.iterations) == 2 and r1.iterations[0]["score"] < r1.best_score  # la boucle améliore
    assert r1.best_score >= 0.8 and r1.status == "a_relire"
    assert len(r1.images) == 2
    # l'avis « trop dur » est appliqué une fois
    assert dbm.reader_profile(con, "leo")["nouveaux_mots_max"] == 2
    # le verrou empêche une deuxième génération concurrente
    try:
        pl.generate_chapter("leo", con=con, progress=lambda m: None)
        assert False, "aurait dû refuser"
    except RuntimeError:
        pass
    # l'archiviste a écrit dans le canon et fermé le fil arrivé à échéance
    assert con.execute("SELECT COUNT(*) n FROM facts WHERE story_id='leo' AND chapter_no=4").fetchone()["n"] >= 1
    assert con.execute("SELECT status FROM open_threads WHERE story_id='leo' AND description LIKE 'Où mène%'").fetchone()["status"] == "ferme"
    # sabotage : tous détectés
    rows = pl.sabotage("leo", con=con, progress=lambda m: None)
    assert rows and all(r["detecte"] for r in rows)
    # renvoi par le gestionnaire : même chapitre régénéré, faits du chapitre désactivés
    pl.send_back(con, "leo", "Plus d'humour avec Tom")
    assert con.execute("SELECT COUNT(*) n FROM facts WHERE story_id='leo' AND chapter_no=4 AND status='actif'").fetchone()["n"] == 0
    r3 = pl.generate_chapter("leo", con=con, progress=lambda m: None)
    assert r3.number == 4 and r3.iterations[0]["n"] > 2
    pl.validate(con, "leo")
    pl.mark_sent(con, "leo")
    pl.record_choice(con, "leo", {"option": 2}, "parfait")
    r4 = pl.generate_chapter("leo", con=con, progress=lambda m: None, illustrate=False)
    assert r4.number == 5


def test_other_heroes(tmp_path):
    con, dbm, pl = _env(tmp_path)
    for sid in ("nina", "ines", "sacha"):
        r = pl.generate_chapter(sid, con=con, progress=lambda m: None, illustrate=False, render=False)
        assert r.best_score > 0
