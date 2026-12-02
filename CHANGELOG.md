# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Unreleased

### Changed
- Accueil WhatsApp : Wuumtaaba présente BurkimbIA et propose un essai sans coordonnées. La demande de contact explique que le nom suffit et que le numéro permet au commerçant d’envoyer une copie avec l’accord du client. Le vocal mooré précise que le nom suffit et que le numéro peut être ajouté avec l’accord du client.
- Parcours mooré : plus de vocal d’accueil après le choix de la langue, une courte consigne écrite suffit. La consigne « nom et numéro du client » est enregistrée par une voix humaine en mooré.

### Changed
- Plus aucune mention de BurkimbIA côté utilisateur : accueil WhatsApp, aide, titre de transcription et messages d’erreur (aussi affichés dans l’application mobile).

### Added
- Attente visible des vocaux WhatsApp : dès réception, le message passe en « lu » et les trois points « en train d’écrire » restent affichés, relancés toutes les 20 s, jusqu’à la réponse. Pas de message écrit d’accusé. Le traitement continue si Meta refuse.
- Option « Gemini 4 Carbon (Medium) · API Gemini, sans le Mac » dans le sélecteur WhatsApp du back-office, pour la transcription et la traduction mooré, appelée directement depuis Fly avec la règle des 5 F CFA.
- API mobile 0.8 : l’application peut enregistrer un accord à partir d’un vocal (français ou mooré, même chaîne que WhatsApp), d’un récit écrit ou de champs saisis, et le mettre à jour (versement, date, prix, numéro) avec un aperçu avant/après. Même extraction, même enregistrement, mêmes rappels et même journal d’audit que WhatsApp ; un message prêt pour le client est renvoyé. Identifiant d’opération fourni par l’appareil pour rejouer sans doublon.
- Rappel d’échéance au commerçant (la veille et le jour, 9 h) indépendant du consentement du client, avec un bouton « Rappeler le client » qui ouvre sa discussion avec le rappel déjà écrit et le montant à jour. Hors fenêtre de 24 h, le rappel passe par le modèle Meta `MERCHANT_REMINDER_TEMPLATE_NAME` et l’adresse signée `/rappel/<jeton>`. Le bot n’écrit au client qu’après son ACCEPTER, comme avant.
- Mise à jour d’un accord enregistré depuis sa fiche (« ✏️ Mettre à jour »), par vocal ou message, en français et en mooré : versement reçu, nouvelle date, prix, objet ou numéro. Aperçu « avant → après » à confirmer ; versement ajouté au registre, échéances et rappels recalculés, ancienne version gardée dans le journal d’audit. Un message adapté (paiement reçu, reste, accord réglé ou modifié) est prêt à envoyer au client. Les versements s’affichent dans la fiche, qui n’a plus de bouton « Versements ».
- Le parcours WhatsApp accepte le nom et le numéro en une étape, affiche les accords par nom de famille et détaille les échéances et leurs rappels. Le parcours mooré utilise des consignes audio préenregistrées.
- Choix persistant de Carbon Low ou Neon Low pour la transcription et la traduction du bot WhatsApp en mooré depuis le back-office. Carbon Low est aussi disponible dans le simulateur.
- Neon Low via Antigravity sur le Mac connecté pour la transcription des vocaux mooré et leur traduction en français, avec sélection indépendante des deux modèles dans le simulateur.
- Simulateur WhatsApp accessible aux administrateurs en dev et en production, avec conversations, accords et audios de test isolés du carnet réel.
- CI/CD avec tests PostgreSQL et JavaScript, vérification du contrat des migrations et migration Fly avant publication sur `main`. Les secrets de la base de production restent sur Fly.io.
- Backoffice commun dev/prod avec navigation partagée, annotations administrateur et environnement local isolé basé sur le schéma réel de production.

- Dedicated WhatsApp annotation routing for assigned A/B examples, ratings and optional corrections; task sources, assignments, response snapshots and idempotent events are stored in Postgres with RLS, and source audio is verified in private Tigris storage before registration.
- Read-only planning and explicit import of the two annotation previews already sent, plus a review document describing task choices and the production persistence checks.

### Changed

