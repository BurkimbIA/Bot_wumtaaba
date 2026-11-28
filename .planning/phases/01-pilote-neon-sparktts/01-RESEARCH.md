# Recherche de phase 1 — Pilotage de SparkTTS par Neon Low

## User Constraints

## Décisions de Josias
Travailler en dev sur le Mac et utiliser Neon Low via Antigravity pour maîtriser le quota. Tester le pilotage de SparkTTS par un skill. Garder le texte à prononcer fixe, demander une transcription indépendante, combiner mesures acoustiques et écoute en aveugle. Les comparaisons de modèles portent sur les mêmes entrées. Conserver les conclusions partielles et les échecs.

## Proposition de comparaison retenue pour la planification
Comparer V4 seul à une sélection par règles et à une sélection pilotée par Neon. Accorder trois candidats aux deux sélections et journaliser les appels. Charly-05 fournit un essai d’intelligibilité ; « Tɩ bõe » un essai de contour final avec référence humaine. Les décisions et annotations antérieures sont dans [l’historique](../../codebase/HISTORIQUE.md). La comparaison sur des phrases réservées sera l’étape suivante.

## Latitude de mise en œuvre
Choisir le format des commandes et des manifestes à partir du code existant. Toute commande d’édition locale doit avoir un effet mesurable et préserver le contenu prononcé. Les seuils perceptifs restent expérimentaux. Un résultat sans gain est recevable si l’expérience est complète et reproductible.

[VERIFIED: 01-CONTEXT.md, 28 novembre 2026]

## Résumé

Le premier livrable utile est une campagne reproductible sur deux phrases. Conserver un point de comparaison V4 inchangé et donner aux deux politiques de sélection les mêmes moyens d’action. Mesurer l’intelligibilité sur Charly-05 et l’intonation finale sur « Tɩ bõe ». L’infrastructure existe en partie dans les dépôts voisins et dans les données locales ignorées par Git. [VERIFIED: .planning/PROJECT.md, .planning/codebase/HISTORIQUE.md, data/dev/tts-pilot/evaluation-v01/RESULTATS.md]

## Standard Stack et points d’entrée

| Responsabilité | Point d’intégration vérifié | Conséquence pour la phase |
|---|---|---|
| Entrée laboratoire | Les routes dev de `src/bot_wumtaaba/dev_tts.py` appellent `authorized`, `same_origin` et `model_bridge.submit("/tts", ...)`. `dev_tts_pilot.py` propose écoute, révision et export. | Garder le parcours historique utilisable. Présenter les expériences sous une route distincte du laboratoire en cas d’intégration web. [VERIFIED: dev_tts.py:15-56, dev_tts_pilot.py:54-116] |
| Moteur | Le serveur Mac possède une route `/api/v1/tts`. Le moteur charge les références vocales prédéfinies et appelle `model.inference` avec une température de 0,8. | Tester les contrôles dans une interface de développement séparée ; garder les valeurs par défaut des clients existants. [VERIFIED: ../inference_endpoints/mac/burkimbia_mac/api.py:240, speech.py:109-140] |
| Transcription indépendante | Le client vérifie le modèle, le répertoire de travail et la lecture du fichier. Le pilote fixe explicitement `carbon.NEON_LOW` malgré le nom historique du module. | Réserver au transcripteur un espace contenant uniquement le WAV. [VERIFIED: src/bot_wumtaaba/carbon.py:17-18,74-134,189 ; evaluation-v01/neon/evaluer.py:14,78-94] |
| Acoustique et votes | Le pilote existant aligne les fenêtres par DTW, estime F0 et conserve les votes d’écoute. | Réutiliser calculs et témoins, préserver l’association secrète entre votes et variantes. [VERIFIED: evaluation-v01/acoustique/mesurer.py:14-66 ; evaluation-v01/RESULTATS.md] |

## Architecture Patterns

Chemin proposé pour le skill : phrase verrouillée → demande structurée à Neon → validation locale du choix de référence et de graine → génération SparkTTS → transcription indépendante et mesures → sélection → export en aveugle. Assigner au moteur Mac la réalisation du signal, au pilote la limite de trois générations et au laboratoire la collecte du vote. Conserver une branche « données insuffisantes » pour un quota épuisé ou une frontière de syllabe incertaine. [VERIFIED: exigences et latitude dans 01-CONTEXT.md]

