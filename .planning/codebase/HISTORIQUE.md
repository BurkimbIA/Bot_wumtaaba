# Wuumtaaba — des accords vocaux au pilote de synthèse mooré

## Périmètre de la relecture

Au 28 novembre 2026, la recherche dans l’historique local Codex a remonté 61 fils candidats, soit 510 messages utilisateurs sélectionnés par titre, dossier ou mots-clés, y compris des échanges périphériques et des forks. Les fichiers de sessions actives et archivées, les notes de projet et les résultats du laboratoire ont complété la recherche. Les chiffres décrivent le repérage, pas 61 expériences indépendantes. La synthèse conserve les décisions pertinentes ; une demande historique de déploiement ne prouve pas l’état actuel de la production.

| Fil retrouvé | Décision ou question | Conséquence pour la conception |
|---|---|---|
| « Rappeler le projet Wumtaaba », maquettes, puis « Situer l’avancement du MVP Wumtaaba » | Partir des accords oraux, permettre le suivi des paiements partiels et du solde. Josias relie l’application et le bot au même projet. | L’audio est un moyen de comprendre et restituer les accords. Tester les montants, dates, quantités et omissions qui changeraient leur sens. |
| « Teste l’application mobile wumtaaba », échanges sur l’avancement du MVP | L’entrée audio passe par WhatsApp ; l’application mobile donne accès aux données du parcours. | Le simulateur du bot, le tableau de bord web et l’émulateur Android correspondent à des points d’entrée distincts. [Architecture](ARCHITECTURE.md) |
| « Vérifier si Fly.io est serverless », comparaison des endpoints BurkimbIA | Demandes de contrôler les coûts et de vérifier sur de vrais appels si le modèle Mac répond. | Documenter la sélection du fournisseur et le modèle réellement invoqué, les dépendances à la disponibilité du Mac et le comportement en cas d’échec. [Intégrations](INTEGRATIONS.md) |
| Expériences Antigravity sur Charly, puis « Lancer l’application Android Wuntaba » | Comparaisons de transcriptions et traductions, vérification du prompt et de l’influence du contexte. Port 8000 choisi pour les essais ensemble. Neon Low retenu pour le coût. | Réutiliser les WAV, séparer traduction, transcription et synthèse. Garder la référence textuelle hors de l’appel de transcription ; conserver version, consigne et empreinte du fichier. |
| « Simule l’envoi d’annotations », puis pilote TTS | Retours humains sur des exemples réalistes. Les écoutes TTS portent sur les mêmes entrées et l’ordre des variantes varie. | Distinguer annotation de corpus, évaluation en aveugle et données ayant servi à entraîner le modèle. |
| Fil parallèle sur les prix en FCFA | Josias précise que l’unité monétaire dans Wuumtaaba est le FCFA. Il demande de vérifier ce que Neon reconnaît spontanément. | Inclure prix et quantités dans les phrases réservées. Distinguer une erreur de lecture, de reconnaissance et d’interprétation du montant. |

## Ce qui motive le pilote Neon + SparkTTS

1. **Point de départ technique.** L’extrait synthétique initialement vide sur le Mac a conduit à reprendre les réglages de V4. La correction de configuration et l’évaluation de l’accent correspondent à deux étapes différentes.
2. **Premier essai local.** Le V4 de BurkimbIA contient déjà une adaptation LoRA au mooré. Un second adaptateur expérimental a été entraîné sur huit extraits consécutifs de Charly, pour 60,06 secondes. Son effet s’entend sur certains énoncés. Ce seul locuteur et cet extrait d’entraînement donnent une base limitée pour la généralisation.
3. **Ce que disent les mesures.** Sur six phrases réservées, Neon compte 34 opérations sur 55 mots pour V4 et 24 pour V4 + LoRA. Sur « Tɩ bõe », le texte reconnu est exact avec LoRA alors que la finale mesurée descend de 6,08 demi-tons ; l’original monte de 7,79. Ces deux observations appellent des contrôles distincts du texte et du ton.
4. **Ce que dit Josias.** Le premier avis favorable à « B » appartenait à une paire précise. Lors de l’écoute suivante décodée, Josias préfère le LoRA sur « Tɩ bõe », V4 sur la devinette de Rachida, et vote « incertain » sur Charly. Il précise ensuite que l’audio de Charly lui paraît assez mauvais. L’incertitude du vote porte sur la préférence relative ; elle ne vaut pas approbation de la qualité des deux versions.
5. **Ce que l’on peut mesurer.** Sur dix comparaisons contrôlées, les mesures acoustiques ont retrouvé les sept perturbations dans les fenêtres déjà annotées et reconnu les trois témoins identiques. La localisation automatique et le jugement d’accent sur de nouvelles phrases restent à éprouver.
6. **Hypothèse suivante.** Donner à Neon Low des moyens d’action sur SparkTTS. Le moteur local actuel fournit une voix prédéfinie et des réglages d’échantillonnage fixes. L’intérêt du pilotage se mesurera en comparant V4 seul, une sélection par règles et une sélection pilotée par Neon, avec le même budget de candidats entre les deux sélections. Maintenir le texte à prononcer fixe. Commencer par l’intelligibilité sur Charly et le mouvement final sur « Tɩ bõe », puis tester sur des phrases inédites.

Les observations de cette section sont consultables sur le Mac dans le [rapport des mesures et votes](../../data/dev/tts-pilot/evaluation-v01/RESULTATS.md). Le dossier de données de développement est ignoré par Git ; la synthèse ci-dessus reste lisible depuis une autre copie du dépôt.

## Questions ouvertes pour la phase 1

- Une meilleure génération vient-elle du choix de référence, du simple échantillonnage ou d’une décision utile de Neon ?
- Laquelle des commandes exposées change réellement le débit, le placement de pause ou le contour de la syllabe visée ?
- Sur une phrase nouvelle sans lecture humaine disponible, quel retour peut-on fournir sans inventer un ton attendu ?
- Le gain se retrouve-t-il en écoute aveugle sur des phrases gardées de côté, à budget et temps de génération comparables ?
