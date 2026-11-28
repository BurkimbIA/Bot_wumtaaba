---
phase: 01-pilote-neon-sparktts
plan: "03"
subsystem: laboratoire audio
tags: [sparktts, antigravity, neon-low, écoute]
requires: [01-01, 01-02]
provides: [campagne reproductible, écoute aveugle, export après clôture]
affects: [phase-02]
tech-stack:
  added: []
  patterns: [manifeste immuable, reprise par empreinte, dépouillement côté serveur]
key-files:
  created: [scripts/pilote_tts_campagne.py, tests/test_pilote_tts_campagne.py, tests/test_dev_tts_ecoute.py]
key-decisions:
  - "Chaque sélection utilise ses propres emplacements et dispose du même catalogue de trois voix et de trois graines."
  - "Une synthèse identique entre bras est conservée. L’audit compte les générations et les WAV distincts."
  - "Une fenêtre peu fiable exclut le mouvement tonal du départage."
requirements-completed: [PIL-02, PIL-05]
completed: 2026-11-28
---

# Phase 1, plan 03 — Comparaison en développement

Les deux phrases disposent chacune d’une référence humaine et de trois pistes sélectionnées. Le laboratoire permet l’écoute à l’aveugle, la sauvegarde des votes et le dépouillement après clôture. [Accéder à l’écoute sur le Mac](http://127.0.0.1:8000/admin/tts/ecoute)

## Résultats techniques

| Indicateur | Mesure |
|---|---:|
| Générations SparkTTS exécutées | 14 |
| WAV synthétiques de contenu distinct | 8 |
| Pistes retenues | 6 |
| Décisions vérifiées de Neon Low, après lecture du skill | 8 |
| Transcriptions Neon Low effectives (originaux compris) | 10 |
| Réutilisations ASR par empreinte | 6 |
| Erreurs ASR | 0 |
| Temps cumulé de synthèse | 183,32 s |
| Temps cumulé de pilotage | 161,67 s |
| Temps cumulé d’ASR, accès cache inclus | 129,81 s |

Le tarif monétaire n’est pas disponible. Sur Charly, les trois conditions conservent un WER de 11 opérations sur 13 mots. Le choix de Neon passe de 15 à 14 opérations sur 46 caractères par rapport à V4 seul. Pour « Tɩ bõe », les trois conditions sélectionnent un fichier de contenu identique ; la transcription est exacte, l’alignement du mouvement tonal reste incertain. Cette campagne démontre le fonctionnement du pilotage. Le gain perceptif reste à établir. Aucun vote de Josias n’a été créé par le runner.

## Preuves et reprise

Les manifestes `protocol.json` et `spark.json` dans `data/dev/tts-pilot/neon-sparktts/phase-01/` conservent textes, empreintes, références, graines et politiques. Les décisions de pilotage et lectures du skill sont dans `agy-spark/`, les WAV et reçus dans `spark/`, les mesures dans `metrics/`. `listening.json` contient les sélections privées ; la page n’en révèle le décodage qu’après clôture.

Depuis la racine du bot, `uv run python scripts/pilote_tts_campagne.py audit` vérifie les deux originaux, les quatorze relations entre texte, action, WAV et ASR ainsi que les décisions de sélection. Une relance réelle a réutilisé les quatorze reçus et conservé les totaux d’appels. Pour les tests déterministes, exécuter `uv run pytest -q tests/test_pilote_tts_campagne.py tests/test_dev_tts_ecoute.py tests/test_dev_tts_pilot.py`.

## Commits

- `bd9b422` — protocole figé, exécution, reprise et vérification des sélections.
- `ef97250` — comptage des WAV distincts, du temps et des appels.
- `1492298` — intégration de l’écoute comparative dans le laboratoire.
- `f44cdb4` — échecs bornés, état incomplet et tests de régression.

## Self-Check: PASSED

Les 14 WAV, les 8 décisions et les six sélections sont vérifiés par l’audit et les commits des tâches existent. Les tests d’interface emploient une campagne technique isolée pour la clôture.