**Comparaison.** Pour isoler la valeur du *choix* de Neon, fournir aux deux sélecteurs les trois mêmes WAV, les mêmes métriques autorisées et les mêmes références. Pour étudier aussi la valeur de *génération guidée*, employer deux bras de trois candidats chacun avec mêmes contrôles admissibles, même banque de références et même budget ; documenter que le résultat cumule alors choix de paramètres et sélection. Fixer avant écoute le mode testé, la règle de classement et la graine de base V4 ; consigner l’ordre A/B indépendamment par extrait, les échecs et les appels réellement consommés. [VERIFIED: comparaison prescrite dans 01-CONTEXT.md ; modalités proposées pour le plan]

## Don't Hand-Roll et code de référence

Réexploiter le contrôle de lecture d’Antigravity, les règles de normalisation Unicode et le cache WAV/modèle/consigne. L’appel existant `await carbon.transcribe(raw, "moore", model=carbon.NEON_LOW)` évite la transmission du texte attendu au transcripteur. Vérifier la présence des ressources locales dès la préparation sur une nouvelle machine, et versionner le code nécessaire aux expériences indépendamment des WAV. [VERIFIED: evaluation-v01/neon/evaluer.py:73-94 ; .planning/codebase/HISTORIQUE.md]

## Common Pitfalls

- Un WER correct peut masquer une inversion tonale. V4 + LoRA retranscrit exactement « Tɩ bõe » alors que la fenêtre mesurée descend de 6,08 demi-tons contre une montée humaine de 7,79. Exiger un résultat par dimension. [VERIFIED: evaluation-v01/RESULTATS.md]
- La transcription humaine de Charly-05 a repris la proposition de Neon et cet extrait appartenait à l’entraînement LoRA. Utiliser cette paire pour le diagnostic et documenter le rôle de l’évaluateur. [VERIFIED: evaluation-v01/RESULTATS.md]
- Une consigne en langage naturel ne garantit pas une variation locale de F0. La commande du moteur amont expose notamment hauteur et débit ; l’interface locale actuelle passe une voix de référence et des réglages fixes. La précision syllabique doit être prouvée sur un segment avant utilisation comme critère de succès. [CITED: https://sparkaudio.github.io/spark-tts/] [VERIFIED: ../inference_endpoints/mac/burkimbia_mac/speech.py:109-140]

## État des travaux et incertitudes

AgentSteerTTS recherche des exemples acoustiques, synthétise avec des commandes apprises et utilise une correction en boucle. Les résultats soutiennent l’intérêt d’une recherche de références et d’une étape de retour, sans fournir une validation en mooré ou sur nos modules. **Confiance élevée** sur le mécanisme décrit ; l’amélioration de Neon avec SparkTTS reste une hypothèse expérimentale. [CITED: https://proceedings.mlr.press/v306/kang26p.html]

## Environnement, sécurité et vérification

- `agy` 1.5.19, `uv` 0.13.8 et l’interpréteur du moteur Mac sont présents. Le quota Neon et la disponibilité de la synthèse doivent être mesurés au lancement de la campagne. [VERIFIED: agy --version, uv --version, ../inference_endpoints/mac/.venv/bin/python]
- Conserver les contrôles existants de session, d’origine et de validation des entrées du laboratoire. Résoudre des identifiants de référence en fichiers autorisés du manifeste ; réserver la table de correspondance côté serveur jusqu’au vote. [VERIFIED: src/bot_wumtaaba/dev_tts*.py ; 01-CONTEXT.md]
- Rejouer les tests étroits `uv run pytest -q tests/test_carbon.py tests/test_dev_tts_pilot.py` ; ajouter les régressions spécifiques aux budgets, à la reprise, à la fuite de la référence et à l’effet acoustique du contrôle. L’évaluation finale de l’accent requiert une écoute humaine. [VERIFIED: tests/test_carbon.py, tests/test_dev_tts_pilot.py, 01-CONTEXT.md]

