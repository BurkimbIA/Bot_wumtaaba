---
phase: "01"
slug: pilote-neon-sparktts
status: draft
shadcn_initialized: false
preset: none
created: 2026-11-28
---

# Écoute à l’aveugle dans le laboratoire

## Système visuel

Réutiliser le shell admin, son indicateur DEV, sa navigation et les lecteurs audio natifs du pilote sur le port 8000. Le contrat couvre PIL-05 et l’affichage des résultats PIL-03/04. Sources de décision : DESIGN.md, 01-CONTEXT.md, REQUIREMENTS.md, static/tts-pilote.css.

| Élément | Contrat |
|---|---|
| Outils et registre | HTML, CSS et JavaScript natifs. Police système. Aucun composant de registre ni bibliothèque d’icônes. |
| Espacement | 4 px pour les libellés, 8 px entre commandes, 16 px dans les cartes, 24 px entre sections, 32 px entre extraits. Cibles d’action de 44 px. |
| Typographie des ajouts | Texte 16 px/1,5 et aides 14 px/1,5, graisse 400. Intertitres 20 px et titre 28 px, graisse 600 et interligne 1,2. |
| Couleurs | Fond clair du laboratoire (60 %), cartes blanches et surfaces secondaires #f2f5f0 (30 %), vert #215b48 pour enregistrer le vote, liens et focus (10 %). États accompagnés de texte. |

## Écouter et voter

- Afficher le titre de l’extrait puis le lecteur « Original » et les lecteurs « A », « B », « C ». Attribuer les lettres dans un ordre aléatoire propre à l’extrait, stable au rechargement pour la même campagne et la même écoute. Conserver l’affectation côté serveur. Avant dépouillement, les URL des pistes, le DOM, les réponses JSON, les noms de fichiers et les libellés accessibles utilisent des identifiants opaques.
- Lancer une piste met la précédente en pause. Chaque piste permet de choisir les bornes « Début (s) » et « Fin (s) », puis « Réécouter le passage » et « Arrêter la boucle ». Valider les bornes dans la durée de cette piste. Les durées des lectures peuvent différer.
- Grouper les radios sous « Quelle lecture préfères-tu ? » avec A, B, C, « Équivalentes » et « Incertain ». Champ facultatif « Mot ou passage qui a motivé ton choix ». Le bouton principal est « Enregistrer mon vote ». Garder le choix et le commentaire saisis si la sauvegarde échoue.
- Après confirmation de la sauvegarde, afficher « Vote enregistré ». Après la clôture des écoutes de la campagne, « Voir les résultats » révèle les conditions, les transcriptions, les mesures avec leurs fenêtres et incertitudes, ainsi que l’export des votes. Garder les identités, classements, scores et noms de modèles masqués pendant toute l’écoute.

## États et accessibilité

| Situation | Texte et action |
|---|---|
| Chargement | « Chargement des lectures… » dans une région de statut discrète. |
| Aucun essai | « Aucun essai disponible. » avec un lien vers le laboratoire TTS. |
| Audio manquant | « Lecture indisponible. Réessayer » pour la piste concernée. Indiquer que la comparaison est incomplète. |
| Bornes invalides | « Choisis une fin après le début, dans la durée de cette piste. » |
| Sauvegarde en échec | « Vote non enregistré. Réessayer » et conserver la saisie. |
| Export | « Exporter les votes » après clôture. Aucune suppression prévue sur cet écran. |

Sous 700 px, empiler les pistes. Utiliser fieldset/legend, libellés associés, focus visible, contrôles audio natifs et navigation complète au clavier. Associer les erreurs au contrôle concerné. Vérifier à 375 px et sur bureau que les quatre pistes restent identifiables au lecteur d’écran, que le vote est retrouvable après rechargement et que la révélation affiche l’affectation correspondant au vote sauvegardé.
