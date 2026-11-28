---
last_mapped_commit: af4adca4f588e40bc99431a0fb4252ef1402b220
---
# Structure du dépôt Wuumtaaba

Cartographie du 28 novembre 2026, depuis la racine de `Bot_wumtaaba/`.

## Arborescence utile

```text
src/bot_wumtaaba/         Application Python et schémas SQL
  static/                Interfaces HTML, CSS et JavaScript
migrations/              Évolutions SQL numérotées et baseline
tests/                   Tests Python, tests JS et fixtures
scripts/                 Préparation locale, migrations de données, benchmarks
docs/                    Architecture, exploitation, parcours et maquettes
examples/                Accords et jeux d’exemples d’annotation
data/dev/                Données et expériences locales ignorées par Git
.github/workflows/       CI et contrôles de PR
.planning/codebase/      Cartographie du projet
```

## Points d’entrée et configuration

- Utiliser `justfile` pour retrouver les commandes du projet et `pyproject.toml` pour les dépendances et la configuration des outils. Les versions résolues figurent dans `uv.lock`.
- Démarrer en production par `src/bot_wumtaaba/server.py` et en développement par `src/bot_wumtaaba/dev.py`. Vérifier les conventions d’environnement dans `docs/DEV_RUNTIME.md` et les garde-fous de base dans `docs/DEV_DATABASE.md`.
- Le packaging et le déploiement sont décrits par `Dockerfile`, `fly.toml`, `compose.yaml` et `compose.dev.yml`. Les procédures et rapports de livraison sont distincts dans `docs/`.

## Où modifier le métier

| Besoin | Point de départ | Vérification associée |
|---|---|---|
| Transition du portail WhatsApp ou accord | `src/bot_wumtaaba/portal.py`, `src/bot_wumtaaba/conversation.py`, `src/bot_wumtaaba/domain.py` | `tests/test_portal.py`, `tests/test_partial_agreements.py`, `tests/test_conversation_v2.py` |
| Fidélité d’un résumé vocal | `src/bot_wumtaaba/agreement_voice.py` | `tests/test_agreement_voice.py` |
| Paiement, rappel, lecture mobile | `src/bot_wumtaaba/payments.py`, `src/bot_wumtaaba/reminders.py`, `src/bot_wumtaaba/mobile.py` | `tests/test_payments_mobile.py`, `tests/test_reminders.py` |
| Nouveau modèle disponible | `src/bot_wumtaaba/model_selection.py`, `src/bot_wumtaaba/model_bridge.py`, `src/bot_wumtaaba/burkimbia.py` | `tests/test_model_selection.py`, `tests/test_model_bridge.py`, `tests/test_burkimbia.py` |
| Annotation admin | `src/bot_wumtaaba/admin_annotations.py`, `src/bot_wumtaaba/annotation_tasks.py`, `src/bot_wumtaaba/annotation_store.py` | `tests/test_admin_annotations.py`, `tests/test_annotation_storage.py` |
| Données métier persistantes | `src/bot_wumtaaba/store.py`, `src/bot_wumtaaba/schema.sql`, `src/bot_wumtaaba/migrations.py`, `migrations/` | `tests/test_store_v2.py`, `tests/test_dev_database.py` |

## Où modifier le laboratoire

- Interface de dialogue et contrôles du simulateur dans `src/bot_wumtaaba/dev_simulator.py` et `src/bot_wumtaaba/static/simulator.js`. Couvrir les deux côtés avec `tests/test_dev_simulator.py` et `tests/test_simulator_ui.cjs`.
- Synthèse de développement dans `src/bot_wumtaaba/dev_tts.py` et `src/bot_wumtaaba/static/tts.js`. Révision des extraits dans `src/bot_wumtaaba/dev_tts_pilot.py` et `src/bot_wumtaaba/static/tts-pilote.js`, avec `tests/test_dev_tts_pilot.py`.
- Diagnostics et comparaison des moteurs dans `src/bot_wumtaaba/check_inference.py`, `src/bot_wumtaaba/experiments.py` et `src/bot_wumtaaba/dev_benchmarks.py`. Voir `src/bot_wumtaaba/static/check.html` et `tests/test_check_inference.py`.
- Les résultats du pilote sont regroupés dans `data/dev/tts-pilot/evaluation-v01/RESULTATS.md`. Les mesures acoustiques, jugements Neon, rapports et votes accompagnent les WAV sous `data/dev/tts-pilot/`. La règle `data/` de `.gitignore` les rend spécifiques au poste.

## Conventions de placement

- Regrouper une nouvelle capacité par domaine sous `src/bot_wumtaaba/`. Les modules `dev_*.py` isolent les routes de laboratoire et `static/` accueille leurs écrans. Le branchement effectif se vérifie dans `src/bot_wumtaaba/admin.py`.
- Réserver `scripts/` aux opérations explicites et aux imports de données, comme `scripts/dev_database.py` et `scripts/migrate_audio_to_tigris.py`. Installer la logique appelée à chaque requête dans le package Python.
- Placer les fixtures sous `tests/fixtures/` et les exemples montrables sous `examples/`. La documentation utilisateur du bot et les supports de conception sont dans `README.md`, `DESIGN.md` et `docs/maquette/`.
- Le projet d’inférence Mac est voisin dans `../inference_endpoints/mac/`, le modèle BurkimbIA dans `../bia-sparktts/` et l’application Flutter dans `../wumtaba/wumtaba_app/`. Le dossier `src/bot_wumtaaba/mobile.py` désigne l’API servie par le bot.
