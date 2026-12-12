# Feuilleton IA — Hackathon G2M

Projet réalisé pendant le hackathon Hypersphere « AI Agents for Good » (Toulouse, 12 décembre 2026), défi proposé par G2M Solutions.

Un workflow d'agents IA génère, chapitre après chapitre, un feuilleton papier imprimable pour enfants de 6 à 12 ans, en français. À chaque chapitre, l'enfant fait un choix qui oriente la suite. Le workflow produit le texte à plusieurs voix (le parent lit le récit, l'enfant lit les répliques de son héros), des illustrations où le héros reste reconnaissable, les options pour le chapitre suivant et la mémoire de l'histoire. Un relecteur note chaque version ; on itère jusqu'à un score minimum réglable, en conservant chaque itération avec son score et son coût.

Aucune donnée d'enfant réel : seules les fiches fictives du brief (Léo, Inès, Sacha, Nina) sont utilisées. Aucune interface enfant à l'écran : l'enfant lit une lettre imprimée et répond sur un coupon papier.

Documentation technique complète : [docs/TECHNIQUE.md](docs/TECHNIQUE.md).

## Lancement

Prérequis : Python 3.11+. Aucune base à installer : SQLite local, fichier `data/feuilleton.db` créé tout seul.

```bash
pip install -r requirements.txt
cp .env.example .env          # puis renseigner ANTHROPIC_API_KEY et GEMINI_API_KEY (jamais commité)

python -m feuilleton init     # crée la base et les histoires fictives du brief
python -m feuilleton demo     # Léo ch. 4 : option 1 puis option 2, test de sabotage, export runs/*.json
streamlit run backoffice/app.py   # backoffice du gestionnaire
streamlit run parent/app.py --server.port 8502   # écran parent : lettre, coupon, lettres précédentes
```

Sans clé, ou avec `MOCK=true`, tout tourne en **mode simulé** (texte gabarit, juge à règles, images « IMAGE SIMULÉE ») : utile pour vérifier la mécanique, pas la qualité.

### Mode local, sans aucune clé (Ollama + Draw Things sur Mac)

Tout tourne sur la machine, coût 0 € (la durée et les tokens de chaque appel restent enregistrés dans `ai_calls`).

1. **Ollama** (texte) : `ollama pull gemma4:12b` (auteur, archiviste, contrôleur d'image par vision) et
   `ollama pull ministral-3:8b` (juge, autre famille que l'auteur). Ollama écoute sur `http://localhost:11434`.
2. **Draw Things** (images) : réglages, onglet avancé, **API Server** activé en **HTTP**, port **7860**, et un modèle
   chargé (testé avec Flux Dev). L'API est compatible `/sdapi/v1/txt2img` et `img2img`.
3. Lancer :

```bash
PROVIDER=local python -m feuilleton init
PROVIDER=local python -m feuilleton generate leo
PROVIDER=local LOCAL_TEXT=mock python -m feuilleton generate leo   # texte simulé, vraies images Draw Things
```

Réglages (variables d'environnement) : `PROVIDER=local|mock|auto` (auto = selon les clés présentes),
`LOCAL_AUTHOR_MODEL`, `LOCAL_JUDGE_MODEL`, `LOCAL_CHECKER_MODEL`, `OLLAMA_URL`, `OLLAMA_NUM_CTX`,
`DRAWTHINGS_URL`, `DT_SEED` (424242), `DT_STEPS` (20), `DT_CFG` (3,5), `DT_WIDTH`×`DT_HEIGHT` (768×576),
`DT_SAMPLER` (Euler A Trailing), `DT_IMG2IMG` (false), `DT_STRENGTH` (0,9).

Cohérence du héros : la description visuelle du héros est traduite une fois en anglais puis figée sur disque
(`outputs/images/<histoire>/sd-perso-<id>.txt`), placée en tête de chaque prompt, avec le même style et la même seed.
Par défaut les scènes sont en txt2img : héros reconnaissable et vrai décor. `DT_IMG2IMG=true` part de la planche
du héros : visage quasi identique, mais le fond blanc de la planche persiste et le décor reste pauvre.
Les petits modèles locaux débordent plus souvent sur le niveau de lecture : les 9 mesures par code du relecteur
les rattrapent et renvoient l'auteur réécrire.

Si le modèle demandé n'est pas installé, le premier modèle d'Ollama est pris (testé avec `bonsai-2:27b`, famille
Qwen 3.5, Q2 : bon français niveau CP, JSON respecté, environ 12 tokens/s ; juge et auteur sont alors de la même famille).

Temps mesurés sur MacBook M5 24 Go (bonsai-2:27b + Flux Dev 768×576, 20 pas), chapitre 2 de Sacha, une itération :
auteur 98 s, juge 36 s, 2 scènes 63 s + 60 s, contrôle d'image 24 s + 28 s, traductions 4 s chacune, archiviste 55 s,
soit **environ 6 min 30 par chapitre** ; plus 3 planches la première fois (3 à 6 min, une fois par saison).
Chaque itération de réécriture ajoute environ 2 min 15. La toute première image après un changement de modèle
peut sortir floue et lente (mémoire saturée) : lancer une image d'essai avant la démo.
Exemples : [docs/local-coherence-heros.png](docs/local-coherence-heros.png), [docs/local-chapitre-sacha.png](docs/local-chapitre-sacha.png).

Autres commandes :

```bash
python -m feuilleton status                                   # où en est chaque histoire et qui elle attend
python -m feuilleton generate leo                             # chapitre suivant (choix et avis du dernier coupon)
python -m feuilleton generate ines --libre "on demande au robot du vaisseau" --feedback parfait
python -m feuilleton sabotage leo                             # le score chute-t-il sur un chapitre abîmé ?
python -m feuilleton validate leo | sent leo                  # actions du gestionnaire
python -m feuilleton sendback leo "Moustache doit être plus présent"
python -m feuilleton choice leo --choice 2 --feedback trop_dur
python -m pytest -q                                           # tests (sans réseau ni clé)
```

Les lettres sont dans `outputs/lettres/<histoire>/chapitre-N.pdf` (ou `.html` à imprimer depuis le navigateur si WeasyPrint n'est pas installé ; sur Mac : `brew install pango`).

## Architecture

```
choix + avis ──► ORCHESTRATEUR (code Python, pas un agent : ordre, seuils, plafonds, verrou)
                   ├─► AUTEUR        Claude Sonnet 5.5, outils de lecture du canon, sortie JSON stricte
                   ├─► RELECTEUR     9 mesures de niveau par code + juge Gemini (autre famille) + plafonds durs
                   │      score < seuil, itérations < max, coût < plafond ? ──► retour ciblé à l'auteur
                   ├─► ILLUSTRATEUR  planches figées + références des personnages présents (Gemini image)
                   │      └─► CONTRÔLEUR D'IMAGE  Claude Haiku vision, checklist des traits, 1 relance
                   ├─► ARCHIVISTE    Claude Haiku : faits, fils, personnages, mots lus → base (après validation)
                   └─► LETTRE        HTML + PDF A4 (Jinja2, WeasyPrint)
              SQLite : stories, chapters, iterations, illustrations, facts, open_threads, vocab_seen, ai_calls…
```

- On garde la **meilleure** itération, pas la dernière. Images seulement sur le texte retenu (elles font l'essentiel du coût).
- Score = 35 % mesures par code + 65 % juge (questions oui/non). Plafonds : contenu inadapté → 0 ; contradiction du canon ou choix non respecté → 0,50 ; réplique enfant trop longue → 0,70.
- Seuil non atteint après le maximum d'itérations : le chapitre passe au gestionnaire avec son meilleur score et les remarques.
- Réglages : `MIN_SCORE`, `MAX_ITERATIONS`, `MAX_COST_EUR`, `MAX_TOOL_TURNS`, `MAX_IMAGE_RETRIES` dans `.env` (ou par histoire en base).

## Modèles, bibliothèques et polices (avec licences)

| Élément | Usage | Licence / conditions |
|---|---|---|
| Notre code | tout le dépôt | MIT |
| Claude Sonnet 5.5, Claude Haiku 5.5 (Anthropic) | auteur ; archiviste, contrôleur d'image | API commerciale Anthropic, conditions d'utilisation d'Anthropic |
| Gemini Flash, Gemini 3 Pro Image « Nano Banana Pro » (Google) | juge ; illustrations | API Gemini, conditions Google ; images marquées SynthID |
| `anthropic` | SDK Claude | MIT |
| `google-genai` | SDK Gemini | Apache-2.0 |
| `pydantic` | validation des sorties | MIT |
| `python-dotenv` | configuration | BSD-3-Clause |
| `jinja2` | gabarit de lettre | BSD-3-Clause |
| `weasyprint` | HTML → PDF | BSD-3-Clause |
| `pillow` | images | MIT-CMU (HPND) |
| `streamlit` | backoffice | Apache-2.0 |
| `pytest` | tests | MIT |
| SQLite | base locale | domaine public |
| Andika (SIL International) | répliques lues par l'enfant | SIL Open Font License 1.1 (`feuilleton/fonts/OFL-Andika.txt`) |
| Atkinson Hyperlegible (Braille Institute) | récit lu par le parent | SIL Open Font License 1.1 (`feuilleton/fonts/OFL-AtkinsonHyperlegible.txt`) |
| Gemma 4 12B (Google), Ministral 3 8B (Mistral AI) via Ollama | mode local : auteur ; juge | licences des modèles (Gemma Terms of Use ; Apache-2.0) |
| Flux.1 Dev via Draw Things | mode local : illustrations | licence non commerciale FLUX.1 [dev] |
| Illustrations | générées par IA, aucune photo ni dessin d'enfant réel | conditions du modèle d'image |

## Coût constaté

> À remplir avec le chiffre mesuré pendant la démo (`python -m feuilleton demo` l'affiche, le backoffice aussi, vue « Coûts »).
> Estimation avant mesure : ~0,45 € par chapitre boucle comprise, dont ~80 % d'images ; ~6 € la saison de 12 chapitres.

## Reste à faire

- [ ] Vérifier avec les vraies clés : ID Gemini du juge et du modèle d'image, prix réel des images, qualité des textes
- [ ] Coupon papier lu par photo (piste D du brief)
- [ ] Le dessin de l'enfant devient un personnage canon
- [ ] Vocabulaire qui grandit avec l'enfant : la table `vocab_seen` est prête, la progression est à régler avec des enseignants
- [ ] Réutiliser un chapitre validé quand un autre enfant fait le même choix (piste F)
- [ ] Relances automatiques des familles (piste A)
- [ ] Valider le score avec de vrais enfants

## Licence

Code sous licence MIT, voir [LICENSE](LICENSE).