- Gemini résume les éléments clés même sans vente détaillée et signale les traductions incertaines. Le numéro client est demandé simplement et ajouté directement au brouillon ; les accords partiels restent confirmables sans numéro. La mention de note personnelle non confirmée est retirée des résumés écrits et vocaux.

- La session administrateur passe de huit heures à 30 jours et persiste en base lors des arrêts/redémarrages Fly.io. La déconnexion et le changement du code administrateur la révoquent.

- All bot audio (agreements, annotation sources and admin experiments) uses private Tigris `burkimbia-store`, with Supabase retaining database records and object references. A read-only/explicit-apply migration verifies existing audio without deleting its source.

- Les accords partiels peuvent être résumés et confirmés avec les informations connues, sans relances successives pour les champs absents.

- WhatsApp opens Wuumtaaba directly; the space selector and standalone BurkimbIA services are removed. Existing agreement drafts and Mooré model integrations are preserved; old portal buttons return to the carnet.

- Postgres connections retain exact floating-point timestamp readback even when the server defaults `extra_float_digits` to zero.

- Data moves from SQLite on the Fly volume to Postgres on Supabase (bia-backend's project, schema `wuumtaaba`); voice notes move to the private Supabase Storage bucket `wuumtaaba-media`. New settings: `DATABASE_URL`, `DATABASE_SCHEMA`, `SUPABASE_URL`, `SUPABASE_API_KEY`, `MEDIA_BUCKET`. `DATABASE_PATH` and `MEDIA_DIRECTORY` are gone.
- The Fly machine has no volume and scales to zero: the bot exits by itself after `IDLE_SHUTDOWN_SECONDS` with empty queues, and the next request starts it again. A daily `pg_cron` call wakes it at 09:00 for reminders.
- The container runs as the `bot` user from the start; `scripts/container_start.py` is gone.
- The project follows the BurkimbIA Python layout: `pyproject.toml` built with hatchling, dependencies locked in `uv.lock`, a `justfile`, prek hooks. `requirements.lock` is gone.

### Added
- Accès direct RunPod pour la transcription cloud de Wumtaaba Check, sans quota de la plateforme BurkimbIA ; traduction cloud retirée (NLLB absent, Mistral et Tengsoaba exclus).
- Wumtaaba Check dans le backoffice authentifié : tests audio privés sur Supabase (`experiments` et Storage), choix des modèles indépendant du bot, écoute et résultats remplacés à chaque analyse.

- The Mac connector can wait in Supabase (table `mac_link`) instead of polling Fly: it writes its presence there and polls Fly only while a job waits, so the machine stops when idle. A connector that still polls Fly keeps working and keeps the machine on.
- `scripts/copy_volume_to_supabase.py` restores a complete SQLite 0.7 snapshot, including payments and mobile sessions. An explicit `--replace-snapshot` restores updates and deletions atomically; schema drift, missing/corrupt audio and differing readback fail closed.

### Fixed

- A slow Supabase write no longer eats a Mac job's deadline: the bot writes `wanted_until` before the job's clock starts. On main, a 10 ms test deadline expired during that write and the job vanished before the connector could take it.

### Security

- Row level security is on for every table of the bot's schema. The bot owns the tables and bypasses it; the policy `mac_connector` keeps the Mac connector's role on its `mac_link` row. `anon`, `authenticated` and `service_role` already had no access to the schema: this guards the day it is exposed to the Data API.
- `search_fold` runs with an empty `search_path`, as Supabase's advisor asks: it only calls Postgres built-ins.

### Intégration de la version 0.7

- Conservation des paiements partiels, sessions mobiles et accords vocaux français/mooré sur Postgres et stockage privé.
- Restauration transactionnelle complète des snapshots SQLite 0.7, vérification des valeurs et refus de schéma inconnu.
- Déploiement Fly limité à une instance et procédure de bascule avec suspension des écritures.

## v0.5.0 - 2026-10-16

### Added

- BurkimbIA services in the WhatsApp menu (translation, Mooré transcription, speech synthesis) and the admin switch between the Mac connector and the RunPod cloud.
- Read-only admin dashboard for agreements, conversations and reminders.
- Durable interaction history, private audio archive and consent-based reminders.
