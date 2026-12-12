-- Feuilleton IA : schéma SQLite local (porté de supabase/schema.sql).
-- Les champs JSON sont stockés en TEXT (json valide). Idempotent.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS story_templates (
  id            TEXT PRIMARY KEY,
  univers       TEXT NOT NULL UNIQUE,
  nb_chapitres  INTEGER NOT NULL DEFAULT 12,
  beats         TEXT NOT NULL,              -- JSON [{"n":1,"temps_fort":"..."}]
  created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS stories (
  id               TEXT PRIMARY KEY,         -- slug lisible : 'leo', 'leo-option2'
  template_id      TEXT REFERENCES story_templates(id),
  hero             TEXT NOT NULL,            -- JSON fiche héros
  univers          TEXT NOT NULL,
  style_graphique  TEXT NOT NULL,
  params           TEXT NOT NULL DEFAULT '{}',
  status           TEXT NOT NULL DEFAULT 'a_generer' CHECK (status IN
                     ('a_generer','generation','a_relire','a_envoyer','attente_choix','a_relancer','en_pause','terminee')),
  current_chapter  INTEGER NOT NULL DEFAULT 0,
  min_score        REAL,                     -- NULL = valeur du .env
  max_iterations   INTEGER,
  max_cost_eur     REAL,
  relances         INTEGER NOT NULL DEFAULT 0,
  histoires_terminees INTEGER NOT NULL DEFAULT 0,
  derniere_lettre  TEXT,
  locked_at        TEXT,
  created_at       TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS reader_profile (
  story_id            TEXT PRIMARY KEY REFERENCES stories(id) ON DELETE CASCADE,
  niveau              TEXT NOT NULL CHECK (niveau IN ('CP','CE1','CE2','CM1','CM2')),
  max_mots_replique   INTEGER NOT NULL,
  max_mots_phrase     INTEGER NOT NULL,
  nouveaux_mots_max   INTEGER NOT NULL,
  part_enfant_cible   REAL NOT NULL,
  longueur_mots       INTEGER NOT NULL,
  police_pt           INTEGER NOT NULL,
  updated_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS characters (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  story_id       TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
  name           TEXT NOT NULL,
  role           TEXT NOT NULL,
  importance     TEXT NOT NULL DEFAULT 'secondaire' CHECK (importance IN ('principal','secondaire','figurant')),
  description    TEXT NOT NULL,
  voice          TEXT,
  visual_traits  TEXT NOT NULL DEFAULT '[]',  -- JSON ; le 1er trait est le trait signature
  ref_image_path TEXT,
  created_by     TEXT NOT NULL DEFAULT 'ia' CHECK (created_by IN ('enfant','parent','ia')),
  first_chapter  INTEGER,
  UNIQUE (story_id, name)
);

CREATE TABLE IF NOT EXISTS relationships (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  story_id       TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
  a_id           INTEGER NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
  b_id           INTEGER NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
  type           TEXT NOT NULL DEFAULT 'lien',
  strength       INTEGER NOT NULL DEFAULT 0 CHECK (strength BETWEEN -2 AND 2),
  since_chapter  INTEGER,
  reason         TEXT,
  CHECK (a_id <> b_id),
  UNIQUE (story_id, a_id, b_id)
);

CREATE TABLE IF NOT EXISTS world_elements (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  story_id       TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
  kind           TEXT NOT NULL CHECK (kind IN ('lieu','objet','creature','groupe','autre')),
  name           TEXT NOT NULL,
  description    TEXT NOT NULL,
  status         TEXT NOT NULL DEFAULT 'actif' CHECK (status IN ('actif','perdu','detruit','obsolete')),
  created_by     TEXT NOT NULL DEFAULT 'ia' CHECK (created_by IN ('enfant','parent','ia')),
  first_chapter  INTEGER,
  UNIQUE (story_id, name)
);

CREATE TABLE IF NOT EXISTS chapters (
  id                 INTEGER PRIMARY KEY AUTOINCREMENT,
  story_id           TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
  number             INTEGER NOT NULL CHECK (number >= 1),
  beat               TEXT,
  status             TEXT NOT NULL DEFAULT 'generation' CHECK (status IN
                       ('generation','a_relire','valide','envoye','rejete')),
  accroche           TEXT,
  segments           TEXT,                   -- JSON
  summary            TEXT,
  options            TEXT,                   -- JSON
  enigme             TEXT,
  enigme_reponse     TEXT,
  choice_made        TEXT,                   -- JSON {"option":1} ou {"libre":"..."}
  feedback           TEXT CHECK (feedback IN ('trop_facile','parfait','trop_dur')),
  profile_snapshot   TEXT,                   -- JSON du profil de lecture utilisé (évite d'appliquer l'avis deux fois)
  final_score        REAL,
  iterations_count   INTEGER NOT NULL DEFAULT 0,
  best_iteration_n   INTEGER,
  duration_ms        INTEGER,
  manager_comment    TEXT,
  html_path          TEXT,
  pdf_path           TEXT,
  created_at         TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (story_id, number)
);

CREATE TABLE IF NOT EXISTS chapter_characters (
  chapter_id    INTEGER NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
  character_id  INTEGER NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
  PRIMARY KEY (chapter_id, character_id)
);

CREATE TABLE IF NOT EXISTS iterations (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  chapter_id   INTEGER NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
  n            INTEGER NOT NULL,
  draft        TEXT,                         -- JSON (NULL si échec technique)
  score        REAL,
  score_code   REAL,
  score_juge   REAL,
  code_metrics TEXT,
  judge        TEXT,
  issues       TEXT NOT NULL DEFAULT '[]',
  error        TEXT,
  sabotage     TEXT,                         -- nom du sabotage, NULL pour une vraie itération
  cost_usd     REAL NOT NULL DEFAULT 0,
  duration_ms  INTEGER,
  created_at   TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (chapter_id, n)
);

CREATE TABLE IF NOT EXISTS illustrations (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  chapter_id     INTEGER REFERENCES chapters(id) ON DELETE CASCADE,
  story_id       TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
  kind           TEXT NOT NULL DEFAULT 'scene' CHECK (kind IN ('scene','planche')),
  scene          INTEGER NOT NULL DEFAULT 0,
  attempt        INTEGER NOT NULL DEFAULT 1,
  prompt         TEXT NOT NULL,
  characters     TEXT NOT NULL DEFAULT '[]',
  image_path     TEXT,
  check_result   TEXT,
  passed         INTEGER,
  selected       INTEGER NOT NULL DEFAULT 0,
  cost_usd       REAL NOT NULL DEFAULT 0,
  created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS facts (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,   -- « fait n° 12 »
  story_id    TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
  subject     TEXT NOT NULL,
  statement   TEXT NOT NULL,
  chapter_id  INTEGER REFERENCES chapters(id) ON DELETE SET NULL,
  chapter_no  INTEGER,
  status      TEXT NOT NULL DEFAULT 'actif' CHECK (status IN ('actif','obsolete')),
  norm        TEXT NOT NULL,                       -- calculée en Python (minuscules, espaces réduits)
  created_at  TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (story_id, norm)
);

CREATE TABLE IF NOT EXISTS open_threads (
  id                 INTEGER PRIMARY KEY AUTOINCREMENT,
  story_id           TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
  description        TEXT NOT NULL,
  opened_in_chapter  INTEGER NOT NULL,
  due_chapter        INTEGER,
  status             TEXT NOT NULL DEFAULT 'ouvert' CHECK (status IN ('ouvert','ferme','abandonne')),
  closed_in_chapter  INTEGER,
  UNIQUE (story_id, description)
);

CREATE TABLE IF NOT EXISTS vocab_seen (
  story_id       TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
  word           TEXT NOT NULL,
  first_chapter  INTEGER NOT NULL,
  times_seen     INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY (story_id, word)
);

CREATE TABLE IF NOT EXISTS ai_calls (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  story_id       TEXT,
  chapter_id     INTEGER,
  iteration_n    INTEGER,
  agent          TEXT NOT NULL,
  provider       TEXT NOT NULL,
  model          TEXT NOT NULL,
  input_tokens   INTEGER NOT NULL DEFAULT 0,
  output_tokens  INTEGER NOT NULL DEFAULT 0,
  cached_tokens  INTEGER NOT NULL DEFAULT 0,
  images_out     INTEGER NOT NULL DEFAULT 0,
  cost_usd       REAL NOT NULL DEFAULT 0,
  duration_ms    INTEGER,
  ok             INTEGER NOT NULL DEFAULT 1,
  error          TEXT,
  created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_chapters_story     ON chapters(story_id, number);
CREATE INDEX IF NOT EXISTS idx_iterations_chapter ON iterations(chapter_id, n);
CREATE INDEX IF NOT EXISTS idx_facts_story        ON facts(story_id, status);
CREATE INDEX IF NOT EXISTS idx_ai_calls_chapter   ON ai_calls(chapter_id);

CREATE TRIGGER IF NOT EXISTS trg_stories_touch AFTER UPDATE ON stories
  FOR EACH ROW WHEN NEW.updated_at = OLD.updated_at
  BEGIN UPDATE stories SET updated_at = datetime('now') WHERE id = NEW.id; END;

DROP VIEW IF EXISTS story_status;
CREATE VIEW story_status AS
SELECT s.id, json_extract(s.hero, '$.prenom') AS enfant, s.univers, s.current_chapter,
       COALESCE(t.nb_chapitres, 12) AS nb_chapitres, s.status,
       CASE s.status WHEN 'a_generer' THEN 'agents' WHEN 'generation' THEN 'agents'
                     WHEN 'a_relire' THEN 'gestionnaire' WHEN 'a_envoyer' THEN 'gestionnaire'
                     WHEN 'terminee' THEN 'rien' ELSE 'famille' END AS waiting_on,
       s.relances, s.derniere_lettre, s.histoires_terminees,
       (SELECT COALESCE(SUM(cost_usd), 0) FROM ai_calls a WHERE a.story_id = s.id) AS cout_cumule_usd
  FROM stories s LEFT JOIN story_templates t ON t.id = s.template_id;

DROP VIEW IF EXISTS chapter_costs;
CREATE VIEW chapter_costs AS
SELECT c.id AS chapter_id, c.story_id, c.number, c.status, c.final_score,
       (SELECT COUNT(*) FROM iterations i WHERE i.chapter_id = c.id AND i.sabotage IS NULL) AS iterations,
       (SELECT COUNT(*) FROM ai_calls a WHERE a.chapter_id = c.id) AS ai_calls,
       (SELECT COALESCE(SUM(cost_usd), 0) FROM ai_calls a WHERE a.chapter_id = c.id) AS cost_usd,
       (SELECT COALESCE(SUM(images_out), 0) FROM ai_calls a WHERE a.chapter_id = c.id) AS images,
       (SELECT COALESCE(SUM(duration_ms), 0) FROM ai_calls a WHERE a.chapter_id = c.id) AS duration_ms
  FROM chapters c;
