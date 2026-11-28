---
phase: 01-pilote-neon-sparktts
plan: "02"
subsystem: audio
tags: [neon-low, asr, praat, mfcc, dtw]
requires: []
provides: [transcription indépendante, cache traçable, mesures de rythme et de ton]
affects: [01-03]
tech-stack:
  added: []
  patterns: [cache par empreinte, verrou par WAV, alignement acoustique avec abstention]
key-files:
  created: [scripts/pilote_tts_mesures.py, tests/test_pilote_tts_mesures.py]
  modified: []
key-decisions:
  - "Conserver la consigne et le WAV seuls dans la session ASR."
  - "Réserver la distance de hauteur aux passages suffisamment voisés et aux alignements stables."
requirements-completed: [PIL-03, PIL-04]
completed: 2026-11-28
---

# Phase 1, plan 02 — Mesure des mots et de la prosodie

Le laboratoire dispose d'une commande ASR et d'une commande acoustique indépendantes. Le code calcule les erreurs de mots et caractères après transcription, avec normalisation Unicode préservant les distinctions du mooré.

| Tâche | Commit | Vérification |
|---|---|---|
| Transcription isolée et cache | `aa2f33c` | Deux tests, dont deux demandes concurrentes pour le même WAV, échec AGY et silence numérique |
| Alignement et incertitude | `7438941` | Un test sur signaux synthétiques, trois réglages d'alignement et calibration locale rejouée |

Le cache dépend du contenu du WAV, du modèle et de l'implémentation de la consigne. Chaque appel consigne le nombre de tentatives, la latence, la réutilisation éventuelle et l'erreur. Le coût monétaire demeure inconnu quand AGY ne donne aucun tarif.

## Calibration rejouée

Analyse de hauteur toutes les 5 ms, plage de 65 à 420 Hz, sur les fenêtres annotées. Le script historique de calibration et les dix observations détaillées sont conservés dans `data/dev/tts-pilot/evaluation-v01/calibration/` sur le Mac. Les dix clés correspondent aux mesures ci-dessous.

| Lot | Observations |
|---|---|
| Charly C01–C04 | Noyau voisé de 235 à 135 ms ; pause déplacée de 900 ms ; témoin intact ; dispersion finale de 5,63 à 0,10 demi-ton |
| Question 1 C01–C03 | Témoin intact ; finale aplatie à −0,17 demi-ton ; finale inversée à −8,02 |
| Question 2 C01–C03 | Finale inversée à +2,46 demi-tons ; finale aplatie à 0,00 ; témoin intact |

Le nouvel évaluateur retrouve sur le WAV V4 existant de « Tɩ bõe » un mouvement final de −10,05 demi-tons pour une référence à +7,79, soit un écart de 17,84. L'alignement est proposé par DTW sur MFCC. Les comparaisons trop faiblement voisées ou instables rendent une distance de sélection nulle au sens JSON (`null`). Sur Charly-05, les frontières lexicales du passage de synthèse restent incertaines et les silences sont descriptifs.

## Exécution

- ASR dans l'environnement du bot avec `uv run python scripts/pilote_tts_mesures.py asr --help`.
- Acoustique dans l'environnement scientifique local avec `uv run --offline --with praat-parselmouth --with scipy python scripts/pilote_tts_mesures.py acoustique --help`.
- Tests avec `uv run pytest -q tests/test_pilote_tts_mesures.py`.

Le client AGY du laboratoire est une dépendance du poste de développement. Le plan 01-03 effectue les appels ASR de la campagne et rassemble les mesures de l'original et des candidats.

## Self-Check: PASSED

Les deux fichiers sont présents, les commits existent et les trois tests ciblés passent. Les données d'écoute locales restent hors Git.
