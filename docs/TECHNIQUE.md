# Feuilleton IA : documentation technique

Défi G2M Solutions, hackathon Hypersphere « AI Agents for Good », Toulouse, 12/12/2026. Démo à 16 h.
Version du 12/12, 13 h 45. Rédigée à partir du brief, de la réunion d'équipe et des notes `architecture-et-decisions`, `idees-v2`, `idees-v3`.

> **Branche `claude/version-locale-sqlite` : le code est écrit et testé.** Base **SQLite locale** (`data/feuilleton.db`), images sur disque (`outputs/`), **pas de Supabase**. Ce qui est implémenté et comment le lancer : section 17 en bas de ce document et le README.
>
> **Lire d'abord la section 0.** Tout le reste est un plan. Ce qui ne tient pas avant 15 h est marqué *[après le hackathon]* et sert de feuille de route dans le README (critère 7, réutilisabilité).

---

## 0. Ce qu'il faut savoir avant de coder

1. **Le jury note le workflow, pas l'interface.** Le brief le dit deux fois. Ordre des critères : envie de lire > cohérence de l'histoire > cohérence du héros en image > niveau de lecture > pertinence du score > coût > réutilisabilité. Le backoffice est un bonus faible.
2. **Pas d'interface enfant à l'écran.** Le brief la met *hors périmètre* et notre propre pitch dit « sans écran ». La note d'architecture prévoit une « page enfant » : elle est abandonnée. L'enfant participe sur **papier** (fiche de départ, coupon de choix), le parent ou le gestionnaire saisit. La seule interface est celle du gestionnaire.
3. **Démo obligatoire** : deux choix différents sur la même situation, le même héros sur au moins deux illustrations, le coût constaté, un repo public avec README, la liste des modèles, bibliothèques et polices avec licences, **aucune clé** dans le repo.
4. **Il reste environ 2 h 15 de code utile.** Gel du code à 15 h 10, enregistrement du secours à 15 h 15. Tout ce qui n'est pas branché à 15 h 10 n'existe pas pour la démo.
5. **Situation de démo retenue : Léo, chapitre 4** (CP, avis « trop dur », options « descendre par la trappe » / « prévenir la Reine »). C'est la plus démonstrative : niveau CP mesurable par code, un chat facile à saboter (« Moustache aboie »), deux options très différentes.

### Périmètre réaliste avant 16 h

| Priorité | Brique | Pourquoi |
|---|---|---|
| **Indispensable** | Auteur + relecteur + boucle avec seuil, max d'itérations, itérations gardées avec score et coût | C'est le cœur du défi |
| **Indispensable** | Deux chapitres pour les deux options de Léo ch. 4 | Exigé en démo |
| **Indispensable** | Planche du héros + 2 illustrations avec la planche en référence | Exigé en démo, critère 3 |
| **Indispensable** | Coût par appel journalisé, total par chapitre | Exigé en démo, critère 6 |
| **Indispensable** | README + tableau des licences + `.env.example` | Exigé |
| Important | Mesures par code du niveau (CP) | Critère 4, rend le score crédible |
| Important | Faits du canon en base + relecteur qui cite le fait contredit + test de sabotage | Critères 2 et 5, notre différence |
| Important | Lettre PDF imprimable (HTML → PDF) | Critère 1 perçu, « format papier » du brief |
| Bonus | Archiviste qui écrit les faits après validation | Montre la mémoire qui s'écrit seule |
| Bonus | Contrôleur d'image (vision) avec checklist des traits | Critère 3 prouvé |
| Bonus | Backoffice Streamlit : liste des histoires, itérations, valider | Bonus du brief |
| *[après le hackathon]* | Coupon papier lu par photo, compagnon dessiné, `vocab_seen` complet, `relationships` piloté par les choix, réutilisation de chapitres (piste F), énigme générée | Bonnes idées, pas le temps |

---

## 1. Architecture

```
                 ┌──────────────── SQLite local (data/feuilleton.db) + images sur disque ────────┐
                 │ stories · reader_profile · characters · relationships · world_elements      │
                 │ chapters · iterations · illustrations · facts · open_threads · vocab_seen   │
                 │ ai_calls (coût) · vues story_status / chapter_costs                         │
                 └───────▲──────────────▲───────────────▲──────────────▲──────────────▲────────┘
                         │ lit (outils) │ écrit          │ écrit         │ écrit         │ lit
 CLI / backoffice ──► ORCHESTRATEUR (Python, code déterministe : pas un agent)                  │
   (choix + avis)        │                                                                       │
                         ├─1─► AUTEUR (Claude Sonnet 5.5, outils de lecture du canon)            │
                         │        └─► brouillon JSON validé (Pydantic)                           │
                         ├─2─► RELECTEUR = mesures par code + juge LLM (Gemini, autre famille)   │
                         │        └─► score, critères, issues ciblées                            │
                         │     score < seuil et itér. < max et coût < plafond ? ──► retour à 1   │
                         ├─3─► ILLUSTRATEUR (Nano Banana Pro, planches en référence)             │
                         │        └─► CONTRÔLEUR D'IMAGE (vision, checklist) ──► relance 1 fois  │
                         ├─4─► ARCHIVISTE (Claude Haiku 5.5, sortie JSON) : après validation     │
                         └─5─► MISE EN PAGE (Jinja2 + WeasyPrint) ──► lettre PDF A4 ─────────────┘
```

Principes :

