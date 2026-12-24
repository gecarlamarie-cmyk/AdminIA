# 02 — Analyse fonctionnelle

> **Statut du document** : Figé (`J0`) — aligné sur l'état du socle `L1.8`
> **Version** : 1.1.0
> **Date** : 24 décembre 2026
> **État du développement** : Socle technique `L1` implémenté (`L1.1`–`L1.8`, en attente de validation finale de `L1`) ; lots métier `L2`–`L7` non démarrés

---

## 1. Acteurs du système

| Acteur | Type | Rôle |
|--------|------|------|
| **Utilisateur** | Humain (principal) | Pilote AdminIA, importe ses documents, configure le fournisseur IA et le compte Google, valide ou refuse les propositions sensibles |
| **Orchestrateur / Agents** | Système interne | Analyse les demandes, consulte les sources autorisées en lecture, produit des propositions structurées |
| **Moteur de rappels** | Système déterministe | Surveille les échéances SQLite indépendamment de l'IA et émet des notifications locales |
| **Google Gmail / Calendar API** | Externe (lecture seule) | Fournit les emails et événements du compte Google autorisé |
| **Fournisseur IA configurable** | Externe ou local | Traite les prompts assemblés et retourne du texte ou des propositions structurées conformes à un schéma |

---

## 2. Cas d'utilisation principaux (CU)

### CU-01 — Discuter avec l'assistant et poser une question contextuelle
- **Préconditions** : Backend local démarré ; fournisseur IA configuré (pour les réponses en langage naturel).
- **Scénario nominal** :
  1. L'utilisateur saisit une demande dans l'interface conversationnelle (ex. « Quels emails importants ai-je reçus hier et ai-je du temps libre demain matin ? »).
  2. Le backend crée une `mission` et persiste le message utilisateur.
  3. L'orchestrateur détermine les capacités requises (`gmail.read`, `calendar.read`).
  4. Le contrôleur de permissions vérifie que chaque capacité est autorisée pour le MVP.
  5. Les agents Gmail et Calendar récupèrent les données en lecture seule, normalisent et balisent les contenus externes comme données non fiables.
  6. L'orchestrateur appelle le fournisseur IA avec un contexte borné et contrôlé par le budget.
  7. L'assistant renvoie une réponse citant explicitement les sources consultées.
  8. La mission passe au statut `completed` et l'exécution est journalisée.
- **Scénarios alternatifs** :
  - *Compte Google non connecté* : réponse claire indiquant la source manquante sans bloquer la conversation.
  - *Fournisseur IA indisponible ou budget dépassé* : statut `failed` ou `budget_exceeded`, message explicite, données locales toujours accessibles.
  - *Instruction malveillante détectée dans un email* : traitée comme donnée brute ; aucune exécution non autorisée.

### CU-02 — Gérer ses tâches personnelles (manuellement)
- **Préconditions** : Backend local démarré (aucun fournisseur IA ni Internet requis).
- **Scénario nominal** :
  1. L'utilisateur crée, édite, filtre, priorise ou termine une tâche.
  2. Le backend valide les données (Pydantic), vérifie les transitions de statut autorisées et persiste dans SQLite.
  3. Un événement d'audit minimal est enregistré.
- **Règles métier** :
  - Statuts valides : `todo`, `in_progress`, `done`, `archived`, `cancelled`.
  - Une tâche peut être liée optionnellement à une source (email, événement calendrier, document, mission).
  - Un rappel interne peut être attaché à une tâche.

### CU-03 — Programmer et recevoir un rappel local
- **Préconditions** : Aucune dépendance IA ni réseau requise.
- **Scénario nominal** :
  1. L'utilisateur crée un rappel (titre, date/heure avec fuseau horaire, tâche liée optionnelle).
  2. Le moteur de rappels persiste l'échéance en UTC dans SQLite.
  3. À l'échéance, le moteur acquiert atomiquement le rappel (`due` → notification émise avec `idempotency_key`), sans appel au LLM.
  4. La notification locale apparaît (in-app + système OS si disponible).
  5. L'utilisateur peut **acquitter** (`acknowledged`) ou **reporter** (`snoozed` + nouvelle date).
- **Cas particulier — machine éteinte à l'heure prévue** :
  - Au prochain démarrage, le moteur identifie les rappels échus non acquittés, les passe à `missed` (ou `due` selon la fenêtre de grâce) et envoie **une seule notification groupée ou individuelle** marquée « En retard ».

