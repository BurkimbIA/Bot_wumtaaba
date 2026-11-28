---
last_mapped_commit: af4adca4f588e40bc99431a0fb4252ef1402b220
---
# Conventions du dépôt

Périmètre du 28 novembre 2026. Les chemins sont relatifs à la racine de `Bot_wumtaaba`. La lecture inclut les modifications du répertoire de travail.

## Nommage et organisation

- Les modules et fonctions Python portent des noms anglais en `snake_case`, les classes en `PascalCase` et les constantes en capitales. Exemples dans `src/bot_wumtaaba/config.py`, `src/bot_wumtaaba/conversation.py` et `src/bot_wumtaaba/dev_tts_pilot.py`.
- Le préfixe `dev_` regroupe les outils locaux tels que `src/bot_wumtaaba/dev_simulator.py` et `src/bot_wumtaaba/dev_tts_pilot.py`. Vérifier leur montage dans `src/bot_wumtaaba/dev.py` avant d’ajouter une route au serveur.
- Les pages du pilote ont des fichiers HTML et JavaScript distincts. Associer le code interactif aux contrôles dans `src/bot_wumtaaba/static/tts-pilote.html` et `src/bot_wumtaaba/static/tts-pilote.js`.
- Les messages destinés aux usagers sont en français, avec du mooré là où l’exige le flux vocal. Conserver les caractères et les mots effectivement entendus dans les résultats. Exemples dans `src/bot_wumtaaba/dev_tts_pilot.py` et `src/bot_wumtaaba/agreement_voice.py`.

## Style et imports

- `pyproject.toml` cible Python 3.12 et configure Ruff avec une longueur de ligne de 110, des guillemets doubles et une indentation par espaces. Les règles de lint activées sont E4, E7, E9 et F.
- Lancer `just lint` pour vérifier, `just format` pour reformater le dépôt. Le hook Ruff de `.pre-commit-config.yaml` peut appliquer des corrections. Éviter d’étendre un changement local aux fichiers déjà modifiés.
- Les modules séparent habituellement bibliothèque standard, paquets tiers et imports internes relatifs. Les tests importent via le nom complet du paquet. Comparer `src/bot_wumtaaba/conversation.py` et `tests/test_agreement_voice.py`. Le tri des imports ne figure pas dans les règles Ruff de `pyproject.toml`.

## Fonctions et frontières

- Injecter les dépendances du parcours dans `Conversation` et conserver le couple état/réponses de `handle`. La méthode copie l’état d’entrée avant modification. Les fabriques de messages et le type `Draft` sont dans `src/bot_wumtaaba/domain.py`.
- Pour un groupe de routes du laboratoire, reprendre l’installation sur routeur injecté avec les contrôles d’autorisation et d’origine de `src/bot_wumtaaba/dev_tts_pilot.py`. Les fonctions de résolution du WAV, d’identification du clip et d’ouverture de la base y sont distinctes.
- Mettre la configuration de service dans `src/bot_wumtaaba/config.py`. Les secrets sont portés par `SecretStr`, les limites numériques par `Field`, et `validate_live` vérifie les paramètres du service réel.
- Pour un choix de modèle persistant, utiliser le catalogue et la validation de `src/bot_wumtaaba/model_selection.py`. `tests/test_model_selection.py` spécifie les combinaisons fournisseur/tâche acceptées et le comportement après réouverture.

## Erreurs, concurrence et journalisation

- Les routes de `src/bot_wumtaaba/dev_tts_pilot.py` traduisent les erreurs métier en statuts HTTP, par exemple 404 pour un WAV inconnu et 409 pour une révision concurrente. Conserver ces distinctions dans les clients.
- Les erreurs des échanges audio traversent l’interface `MediaError` de `src/bot_wumtaaba/clients.py`. Les clients et routes ont des responsabilités distinctes. Examiner leur contrat dans `tests/test_runpod.py`.
- Le logger de `src/bot_wumtaaba/main.py` utilise des événements nommés et des arguments structurés simples tels que le type d’exception ou le statut HTTP. Préserver cette sobriété pour les données de conversation et le contenu des accords.
- La clé de revue audio de `src/bot_wumtaaba/dev_tts_pilot.py` dépend de la source, de l’identifiant, du fichier, de la fenêtre et de l’empreinte disponible. Respecter cette identité en relançant une expérience.

## Documentation et livraison

- Documenter les règles métier et les raisons d’une contrainte au voisinage du code, comme dans `src/bot_wumtaaba/conversation.py` et les fixtures de `tests/conftest.py`. Le dépôt emploie des docstrings courtes en anglais ou en français.
- Pour les PR vers main touchant les chemins de code et de déploiement listés dans `.github/workflows/prcheck.yml`, le contrôle demande une modification de `CHANGELOG.md`.
