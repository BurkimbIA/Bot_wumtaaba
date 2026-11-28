---
phase: 01-pilote-neon-sparktts
verified: 2026-11-28T13:19:39Z
status: passed
score: 5/5
overrides_applied: 0
---

# Vérification du pilote Neon Low et SparkTTS

**Résultat.** Le laboratoire de développement propose les deux originaux et six sorties retenues. Les quatre critères d’acceptation de la feuille de route et les cinq exigences de phase sont vérifiés. Le vote d’accent appartient à Josias et ne fait pas partie du verdict technique.

| Exigence | Statut | Preuve contrôlée |
|---|---|---|
| PIL-01 · commandes et effet sur le son | Vérifiée | Le contrôleur valide le protocole, la référence, la graine et l’emplacement. Le skill installé correspond à la source partagée. Le témoin hors campagne, à graine 2811 et texte identique, donne 1,60 s avec la référence féminine et 1,18 s avec la masculine. Les empreintes des deux WAV correspondent aux reçus. |
| PIL-02 · campagne équitable | Vérifiée | Audit sur le manifeste réel. Pour chaque extrait, un emplacement V4, trois emplacements par règles et trois par Neon, avec le même catalogue et les mêmes graines admissibles. Chaque sélection pointe sur un WAV lisible dont l’empreinte correspond à sa mesure. |
| PIL-03 · transcription indépendante | Vérifiée | Le client transcrit le WAV isolé avant que le script ne compare le texte attendu. Deux mesures d’originaux et quatorze mesures de candidats sont disponibles. L’audit relève 10 appels ASR, six lectures de cache et zéro erreur ASR. |
| PIL-04 · prosodie et témoins | Vérifiée | Les dix lignes de calibration correspondent aux dix étiquettes attendues, dont trois témoins intacts. Les tests synthétiques valident le sens des mouvements et l’abstention. Sur les deux extraits de campagne, les six sorties retenues ont une distance tonale de sélection indéterminée. Les fenêtres et mesures descriptives restent consultables. |
| PIL-05 · écoute et vote | Vérifiée | Affectation persistante par extrait, URL audio opaque, protection des routes et export décodé après clôture. Test de non-divulgation avant le premier vote, après un vote et après les deux votes avant clôture. Essai Chrome isolé à 375 et 1 100 px, sauvegarde et rechargement. |

## Chaîne vérifiée

Le skill lu par Antigravity émet une action JSON bornée. La synthèse locale produit un WAV et son reçu. Le runner transmet le WAV au module de mesure, rassemble les candidats et écrit le manifeste d’écoute après audit. Le serveur de développement lit ce manifeste et garde la clé de décodage et les votes dans SQLite. Les navigateurs reçoivent les pistes anonymes, puis les mesures après clôture. Le laboratoire réel sur le port 8000 a servi les huit pistes, dont les réponses partielles HTTP 206 ; les résultats et l’export sont restés fermés pendant l’écoute.

## Vérifications reproductibles

- `uv run python scripts/pilote_tts_campagne.py audit` confirme 14 générations comptabilisées, 8 formes d’onde distinctes, 6 retenues et 8 appels de pilotage vérifiés. La répétition de formes d’onde est compatible avec les mêmes références et graines entre bras.
- Tests ciblés du vérificateur sur les scripts Spark, ASR/acoustique, campagne et routes d’écoute. Onze tests ont réussi. La suite du dépôt avec PostgreSQL local a également réussi durant l’intégration.
- Traces et relevés conservés sous `data/dev/tts-pilot/neon-sparktts/phase-01`. Les sommes des temps observés sont de 183,32 s pour la synthèse, 161,67 s pour le pilotage et 129,81 s pour l’ASR. Le prix facturé reste inconnu.

## Portée

Les contrôles disponibles pilotent le choix de référence et de graine. Le vote humain départagera les sorties des deux cas d’étude. La généralisation sur d’autres phrases est prévue en phase 2. Aucun résultat de préférence ou de supériorité acoustique n’est imputé au pilote à ce stade.
