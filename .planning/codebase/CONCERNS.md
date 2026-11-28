# Points de vigilance du dépôt

Relevé du 28 novembre 2026 sur la copie de travail.

## Dette technique et frontières des services

- Le laboratoire de synthèse utilise le pont d’inférence depuis `src/bot_wumtaaba/dev_tts.py`. La route accepte un texte de 1 à 512 caractères et transmet un modèle et une option de clonage fixes. Un contrôle de la graine, d’une référence vocale ou de la prosodie doit traverser toute la chaîne, jusqu’au moteur dans `../inference_endpoints/mac/burkimbia_mac/speech.py`. Une instruction ajoutée au prompt de Neon ne suffit pas à modifier ces paramètres.
- Le stockage de production est PostgreSQL dans `src/bot_wumtaaba/store.py`. Le laboratoire conserve séparément les révisions du pilote via SQLite dans `src/bot_wumtaaba/dev_tts_pilot.py`. Associer export, identifiant de clip et version du corpus avant de comparer deux séries.

## Conditions de panne connues

- Le simulateur conserve ses sessions dans un dictionnaire propre au processus, et les expire après une heure d’inactivité. Après redémarrage ou expiration, la recherche de session retourne HTTP 410 dans `src/bot_wumtaaba/dev_simulator.py`. Les observations à conserver doivent être enregistrées avant le renouvellement de session. Vérifier cette transition dans `tests/test_dev_simulator.py` et `tests/test_simulator_ui.cjs`.
- La route de synthèse vérifie le conteneur RIFF/WAVE dans `src/bot_wumtaaba/dev_tts.py`. Une sortie silencieuse peut posséder cet en-tête. Pour une modification du moteur, mesurer aussi le niveau et la durée du signal produit.

## Données, accès et exploitation

- `fly.toml` configure une rétention à zéro et `src/bot_wumtaaba/store.py` désactive la purge temporelle pour cette valeur. Pour établir la rétention effective d'une instance, vérifier sa configuration et le périmètre de la purge avant de communiquer une durée.
- `src/bot_wumtaaba/dev_tts.py` vérifie l’accès admin et l’origine sur le POST de synthèse. Conserver ces contrôles pour les nouvelles routes de génération et d’annotation. Les WAV et les votes du pilote vivent sous `data/dev/tts-pilot/`, ignoré par Git. Un clone neuf exige de provisionner ces fichiers séparément.

## Performance et capacité

- `src/bot_wumtaaba/store.py` utilise une connexion PostgreSQL synchrone par instance de Store, protégée par un verrou réentrant. Mesurer l’attente sous charge avant d’augmenter la concurrence des tâches audio ou des appels de stockage.
- `src/bot_wumtaaba/carbon.py` lance le client Antigravity avec un délai maximal. Pour les essais Neon/ASR, distinguer le temps d’attente, les erreurs de fournisseur et la qualité du WAV dans les résultats ; un échec de lecture ne produit aucun score exploitable.
- `fly.toml` autorise zéro instance au repos. Le processus pilote son arrêt une fois les files vidées. Une tâche TTS intégrée au bot devrait participer à ce suivi, couvert pour les files actuelles par `tests/test_scale_to_zero.py`.

## Couverture et interprétation des essais

- `tests/test_dev_tts_pilot.py` couvre le flux de révision. La qualité perçue relève des écoutes appariées de `data/dev/tts-pilot/evaluation-v01/RESULTATS.md`. Sur les deux questions hors adaptation, chaque modèle obtient une préférence ; le vote Charly reste incertain.
- L’étalonnage de `data/dev/tts-pilot/evaluation-v01/calibration/RAPPORT.md` utilise des fenêtres déjà annotées. Dans les nouvelles synthèses, confirmer l'alignement du son visé avant de qualifier une voyelle, une pause ou un mouvement tonal.
- `data/dev/tts-pilot/evaluation-v01/neon/resultats.md` montre que Neon commet aussi des erreurs sur l’original humain. Présenter la retranscription de l’original à côté des synthèses et conserver la distinction entre les mesures lexicales et les votes d’accent.
