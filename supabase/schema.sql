-- Feuilleton IA : schéma Supabase (PostgreSQL 15+)
-- À coller tel quel dans Supabase > SQL Editor. Idempotent sur une base vide.
-- Convention : statuts en text + CHECK (plus simple à faire évoluer qu'un ENUM pendant le hackathon).

create extension if not exists pgcrypto;  -- gen_random_uuid()

-- ---------------------------------------------------------------------------
-- 1. Trames réutilisables (un univers = une ligne, pas un prompt)
-- ---------------------------------------------------------------------------
create table if not exists story_templates (
  id            uuid primary key default gen_random_uuid(),
  univers       text not null unique,            -- 'medieval', 'espace', 'ninja', 'aventure'
  nb_chapitres  int  not null default 12 check (nb_chapitres between 1 and 24),
  beats         jsonb not null,                  -- [{"n":1,"temps_fort":"...","cases":["allie","objet"]}, ...]
  created_at    timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- 2. Histoires (une ligne par saison d'un enfant fictif)
-- ---------------------------------------------------------------------------
create table if not exists stories (
  id               uuid primary key default gen_random_uuid(),
  template_id      uuid references story_templates(id),
  hero             jsonb not null,               -- fiche héros : prenom, age, classe, apparence, caractere, proches
  univers          text  not null,
  style_graphique  text  not null,               -- 'BD européenne', 'manga', 'comic US'
  params           jsonb not null default '{}',  -- époque, lieu, niveau de fantaisie (1-3), créatures...
  status           text  not null default 'a_generer' check (status in
                     ('a_generer','generation','a_relire','a_envoyer','attente_choix','a_relancer','en_pause','terminee')),
  waiting_on       text  generated always as (case status
                     when 'a_generer'     then 'agents'
                     when 'generation'    then 'agents'
                     when 'a_relire'      then 'gestionnaire'
                     when 'a_envoyer'     then 'gestionnaire'
                     when 'terminee'      then 'rien'
                     else 'famille' end) stored,
  current_chapter  int   not null default 0 check (current_chapter >= 0),
  min_score        numeric(4,3) not null default 0.80 check (min_score between 0 and 1),
  max_iterations   int   not null default 3 check (max_iterations between 1 and 10),
  max_cost_eur     numeric(8,4) not null default 1.50,   -- plafond dur par chapitre
  relances         int   not null default 0,
  locked_at        timestamptz,                  -- verrou de génération (voir doc §11)
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now()
);

-- Profil de lecture : ce que le relecteur mesure par code
create table if not exists reader_profile (
  story_id            uuid primary key references stories(id) on delete cascade,
  niveau              text not null check (niveau in ('CP','CE1','CE2','CM1','CM2')),
  max_mots_replique   int  not null,             -- CP : 6
  max_mots_phrase     int  not null,             -- phrases du récit (lu par le parent)
  nouveaux_mots_max   int  not null,             -- mots jamais vus autorisés dans les répliques enfant
  part_enfant_cible   numeric(3,2) not null,     -- part des mots lus par l'enfant (0.15 = 15 %)
  longueur_mots       int  not null,             -- longueur cible du chapitre
  police_pt           int  not null,             -- taille de police des répliques enfant
  updated_at          timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- 3. Canon de l'histoire : personnages, relations, monde, faits, fils ouverts
-- ---------------------------------------------------------------------------
create table if not exists characters (
  id             uuid primary key default gen_random_uuid(),
  story_id       uuid not null references stories(id) on delete cascade,
  name           text not null,
  role           text not null,                  -- 'héros', 'ami', 'animal', 'antagoniste'...
  importance     text not null default 'secondaire' check (importance in ('principal','secondaire','figurant')),
  description    text not null,                  -- caractère, histoire
  voice          text,                           -- tic de langage : 'Par mes boulons !'
  visual_traits  jsonb not null default '[]',    -- ["lunettes rondes rouges","une dent en moins"] : checklist du contrôleur
  ref_image_url  text,                           -- planche de référence (Supabase Storage)
  created_by     text not null default 'ia' check (created_by in ('enfant','parent','ia')),
  first_chapter  int,
  created_at     timestamptz not null default now(),
  unique (story_id, name)
);

create table if not exists relationships (
  id             uuid primary key default gen_random_uuid(),
  story_id       uuid not null references stories(id) on delete cascade,
  a_id           uuid not null references characters(id) on delete cascade,
  b_id           uuid not null references characters(id) on delete cascade,
  type           text not null,                  -- 'ami', 'rival', 'mentor'...
  strength       smallint not null default 0 check (strength between -2 and 2),
  since_chapter  int,
  reason         text,
  updated_at     timestamptz not null default now(),
  check (a_id <> b_id),
  unique (story_id, a_id, b_id)
);

create table if not exists world_elements (
  id             uuid primary key default gen_random_uuid(),
  story_id       uuid not null references stories(id) on delete cascade,
  kind           text not null check (kind in ('lieu','objet','creature','groupe','autre')),
  name           text not null,
  description    text not null,
  status         text not null default 'actif' check (status in ('actif','perdu','detruit','obsolete')),
  created_by     text not null default 'ia' check (created_by in ('enfant','parent','ia')),
  first_chapter  int,
  unique (story_id, name)
);

-- ---------------------------------------------------------------------------
-- 4. Chapitres, itérations, illustrations
-- ---------------------------------------------------------------------------
create table if not exists chapters (
  id                 uuid primary key default gen_random_uuid(),
  story_id           uuid not null references stories(id) on delete cascade,
  number             int  not null check (number >= 1),
  beat               text,                       -- temps fort de la trame
  status             text not null default 'generation' check (status in
                       ('generation','a_relire','valide','envoye','rejete')),
  accroche           text,                       -- phrase de la page 1, gros caractères
  segments           jsonb,                      -- [{"voix":"parent|enfant|<prenom>","texte":"..."}]
  summary            text,                       -- résumé court pour la suite
  options            jsonb,                      -- [{"id":1,"texte":"..."},{"id":2,"texte":"..."}]
  enigme             jsonb,
  choice_made        jsonb,                      -- {"option":1} ou {"libre":"on demande au robot"}
  feedback           text check (feedback in ('trop_facile','parfait','trop_dur')),
  final_score        numeric(4,3),
  iterations_count   int not null default 0,
  cost_eur           numeric(8,4) not null default 0,
  duration_ms        int,
  best_iteration_id  uuid,                       -- FK ajoutée plus bas (dépendance circulaire)
  manager_comment    text,
  pdf_url            text,
  created_at         timestamptz not null default now(),
  unique (story_id, number)                      -- empêche deux chapitres 4 pour la même histoire
);

create table if not exists chapter_characters (
  chapter_id    uuid not null references chapters(id) on delete cascade,
  character_id  uuid not null references characters(id) on delete cascade,
  primary key (chapter_id, character_id)
);

create table if not exists iterations (
  id           uuid primary key default gen_random_uuid(),
  chapter_id   uuid not null references chapters(id) on delete cascade,
  n            int  not null check (n >= 1),
  draft        jsonb not null,                   -- sortie complète de l'auteur (segments, options...)
  score        numeric(4,3),
  code_metrics jsonb,                            -- mesures calculées par code
  judge        jsonb,                            -- réponses oui/non du juge + raisons
  issues       jsonb not null default '[]',      -- [{"critere":"canon","fait_id":12,"phrase":"...","raison":"..."}]
  sabotage     boolean not null default false,   -- itération injectée pour le test de sabotage
  cost_eur     numeric(8,4) not null default 0,
  duration_ms  int,
  created_at   timestamptz not null default now(),
  unique (chapter_id, n)
);

alter table chapters drop constraint if exists chapters_best_iteration_fk;
alter table chapters add constraint chapters_best_iteration_fk
  foreign key (best_iteration_id) references iterations(id) on delete set null;

create table if not exists illustrations (
  id             uuid primary key default gen_random_uuid(),
  chapter_id     uuid not null references chapters(id) on delete cascade,
  scene          int  not null,                  -- 1..3 dans le chapitre
  attempt        int  not null default 1,
  prompt         text not null,
  character_ids  uuid[] not null default '{}',   -- personnages présents = références passées au modèle
  image_url      text,
  check_result   jsonb,                          -- {"lunettes rondes rouges":true,...,"style_ok":true}
  passed         boolean,
  cost_eur       numeric(8,4) not null default 0,
  created_at     timestamptz not null default now(),
  unique (chapter_id, scene, attempt)
);

-- ---------------------------------------------------------------------------
-- 5. Mémoire écrite par l'archiviste (après validation seulement)
-- ---------------------------------------------------------------------------
create table if not exists facts (
  id          bigint generated always as identity primary key,  -- id court, cité par le relecteur ("fait n° 12")
  story_id    uuid not null references stories(id) on delete cascade,
  subject     text not null,                    -- 'Moustache', 'la couronne'
  statement   text not null,                    -- 'Moustache est un chat'
  chapter_id  uuid references chapters(id) on delete set null,
  chapter_no  int,
  status      text not null default 'actif' check (status in ('actif','obsolete')),
  norm        text generated always as (lower(regexp_replace(subject || '|' || statement, '\s+', ' ', 'g'))) stored,
  created_at  timestamptz not null default now(),
  unique (story_id, norm)                        -- l'archiviste peut rejouer sans dupliquer
);

create table if not exists open_threads (
  id                 uuid primary key default gen_random_uuid(),
  story_id           uuid not null references stories(id) on delete cascade,
  description        text not null,             -- 'la trappe sous la tour'
  opened_in_chapter  int  not null,
  due_chapter        int,
  status             text not null default 'ouvert' check (status in ('ouvert','ferme','abandonne')),
  closed_in_chapter  int,
  unique (story_id, description)
);

create table if not exists vocab_seen (
  story_id       uuid not null references stories(id) on delete cascade,
  word           text not null,                 -- forme normalisée (minuscules, sans accent final de pluriel)
  first_chapter  int  not null,
  times_seen     int  not null default 1,
  primary key (story_id, word)
);

-- ---------------------------------------------------------------------------
-- 6. Journal de chaque appel IA : la source unique du coût
-- ---------------------------------------------------------------------------
create table if not exists ai_calls (
  id             bigint generated always as identity primary key,
  story_id       uuid references stories(id) on delete cascade,
  chapter_id     uuid references chapters(id) on delete cascade,
  iteration_n    int,
  agent          text not null check (agent in
                   ('auteur','relecteur','archiviste','illustrateur','controleur_image','planche','lecture_coupon')),
  model          text not null,
  input_tokens   int not null default 0,
  output_tokens  int not null default 0,
  cached_tokens  int not null default 0,
  images_out     int not null default 0,
  cost_usd       numeric(10,6) not null default 0,
  duration_ms    int,
  ok             boolean not null default true,
  error          text,
  created_at     timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- 7. Index
-- ---------------------------------------------------------------------------
create index if not exists idx_chapters_story      on chapters(story_id, number);
create index if not exists idx_iterations_chapter  on iterations(chapter_id, n);
create index if not exists idx_facts_story_subject on facts(story_id, subject) where status = 'actif';
create index if not exists idx_threads_open        on open_threads(story_id, due_chapter) where status = 'ouvert';
create index if not exists idx_ai_calls_chapter    on ai_calls(chapter_id);
create index if not exists idx_characters_story    on characters(story_id);

-- updated_at automatique
create or replace function touch_updated_at() returns trigger language plpgsql as $$
begin new.updated_at := now(); return new; end $$;
drop trigger if exists trg_stories_touch on stories;
create trigger trg_stories_touch before update on stories
  for each row execute function touch_updated_at();

-- ---------------------------------------------------------------------------
-- 8. Verrou de génération atomique (anti double-lancement)
-- Renvoie la ligne si le verrou est pris, rien sinon. Un verrou de plus de 10 min est considéré mort.
-- ---------------------------------------------------------------------------
create or replace function claim_story_for_generation(p_story uuid)
returns setof stories language sql as $$
  update stories
     set status = 'generation', locked_at = now()
   where id = p_story
     and (status = 'a_generer'
          or (status = 'generation' and locked_at < now() - interval '10 minutes'))
  returning *;
$$;

-- ---------------------------------------------------------------------------
-- 9. Vues du backoffice
-- ---------------------------------------------------------------------------
create or replace view chapter_costs as
select c.id as chapter_id, c.story_id, c.number, c.status, c.final_score,
       (select count(*) from iterations i where i.chapter_id = c.id and not i.sabotage) as iterations,
       coalesce(a.ai_calls, 0) as ai_calls, coalesce(a.cost_usd, 0) as cost_usd,
       coalesce(a.input_tokens, 0) as input_tokens, coalesce(a.output_tokens, 0) as output_tokens,
       coalesce(a.images, 0) as images
  from chapters c
  left join lateral (
    select count(*) as ai_calls, sum(cost_usd) as cost_usd, sum(input_tokens) as input_tokens,
           sum(output_tokens) as output_tokens, sum(images_out) as images
      from ai_calls x where x.chapter_id = c.id) a on true;

create or replace view story_status as
select s.id, s.hero->>'prenom' as enfant, s.univers, s.current_chapter,
       coalesce(t.nb_chapitres, 12) as nb_chapitres, s.status, s.waiting_on, s.relances,
       (select max(created_at) from chapters c where c.story_id = s.id and c.status = 'envoye') as derniere_lettre,
       (select coalesce(sum(cost_usd),0) from ai_calls a where a.story_id = s.id) as cout_cumule_usd
  from stories s left join story_templates t on t.id = s.template_id;

-- ---------------------------------------------------------------------------
-- 10. Sécurité : RLS activée, aucune policy.
-- Seul le backend (clé service_role, jamais dans le navigateur ni dans le repo) lit et écrit.
-- ---------------------------------------------------------------------------
do $$ declare t text; begin
  foreach t in array array['story_templates','stories','reader_profile','characters','relationships',
    'world_elements','chapters','chapter_characters','iterations','illustrations','facts',
    'open_threads','vocab_seen','ai_calls'] loop
    execute format('alter table %I enable row level security', t);
  end loop;
end $$;
