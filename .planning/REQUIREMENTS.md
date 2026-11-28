# Exigences du pilote mooré

## Pilote en développement

- [x] **PIL-01** — Depuis Antigravity, Neon Low peut déclencher sur le Mac une synthèse SparkTTS V4 pour un texte immuable avec des commandes bornées. La trace associe réglages, référence vocale, modèle et fichier obtenu ; un rejet de commande ou une dépendance indisponible apparaît dans le résultat.
- [x] **PIL-02** — Josias peut comparer sur Charly-05 et « Tɩ bõe » une lecture V4 seule, la sortie retenue par des règles fixées avant l'essai parmi trois candidats et la sortie retenue par le pilotage Neon Low parmi trois candidats. Les deux sélections disposent du même budget de génération et des mêmes leviers autorisés ; chaque sortie reste reliée à ses candidats et à son choix.
- [x] **PIL-03** — Chaque original et chaque synthèse peuvent être transcrits à l'aveugle par Neon Low dans un contexte indépendant. Le rapport compare la transcription au texte relu et conserve empreinte audio, modèle, consigne, cache, nombre d'appels et temps observé. Une relance identique réutilise les résultats valides.
- [x] **PIL-04** — Pour une paire alignée, Josias peut lire la direction et l'amplitude de la hauteur sur la finale, les durées et pauses pertinentes avec les fenêtres mesurées. La mesure indique l'incertitude en cas de correspondance ou de voisement douteux. Chaque contrôle acoustique retenu est confronté à un témoin et à une modification connue.
- [x] **PIL-05** — Dans le laboratoire de développement, Josias peut écouter l'original et les lectures anonymisées, réécouter un passage, voter ou indiquer une préférence indéterminée et consigner un commentaire. Les votes conservés peuvent être décodés et rapprochés des mesures après l'écoute.

## Généralisation et décision

- [ ] **GEN-01** — Josias peut réappliquer le protocole figé sur des phrases mooré validées et réservées à l'évaluation, comprenant prix en FCFA, quantités et dates. Le résultat distingue les erreurs potentiellement liées à Neon, les mots critiques et les cas sans référence humaine.
- [ ] **GEN-02** — Josias dispose d'une décision motivée sur l'intérêt du pilotage Neon, fondée sur les votes recueillis, la fidélité, la prosodie, la latence et les appels. Les résultats indécis et les cas de régression restent visibles.

## Traceability — affectation aux phases

| Exigence | Phase | État |
|---|---|---|
| PIL-01 | Phase 1 | Complete |
| PIL-02 | Phase 1 | Complete |
| PIL-03 | Phase 1 | Complete |
| PIL-04 | Phase 1 | Complete |
| PIL-05 | Phase 1 | Complete |
| GEN-01 | Phase 2 | Pending |
| GEN-02 | Phase 2 | Pending |

Le périmètre approuvé couvre le laboratoire local. Une publication en production ou un nouvel entraînement demanderaient une décision ultérieure.