### CU-04 — Préparer l'organisation quotidienne (Briefing)
- **Préconditions** : Backend local démarré.
- **Scénario nominal** :
  1. L'utilisateur déclenche « Briefing du jour » (ou déclenchement local configuré).
  2. Le module d'organisation collecte de façon déterministe :
     - les événements Google Calendar du jour (si connecté),
     - les emails récents ou non lus sur une fenêtre bornée (si connecté),
     - les tâches dues/en retard/prioritaires,
     - les rappels dus ou manqués,
     - les documents récemment importés non encore traités.
  3. Si un fournisseur IA est configuré et dans le budget, une synthèse priorisée et des propositions structurées (ex. créer 2 tâches, ajouter 1 rappel) sont produites.
  4. Les propositions d'action sont placées en attente de validation humaine (`approval_requests`), **jamais exécutées automatiquement**.
- **Mode dégradé (sans IA)** : le briefing reste affiché sous forme de sections factuelles déterministes (agenda, tâches, rappels, emails récents).

### CU-05 — Importer et analyser un document local
- **Préconditions** : Fichier local fourni par l'utilisateur dans un format supporté et sous la limite de taille configurée.
- **Scénario nominal** :
  1. L'utilisateur sélectionne un fichier (PDF natif, TXT, Markdown, DOCX).
  2. Le backend vérifie la taille, l'extension ET le type MIME réel, calcule l'empreinte SHA-256 (détection de doublon) et copie le fichier sous un nom UUID dans le coffre documentaire local.
  3. Le parseur extrait le texte brut (avec limites mémoire et timeout) et l'indexe dans SQLite FTS5.
  4. Si l'utilisateur demande une analyse IA, l'orchestrateur résume le contenu et propose éventuellement des métadonnées (tags, résumé, échéances détectées) ou des tâches/rappels à créer via validation humaine.
- **Scénarios d'erreur** :
  - *Fichier corrompu / protégé par mot de passe / type non autorisé* : rejet propre avec message clair ; aucun fichier orphelin laissé sur disque.
  - *PDF scanné sans couche texte* : statut `extraction_empty`, information explicite à l'utilisateur (OCR hors MVP par défaut, cf. H-05).
  - *Doublon SHA-256* : notification de doublon et lien vers le document existant.

### CU-06 — Valider ou refuser une proposition IA
- **Préconditions** : Au moins une demande `approval_requests` au statut `pending`.
- **Scénario nominal** :
  1. L'utilisateur ouvre la file de validations (ou la carte intégrée dans le fil de conversation).
  2. L'interface affiche : l'action cible, la justification, la source précise (extrait cité), les paramètres structurés exacts et la date d'expiration.
  3. L'utilisateur choisit :
     - **Approuver** : le backend vérifie que la demande est toujours `pending`, non expirée, que le hash du payload correspond, vérifie à nouveau la permission applicative, exécute l'action de manière idempotente et journalise l'exécution.
     - **Modifier puis approuver** : les paramètres édités sont revalidés strictement côté backend (impossible d'élargir le type d'action ou la permission) avant exécution.
     - **Refuser** : statut `rejected`, aucune exécution, trace conservée.
- **Invariant de sécurité** : une décision humaine ne peut **jamais** outrepasser une interdiction applicative (ex. même si un payload contenait `gmail.send`, le backend le refuse).

### CU-07 — Consulter l'historique des missions et exécutions
- **Scénario nominal** :
  1. L'utilisateur accède à la vue « Historique ».
  2. Il filtre par période, statut, agent ou texte.
  3. Pour une mission sélectionnée, il inspecte la chronologie complète : demande initiale → plan → appels d'outils (en lecture) → propositions IA → décisions de validation → exécutions effectives → consommation de jetons / coût estimé.

### CU-08 — Configurer le fournisseur IA et les limites de coût
- **Scénario nominal** :
  1. L'utilisateur sélectionne un type de fournisseur (API cloud ou serveur local), le modèle, et définit les plafonds (jetons/mission, budget quotidien estimé).
  2. Si une clé API est requise, elle est enregistrée via l'interface dédiée vers le coffre de secrets local (jamais relue en clair ni affichée intégralement après saisie).
  3. L'utilisateur lance un test de connectivité.
  4. Les paramètres non sensibles sont persistés dans SQLite.