- **L'orchestrateur est du code, pas un agent.** L'ordre des étapes, les seuils, les plafonds et les relances sont en Python. Les agents ne décident pas quand s'arrêter : c'est le premier rempart contre la boucle infinie et l'explosion des coûts (voir §12).
- **La mémoire vit dans les tables, pas dans un prompt qui grossit.** L'auteur ne reçoit jamais les chapitres précédents en entier. Il reçoit un paquet de contexte construit par des outils : résumé glissant, fiches des personnages présents, faits actifs, fils ouverts arrivés à échéance.
- **Le texte d'abord, les images ensuite.** On n'illustre qu'un texte validé. Sinon chaque itération de texte refait des images à 0,13 $ pièce.
- **Retour ciblé.** Si seule l'image rate, on ne réécrit pas le texte. Si seule la longueur des répliques rate, la consigne de réécriture ne parle que de ça.
- **4 agents, pas plus** (décision de l'équipe). L'archiviste et la lecture du coupon sont des appels JSON ponctuels, pas des agents.

Correspondance avec le découpage indicatif du brief : *scénariste + rédacteur + adaptateur de niveau* = notre **auteur** (une génération, avec le profil de lecture dans le prompt, et le contrôle du niveau fait par du code dans le relecteur). *Dessinateur* = **illustrateur + contrôleur**. *Relecteur* = **relecteur**. Raison : trois agents texte en chaîne triplent le coût et la latence, et chaque passage abîme la voix du précédent. À dire au jury si la question vient.

---

## 2. Parcours

### Parent (une fois)
1. Le parent remplit la fiche du héros avec l'enfant (prénom, apparence, caractère, proches, niveau). En démo : fiche fictive du brief.
2. L'enfant co-crée **sur papier** : univers, niveau de fantaisie (1 à 3), créatures. Saisi dans `stories.params`. Ce que l'enfant invente est marqué `created_by = 'enfant'`.
3. Le service génère la planche de référence du héros et des proches, puis le chapitre 1.

### Enfant (chaque semaine, sans écran)
1. Il reçoit la lettre (PDF imprimé) : page 1 avec l'accroche en gros, récit lu par le parent, ses répliques dans une police dédiée (Andika), une illustration par page, l'énigme, le coupon.
2. Il coche une option ou écrit une idée libre, et coche « trop facile / parfait / trop dur ».
3. Le parent renvoie le coupon (saisie ou photo *[après le hackathon]*). Le choix déclenche la génération.

### Gestionnaire (backoffice)
1. Voit chaque histoire, son statut et ce qu'elle attend (vue `story_status`).
2. Suit une génération : itération, score, remarques, coût cumulé (vue `chapter_costs`, table `iterations`).
3. Relit, valide ou renvoie avec un commentaire. Un chapitre qui n'atteint pas le seuil lui arrive avec son meilleur score : passage de relais, pas échec.

### Cycle de statut d'une histoire
`a_generer` → `generation` (verrou) → `a_relire` → `a_envoyer` → `attente_choix` → (`a_relancer` → `en_pause`) → `a_generer` … → `terminee`.

---

## 3. Choix des modèles

| Rôle | Modèle | Pourquoi | Prix indicatif |
|---|---|---|---|
| Auteur | Claude Sonnet 5.5 (`claude-sonnet-5-5`) | Bonne prose française, suit des contraintes fines, outils fiables | 2 $ / 10 $ par M tokens |
| Juge LLM du relecteur | Gemini Flash (ID exact à vérifier dans Google AI Studio) | **Autre famille que l'auteur** : évite qu'il se note lui-même | quelques centimes par chapitre |
| Archiviste, contrôleur d'image | Claude Haiku 5.5 (`claude-haiku-5-5`), vision | Tâches d'extraction et de checklist, très bon marché | 0,10 $ / 0,50 $ par M tokens |
| Illustrateur, planches | Nano Banana Pro (Gemini 3 Pro Image, ID à vérifier) | Jusqu'à 14 images de référence, personnages cohérents | ~0,134 $ / image (1K-2K) |
| Secours si quota image épuisé | FLUX Kontext Pro ou Seedream | Édition avec référence | 0,04 à 0,135 $ / image |

Prix Claude tirés de la grille Anthropic en vigueur (cache de novembre 2026). Prix image tirés de la recherche du matin (datacamp, invideo, img.ly) : **à revérifier**, ils bougent vite.
Taux de change : constante `USD_EUR` dans `.env`, à régler sur le cours du jour. Le coût est toujours stocké en USD dans `ai_calls` et converti à l'affichage.

Pièges d'API Claude à connaître (ils renvoient une erreur 400, pas un avertissement) :
- **Ne pas envoyer `temperature`, `top_p` ni `top_k`** : refusés sur ces modèles.
- **Pas de pré-remplissage** du message assistant (le vieux truc `{"role":"assistant","content":"{"}` pour forcer le JSON).
- **Pas de `tool_choice` forcé** (`any` ou `tool`) sur Sonnet 5.5 : utiliser `tool_choice: auto` + `strict: true` sur l'outil + consigne explicite, ou `client.messages.parse(..., output_format=ModelePydantic)`.
- La réflexion (*thinking*) ne se coupe pas avec `disabled` sur Sonnet 5.5 : régler la profondeur avec `output_config={"effort": "medium"}`. Elle est facturée en tokens de sortie : c'est souvent la moitié du coût de l'auteur.
- Toujours tester `stop_reason` avant de lire la réponse (`max_tokens` = JSON tronqué, `refusal` = refus).

---

## 4. Les agents et leurs prompts de base

Les prompts vivent dans `prompts/*.md`, pas dans le code : un univers ou un ton nouveau, c'est un fichier, pas un déploiement. Les variables `{{...}}` sont remplies par l'orchestrateur à partir de la base. La partie fixe du prompt système vient **en premier** et ne change jamais, pour profiter du cache de prompt (voir §12, coûts).

### 4.1 Auteur (`prompts/auteur.md`)

```text
Tu es l'auteur d'un feuilleton illustré pour enfants de 6 à 12 ans, envoyé chaque semaine par courrier.
Un parent lit le récit à voix haute. L'enfant lit lui-même les répliques de son héros.
Ton seul but : que l'enfant réclame la lettre suivante.

RÈGLES D'ÉCRITURE (non négociables)
1. Français correct, phrases au présent ou au passé composé, aucun anglicisme.
2. Le chapitre suit EXACTEMENT le choix de l'enfant. S'il a écrit une idée libre, elle se produit vraiment
   dans le chapitre, même si elle surprend. Tu peux l'adapter à l'univers, jamais l'ignorer.
3. Tu ne contredis aucun fait du canon fourni. En cas de doute, appelle get_facts avant d'écrire.
4. Chaque personnage garde son caractère et sa voix (tic de langage fourni dans sa fiche).
5. Répliques du héros : au plus {{max_mots_replique}} mots chacune, mots courts et courants.
   Au plus {{nouveaux_mots_max}} mots que l'enfant n'a jamais lus dans ses répliques (liste fournie).
   Onomatopées bienvenues (« Miaou ! », « Chut ! ») : ce sont les répliques les plus faciles à lire.
6. Part lue par l'enfant : environ {{part_enfant_pct}} % des mots. Longueur totale : {{longueur_mots}} mots (± 15 %).
7. Une page 1 lisible en dix secondes : une phrase d'accroche de 12 mots maximum.
8. Le chapitre se termine sur une action suspendue, juste avant une décision.
9. Deux options pour la suite, TOUTES DEUX désirables (jamais une bonne et une mauvaise réponse),
   de 10 mots maximum chacune, formulées pour un enfant.
10. Reprends au moins un fil ouvert arrivé à échéance s'il y en a un, et rappelle explicitement
    un choix passé de l'enfant (« Grâce à la corde que tu as gardée… »).
11. Contenu adapté à l'âge : pas de violence explicite, pas de peur durable, pas de moquerie d'un trait physique.
12. Les éléments marqués « inventé par l'enfant » apparaissent au moins une fois tous les deux chapitres.

OUTILS
Tu disposes d'outils de LECTURE du canon. Utilise-les seulement si le contexte fourni ne suffit pas :
au plus 3 appels. Quand ton chapitre est prêt, appelle submit_chapter une seule fois, avec le chapitre complet.

---- CONTEXTE DE L'HISTOIRE (variable, après la partie fixe) ----
Héros : {{fiche_heros}}
Univers : {{univers}} · Style : {{style_graphique}} · Fantaisie : {{fantaisie}}/3
Temps fort imposé par la trame pour ce chapitre : {{beat}}
Résumé des chapitres précédents : {{resume}}
Personnages (fiches) : {{personnages_presents}}
Faits du canon (actifs) : {{faits}}
Fils ouverts arrivés à échéance : {{fils_ouverts}}
Mots déjà lus par l'enfant (extrait) : {{vocab_vu}}
Choix de l'enfant : {{choix}} · Son avis sur la lettre précédente : {{avis}}
{{#retour_relecteur}}
RÉÉCRITURE : corrige UNIQUEMENT les points ci-dessous, ne touche pas au reste.
{{retour_relecteur}}
Points déjà réussis à conserver : {{criteres_ok}}
{{/retour_relecteur}}
```

Sortie (outil `submit_chapter`, `strict: true`, validée par Pydantic) :

```json
{
  "accroche": "La trappe grince… et quelque chose respire en bas !",
  "segments": [
    {"voix": "parent", "texte": "Léo pose un pied sur la première marche..."},
    {"voix": "enfant", "personnage": "Léo", "texte": "Tom, tu as la torche ?"},
    {"voix": "parent", "personnage": "Moustache", "texte": "Miaou !"}
  ],
  "scenes_a_illustrer": [
    {"n": 1, "description": "Léo et Tom descendent l'escalier en colimaçon, torche à la main", "personnages": ["Léo","Tom","Moustache"]},
    {"n": 2, "description": "Une grande salle voûtée, la couronne brille au loin", "personnages": ["Léo","Moustache"]}
  ],
  "options": [{"id": 1, "texte": "Suivre Moustache dans le tunnel"}, {"id": 2, "texte": "Ramasser la clé rouillée"}],
  "personnages_presents": ["Léo","Tom","Moustache"],
  "fils_repris": ["Où mène la trappe sous la tour ?"],
  "resume": "Léo, Tom et Moustache descendent par la trappe et découvrent..."
}
```

### 4.2 Relecteur (code + juge, `prompts/juge.md`)

Le relecteur n'est **pas** un seul appel LLM qui donne une note sur 10 (ces notes sont prévisibles et complaisantes, voir l'état de l'art). Il combine :

**A. Mesures par code** (gratuites, déterministes, `feuilleton/scoring/metrics.py`)

| Mesure | Règle (Léo, CP) | Critère |
|---|---|---|
| Mots max par réplique enfant | ≤ `max_mots_replique` (6) | niveau |
| Mots nouveaux dans les répliques enfant | ≤ `nouveaux_mots_max` (4, ou 2 après « trop dur ») | niveau |
| Mots longs (≥ 3 syllabes approx.) dans les répliques enfant | ≤ 1 par réplique | niveau |
| Part des mots lus par l'enfant | `part_enfant_cible` ± 5 points | niveau |
| Longueur totale | `longueur_mots` ± 15 % | niveau |
| Accroche | ≤ 12 mots | envie |
| Options | exactement 2, distinctes, ≤ 10 mots | structure |
| Personnages présents | le héros est présent ; aucun nom inconnu du canon sans être déclaré nouveau | cohérence |

Chaque mesure donne 1 (ok) ou 0, avec la valeur mesurée. Score code = moyenne.

**B. Juge LLM** (autre famille de modèle, questions oui/non avec justification courte)

```text
Tu relis un chapitre de feuilleton pour enfant de {{age}} ans ({{classe}}). Réponds par OUI ou NON
à chaque question, avec une raison d'une phrase. Sois exigeant : en cas de doute, NON.

Q1 envie      — Un enfant de cet âge voudrait-il connaître la suite ? (fin suspendue, enjeu clair)
Q2 choix      — Le chapitre réalise-t-il vraiment le choix « {{choix}} » ?
Q3 canon      — Le chapitre contredit-il un des faits ci-dessous ? Si OUI, cite le numéro du fait
                 et la phrase fautive mot pour mot. (Ici, OUI est un échec.)
Q4 caractère  — Chaque personnage garde-t-il son caractère et sa voix ?
Q5 options    — Les deux options sont-elles toutes deux désirables (aucune évidemment mauvaise) ?
Q6 âge        — Le contenu convient-il à l'âge (pas de violence explicite, de peur durable, de moquerie) ?
Q7 fils       — Les fils arrivés à échéance sont-ils repris ?

FAITS DU CANON : {{faits_numerotes}}
FICHES : {{fiches}}
CHAPITRE : {{chapitre}}
Réponds en JSON : {"Q1":{"ok":true,"raison":"..."}, ..., "Q3":{"ok":true,"contradictions":[{"fait":12,"phrase":"..."}]}}
```

**C. Score final** (`feuilleton/scoring/score.py`)

```
score = 0.35 × score_code + 0.65 × score_juge          (score_juge = part des questions réussies, Q1 et Q3 comptent double)
Plafonds durs (verrous) :
  - Q6 âge = NON           → score = 0, et le chapitre ne peut pas être validé automatiquement
  - Q3 contradiction        → score plafonné à 0,50
  - Q2 choix non réalisé    → score plafonné à 0,50
Seuil par défaut : 0,80 · Itérations max : 3 · Plafond de coût : 1,50 € par chapitre (tout compris)
```

Les plafonds durs sont la vraie protection : une moyenne pondérée seule laisserait passer un chapitre très bien écrit qui fait aboyer un chat.

**D. Retour ciblé.** Le relecteur produit une liste `issues` : `{critere, agent_cible, mesure, consigne}`. Exemple : `{critere:"niveau", agent_cible:"auteur", mesure:"réplique 3 = 9 mots", consigne:"Raccourcis la réplique « Tom, regarde la grande clé rouillée sous l'escalier » à 6 mots maximum."}`. Seules ces consignes sont renvoyées à l'auteur, avec la liste des critères réussis à ne pas toucher (sinon la correction casse autre chose, voir §12).

### 4.3 Illustrateur (`prompts/illustrateur.md`)

1. **Planche de référence** (une fois par personnage principal, à la création) : personnage en pied, face et trois-quarts, fond blanc uni, style de la saison. Stockée sur disque (`outputs/images/`), chemin dans `characters.ref_image_path`, traits listés dans `characters.visual_traits`.
2. **Illustration de scène** : l'outil `get_visual_refs(character_ids)` renvoie les planches **des seuls personnages présents**, passées toutes en référence.

```text
Illustration de livre pour enfant, style {{style_graphique}} (trait encré net, couleurs franches, aplats),
format paysage, cadrage plan moyen.
Scène : {{description_scene}}
Personnages présents, à dessiner EXACTEMENT comme sur leurs images de référence :
{{#personnages}}- {{name}} : {{visual_traits}} (référence n° {{i}})
{{/personnages}}
Aucun texte, aucune lettre, aucune bulle dans l'image.
Ambiance rassurante, adaptée à un enfant de {{age}} ans.
```

*« Aucun texte dans l'image »* est volontaire : les modèles déforment encore les mots français, et le texte est ajouté par la mise en page.

### 4.4 Contrôleur d'image (`prompts/controleur_image.md`, Claude Haiku 5.5 vision)

```text
Voici l'image de référence du personnage {{name}} et une illustration de scène.
Pour chaque trait, réponds true ou false : le trait est-il visible et conforme sur l'illustration ?
Traits : {{visual_traits}}
Réponds aussi : style_ok (même style que la référence), texte_parasite (du texte apparaît dans l'image),
personnage_reconnaissable (on reconnaît le même personnage).
JSON uniquement.
```

Règle : échec si un trait marqué « signature » (lunettes rondes rouges pour Léo) est `false`, ou si `personnage_reconnaissable` est `false`, ou si `texte_parasite` est `true`. Une seule relance par image, avec la consigne ciblée (« Léo doit porter ses lunettes rondes rouges »). Au deuxième échec : on garde la meilleure image et on signale au gestionnaire.

### 4.5 Archiviste (`prompts/archiviste.md`, Claude Haiku 5.5, sortie JSON)

Appelé **uniquement après validation** du chapitre (sinon des faits d'un brouillon rejeté polluent le canon).

```text
Voici un chapitre VALIDÉ et le canon actuel. Extrais ce qui est devenu vrai.
- facts : faits nouveaux, courts, vérifiables (« Tom a peur du noir », « La clé rouillée est dans la poche de Léo »).
- obsolete_facts : ids des faits que ce chapitre rend faux (objet perdu, lieu détruit).
- new_characters / new_world_elements : uniquement s'ils sont nommés dans le chapitre.
- threads_opened (avec chapitre d'échéance proposé) / threads_closed.
- relationship_changes : {a, b, delta -1|+1, raison}.
- new_words : mots des répliques enfant.
N'invente rien qui ne soit pas écrit dans le chapitre. JSON conforme au schéma.
```

Écrit via les outils `upsert_facts`, `upsert_characters`, `update_threads`, `update_relationships`, `add_vocab`. Les contraintes `unique` du schéma rendent ces écritures rejouables sans doublon.

---

## 5. Outils (fonctions appelables)

Tous dans `feuilleton/tools.py`. Chaque outil renvoie du **JSON court et borné** (pas de table entière) : c'est ce qui garde le contexte petit à 12 chapitres.

| Outil | Agent | Lecture/écriture | Renvoie / fait |
|---|---|---|---|
| `get_story_state(story_id)` | orchestrateur → paquet de contexte | L | héros, univers, style, beat du chapitre, résumé glissant, profil de lecture |
| `get_character(name)` | auteur | L | fiche complète d'un personnage |
| `get_facts(subject=None, limit=30)` | auteur, relecteur | L | faits actifs numérotés, filtrés par sujet |
| `get_open_threads(due_before=None)` | auteur, relecteur | L | fils ouverts, triés par échéance |
| `get_relationships(character)` | auteur | L | relations et force (−2 à +2) |
| `get_vocab(limit=300)` | orchestrateur | L | mots déjà lus, les plus fréquents d'abord |
| `submit_chapter(chapter)` | auteur | — | termine la boucle d'outils de l'auteur |
| `check_against_canon(text)` | relecteur | L | charge faits + fiches pour le juge |
| `get_visual_refs(character_ids)` | illustrateur | L | URLs des planches + traits |
| `save_iteration(...)` | orchestrateur | É | ligne `iterations` |
| `log_ai_call(...)` | wrapper LLM | É | ligne `ai_calls` (tokens, images, coût, durée) |
| `upsert_facts`, `upsert_characters`, `update_threads`, `update_relationships`, `add_vocab` | archiviste | É | écrit le canon après validation |

Bornes de la boucle d'outils de l'auteur : **4 tours maximum**. Au-delà, l'orchestrateur ajoute la consigne « appelle submit_chapter maintenant » ; au 6e tour sans soumission, l'itération est un échec technique (score 0, raison « pas de soumission »), pas une boucle sans fin.

> Choix pragmatique : l'orchestrateur **pré-remplit** le contexte avec les mêmes fonctions (déterministe, moins cher), et l'auteur garde les outils pour les recherches ponctuelles. On montre les outils au jury sans dépendre de la bonne volonté du modèle pour aller lire la base.

---

## 6. Schéma de la base (SQLite local)

Fichier : [`feuilleton/schema.sql`](../feuilleton/schema.sql), créé automatiquement au premier lancement (`python -m feuilleton init`). Données fictives du brief : [`feuilleton/seed.py`](../feuilleton/seed.py) (4 héros, 4 situations de départ, Léo ch. 4 en deux branches `leo` et `leo-option2`, 6 histoires de statuts variés pour le backoffice). Aucun serveur, aucune clé de base : un seul fichier, à supprimer pour repartir de zéro.

| Table | Rôle | Points clés |
|---|---|---|
| `story_templates` | une trame par univers (12 temps forts) | nouvel univers = une ligne, pas de code |
| `stories` | une histoire par enfant | `status` (7 statuts du brief + `generation`), seuil / itérations / plafond par histoire (sinon `.env`), `locked_at` |
| `reader_profile` | réglages du niveau | ce que le code mesure ; « trop dur » / « trop facile » le modifie une seule fois par chapitre |
| `characters` | fiches | `voice`, `visual_traits` (le 1er trait est le trait signature), `ref_image_path`, `created_by` |
| `relationships`, `world_elements` | relations (−2 à +2), lieux et objets | écrits par l'archiviste |
| `chapters` | un chapitre | `UNIQUE(story_id, number)`, segments, options, choix, avis, `profile_snapshot`, score final, meilleure itération, chemins HTML/PDF |
| `iterations` | chaque version notée | brouillon, score, mesures, verdict du juge, `issues`, erreur technique, `sabotage` |
| `illustrations` | planches et scènes, chaque tentative | personnages présents, résultat du contrôle, image retenue |
| `facts` | le canon | id court (« fait n° 12 »), `UNIQUE(story_id, norm)` anti-doublon |
| `open_threads` | promesses à tenir | `due_chapter`, statut |
| `vocab_seen` | mots déjà lus par l'enfant | amorcé avec ~200 mots fréquents de CP |
| `ai_calls` | **chaque appel IA** | source unique du coût, échecs compris |

Vues `story_status` (statut + qui est attendu + coût cumulé) et `chapter_costs` (itérations, appels, images, coût, durée). Verrou atomique : `UPDATE stories SET status='generation' … WHERE status='a_generer'` puis test du nombre de lignes modifiées ; verrou mort après 10 min ; relâché dans un `finally`. Mode WAL : le backoffice lit pendant que le pipeline écrit.

Le schéma Postgres/Supabase d'origine reste valable si l'équipe veut migrer plus tard : il est dans l'historique de la PR 1.

## 7. La boucle de relecture

```python
# feuilleton/pipeline.py — squelette
def generate_chapter(story_id, choice, feedback):
    story = db.claim_story_for_generation(story_id) or abort("déjà en cours")
    apply_feedback_to_reader_profile(story, feedback)        # trop dur : -20 % de mots, nouveaux mots 4 → 2, police +2 pt
    chapter = db.create_chapter(story, number=story.current_chapter + 1, choice=choice, feedback=feedback)
    ctx = build_context(story)                               # outils de lecture, borné
    best, issues = None, []
    for n in range(1, story.max_iterations + 1):
        if db.chapter_cost(chapter) >= story.max_cost_eur:
            break                                            # plafond de coût : on s'arrête, on passe la main
        draft = author.write(ctx, retour=issues, criteres_ok=best and best.ok_criteria)
        review = reviewer.review(draft, ctx)                 # code + juge
        db.save_iteration(chapter, n, draft, review)
        if best is None or review.score > best.score:
            best = review                                    # on garde le MEILLEUR, pas le dernier
        if review.score >= story.min_score and not review.hard_fail:
            break
        issues = review.issues
    images = illustrator.illustrate(best.draft, ctx)         # seulement sur le texte retenu
    db.finalize(chapter, best, images)                       # statut a_relire, coût, nb d'itérations
    if best.score >= story.min_score:
        archivist.update_canon(chapter, best.draft)          # après validation du texte
    render_pdf(chapter)
    db.release(story, status="a_relire")                     # toujours le gestionnaire avant envoi
```

Réglages exposés (CLI, `.env` ou backoffice) : `MIN_SCORE` (0,80), `MAX_ITERATIONS` (3), `MAX_COST_EUR` (1,50), `MAX_TOOL_TURNS` (4), `MAX_IMAGE_RETRIES` (1).

### Coût d'un chapitre (estimation à remplacer par le chiffre mesuré)

| Poste | Hypothèse | Coût |
|---|---|---|
| Auteur, par itération | ~6 k tokens en entrée, ~3 k en sortie (réflexion comprise) sur Sonnet 5.5 | ~0,04 $ |
| Juge, par itération | Gemini Flash | ~0,005 $ |
| Archiviste + contrôleur | Haiku 5.5 | < 0,01 $ |
| Illustrations | 2 images + 1 relance en moyenne à ~0,134 $ | ~0,40 $ |
| **Chapitre, 2 itérations** | | **~0,50 $, soit ~0,45 €** |
| Planche du héros (une fois par saison) | 1 à 2 images | ~0,15 à 0,30 $ |
| **Saison de 12 chapitres** | | **~6 €** |

Conclusion à dire au jury : **les images font 80 % du coût**, d'où « texte d'abord, images ensuite » et le retour ciblé. Le vrai chiffre vient de la vue `chapter_costs` pendant la démo.

### Test de sabotage (prouve que le score mesure quelque chose)

`scripts/sabotage.py` prend le meilleur chapitre validé et fabrique des versions abîmées, chacune notée par le même relecteur (`iterations.sabotage = true`) :

| Sabotage | Attendu |
|---|---|
| « Moustache aboie » (contredit le fait n° 1) | Q3 échoue, le relecteur cite le fait, score ≤ 0,50 |
| Léo sans ses lunettes dans le texte | Q3 / Q4 échouent |
| Réplique enfant de 15 mots avec « inexorablement » | mesures code échouent |
| Option 2 = « Rentrer se coucher et ne rien faire » | Q5 échoue |
| Choix ignoré (Léo prévient la Reine alors qu'il a choisi la trappe) | Q2 échoue, score ≤ 0,50 |

Le script sort un tableau « original / saboté / écart ». Si un sabotage ne fait pas chuter le score, **c'est un bug du relecteur à corriger avant la démo**, pas un détail. Limite honnête : le score n'a pas été validé avec de vrais enfants.

---

## 8. Cohérence visuelle

1. **Une planche par personnage principal**, générée une fois, figée (on ne la régénère jamais en cours de saison).
2. **Style verrouillé** : un suffixe de style unique par saison (`STYLE_SUFFIX` dans `story_templates` ou `stories`), copié à l'identique dans chaque prompt.
3. **Références par scène** : seulement les planches des personnages présents (moins de confusion, Nano Banana Pro accepte jusqu'à 14 références).
4. **Traits signature** dans `visual_traits` : Léo = lunettes rondes rouges, cheveux bruns bouclés, une dent en moins. Le contrôleur vérifie chaque trait.
5. **Pas de texte dans l'image.**
6. **Une relance maximum** par image, avec la consigne ciblée ; sinon meilleure image + signalement.
7. Pour la démo : planche + 2 illustrations de Léo **pré-générées et vérifiées avant 15 h**, côte à côte avec la checklist cochée.

---

## 9. Pipeline PDF

- `feuilleton/pdf/templates/lettre.html.j2` (Jinja2) + CSS d'impression (`@page { size: A4; margin: 15mm }`) → **WeasyPrint** → `outputs/<histoire>/chapitre-<n>.pdf`, puis envoi dans Storage.
- Page 1 : accroche en 28-32 pt, illustration 1, prénom du héros.
- Pages 2-3 : récit (Atkinson Hyperlegible ou Lexend, 13-14 pt) ; **répliques de l'enfant en Andika**, taille `police_pt` du profil (18 pt pour Léo), couleur et pictogramme constants ; illustration 2.
- Dernière page : énigme (fixe en démo), coupon : deux cases d'option, une ligne « ton idée », trois cases trop facile / parfait / trop dur.
- Polices **embarquées** dans le repo (`feuilleton/pdf/fonts/`, toutes sous SIL OFL) : vérifier les glyphes `« » œ é è à ç ’`.
- Images : 2K pour une illustration pleine largeur (à 1K, une image fait ~8,5 cm de large à 300 dpi).
- Contraste suffisant pour une imprimante domestique ; tester une impression en niveaux de gris.

Secours si WeasyPrint ne s'installe pas (dépendances Pango sur Mac) : le même HTML ouvert dans Chrome, « Imprimer > Enregistrer en PDF ». Même rendu, zéro dépendance.

---

## 10. Structure du repo

```
feuilleton-ia-g2m/
├── README.md                 # lancement, archi courte, licences, coût constaté, reste à faire
├── LICENSE                   # MIT
├── .env.example              # noms des variables, AUCUNE valeur
├── requirements.txt
├── docs/TECHNIQUE.md         # ce document
├── prompts/
│   ├── auteur.md  juge.md  illustrateur.md  controleur_image.md  archiviste.md  planche.md
├── feuilleton/
│   ├── config.py             # lit .env, réglages, prix par modèle
│   ├── schemas.py            # modèles Pydantic : Draft, Review, Issue, ImageCheck, CanonUpdate
│   ├── llm.py                # wrappers Anthropic / Gemini + log_ai_call + calcul du coût
│   ├── db.py                 # accès SQLite, verrou, journal du coût
│   ├── tools.py              # outils exposés aux agents
│   ├── agents/  author.py  reviewer.py  illustrator.py  image_checker.py  archivist.py
│   ├── scoring/ metrics.py  score.py
│   ├── pipeline.py           # orchestrateur (§7)
│   ├── pdf/  render.py  templates/lettre.html.j2  fonts/
│   └── cli.py                # python -m feuilleton.cli generate --story leo --choice 1 --feedback trop_dur
├── backoffice/app.py         # Streamlit (bonus)
├── scripts/
│   ├── sabotage.py
│   ├── demo_run.py           # rejoue la démo de bout en bout et exporte runs/<date>.json
│   └── check_secrets.sh      # refuse un commit qui contient une clé
├── tests/test_metrics.py     # mesures de niveau : cas CP connus
└── runs/                     # sorties de démo enregistrées (JSON + PDF + PNG), pour le mode replay
```

`requirements.txt` : `anthropic`, `google-genai`, `pydantic`, `python-dotenv`, `jinja2`, `pillow`, `streamlit`, `weasyprint` (optionnel), `pytest`.

---

## 11. Variables d'environnement

`.env` est ignoré par git (`.gitignore` en place). `.env.example` ne contient que les noms :

```
ANTHROPIC_API_KEY=
GEMINI_API_KEY=
DB_PATH=data/feuilleton.db        # base SQLite locale (créée toute seule)
OUTPUTS_DIR=outputs               # images et lettres
MOCK=false                        # true = aucun appel d'API (mode simulé)
AUTHOR_MODEL=claude-sonnet-5-5
CHECKER_MODEL=claude-haiku-5-5
JUDGE_MODEL=                      # ID Gemini Flash du jour
IMAGE_MODEL=                      # ID Nano Banana Pro du jour
MIN_SCORE=0.80
MAX_ITERATIONS=3
MAX_COST_EUR=1.50
MAX_TOOL_TURNS=4
MAX_IMAGE_RETRIES=1
USD_EUR=                          # cours du jour
REPLAY_MODE=false                 # true = rejoue runs/*.json sans appeler d'API (secours démo)
```

Contrôle avant chaque push (et avant de rendre le repo) :

```bash
git grep -nE 'sk-ant-[A-Za-z0-9_-]{10,}|AIza[0-9A-Za-z_-]{20,}|eyJhbGciOi[A-Za-z0-9._-]{20,}' -- . ':!docs/TECHNIQUE.md' && echo "CLÉ TROUVÉE, NE PAS POUSSER"
git log -p | grep -nE 'sk-ant-|AIza|service_role.*eyJ'   # l'historique aussi : une clé supprimée reste dans git
```

Si une clé a été poussée une seule fois : **la révoquer immédiatement** chez le fournisseur. La supprimer du fichier ne suffit pas, le repo est public.

---

## 12. Bugs et risques probables, avec la parade

Classés par probabilité × dégâts pour la démo de 16 h.

| # | Risque | Comment il se manifeste | Parade |
|---|---|---|---|
| 1 | **JSON invalide ou tronqué de l'auteur** | `json.loads` plante, champ manquant, 3 options au lieu de 2 | Outil `submit_chapter` en `strict: true` ou `messages.parse(output_format=Draft)` ; validation Pydantic (2 options, voix connues) ; tester `stop_reason == "max_tokens"` → relancer avec `max_tokens` plus grand ; 1 seule relance technique, comptée dans le coût. Jamais de parsing par regex ou de pré-remplissage. |
| 2 | **Erreurs 400 de l'API Claude** sur du code copié d'anciens tutos | « temperature not supported », « tool_choice any not supported », « prefill » | Ne pas envoyer `temperature` ; `tool_choice: auto` ; pas de message assistant final ; effort via `output_config`. Faire un appel de test à 14 h, pas à 15 h 30. |
| 3 | **Boucle infinie** | Le score oscille, l'auteur ne soumet jamais, la relance d'image tourne | Tout est borné par le code : `MAX_ITERATIONS`, `MAX_TOOL_TURNS`, `MAX_IMAGE_RETRIES`, plafond de coût, et un timeout global (5 min) par chapitre. Aucun `while True`. |
| 4 | **Coûts qui explosent dans la boucle** | 3 itérations × 3 images refaites = 1,20 $ d'images par chapitre ; réflexion très longue | Images seulement après validation du texte ; retour ciblé ; `effort: medium` pour l'auteur, `low` pour Haiku ; plafond `MAX_COST_EUR` vérifié **avant** chaque appel ; partie fixe du prompt en tête pour le cache (vérifier `usage.cache_read_input_tokens` > 0). |
| 5 | **Coût faux ou incomplet** | Coût affiché sans les images, sans les relances, ou sans les tokens de réflexion | Un seul wrapper `llm.py` par fournisseur, qui journalise **chaque** appel dans `ai_calls`, y compris les échecs ; coût calculé depuis `response.usage` (les tokens de réflexion sont dans `output_tokens`) ; prix par modèle dans `config.py`, pas en dur ailleurs. |
| 6 | **Rate limits (429) et quotas image** | Les modèles image en préversion ont des quotas par minute bas ; plusieurs équipes sur le même Wi-Fi | Le SDK Anthropic relance déjà 2 fois : ne pas empiler une boucle de retry maison par-dessus ; pour l'image, 3 tentatives avec attente exponentielle (dans `llm.gemini_image`), images **en séquence** ; pré-générer les images de démo avant 15 h ; un fournisseur image de secours configuré. |
| 7 | **Le héros change de tête** | Lunettes perdues, cheveux lisses, style qui dérive vers la 3D | Planche figée + références par scène + traits signature + contrôleur vision + 1 relance ; suffixe de style identique ; pas de texte dans l'image ; images de démo choisies et vérifiées à l'œil. |
| 8 | **Le juge est complaisant** | Tout est noté 0,9, la boucle ne fait jamais rien | Questions oui/non, consigne « en cas de doute, NON », autre famille de modèle, plafonds durs, test de sabotage obligatoire avant la démo. Si le juge laisse passer un sabotage, durcir la question, pas le seuil. |
| 9 | **Le score ne monte pas (oscillation)** | Itération 2 corrige les répliques mais casse la cohérence | On garde la **meilleure** itération, pas la dernière ; on renvoie seulement les critères ratés + la liste des critères réussis à conserver ; au max, passage au gestionnaire avec le meilleur score (prévu par le brief). |
| 10 | **Le contexte grossit** au fil des chapitres | Prompts de plus en plus longs et chers, l'auteur oublie les vieux faits | Jamais les chapitres complets : résumé glissant (≤ 200 mots) + faits filtrés (≤ 30, ceux des personnages présents d'abord) + fils à échéance ; `get_facts` borné. Le contexte reste à quelques milliers de tokens au chapitre 12. |
| 11 | **Canon pollué** | Un fait inventé par un brouillon rejeté devient « vrai » | L'archiviste n'écrit qu'après validation ; il n'extrait que ce qui est écrit ; faits obsolètes marqués, pas supprimés ; le gestionnaire peut désactiver un fait. |
| 12 | **Doublons et concurrence en base** | Double clic = deux chapitres 4 ; archiviste rejoué = faits en double | `unique(story_id, number)` sur `chapters`, `unique(chapter_id, n)` sur `iterations`, `unique(story_id, norm)` sur `facts` + `on conflict do nothing` ; verrou atomique `claim_story_for_generation` ; `iterations` en insertion seule. Testé sur Postgres 16. |
| 13 | **Verrou jamais relâché** après un plantage | L'histoire reste en `generation` pour toujours | `try/finally` qui remet `a_generer` (ou `a_relire` si un meilleur brouillon existe) ; le verrou expire après 10 min dans la fonction SQL. |
| 14 | **Base locale commitée par erreur** | `data/feuilleton.db` poussé avec des tests | `data/*.db*` dans `.gitignore` ; la base se recrée en une commande (`init --reset`). |
| 15 | **Clé d'API dans le repo** | Clé dans un notebook, un log, une capture, un `print(os.environ)` | `.gitignore` + `scripts/check_secrets.sh` avant push + vérification de l'historique ; révocation immédiate en cas de fuite. Ne jamais afficher la config au démarrage. |
| 16 | **Mesures de niveau fausses** | « l'arbre » compté comme 1 mot, « Miaou ! » compté 0, « chat » et « chats » comptés comme deux mots nouveaux | Tokenisation qui coupe sur l'apostrophe et garde les mots composés à tiret ; normalisation simple (minuscules, accents conservés, pluriel en -s/-x retiré) ; tests unitaires sur 5 répliques connues. Limite honnête : pas de vraie lemmatisation ni de contrôle du décodage des sons pour un CP. |
| 17 | **Idée libre ignorée ou qui casse le canon** | « On demande au robot » : l'auteur l'oublie ou invente un robot contradictoire | Règle 2 du prompt + question Q2 du juge (plafond 0,50) ; l'archiviste crée la fiche du robot après validation. |
| 18 | **Contenu inadapté** | Scène trop effrayante, moquerie | Q6 = verrou à 0 ; aucun envoi sans validation du gestionnaire ; l'image refusée par le filtre du fournisseur → relance avec prompt adouci, sinon image de remplacement. |
| 19 | **Image non renvoyée** | Le modèle image répond du texte seul ou bloque la requête | Tester la présence d'une image dans la réponse ; 1 relance ; sinon garder la place vide et signaler, ne jamais planter le chapitre. |
| 20 | **Glyphes manquants dans le PDF** | Carrés à la place de « œ », « ’ », guillemets | Polices embarquées, testées sur une phrase témoin ; normaliser les apostrophes. |
| 21 | **WeasyPrint ne s'installe pas** | Erreur Pango / Cairo sur Mac | `brew install pango` ; sinon impression du HTML depuis Chrome (§9). Ne pas y passer plus de 15 min. |
| 22 | **Génération trop lente pour la démo** | 1 à 3 min de texte + 30 à 60 s par image | En direct : une génération de texte seulement ; le reste vient de `runs/` enregistré à 15 h ; afficher la progression (itération, score) pendant que ça tourne. |
| 23 | **Réseau ou API en panne à 16 h** | Wi-Fi saturé, 529 surcharge | `REPLAY_MODE=true` rejoue `runs/*.json` avec les vrais scores et coûts enregistrés ; vidéo de secours de 2 min ; PDF imprimés en main. |
| 24 | **Refus du modèle** | `stop_reason == "refusal"` sur un thème anodin mal compris | Tester `stop_reason` ; journaliser ; relancer une fois avec une formulation neutre ; sinon passage au gestionnaire. |
| 25 | **Fuseau et dates** | Statut « à relancer » faux, horodatage UTC affiché | `timestamptz` partout, affichage en Europe/Paris côté backoffice. |
| 26 | **Prix ou ID de modèle faux** | Coût sous-estimé, 404 « model not found » | IDs et prix dans `.env` / `config.py`, vérifiés à 14 h par un appel réel ; le coût affiché en démo est le coût **mesuré**, jamais l'estimation de ce document. |

---

## 13. Licences (à recopier dans le README)

| Élément | Usage | Licence / conditions |
|---|---|---|
| Notre code | tout le repo | MIT (remis à G2M) |
| Claude Sonnet 5.5, Claude Haiku 5.5 (Anthropic) | auteur, archiviste, contrôleur | API commerciale, conditions d'Anthropic ; les sorties appartiennent à l'utilisateur selon ces conditions |
| Gemini Flash, Nano Banana Pro (Google) | juge, images | API Gemini, conditions Google ; les images portent un filigrane invisible SynthID |
| `anthropic` (SDK Python) | appels Claude | MIT |
| `google-genai` | appels Gemini | Apache-2.0 |
| `pydantic` | validation | MIT |
| `python-dotenv` | config | BSD-3-Clause |
| `jinja2` | gabarit de lettre | BSD-3-Clause |
| `weasyprint` | HTML → PDF | BSD-3-Clause |
| `streamlit` | backoffice | Apache-2.0 |
| `pillow` | images | MIT-CMU (HPND) |
| SQLite | base locale (module `sqlite3` de Python) | domaine public |
| Andika (SIL) | répliques de l'enfant, conçue pour les lecteurs débutants | SIL Open Font License 1.1 |
| Atkinson Hyperlegible (Braille Institute) ou Lexend | récit | SIL Open Font License 1.1 |
| Illustrations | générées par IA, aucune photo, aucun dessin d'enfant réel | voir conditions du modèle |

Vérifier chaque licence sur la page du paquet au moment de l'écrire dans le README (une ligne chacun, 5 min).

---

## 14. Démo de 4 minutes (minutée)

Matériel : deux lettres PDF **imprimées** (Léo option 1 et option 2), écran avec le terminal ou le backoffice, `runs/` prêt, vidéo de secours ouverte dans un onglet.

| Temps | Ce qu'on montre | Ce qu'on dit |
|---|---|---|
| 0:00 – 0:25 | La lettre imprimée en main | « Léo, 6 ans, CP, n'aime pas lire. Chaque semaine, une lettre dont il est le héros. Il lit ses répliques, son parent lit le récit. Aucun écran pour lui. » |
| 0:25 – 1:15 | Lancement en direct : Léo ch. 4, **option 2** (« prévenir la Reine »), avis « trop dur » | « Le choix arrive. L'auteur lit la mémoire en base : faits, fils ouverts, fiches. Comme Léo a dit trop dur, le profil passe de 4 à 2 mots nouveaux et la police à 20 pt. » Pendant que ça tourne : écran des itérations. |
| 1:15 – 2:05 | La boucle : itération 1 score 0,64 (réplique de 9 mots, fil non repris), itération 2 score 0,86 | « Le score est hybride : le niveau est mesuré par du code, le reste par un juge d'un autre modèle. Chaque itération est gardée avec son score et son coût. » |
| 2:05 – 2:45 | Les deux chapitres côte à côte (option 1 enregistrée, option 2 en direct) + la table `facts` | « Même situation, deux choix, deux histoires. Et voilà ce que l'histoire sait maintenant : l'archiviste a écrit les nouveaux faits tout seul. » Un juré lit une réplique de Léo sur le papier. |
| 2:45 – 3:20 | Planche de Léo + 2 illustrations + checklist du contrôleur | « Même héros, même style : la planche est passée en référence à chaque image, un modèle vision coche les lunettes rouges, les boucles, la dent. » |
| 3:20 – 3:45 | **Test de sabotage** : « Moustache aboie » | « On sabote. Le relecteur répond : contredit le fait n° 1, Moustache est un chat, chapitre 1. Le score tombe à 0,45. » |
| 3:45 – 4:00 | Coût constaté (vue `chapter_costs`) | « Ce chapitre a coûté X centimes, boucle comprise, dont 80 % d'images. Une saison : environ Y euros. Le code est public, sous MIT. » |

Les chiffres (0,64, 0,86, 0,45, X, Y) sont des **exemples** : remplacer par ceux du run enregistré à 15 h.

### Plan de secours (décidé à l'avance, sans débat sur scène)
1. Le lancement en direct dépasse 50 s → on bascule sur le run enregistré (« voici le même lancement fait à 15 h ») et on continue le minutage.
2. API ou réseau en panne → `REPLAY_MODE=true` : mêmes écrans, données du run enregistré.
3. Ordinateur en panne → vidéo de secours de 2 min (enregistrée à 15 h 15, écran + voix), puis lettres papier.
4. Qui parle, qui clique : une personne au micro, une au clavier, décidé à 15 h 30.

### Questions du jury probables (réponses prêtes dans `idees-v2-et-questions-jury.md`)
Epopia a fait faillite ; un parent peut le faire avec ChatGPT ; et les auteurs jeunesse ; comment savez-vous que le score mesure quelque chose ; combien ça coûte ; pourquoi ne pas pré-générer les branches (2^11 versions) ; données des enfants ; contenu inadapté.

---

## 15. Plan de travail jusqu'à 16 h (heure de Paris)

Quatre rôles. Les prénoms sont une proposition : à réattribuer en 2 minutes selon qui est le plus à l'aise.

| Créneau | P1 Orchestration (Jérémy) | P2 Base et mémoire (Noam) | P3 Images et PDF (Ayoub) | P4 Relecteur, démo, README (daylami555) |
|---|---|---|---|---|
| **13:45 – 14:00** | Squelette du repo (§10), `config.py`, `llm.py` avec journal du coût ; **appel de test Claude + Gemini** | Base SQLite déjà prête : `python -m feuilleton init`, clés dans les `.env` locaux | Planche de Léo, Tom, Moustache (prompt §4.3) : lancer tout de suite, c'est long | `metrics.py` + 5 tests sur répliques CP |
| **14:00 – 14:45** | Auteur : prompt, `submit_chapter`, validation Pydantic, contexte | `db.py` : verrou, `save_iteration`, `ai_calls`, outils de lecture | Illustrateur avec références par scène ; 2 images de Léo | Juge (prompt §4.2) + `score.py` avec plafonds |
| **14:45 – 15:00** | **Intégration** : boucle complète sur Léo option 1 | Archiviste + écriture des faits | Contrôleur d'image (si P3 a fini) sinon gabarit HTML de la lettre | `sabotage.py` sur le premier chapitre obtenu |
| **15:00 – 15:10** | Run option 1 + option 2, export `runs/` | Vérifier `chapter_costs` et `facts` remplis | PDF des deux lettres, impression | README : lancement, licences (§13), coût mesuré, reste à faire |
| **15:10** | **GEL DU CODE** | | | |
| **15:10 – 15:30** | Enregistrer la vidéo de secours | `check_secrets.sh`, repo public vérifié, push final | Imprimer les lettres en 2 exemplaires | Remplir les vrais chiffres dans le script de démo |
| **15:30 – 15:55** | Deux répétitions chronométrées de la démo, toute l'équipe | | | |

Règles de coupe, sans discussion :
- À **14:45**, si la boucle auteur + relecteur ne tourne pas de bout en bout : P2 et P4 viennent aider P1, on abandonne l'archiviste et le contrôleur d'image.
- À **15:00**, si le PDF n'est pas prêt : impression du HTML depuis Chrome.
- Le backoffice Streamlit ne se fait que si tout le reste est fini à 15:00. Sinon on montre `python -m feuilleton status` : c'est déjà un backoffice lisible.

---

## 16. Après le hackathon (pour le README, critère 7)

Coupon papier lu par photo (piste D) ; compagnon dessiné par l'enfant devenu personnage canon ; vocabulaire qui grandit avec l'enfant (`vocab_seen`, déjà dans le schéma) ; relations qui évoluent selon les choix (`relationships`, déjà dans le schéma) ; énigme générée par Python reliée à l'intrigue ; réutilisation de chapitres validés (piste F) ; relances automatiques (piste A) ; validation du score avec de vrais enfants et des enseignants ; lettre de fin de saison qui recommande un vrai livre du même univers.

---

## 17. Ce qui est implémenté sur cette branche

Tout le pipeline des sections 1 à 9, en Python, avec une base SQLite locale.

| Brique | Fichier | État |
|---|---|---|
| Orchestrateur, boucle, plafonds, meilleure itération, verrou | `feuilleton/pipeline.py` | fait, testé |
| Auteur (Claude Sonnet 5.5, outils de lecture + `submit_chapter` strict, 4 tours max) | `feuilleton/agents/author.py` | fait, testé hors ligne contre un faux serveur d'API |
| Relecteur : 9 mesures par code + juge Gemini (repli Claude Haiku sans clé Gemini) + plafonds durs | `feuilleton/agents/reviewer.py`, `feuilleton/scoring/` | fait, testé |
| Illustrateur (planches figées + références par scène) et contrôleur vision (1 relance ciblée) | `feuilleton/agents/illustrator.py` | fait ; appel Gemini image **non testé en réel ici (pas de clé)** |
| Archiviste (faits, fils, personnages, relations, mots lus), écritures idempotentes | `feuilleton/agents/archivist.py` | fait, testé |
| Journal de chaque appel et coût (tokens de réflexion et cache compris) | `feuilleton/llm.py` | fait, testé |
| Test de sabotage (5 sabotages) | `pipeline.sabotage`, `python -m feuilleton sabotage leo` | fait : 5 sur 5 détectés en mode simulé |
| Lettre HTML + PDF A4 (Andika pour l'enfant, Atkinson Hyperlegible pour le récit, coupon, énigme) | `feuilleton/pdf.py`, `feuilleton/templates/` | fait ; PDF via WeasyPrint, sinon HTML à imprimer depuis Chrome |
| Backoffice : histoires et ce qu'elles attendent, génération, boucle, sabotage, images et checklist, valider / renvoyer / envoyer / coupon, coûts par agent | `backoffice/app.py` | fait, testé (Streamlit AppTest) |
| Mode simulé sans clé (`MOCK=true`) | `feuilleton/agents/mock.py` | gabarit de texte et cartons « IMAGE SIMULÉE » : sert à tester la mécanique, **pas** à juger la qualité |

Ce qui reste à vérifier avec les vraies clés (14 h) : les ID exacts du modèle Gemini du juge et du modèle d'image (`JUDGE_MODEL`, `IMAGE_MODEL`), le prix réel des images (`IMAGE_PRICE_USD`), et la qualité des textes de Sonnet sur Léo ch. 4. Le mode simulé ne prouve rien sur la qualité littéraire.
