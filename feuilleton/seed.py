"""Données fictives du brief G2M (aucune donnée d'enfant réel)."""
from __future__ import annotations

import uuid

from . import db
from .scoring.metrics import norm_word

PROFILES = {
    # niveau: (max_mots_replique, max_mots_phrase, nouveaux_mots_max, part_enfant, longueur_mots, police_pt)
    "CP": (6, 12, 4, 0.15, 450, 18),
    "CE1": (10, 15, 8, 0.20, 650, 16),
    "CE2": (12, 16, 10, 0.22, 750, 15),
    "CM1": (15, 18, 15, 0.25, 900, 14),
    "CM2": (18, 20, 20, 0.28, 1000, 13),
}


def _beats(themes: list[str]) -> list[dict]:
    return [{"n": i + 1, "temps_fort": t} for i, t in enumerate(themes)]


TEMPLATES = {
    "medieval": _beats([
        "Situation initiale : le héros et son château", "Élément perturbateur : un trésor disparaît",
        "Premier indice", "Le passage secret", "Épreuve dans les souterrains", "Fausse piste",
        "Révélation sur le coupable", "Dilemme : aider ou poursuivre", "Tout semble perdu",
        "Climax : la confrontation", "Les promesses se tiennent", "Dénouement et fête au château"]),
    "espace": _beats([
        "Situation initiale : la vie à bord", "Un signal inconnu", "Décollage", "Atterrissage sur une planète",
        "Rencontre étrange", "Panne", "Un vieux secret de famille", "La trace mystérieuse",
        "Tout semble perdu", "Climax : la tempête cosmique", "Les promesses se tiennent", "Retour à la maison"]),
    "ninja": _beats([
        "Situation initiale : le dojo", "Le rouleau secret", "Qui est le voleur ?", "Entraînement secret",
        "La forêt des bambous", "Fausse piste", "Le masque tombe", "Dilemme : la loyauté",
        "Tout semble perdu", "Climax : le duel sur les toits", "Les promesses se tiennent", "La cérémonie"]),
    "aventure": _beats([
        "Situation initiale : la maison et la carte", "La carte mystérieuse", "Le départ", "La rivière",
        "La grotte aux échos", "Fausse piste", "L'allié inattendu", "Dilemme : le trésor ou l'ami",
        "Tout semble perdu", "Climax : le pont de lianes", "Les promesses se tiennent", "Le retour des héros"]),
}

