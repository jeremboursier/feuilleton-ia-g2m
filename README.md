# Feuilleton IA — Hackathon G2M

Projet réalisé pendant le hackathon Hypersphere « AI Agents for Good » (Toulouse, 12 décembre 2026), défi proposé par G2M Solutions.

Un workflow d'agents IA génère, chapitre après chapitre, un feuilleton papier imprimable pour enfants de 6 à 12 ans, en français. À chaque chapitre, l'enfant fait un choix qui oriente la suite : texte multi-voix (parent / enfant), illustrations avec un héros visuellement cohérent, options pour le chapitre suivant et mémoire de l'histoire. Un agent relecteur note chaque version ; on itère jusqu'à un score minimum réglable, en conservant chaque itération avec son score et son coût.

Aucune donnée d'enfant réel : seules les fiches fictives fournies (Léo, Inès, Sacha, Nina) sont utilisées.

## Lancement

> À compléter : prérequis, installation, variables d'environnement (`.env`, jamais commité), commande pour générer un chapitre.

```bash
# exemple, à adapter
cp .env.example .env   # puis renseigner les clés
pip install -r requirements.txt
python -m feuilleton --profil leo --choix A
```

## Architecture

Documentation technique complète : [docs/TECHNIQUE.md](docs/TECHNIQUE.md) (agents, prompts, schéma Supabase, boucle de relecture, coûts, risques, démo). Schéma de base : [supabase/schema.sql](supabase/schema.sql), données de démo : [supabase/seed.sql](supabase/seed.sql).

## Modèles, bibliothèques et polices (avec licences)

| Élément | Usage | Licence |
|---|---|---|
| _à compléter_ | | |

## Coût constaté

> À compléter : coût par chapitre et par itération, mesuré pendant la démo.

## Reste à faire

- [ ] Pipeline de génération du chapitre (texte + options)
- [ ] Génération d'illustrations avec héros cohérent sur au moins 2 images
- [ ] Agent relecteur + score minimum réglable
- [ ] Historique des itérations (score, coût)
- [ ] Export papier imprimable (PDF)
- [ ] Démo : 2 choix différents depuis la même situation
- [ ] Tableau des modèles / libs / polices avec licences

## Licence

Code sous licence MIT, voir [LICENSE](LICENSE).