### CU-09 — Connecter ou déconnecter le compte Google (lecture seule)
- **Scénario nominal** :
  1. L'utilisateur initie la connexion Google (OAuth 2.0 Desktop + PKCE) — cf. [10 — Connecteurs Google](./10_CONNECTEURS_GOOGLE.md).
  2. Les seuls scopes demandés sont `gmail.readonly` et `calendar.readonly`.
  3. Le backend vérifie les scopes effectivement accordés avant d'activer les connecteurs.
  4. À tout moment, l'utilisateur peut révoquer localement la connexion (suppression des jetons locaux + révocation auprès de Google si en ligne).

---

## 3. Règles métier transverses

| ID | Règle métier |
|----|--------------|
| **RM-01** | **Unicité du compte Google** : un seul compte Google actif peut être lié dans le MVP. Toute tentative d'en lier un second exige la déconnexion préalable. |
| **RM-02** | **Lecture seule externe** : toute action sur Gmail ou Google Calendar dans le MVP est strictement de nature consultative (`GET` / `list` / `search`). |
| **RM-03** | **Validation obligatoire des effets de bord suggérés par l'IA** : lorsqu'une création/modification de tâche, de rappel ou de tag découle d'une proposition IA (et non d'un formulaire saisi directement par l'utilisateur), elle passe par une demande de validation humaine. |
| **RM-04** | **Expiration des validations** : une demande de validation en attente expire après un délai configurable (défaut recommandé : 24 h) et n'est plus exécutable sans régénération. |
| **RM-05** | **Conservation des sources** : une synthèse IA issue d'emails, d'agenda ou de documents conserve les références (identifiants locaux/externes) pour permettre la vérification humaine. |
| **RM-06** | **Déconnexion gracieuse de l'IA** : aucun flux métier déterministe (tâches, rappels, notifications, consultation documentaire, historique) ne doit échouer parce que le fournisseur IA est absent ou hors budget. |
| **RM-07** | **Horodatage standardisé** : toutes les dates/heures persistées sont stockées en UTC ISO-8601 avec conservation du fuseau horaire IANA de l'utilisateur pour l'affichage et les rappels locaux. |
| **RM-08** | **Idempotence des rappels et actions validées** : une notification ou une approbation exécutée ne doit jamais produire un doublon en cas de clic répété ou de redémarrage. |

---

## 4. États et transitions clés

### 4.1 Cycle de vie d'une mission
`queued` → `running` → (`awaiting_approval` → `running`) → `completed`
Sorties d'arrêt à tout moment actif : `failed`, `cancelled`, `budget_exceeded`, `expired`.

### 4.2 Cycle de vie d'un rappel
`scheduled` → `due` → `notified` → `acknowledged`
Transitions alternatives : `notified`/`due` → `snoozed` → `scheduled` ; `scheduled` → `missed` (si échéance dépassée pendant arrêt machine) → `notified` ; tout état non terminal → `cancelled`.

### 4.3 Cycle de vie d'une demande de validation
`pending` → `approved` → `executed` (ou `execution_failed`)
Transitions alternatives : `pending` → `approved_modified` → `executed` (ou `execution_failed`) ; `pending` → `rejected` ; `pending` → `expired`.

---

## 5. Parcours d'erreur et modes dégradés

| Situation | Comportement attendu |
|-----------|---------------------|
| Perte de connexion Internet | Rappels, tâches, documents locaux et historique fonctionnent normalement. Les appels Gmail/Calendar et IA cloud affichent un état hors ligne explicite. |
| Jeton Google expiré ou révoqué | Tentative unique de rafraîchissement silencieux ; si échec, marquage du connecteur `reconnect_required` et notification interne invitant à reconnecter. |
| Limite de débit Google (`429`) ou erreur transitoire (`5xx`) | Retry borné avec *exponential backoff* + jitter, puis message propre sans blocage du thread principal. |
| Réponse IA malformée (JSON invalide, champ interdit) | Rejet de la proposition par validation de schéma Pydantic ; journalisation de l'incident ; aucune action exécutée. |
| Plafond de budget IA atteint | Transition de la mission en `budget_exceeded`, blocage immédiat de tout nouvel appel payant, proposition de basculer en mode manuel ou d'ajuster le plafond. |