HEROES = {
    "leo": {
        "prenom": "Léo", "age": 6, "classe": "CP", "niveau_lecture": "Déchiffre des mots simples, syllabe par syllabe",
        "apparence": "Cheveux bruns bouclés, lunettes rondes rouges, une dent en moins",
        "caractere": "Prudent, curieux, pose mille questions", "univers": "medieval", "style": "BD européenne",
        "proches": [
            ("Tom", "écuyer et copain", "principal", "Copain fidèle et gourmand, rit fort.", "Par ma brioche !",
             ["cheveux roux en brosse", "tunique verte", "joues rondes"]),
            ("Moustache", "chat de Léo", "principal", "Chat tigré malin qui guide Léo. Il ne parle pas, il miaule.",
             "Miaou !", ["chat tigré orange", "très longues moustaches", "collier bleu"]),
            ("Reine Dupuis", "reine (la maîtresse de Léo)", "secondaire", "Reine sévère mais juste, adore sa couronne.",
             "Silence, je vous prie.", ["chignon gris", "robe violette", "lunettes en demi-lune"]),
        ],
        "traits": ["lunettes rondes rouges", "cheveux bruns bouclés", "une dent en moins", "armure de chevalier trop grande"],
    },
    "ines": {
        "prenom": "Inès", "age": 7, "classe": "CE1", "niveau_lecture": "Lit des phrases courtes, lentement",
        "apparence": "Cheveux noirs longs en tresse, taches de rousseur, salopette jaune",
        "caractere": "Fonceuse, drôle, déteste perdre", "univers": "espace", "style": "comic US",
        "proches": [
            ("Lina", "grande sœur et copilote", "principal", "Grande sœur calme qui réfléchit avant d'agir.",
             "Respire, capitaine.", ["cheveux noirs courts", "combinaison bleue", "casque argenté"]),
            ("Papi Jo", "papi inventeur", "principal", "Vieil inventeur farceur, disparu avec son vaisseau.",
             "Par mes boulons !", ["barbe blanche", "lunettes d'aviateur", "salopette pleine de taches"]),
        ],
        "traits": ["longue tresse noire", "taches de rousseur", "salopette jaune", "casque de capitaine"],
    },
    "sacha": {
        "prenom": "Sacha", "age": 7, "classe": "CE1", "niveau_lecture": "Lit couramment, mais se décourage vite",
        "apparence": "Cheveux blonds courts, pansement sur le genou, sweat à capuche vert",
        "caractere": "Rêveur, inventif, ami des animaux", "univers": "ninja", "style": "manga",
        "proches": [
            ("Zoé", "copine ninja", "principal", "Copine rapide et rusée, adore les énigmes.", "Trop facile !",
             ["queue de cheval brune", "bandeau rouge", "tenue ninja grise"]),
            ("Biscuit", "chien de Sacha", "principal", "Petit chien courageux qui aboie au moindre danger.", "Ouaf !",
             ["chien beige", "oreilles tombantes", "foulard vert"]),
        ],
        "traits": ["cheveux blonds courts", "pansement sur le genou", "sweat à capuche vert", "ceinture de ninja"],
    },
    "nina": {
        "prenom": "Nina", "age": 9, "classe": "CM1", "niveau_lecture": "Lit seule des textes courts, bute sur les mots longs",
        "apparence": "Cheveux roux mi-longs, bandana bleu, sac à dos trop grand",
        "caractere": "Téméraire, bavarde, collectionne les cailloux", "univers": "aventure", "style": "BD européenne",
        "proches": [
            ("Malo", "petit frère", "principal", "Petit frère peureux mais plein d'idées.", "On rentre ?",
             ["cheveux roux en bataille", "bottes de pluie jaunes", "doudou lapin"]),
            ("Mamie Rose", "mamie", "secondaire", "Mamie aventurière qui a caché une carte.", "Ma petite caillou !",
             ["cheveux blancs en chignon", "gilet rose", "canne sculptée"]),
        ],
        "traits": ["cheveux roux mi-longs", "bandana bleu", "sac à dos trop grand", "poche pleine de cailloux"],
    },
}

SITUATIONS = {
    "nina": {"chapter": 1, "resume": None, "options": None, "choice": None, "feedback": None, "facts": [], "threads": []},
    "leo": {
        "chapter": 4,
        "resume": "Le chevalier Léo et son écuyer Tom ont découvert que la couronne de la Reine Dupuis a disparu. "
                  "Le chat Moustache les a menés jusqu'à une trappe sous la tour du château.",
        "options": ["Descendre par la trappe.", "Prévenir la Reine d'abord."],
        "choice": {"option": 1}, "feedback": "trop_dur",
        "facts": [("Moustache", "Moustache est un chat tigré : il miaule et ne parle pas.", 1),
                  ("Léo", "Léo porte toujours ses lunettes rondes rouges.", 1),
                  ("la couronne", "La couronne de la Reine Dupuis a disparu.", 2),
                  ("la trappe", "Moustache a mené Léo et Tom à une trappe sous la tour du château.", 3)],
        "threads": [("Qui a volé la couronne ?", 2, 10), ("Où mène la trappe sous la tour ?", 3, 4)],
    },
    "ines": {
        "chapter": 7,
        "resume": "La capitaine Inès et sa copilote Lina ont capté un signal venu d'une planète inconnue. En se posant, "
                  "elles ont trouvé le vieux vaisseau de Papi Jo, vide, avec un message à moitié effacé.",
        "options": ["Suivre les traces dans le sable.", "Réparer la radio du vaisseau."],
        "choice": {"libre": "on demande au robot du vaisseau"}, "feedback": "parfait",
        "facts": [("Papi Jo", "Papi Jo a disparu ; son vaisseau est vide.", 6),
                  ("le message", "Un message à moitié effacé a été trouvé dans le vaisseau de Papi Jo.", 6)],
        "threads": [("Où est Papi Jo ?", 5, 11), ("Que dit le message effacé ?", 6, 8)],
    },
    "sacha": {
        "chapter": 2,
        "resume": "Le jeune ninja Sacha a reçu un rouleau secret de son maître. La nuit même, quelqu'un a essayé de le "
                  "voler dans le dojo. Biscuit a aboyé, le voleur s'est enfui.",
        "options": ["Suivre la piste avec Biscuit.", "Ouvrir le rouleau avec Zoé."],
        "choice": {"option": 2}, "feedback": "trop_facile",
        "facts": [("Biscuit", "Biscuit est le chien de Sacha : il aboie.", 1),
                  ("le rouleau", "Sacha garde un rouleau secret donné par son maître.", 1)],
        "threads": [("Qui a essayé de voler le rouleau ?", 1, 5)],
    },
}

