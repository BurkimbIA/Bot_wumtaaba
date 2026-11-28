---
phase: 01-pilote-neon-sparktts
plan: "01"
subsystem: audio
tags: [sparktts, antigravity, moore]
requires: []
provides: [catalog, generate, inspect, choisir, retenir]
affects: [01-03]
tech-stack:
  added: []
  patterns: [action JSON validée, reçu audio atomique]
key-files:
  created: [scripts/pilote_tts_spark.py, tests/test_pilote_tts_spark.py, "~/ai-hub/skills/piloter-sparktts-moore/SKILL.md"]
  modified: []
key-decisions:
  - "Une session AGY lit le skill installé dans un espace isolé et produit une décision structurée ; le contrôleur local lance le moteur V4."
requirements-completed: [PIL-01]
duration: 4min
completed: 2026-11-28
---

# Phase 01, plan 01 — pilotage réel de SparkTTS sur Mac

Neon Low a lu le skill partagé et choisi la voix female et la graine 2811 pour « Tɩ bõe ». Le moteur V4 a produit un WAV mono PCM16 de 1,60 s à 16 kHz et −25,29 dBFS RMS. Son empreinte est `fbc4a8620f05c2f0453310b93537c52f7565120d371607aa5c35c66c946a101d`. La trace `agy-spark/q1/choisir-1.json` et le reçu `spark/q1/neon/1/receipt.json` sont conservés sous `data/dev/tts-pilot/smoke-neon-01/`.

Un témoin technique sur le même texte et la même graine, avec la référence male, donne 1,18 s et −22,94 dBFS RMS ; l'empreinte est `e3a6e5464ecc4a71eb864d8c750ad335dc4ac204d3373a66b2c9877ecd08e914`. Ce changement mesure l'effet du choix de référence. L'essai comparatif et les préférences d'accent relèvent du plan 01-03.

## Vérifications

- Ruff et quatre tests ciblés réussis : référence et graine reçues par le moteur, cache, entrée sortie hors budget, confinement des chemins, silence, conflits d'emplacement et actions structurées interdites.
- Les reçus vérifiés par `inspect` correspondent aux WAV réellement retournés. Le premier appel AGY a révélé une erreur dans la lecture de l'événement du hook ; le correctif utilise la clé documentée dans le client local existant. Le nouvel appel confirme `read_file` sur le skill, le modèle `gemini-4-neon-low` et la réussite du tour.
- Le skill a été installé par `~/ai-hub/install.sh --skills` et son identité a été vérifiée dans le chemin de découverte Antigravity. Le contrôleur copie ce skill installé dans un espace de lecture isolé pour chaque décision.

## Commits

- Bot_wumtaaba `56c114e` — commandes de synthèse bornées.
- ai-hub `ca2d877` — distribution du skill.
- Bot_wumtaaba `6214368` — décisions Neon validées et traçables.

## Self-Check: PASSED

Les deux fichiers du dépôt, le skill installé, les deux reçus et les trois commits ont été contrôlés sur le Mac.
