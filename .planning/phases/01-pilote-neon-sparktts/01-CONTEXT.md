# Phase 1 — Pilote Neon Low et SparkTTS

## Décisions de Josias
Travailler en dev sur le Mac et utiliser Neon Low via Antigravity pour maîtriser le quota. Tester le pilotage de SparkTTS par un skill. Garder le texte à prononcer fixe, demander une transcription indépendante, combiner mesures acoustiques et écoute en aveugle. Les comparaisons de modèles portent sur les mêmes entrées. Conserver les conclusions partielles et les échecs.

## Proposition de comparaison retenue pour la planification
Comparer V4 seul à une sélection par règles et à une sélection pilotée par Neon. Accorder trois candidats aux deux sélections et journaliser les appels. Charly-05 fournit un essai d’intelligibilité ; « Tɩ bõe » un essai de contour final avec référence humaine. Les décisions et annotations antérieures sont dans [l’historique](../../codebase/HISTORIQUE.md). La comparaison sur des phrases réservées sera l’étape suivante.

## Latitude de mise en œuvre
Choisir le format des commandes et des manifestes à partir du code existant. Toute commande d’édition locale doit avoir un effet mesurable et préserver le contenu prononcé. Les seuils perceptifs restent expérimentaux. Un résultat sans gain est recevable si l’expérience est complète et reproductible.
