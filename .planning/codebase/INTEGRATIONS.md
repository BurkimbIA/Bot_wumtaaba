---
last_mapped_commit: af4adca4f588e40bc99431a0fb4252ef1402b220
---
# Intégrations de Wuumtaaba

Cartographie du 28 novembre 2026. Les chemins se lisent depuis la racine de `Bot_wumtaaba`. Les fournisseurs décrits sont implémentés dans la copie de travail. Le fournisseur actif d’une instance dépend de sa configuration persistée.

## Services et échanges

| Service | Usage et frontière de code |
|---|---|
| WhatsApp Cloud API / Meta Graph | Vérification du webhook, réception des messages et statuts dans `src/bot_wumtaaba/main.py`. Le client HTTPX émet les réponses et récupère les médias via `src/bot_wumtaaba/clients.py`. Les rappels s’appuient sur `src/bot_wumtaaba/reminders.py` et `docs/reminder_template.json`. |
| API Gemini | Le client `Intelligence` appelle `generateContent` pour les tâches configurées. Les modèles de transcription, d’extraction et de voix française sont définis dans `src/bot_wumtaaba/config.py` et utilisés dans `src/bot_wumtaaba/clients.py`. |
| API BurkimbIA | Le client métier relaie traduction, transcription et TTS sur `/translate`, `/transcribe` et `/tts` ; l’extraction locale peut utiliser `/chat`. Voir `src/bot_wumtaaba/burkimbia.py` et `docs/BURKIMBIA.md`. |
| RunPod Serverless | Le client `src/bot_wumtaaba/runpod.py` pilote les jobs de l’endpoint configuré et leur délai maximal. La sélection par tâche et fournisseur se lit dans `src/bot_wumtaaba/model_selection.py` et `src/bot_wumtaaba/model_bridge.py`. |
| Mac BurkimbIA | Le bridge expose des jobs que le Mac vient récupérer puis renseigner. Les routes `/internal/mac/jobs` et `/internal/mac/jobs/{identifier}` se trouvent dans `src/bot_wumtaaba/model_bridge.py`; leur authentification utilise la clé configurée par `src/bot_wumtaaba/config.py`. Le démarrage de développement installe son propre `LocalBridge` dans `src/bot_wumtaaba/dev.py`. |
| Antigravity | Pour les identifiants de modèles AGY reconnus, le chemin de développement appelle la CLI `agy`, utilise un répertoire temporaire par requête et vérifie la réponse. Les appels implémentés sont transcription et traduction. Voir `src/bot_wumtaaba/carbon.py` et `src/bot_wumtaaba/dev.py`. |
| SparkTTS | Le laboratoire authentifié envoie au bridge le texte mooré, le modèle logique `bia-tts-v1` et `voice_cloning=False`, puis vérifie le conteneur WAV. La requête et la limite de 512 caractères figurent dans `src/bot_wumtaaba/dev_tts.py`. Le moteur de synthèse Mac appartient au dépôt voisin `../inference_endpoints/mac/burkimbia_mac/speech.py`. |
| Application mobile | Le serveur expose la session d’appairage, les clients et les accords sous `/mobile/v1` dans `src/bot_wumtaaba/mobile.py`. Le rapprochement avec la conversation WhatsApp passe par les opérations de pairage de ce module. |

## Persistance et fichiers

- PostgreSQL stocke l’état conversationnel, les accords et files durables dans `src/bot_wumtaaba/store.py`. Les annotations et expériences utilisent `src/bot_wumtaaba/annotation_store.py` et `src/bot_wumtaaba/experiments.py`. Les migrations versionnées résident dans `migrations/`.
- La production décrite dans `Dockerfile` utilise Supabase pour les métadonnées et Tigris pour l’audio privé. Le client S3 signé du bot se trouve dans `src/bot_wumtaaba/tigris.py`. Pour les essais locaux, suivre l’isolation décrite par `scripts/dev_database.py` et `docs/DEV_DATABASE.md`.
- Les avis de révision des clips Charly utilisent la base SQLite locale du pilote. Le format d’export et les routes sont dans `src/bot_wumtaaba/dev_tts_pilot.py`. Les votes A/B du pilote acoustique disposent de leur propre export dans `data/dev/tts-pilot/evaluation-v01/`.

## Authentification et paramètres

- Le callback Meta valide le jeton de vérification pour le GET et la signature de la requête POST. Les réglages de `src/bot_wumtaaba/config.py` regroupent authentification WhatsApp, secret d’application, identifiant du téléphone et expéditeurs autorisés. Voir `src/bot_wumtaaba/main.py` et `docs/SETUP_META.md`.
- Le backoffice utilise un cookie de session HttpOnly, SameSite strict, limité à `/admin`. La persistance et l’expiration sont gérées par `src/bot_wumtaaba/admin.py`, `src/bot_wumtaaba/store.py` et `migrations/0002_persistent_admin_sessions.sql`. Les routes du laboratoire TTS vérifient session et origine dans `src/bot_wumtaaba/dev_tts.py`.
- Les paramètres sont déclarés dans `src/bot_wumtaaba/config.py` : base et schéma PostgreSQL, fournisseur BurkimbIA, clé Gemini, endpoints RunPod, bucket et accès S3, clé du bridge Mac. Consulter les noms dans le code ; les valeurs d’accès restent dans la configuration privée de l’environnement.

## Exploitation et livraison

- `GET /healthz` est défini dans `src/bot_wumtaaba/main.py`. Les journaux de processus sont consultables selon la cible de lancement décrite dans `docs/DEV_RUNTIME.md` et `docs/DEPLOY_FLY.md`.
- `.github/workflows/ci.yml` construit l’image, démarre PostgreSQL 17 pour les tests, exerce l’audio avec FFmpeg de l’image et teste les interfaces avec Node. Le job de déploiement Fly dépend des tests et des événements de branche configurés dans ce fichier. La définition de l’application se trouve dans `fly.toml`.
