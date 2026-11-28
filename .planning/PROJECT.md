# Wuumtaaba — pilote de synthèse vocale en mooré

## Produit et valeur

Wuumtaaba aide à formaliser et suivre des accords oraux. Le bot WhatsApp et l’application mobile font partie du même produit. Pour une confirmation vocale, un locuteur doit comprendre les termes de l’accord et trouver sa lecture naturelle, notamment pour les quantités, les prix en FCFA et les dates.

## Acquis

- Le laboratoire du bot sur le port 8000 permet de travailler en développement sur des audios et leurs transcriptions.
- Le moteur SparkTTS V4 local et son adaptateur expérimental ont produit des synthèses comparables à texte fixé.
- La première campagne dispose d’originaux humains, de transcriptions indépendantes, de mesures de hauteur et de durée et de votes à l’aveugle. [Historique et limites](codebase/HISTORIQUE.md)

## Objectifs actifs

- [ ] Donner à Neon Low, dans Antigravity, des commandes de synthèse dont les effets sont vérifiables sur le signal.
- [ ] Comparer sur une même entrée V4 seul, une sélection par règles et un pilotage par Neon. Allouer le même nombre de candidats aux deux sélections.
- [ ] Contrôler séparément fidélité des mots, tons et rythme. Permettre une écoute aveugle avec annotation du passage décisif.
- [ ] Vérifier sur des phrases réservées si un résultat favorable se reproduit au-delà des cas de développement.

## Contraintes et décisions

| Décision | Motif | Statut |
|---|---|---|
| Premier pilote sur le Mac en développement | Réécoute rapide sur le laboratoire déjà utilisé | Retenu |
| Utiliser Neon Low | Préserver les quotas et bénéficier de la retranscription en mooré | Retenu |
| Charly pour l’intelligibilité et « Tɩ bõe » pour le mouvement final | Les échecs observés sont différents et mesurables | Retenu comme point de départ |
| Élargir la commande de synthèse et éventuellement retoucher une portion alignée | Une consigne de ton doit produire un changement audible et localisable | Hypothèse à tester |
| Retenir un nouveau réglage global | Les écoutes existantes donnent des préférences différentes selon la phrase | À décider après l’essai |

L’entraînement d’un nouveau modèle et la mise en production relèvent d’une décision ultérieure. Les fichiers d’essai restent dans l’environnement de développement.

## Évolution

À chaque campagne, relier les mesures, votes et cas d’échec à la décision prise ; conserver les phrases d’évaluation séparées des exemples de réglage. Revoir les objectifs à chaque fin de phase.

*Initialisé le 28 novembre 2026 après la cartographie du dépôt et de l’historique accessible.*