# Histoires du brief pour le backoffice (statuts variés), héros minimal
BACKOFFICE = [
    ("lou", "Lou", "medieval", 9, "a_relire", "2026-12-04", 0, 1),
    ("adam", "Adam", "espace", 1, "a_envoyer", None, 0, 0),
    ("hugo", "Hugo", "aventure", 3, "attente_choix", "2026-12-09", 0, 0),
    ("jade", "Jade", "ninja", 6, "a_relancer", "2026-11-30", 0, 0),
    ("noe", "Noé", "vie quotidienne", 5, "en_pause", "2026-11-07", 3, 0),
    ("maya", "Maya", "aventure", 12, "terminee", "2026-12-02", 0, 2),
]


# Mots supposés déjà lus (approximation des mots fréquents de CP). Sert de base au contrôle « mots nouveaux ».
BASE_VOCAB = """le la les un une des de du au aux et ou mais donc car ni je tu il elle on nous vous ils elles me te se moi toi
lui ce ça cela c est sont es suis ai as a avons ont va vais vas allons vont fait fais faire dit dis dire voir vois voit
regarde regarder viens vient venir prend prends prendre peux peut veux veut sais sait savais là ici oui non pas plus
très bien mal tout tous toute petit petite grand grande gros beau belle vieux vieille bon bonne vite fort haut bas
chat chien papa maman ami amie copain maison porte clé roi reine château tour trappe nuit jour soleil lune eau feu
arbre bois mur sol main pied tête yeux nez bouche dent lit table pomme pain gâteau bruit cri chut oh ah aïe hé
qui quoi où quand comment pourquoi lequel laquelle ensemble entends entend écoute vingt un deux trois quatre cinq
marche marches y en sur sous dans avec sans pour par devant derrière vers chez avant après encore aussi alors enfin
merci bonjour salut allez vas-y regarde-moi""".split()


def ensure_templates(con) -> None:
    for univers, beats in TEMPLATES.items():
        con.execute(
            "INSERT OR IGNORE INTO story_templates (id, univers, nb_chapitres, beats) VALUES (?, ?, 12, ?)",
            (f"tpl-{univers}", univers, db.j(beats)),
        )


