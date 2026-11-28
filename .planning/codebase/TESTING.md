---
last_mapped_commit: af4adca4f588e40bc99431a0fb4252ef1402b220
---
# Tests et vérification

Cartographie du 28 novembre 2026. Les chemins partent de la racine de `Bot_wumtaaba`.

## Exécution

| Vérification | Commande | Définition |
|---|---|---|
| Installer le groupe de développement verrouillé | `just install` | `justfile`, `uv.lock` |
| Tests Python | `just test` | `justfile`, `pyproject.toml` |
| Tests du pilote de revue TTS | `uv run pytest -q tests/test_dev_tts_pilot.py` | `tests/test_dev_tts_pilot.py` |
| Interface administrateur, laboratoire et simulateur | `node --test tests/test_admin_shell.cjs tests/test_check_ui.cjs tests/test_simulator_ui.cjs` | Fichiers JS correspondants dans `tests/` |
| Analyse de style et de types | `just lint`, `just typecheck` | `justfile`, `pyproject.toml` |

Pytest 8 et pytest-asyncio sont déclarés dans `pyproject.toml`. La découverte part de `tests/`, le mode asyncio est automatique. Les tests utilisent les assertions natives et `pytest.raises`. Les tests JavaScript utilisent `node:test` et `node:assert/strict`.

## Isolation, données et fixtures

- Pour un test de persistance, demander `store` ou `make_store` à `tests/conftest.py`. Chaque test dispose d’un schéma PostgreSQL au nom aléatoire dans la base de test. Les connexions sont fermées et le schéma est supprimé au nettoyage. Utiliser une base de développement ou de test dédiée via `TEST_DATABASE_URL`.
- `make_store` permet de simuler la réouverture d’un même schéma. `tests/test_model_selection.py` vérifie ainsi qu’un changement de fournisseur conserve ses préférences.
- Pour un test qui écrit de l’audio, la fixture `media` de `tests/conftest.py` expose une réserve en mémoire. Pour les migrations historiques, les bases SQLite synthétiques et leur provenance figurent dans `tests/fixtures/README.md`.
- Pour le pilote TTS, `tests/test_dev_tts_pilot.py` injecte `tmp_path` via `monkeypatch`, écrit un manifeste minimal, crée les fichiers, puis rouvre l’application avec un second `TestClient` pour confirmer la persistance.

## Familles de tests

| Surface | Point d’entrée utile |
|---|---|
| Modèles métier, dialogues et accords partiels | `tests/test_domain.py`, `tests/test_conversation_v2.py`, `tests/test_partial_agreements.py` |
| Webhook et accès administrateur | `tests/test_webhook.py`, `tests/test_admin.py`, `tests/test_admin_annotations.py` |
| Portail, paiement, association mobile et rappels | `tests/test_portal.py`, `tests/test_payments_mobile.py`, `tests/test_reminders.py` |
| Stockage, objets et reprise des anciens formats | `tests/test_store_v2.py`, `tests/test_tigris.py`, `tests/test_audio_migration.py`, `tests/test_copy_volume.py` |
| Clients modèles, choix de fournisseur et modèles locaux | `tests/test_burkimbia.py`, `tests/test_carbon.py`, `tests/test_model_bridge.py`, `tests/test_model_selection.py`, `tests/test_runpod.py` |
| Voix, simulateur, essais et révisions | `tests/test_agreement_voice.py`, `tests/test_dev_simulator.py`, `tests/test_experiments.py`, `tests/test_dev_tts_pilot.py` |

## Assertions et doubles

- Simuler un transport HTTP avec `httpx.MockTransport` pour vérifier méthode, chemin, corps et nombre d’appels. `tests/test_runpod.py` valide une soumission suivie d’un sondage, et que la vérification de santé ne soumet aucun travail.
- Injecter des `AsyncMock` pour l’intelligence, WhatsApp ou le service vocal dans un scénario de conversation. `tests/test_agreement_voice.py` combine ces doubles avec un store de test.
- Tester les statuts HTTP et les effets persistés avec `fastapi.testclient.TestClient`. Le pilote vérifie authentification, origine, révision périmée, chemin de média et contenu exact du ZIP exporté dans `tests/test_dev_tts_pilot.py`.
- Les tests d’interface du simulateur chargent le script réel dans `node:vm` avec des doublures de DOM, de réseau et de lecture de fichier. `tests/test_simulator_ui.cjs` teste notamment la reprise après une réponse 410. L’enregistrement du micro et la lecture audio dans un navigateur demandent une vérification séparée.

## CI et portée des résultats

- `.github/workflows/ci.yml` démarre PostgreSQL 17, construit l’image et exécute les conversions de test avec le FFmpeg de cette image. Le job lance `just lint`, `just test` et deux suites Node explicites, administrateur et Check. Le simulateur JS peut être lancé avec la commande plus large ci-dessus.
- Aucun seuil chiffré de couverture n’est défini dans `pyproject.toml` ou imposé par `.github/workflows/ci.yml`. La recette de vérification des types se trouve dans `justfile`.
- Les tests du pilote vérifient des contrats HTTP et de revue. La qualité de prononciation du mooré demande les WAV réels, les fenêtres acoustiques et l’écoute à l’aveugle du lot local documenté dans `data/dev/tts-pilot/evaluation-v01/RESULTATS.md`. Garder distincts succès des tests logiciel, transcription par Neon et préférence humaine.
