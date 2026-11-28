---
last_mapped_commit: af4adca4f588e40bc99431a0fb4252ef1402b220
---
# Pile technique de Wuumtaaba

Cartographie du 28 novembre 2026. Les chemins se lisent depuis la racine de `Bot_wumtaaba`. Le relevé comprend le code de travail présent sur le Mac.

## Langages et runtime

- Python 3.12 est la version sélectionnée dans `.python-version` et l’image de `Dockerfile`. Le paquet `bot-wumtaaba` déclare Python ≥3.12 et sa version 0.7.0 dans `pyproject.toml`.
- SQL PostgreSQL porte le schéma et les migrations dans `src/bot_wumtaaba/schema.sql`, `src/bot_wumtaaba/annotation_schema.sql` et `migrations/`.
- HTML, CSS et JavaScript navigateur portent les interfaces du backoffice, du simulateur et des laboratoires dans `src/bot_wumtaaba/static/`. FastAPI sert ces fichiers directement, par exemple depuis `src/bot_wumtaaba/dev_tts.py`. La maquette autonome réside dans `docs/maquette/index.html`.
- La CI utilise Node 22 pour exécuter les tests JavaScript avec `node --test`. L’image de service démarre Python via `bot_wumtaaba.server`. Voir `.github/workflows/ci.yml` et `Dockerfile`.

## Dépendances et construction

| Élément | Fonction et source |
|---|---|
| FastAPI ≥0.115, Uvicorn ≥0.30 | Serveur ASGI, routage, cycle de vie de l’application dans `src/bot_wumtaaba/main.py` et `src/bot_wumtaaba/server.py`. |
| HTTPX ≥0.28 | Client HTTP partagé pour les appels asynchrones aux services voix, WhatsApp et inférence dans `src/bot_wumtaaba/clients.py`, `src/bot_wumtaaba/burkimbia.py` et `src/bot_wumtaaba/runpod.py`. |
| Psycopg 3, distribution binary | Connexions et transactions PostgreSQL dans `src/bot_wumtaaba/store.py`. |
| Pydantic Settings ≥2.7 | Chargement et validation des réglages avec `Settings` dans `src/bot_wumtaaba/config.py`. |
| FFmpeg | Conversion des médias audio du service. L’image le fournit, la CI réutilise ce binaire pour les tests. Voir `Dockerfile`, `src/bot_wumtaaba/media.py`, `.github/workflows/ci.yml`. |
| Hatchling et uv | Construction du paquet Python depuis `src/`. `uv.lock` fige les versions. `Dockerfile` installe uv 0.13.4 et synchronise avec le verrou. |

Les bornes de compatibilité complètes figurent dans `pyproject.toml`. Les paquets de calcul utilisés pour les expériences SparkTTS ont leur propre environnement. Pour la synthèse locale, suivre `../inference_endpoints/mac/burkimbia_mac/speech.py`; la page du bot appelle ce service via le bridge dans `src/bot_wumtaaba/dev_tts.py`.

## Développement, tests et plateformes

- `just install` synchronise le groupe de développement. `just dev` prépare PostgreSQL avec Docker puis démarre le backoffice de développement sur le port 8000. Les commandes et points d’entrée figurent dans `justfile`, `scripts/bootstrap_dev.py` et `src/bot_wumtaaba/dev.py`.
- `just test` lance pytest ; pytest-asyncio utilise le mode automatique. Ruff cible Python 3.12 avec une largeur de 110. `just typecheck` invoque ty. Voir `pyproject.toml`, `justfile` et `tests/`.
- Le service distribué s’exécute en conteneur Linux sous un utilisateur dédié. PostgreSQL assure la persistance métier ; Tigris héberge les objets audio. L’inférence Mac a son propre cycle de vie. Voir `Dockerfile`, `fly.toml` et `docs/DEV_RUNTIME.md`.
- Pour retrouver les essais et corpus locaux du pilote, suivre `data/dev/tts-pilot/` et `src/bot_wumtaaba/dev_tts_pilot.py`. La base SQLite du pilote contient les révisions locales des extraits. La base du bot est définie dans `src/bot_wumtaaba/store.py`.
