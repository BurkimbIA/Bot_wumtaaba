---
last_mapped_commit: af4adca4f588e40bc99431a0fb4252ef1402b220
---
# Architecture de Wuumtaaba

Cartographie du 28 novembre 2026. Le périmètre est le répertoire de travail, y compris les modifications locales. Le commit en en-tête identifie la base Git.

## Vue système

```text
Meta → webhook FastAPI → inbox PostgreSQL → worker → conversation
                                             ↓           ↓
WhatsApp ← envoi HTTP ← outbox PostgreSQL ← réponses    médias et IA

Navigateur du Mac → FastAPI de développement → LocalBridge → inférence Mac
                           ↓
                 simulateur, tests et révision
```

La fabrique de production est `src/bot_wumtaaba/main.py`, la fabrique de développement `src/bot_wumtaaba/dev.py`. Elles partagent des briques métier et d’administration. Leurs services externes, données et worker ont des cycles de vie distincts.

## Composants et couches

| Composant | Responsabilité | Implémentation |
|---|---|---|
| Entrée HTTP | Vérifier le webhook, installer admin, mobile et passerelle Mac | `src/bot_wumtaaba/main.py` |
| Traitement des messages | Charger la session, exécuter la transition, écrire les réponses et traiter l’envoi | `src/bot_wumtaaba/main.py`, fonction `process_once` |
| Portail conversationnel | Distribuer les messages entre services et parcours d’accord | `src/bot_wumtaaba/portal.py`, `src/bot_wumtaaba/conversation.py` |
| Métier | Représenter réponses et accords, gérer paiements et rappels | `src/bot_wumtaaba/domain.py`, `src/bot_wumtaaba/payments.py`, `src/bot_wumtaaba/reminders.py` |
| Voix | Préparer un résumé parlé, vérifier les montants et encoder les médias WhatsApp | `src/bot_wumtaaba/agreement_voice.py`, `src/bot_wumtaaba/media.py` |
| Inférence | Résoudre fournisseur et modèle par tâche, transmettre traduction, transcription, synthèse ou chat | `src/bot_wumtaaba/burkimbia.py`, `src/bot_wumtaaba/model_selection.py`, `src/bot_wumtaaba/model_bridge.py` |
| Stockage | Gérer les transactions PostgreSQL et l’archivage audio Tigris | `src/bot_wumtaaba/store.py`, `src/bot_wumtaaba/tigris.py` |
| Administration et annotation | Monter les routeurs, authentifier les opérateurs, servir les vues et conserver les annotations | `src/bot_wumtaaba/admin.py`, `src/bot_wumtaaba/admin_annotations.py`, `src/bot_wumtaaba/annotation_store.py` |
| Applications clientes | Fournir sessions, synthèses, clients et accords via l’API mobile | `src/bot_wumtaaba/mobile.py` |

## Parcours d’un message

1. Le webhook contrôle la signature HMAC du corps et sélectionne le numéro Meta configuré. Il conserve les champs nécessaires aux messages et traite les statuts de livraison dans `src/bot_wumtaaba/main.py`.
2. Le worker réclame un élément de l’inbox et charge la session de l’expéditeur via `src/bot_wumtaaba/store.py`. Il appelle `PortalConversation.handle` pour produire le nouvel état, les réponses et, le cas échéant, l’accord.
3. Le parcours vocal appelle les clients IA et média via `src/bot_wumtaaba/conversation.py`, `src/bot_wumtaaba/portal.py` et `src/bot_wumtaaba/burkimbia.py`. L’accès Meta est encapsulé dans `src/bot_wumtaaba/clients.py`.
4. `finish_inbox` conserve le résultat de la transition. Le worker réclame ensuite un message de l’outbox et enregistre son identifiant distant après l’envoi. Les rappels passent par une vérification d’autorisation juste avant l’émission dans `src/bot_wumtaaba/main.py`.

## Laboratoire et pilote TTS

- `src/bot_wumtaaba/dev.py` vérifie la base locale, installe `LocalMedia` et `LocalBridge`, et borne le serveur aux hôtes de boucle locale. Son endpoint de santé indique que le worker WhatsApp est désactivé.
- Le simulateur `src/bot_wumtaaba/dev_simulator.py` instancie un magasin, des médias et un transport WhatsApp en mémoire. Il fait passer les entrées par la conversation et l’inférence configurée. Un test de dialogue peut ainsi exercer le métier sans contacter un destinataire WhatsApp.
- La page `/admin/tts` installée via `src/bot_wumtaaba/dev_tts.py` accepte du texte mooré, soumet une requête `/tts` au bridge et vérifie le conteneur WAV. Le routeur et sa page de révision sont installés dans l’environnement de développement via `src/bot_wumtaaba/admin.py`.
- `src/bot_wumtaaba/dev_tts_pilot.py` relie manifeste, WAV, révisions et export. Le laboratoire comparatif possède aussi ses propres fichiers locaux dans `data/dev/tts-pilot/evaluation-v01/`. Sa page d’écoute et ses scripts peuvent être ouverts ou lancés séparément.
- Le moteur qui synthétise effectivement le son est dans le projet voisin `../inference_endpoints/mac/burkimbia_mac/speech.py`. La sélection des modèles côté bot et la génération audio côté Mac sont des points de modification différents.

## Contraintes, état et gestion des erreurs

- Le serveur démarre un processus Uvicorn et un worker asynchrone. Une future de `ModelBridge` et le bail d’un job appartiennent au processus actif. Les choix de modèle sont persistés en base. Voir `src/bot_wumtaaba/server.py`, `src/bot_wumtaaba/main.py` et `src/bot_wumtaaba/model_bridge.py`.
- Le démarrage récupère les travaux et purge les données selon la rétention. Le worker peut demander un arrêt propre après inactivité, en tenant compte des requêtes et travaux en attente. Voir `src/bot_wumtaaba/main.py`.
- Une erreur 429 de Meta peut être réessayée. Après un envoi au résultat ambigu, le statut devient `uncertain` pour éviter un doublon. Les erreurs génériques d’inbox suivent un nombre limité de tentatives. Voir `src/bot_wumtaaba/main.py`.
- Pour ajouter une expérience TTS, réutiliser les contrôles d’autorisation et d’origine de `src/bot_wumtaaba/dev_tts.py`. Pour toucher au comportement d’une conversation réelle, vérifier les tests de webhook, de conversation et de transport dans `tests/`.