def create_story(con, hero_key: str, story_id: str | None = None) -> str:
    """Crée une histoire à partir d'une situation de départ du brief. Renvoie son id."""
    h, sit = HEROES[hero_key], SITUATIONS[hero_key]
    sid = story_id or hero_key
    hero_json = {k: h[k] for k in ("prenom", "age", "classe", "niveau_lecture", "apparence", "caractere")}
    hero_json["proches"] = [p[0] for p in h["proches"]]
    with db.tx(con):
        ensure_templates(con)
        con.execute(
            """INSERT INTO stories (id, template_id, hero, univers, style_graphique, params, status, current_chapter)
               VALUES (?, ?, ?, ?, ?, ?, 'a_generer', ?)""",
            (sid, f"tpl-{h['univers']}", db.j(hero_json), h["univers"], h["style"], db.j({"fantaisie": 2}),
             sit["chapter"] - 1),
        )
        p = PROFILES[h["classe"]]
        con.execute(
            """INSERT INTO reader_profile (story_id, niveau, max_mots_replique, max_mots_phrase, nouveaux_mots_max,
               part_enfant_cible, longueur_mots, police_pt) VALUES (?,?,?,?,?,?,?,?)""",
            (sid, h["classe"], *p),
        )
        con.execute(
            """INSERT INTO characters (story_id, name, role, importance, description, voice, visual_traits, created_by, first_chapter)
               VALUES (?, ?, 'héros', 'principal', ?, ?, ?, 'parent', 1)""",
            (sid, h["prenom"], f"{h['caractere']}. {h['apparence']}.", "", db.j(h["traits"])),
        )
        for name, role, imp, desc, voice, traits in h["proches"]:
            con.execute(
                """INSERT INTO characters (story_id, name, role, importance, description, voice, visual_traits, created_by, first_chapter)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 'parent', 1)""",
                (sid, name, role, imp, desc, voice, db.j(traits)),
            )
        for w in BASE_VOCAB:
            con.execute("INSERT OR IGNORE INTO vocab_seen (story_id, word, first_chapter) VALUES (?, ?, 0)", (sid, norm_word(w)))
        for subject, statement, n in sit["facts"]:
            con.execute(
                "INSERT OR IGNORE INTO facts (story_id, subject, statement, chapter_no, norm) VALUES (?,?,?,?,?)",
                (sid, subject, statement, n, db.norm_fact(subject, statement)),
            )
        for desc, opened, due in sit["threads"]:
            con.execute(
                "INSERT OR IGNORE INTO open_threads (story_id, description, opened_in_chapter, due_chapter) VALUES (?,?,?,?)",
                (sid, desc, opened, due),
            )
        if sit["chapter"] > 1:
            # Chapitre précédent « envoyé » : porte le résumé, les options, le choix et l'avis du brief
            con.execute(
                """INSERT INTO chapters (story_id, number, status, summary, options, choice_made, feedback)
                   VALUES (?, ?, 'envoye', ?, ?, ?, ?)""",
                (sid, sit["chapter"] - 1, sit["resume"],
                 db.j([{"id": i + 1, "texte": t} for i, t in enumerate(sit["options"])]),
                 db.j(sit["choice"]), sit["feedback"]),
            )
    return sid


def seed_all(con, reset: bool = False) -> list[str]:
    if reset:
        con.executescript(
            "PRAGMA foreign_keys=OFF; DELETE FROM ai_calls; DELETE FROM illustrations; DELETE FROM iterations;"
            "DELETE FROM chapter_characters; DELETE FROM chapters; DELETE FROM facts; DELETE FROM open_threads;"
            "DELETE FROM vocab_seen; DELETE FROM relationships; DELETE FROM world_elements; DELETE FROM characters;"
            "DELETE FROM reader_profile; DELETE FROM stories; PRAGMA foreign_keys=ON;"
        )
    created = []
    existing = {r["id"] for r in con.execute("SELECT id FROM stories")}
    for key in HEROES:
        if key not in existing:
            created.append(create_story(con, key))
    # Deuxième branche de Léo : même situation, option 2 (« Prévenir la Reine d'abord »)
    if "leo-option2" not in existing:
        create_story(con, "leo", "leo-option2")
        con.execute("UPDATE chapters SET choice_made = ? WHERE story_id = 'leo-option2' AND number = 3",
                    (db.j({"option": 2}),))
        created.append("leo-option2")
    with db.tx(con):
        ensure_templates(con)
        for sid, prenom, univers, chap, status, last, relances, done in BACKOFFICE:
            if sid in existing:
                continue
            con.execute(
                """INSERT INTO stories (id, template_id, hero, univers, style_graphique, status, current_chapter,
                   relances, histoires_terminees, derniere_lettre) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (sid, f"tpl-{univers}" if univers in TEMPLATES else None, db.j({"prenom": prenom}), univers,
                 "BD européenne", status, chap, relances, done, last),
            )
            created.append(sid)
    return created


def new_id() -> str:
    return uuid.uuid4().hex[:8]
