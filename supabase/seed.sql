-- Données fictives du brief : Léo, chapitre 4 (situation de départ de la démo).
-- Aucune donnée d'enfant réel. À lancer après schema.sql.

insert into story_templates (univers, nb_chapitres, beats) values
('medieval', 12, '[
 {"n":1,"temps_fort":"Situation initiale : le héros et son monde"},
 {"n":2,"temps_fort":"Élément perturbateur"},
 {"n":3,"temps_fort":"Premier indice","cases":["allie"]},
 {"n":4,"temps_fort":"Le passage secret","cases":["objet"]},
 {"n":5,"temps_fort":"Épreuve dans les souterrains","cases":["lieu"]},
 {"n":6,"temps_fort":"Fausse piste"},
 {"n":7,"temps_fort":"Révélation sur le coupable"},
 {"n":8,"temps_fort":"Dilemme moral","cases":["decision"]},
 {"n":9,"temps_fort":"Tout semble perdu"},
 {"n":10,"temps_fort":"Climax : affrontement"},
 {"n":11,"temps_fort":"Les promesses se tiennent"},
 {"n":12,"temps_fort":"Dénouement et fête au château"}]')
on conflict (univers) do nothing;

with t as (select id from story_templates where univers = 'medieval'),
s as (
  insert into stories (template_id, hero, univers, style_graphique, params, status, current_chapter)
  select t.id,
   '{"prenom":"Léo","age":6,"classe":"CP",
     "niveau":"Déchiffre des mots simples, syllabe par syllabe",
     "apparence":"Cheveux bruns bouclés, lunettes rondes rouges, une dent en moins",
     "caractere":"Prudent, curieux, pose mille questions",
     "proches":["Mme Dupuis (sa maîtresse)","Tom (son copain)","Moustache (son chat)"]}'::jsonb,
   'medieval', 'BD européenne', '{"fantaisie":2}'::jsonb, 'a_generer', 3
  from t returning id)
, rp as (
  insert into reader_profile (story_id, niveau, max_mots_replique, max_mots_phrase, nouveaux_mots_max,
                              part_enfant_cible, longueur_mots, police_pt)
  select id, 'CP', 6, 12, 4, 0.15, 450, 18 from s returning story_id)
, ch as (
  insert into characters (story_id, name, role, importance, description, voice, visual_traits, created_by, first_chapter)
  select s.id, v.name, v.role, v.importance, v.description, v.voice, v.traits::jsonb, v.cb, 1
  from s, (values
   ('Léo','héros','principal','Chevalier prudent et curieux, pose mille questions.','Pourquoi ?',
    '["cheveux bruns bouclés","lunettes rondes rouges","une dent en moins","armure trop grande"]','parent'),
   ('Tom','écuyer','principal','Copain fidèle, un peu gourmand, rit fort.','Par ma brioche !',
    '["cheveux roux en brosse","tunique verte"]','parent'),
   ('Moustache','animal','principal','Chat tigré malin qui guide Léo. Ne parle pas : miaule.','Miaou !',
    '["chat tigré orange","moustaches très longues","collier bleu"]','parent'),
   ('Reine Dupuis','reine','secondaire','Reine sévère mais juste, adore sa couronne.','Silence, je vous prie.',
    '["chignon gris","robe violette"]','parent')
  ) as v(name, role, importance, description, voice, traits, cb)
  returning story_id)
insert into facts (story_id, subject, statement, chapter_no)
select s.id, f.subject, f.statement, f.n from s, (values
  ('Moustache','Moustache est un chat tigré, il miaule et ne parle pas.',1),
  ('Léo','Léo porte toujours ses lunettes rondes rouges.',1),
  ('la couronne','La couronne de la Reine Dupuis a disparu.',2),
  ('la trappe','Moustache a mené Léo et Tom à une trappe sous la tour du château.',3)
) as f(subject, statement, n);

insert into open_threads (story_id, description, opened_in_chapter, due_chapter)
select id, 'Qui a volé la couronne ?', 2, 10 from stories where hero->>'prenom' = 'Léo'
union all
select id, 'Où mène la trappe sous la tour ?', 3, 5 from stories where hero->>'prenom' = 'Léo';
