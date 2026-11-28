# Wuumtaaba — feuille de route du pilote TTS

## Phases

- [x] **Phase 1: Pilote Neon SparkTTS** — comparer les trois méthodes sur deux cas de développement avec audio, mesures et écoute. (completed 2026-11-28)
- [ ] **Phase 2: Généralisation sur phrases réservées** — décider si le gain se maintient sur des accords oraux inédits.

## Phase Details

### Phase 1: Pilote Neon SparkTTS

**Goal**: Josias peut essayer le pilotage de SparkTTS par Neon Low dans le laboratoire local et comparer ses sorties à V4 et à une sélection par règles.
**Depends on**: Aucune.
**Requirements**: PIL-01, PIL-02, PIL-03, PIL-04, PIL-05
**Success Criteria** (what must be TRUE):

1. Depuis Antigravity, une commande obtient un WAV de V4 sur le Mac et une trace qui relie le réglage demandé au fichier. Les contrôles acoustiques retenus montrent un effet vérifiable sur des cas étalonnés.
2. Pour chacun des deux textes exacts, Charly-05 et « Tɩ bõe », Josias retrouve la lecture V4 seule et les deux sorties sélectionnées. Chaque sélection dispose de trois candidats et le manifeste rend visibles ses choix, ses réglages et son coût.
3. Josias peut confronter les textes reconnus chez Charly et dans les synthèses. Sur « Tɩ bõe », il peut vérifier le mouvement final dans les fenêtres alignées. Le rapport indique les passages incertains et le résultat des témoins.
4. Dans le laboratoire sur le port 8000, Josias peut écouter à l'aveugle, isoler un passage et conserver son vote avec un commentaire. Le dépouillement retrouve la condition et ses mesures. Une relance du même essai récupère les résultats valides.

**Plans**: 3 plans vérifiés.

- [x] [01-01 · Commandes SparkTTS depuis Antigravity](phases/01-pilote-neon-sparktts/01-01-PLAN.md)
- [x] [01-02 · Transcription indépendante et mesures acoustiques](phases/01-pilote-neon-sparktts/01-02-PLAN.md)
- [x] [01-03 · Campagne comparative et écoute en aveugle](phases/01-pilote-neon-sparktts/01-03-PLAN.md)
**UI hint**: yes

### Phase 2: Généralisation sur phrases réservées

**Goal**: Josias peut décider si le pilotage par Neon mérite d'être retenu sur des confirmations d'accords inédites.
**Depends on**: Phase 1.
**Requirements**: GEN-01, GEN-02
**Success Criteria** (what must be TRUE):

1. Un lot de phrases validées et écartées du réglage contient des prix en FCFA, des dates et des quantités. Son inventaire et le protocole sont figés avant la campagne.
2. Pour chaque phrase, les trois conditions sont comparables. Les mots critiques, votes, durées, appels et limites des références figurent dans le résultat consultable.
3. Le rapport final relie gains et régressions à des phrases précises, y compris les votes incertains. Il consigne la décision de retenir le pilotage, de le réviser ou de conserver le fonctionnement actuel.

**Plans**: À définir après le pilote.

## Progress

| Phase | Plans terminés | État | Date de fin |
|---|---|---|---|
| 1. Pilote Neon SparkTTS | 3/3 | Complete    | 2026-11-28 |
| 2. Généralisation sur phrases réservées | 0 | À planifier après écoute | — |
