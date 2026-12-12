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
```

Sans clé, ou avec `MOCK=true`, tout tourne en **mode simulé** (texte gabarit, juge à règles, images « IMAGE SIMULÉE ») : utile pour vérifier la mécanique, pas la qualité.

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
