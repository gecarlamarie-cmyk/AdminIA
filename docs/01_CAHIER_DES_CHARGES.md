# 01 — Cahier des charges AdminIA (MVP)

> **Statut du document** : Figé (`J0`) — socle `L1` validé avec réserves ; **`L2 — VALIDÉE AVEC RÉSERVES`** (`H-02`/`H-07` tranchées en `L2.0` ; `R5 — LEVÉE` en `L2.6.2`)
> **Version** : 1.3.0
> **Date** : 29 décembre 2026
> **État du développement** : Socle `L1` validé (`L1.1`–`L1.8.1`) ; `L2.0`–`L2.6.2` terminés (`R5 — LEVÉE : CI GitHub validée sur le commit e0b39ae0c857a84c0c281cdc544df670564d9ff3`, Run `#5` / `52575904237`) ; **`L3 — NON DÉMARRÉE`**

---

## 1. Objet du document

Le présent cahier des charges définit de manière contractuelle le périmètre fonctionnel, les exigences non fonctionnelles, les exclusions explicites et les critères d'acceptation du **MVP d'AdminIA**.

Chaque exigence dispose d'un identifiant unique (`EF-xx` pour les exigences fonctionnelles, `ENF-xx` pour les exigences non fonctionnelles, `EX-xx` pour les exclusions) suivi dans la [Matrice de traçabilité](./MATRICE_TRACABILITE.md).

---

## 2. Périmètre du MVP

### 2.1 Fonctionnalités incluses

1. Interface conversationnelle.
2. Orchestrateur central.
3. Gestion des tâches.
4. Moteur interne de rappels.
5. Notifications locales.
6. Agent Gmail en lecture seule.
7. Agent Google Calendar en lecture seule.
8. Organisation quotidienne.
9. Importation et analyse documentaire.
10. Validation humaine.
11. Historique des missions et exécutions.
12. Configuration du fournisseur IA.

### 2.2 Fonctionnalités explicitement exclues du MVP

| ID | Exclusion | Justification |
|----|-----------|---------------|
| **EX-01** | Envoi automatique (ou manuel via API) d'emails | Risque de fuite ou d'erreur irréversible ; portée OAuth limitée à la lecture seule |
| **EX-02** | Modification et suppression d'événements Google Calendar | Risque d'altération de l'agenda externe ; portée OAuth limitée à la lecture seule |
| **EX-03** | Agents autonomes sans supervision | Contraire au principe d'autonomie supervisée par l'utilisateur |
| **EX-04** | Gestion de plusieurs comptes Google | Complexité OAuth et de cloisonnement hors périmètre personnel initial |
| **EX-05** | Automatisations financières (paiements, virements, gestion comptable active) | Risque critique hors périmètre d'assistant personnel MVP |
| **EX-06** | Hébergement public / accès distant exposé sur Internet | Le MVP est strictement local (`127.0.0.1`) |

---

## 3. Exigences fonctionnelles (EF)

### EF-01 — Interface conversationnelle
- **Description** : Permettre à l'utilisateur de dialoguer en langage naturel avec AdminIA, consulter les réponses structurées, visualiser les sources utilisées (email, événement, document, tâche) et suivre l'avancement d'une mission.
- **Critères d'acceptation** :
  - L'utilisateur peut créer une conversation, envoyer un message et consulter l'historique des échanges persisté localement.
  - Les réponses citent explicitement leurs sources (identifiant et métadonnées).
  - Les erreurs (fournisseur IA indisponible, quota dépassé, connecteur Google déconnecté) sont affichées clairement sans exposer de secrets ni de traces sensibles.
- **Priorité** : Indispensable (P0).

### EF-02 — Orchestrateur central
- **Description** : Recevoir toute demande utilisateur (ou commande explicite), qualifier l'intention, planifier les étapes autorisées, router vers les agents spécialisés/outils internes, appliquer les budgets (étapes, durée, jetons IA) et produire un résultat traçable.
- **Critères d'acceptation** :
  - Toute mission possède un cycle de vie explicite (`queued`, `running`, `awaiting_approval`, `completed`, `failed`, `cancelled`, `budget_exceeded`).
  - L'orchestrateur respecte un nombre maximal d'étapes et de tentatives par mission.
  - Aucun outil externe ou opération d'écriture locale sensible n'est invoqué sans passer par le contrôleur de permissions backend.
- **Priorité** : Indispensable (P0).

### EF-03 — Gestion des tâches
- **Description** : Permettre la création, la consultation, la modification, la priorisation, l'échéance, le filtrage, la complétion et l'archivage de tâches personnelles en local.
- **Critères d'acceptation** :
  - CRUD complet localement sur les tâches (titre, description, statut, priorité, échéance, tags, source liée éventuelle).
  - Les tâches proposées par l'IA (depuis un email ou un document) ne sont créées qu'après validation humaine explicite (ou confirmation directe de l'utilisateur lors d'une saisie explicite).
- **Priorité** : Indispensable (P0).

### EF-04 — Moteur interne de rappels
- **Description** : Gérer un moteur interne déterministe de rappels persisté dans SQLite, **totalement indépendant du fournisseur IA**, permettant de programmer des rappels ponctuels ou liés à une tâche.
- **Critères d'acceptation** :
  - Création, report (`snooze`), marquage comme acquitté (`acknowledge`), modification et suppression d'un rappel.
  - Le déclenchement fonctionne même si aucun fournisseur IA n'est configuré ou si la machine est hors ligne.
  - Reprise sur incident : après redémarrage de la machine ou du backend, les rappels manqués sont détectés et marqués `missed`/`due` sans double déclenchement (idempotence).
- **Priorité** : Indispensable (P0).

### EF-05 — Notifications locales
- **Description** : Notifier l'utilisateur localement lors de l'échéance d'un rappel, d'une demande de validation humaine en attente ou de la fin/échec d'une mission longue.
- **Critères d'acceptation** :
  - Les notifications s'affichent dans l'interface locale et, selon la disponibilité de l'OS (cf. hypothèse ouverte H-02), via une notification système native.
  - Chaque notification possède un identifiant d'idempotence évitant l'envoi multiple pour un même événement.
  - L'utilisateur peut consulter le centre de notifications internes et acquitter les alertes.
- **Priorité** : Indispensable (P0).

### EF-06 — Agent Gmail en lecture seule
- **Description** : Permettre la recherche, le listage, la lecture et la synthèse d'emails provenant d'un unique compte Google connecté via OAuth 2.0 en **lecture seule stricte**.
- **Critères d'acceptation** :
  - Seule la portée minimale de lecture (`gmail.readonly`) est demandée et acceptée par le connecteur.
  - Aucune méthode d'envoi, de brouillon, de suppression, de modification de libellé ou de marquage lu/non lu n'existe dans le contrat d'interface du MVP.
  - Les contenus HTML/texte d'emails sont assainis et encapsulés comme données non fiables avant transmission au modèle IA.
  - Les pièces jointes ne sont pas téléchargées automatiquement sans action ou règle explicite ; l'import documentaire reste sous contrôle utilisateur.
- **Priorité** : Indispensable (P0).

### EF-07 — Agent Google Calendar en lecture seule
- **Description** : Permettre la consultation des calendriers, la recherche d'événements sur une plage de dates, la détection de conflits et le calcul de créneaux libres sur un unique compte Google en **lecture seule stricte**.
- **Critères d'acceptation** :
  - Seule la portée minimale de lecture (`calendar.readonly`) est demandée.
  - Aucune opération de création, modification ou suppression d'événement Google n'est exposée.
  - Les fuseaux horaires sont normalisés en UTC en base et convertis dans le fuseau local de l'utilisateur à l'affichage.
- **Priorité** : Indispensable (P0).

### EF-08 — Organisation quotidienne
- **Description** : Produire une synthèse structurée de la journée (« Briefing quotidien ») croisant les événements du jour (Calendar), les emails prioritaires/récents (Gmail), les tâches actives/en retard, les rappels dus et les documents récemment importés.
- **Critères d'acceptation** :
  - Génération à la demande (et éventuellement programmée localement en lecture seule selon configuration).
  - La synthèse distingue clairement les faits bruts (dates, expéditeurs, échéances) des suggestions générées par l'IA.
  - L'utilisateur peut transformer une suggestion en tâche ou rappel via le flux de validation humaine.
- **Priorité** : Haute (P1).

### EF-09 — Importation et analyse documentaire
- **Description** : Permettre à l'utilisateur d'importer des documents locaux, d'en extraire le texte, de les classer (titre, type, tags, métadonnées), de rechercher dedans et de demander à l'IA une synthèse ou une extraction d'informations clés (échéances, actions, contacts).
- **Critères d'acceptation** :
  - Formats cibles initiaux : PDF (texte natif), TXT, Markdown, DOCX (cf. hypothèse ouverte H-05 pour les PDF scannés/OCR).
  - Validation stricte du type MIME réel, de la taille maximale et protection contre le *path traversal*.
  - Stockage sous identifiant opaque (UUID) dans le répertoire local géré par AdminIA, avec empreinte SHA-256 pour détecter les doublons.
  - Le texte extrait est traité comme donnée non fiable (protection prompt injection).
- **Priorité** : Haute (P1).

### EF-10 — Validation humaine (Human-in-the-Loop)
- **Description** : Interrompre toute mission proposant une action soumise à approbation (ex. création/modification/suppression de tâches en lot ou à partir d'un email, création d'un rappel suggéré par l'IA, indexation d'une pièce jointe, appel IA dépassant un seuil de coût configuré) afin d'obtenir une décision explicite de l'utilisateur.
- **Critères d'acceptation** :
  - La demande de validation expose précisément : l'action proposée, le motif, la source ayant déclenché la proposition, les paramètres exacts, les risques potentiels et une date d'expiration.
  - Les décisions possibles sont : `approve`, `reject`, `approve_modified` (avec revalidation complète du schéma côté backend).
  - Une validation n'est consommable qu'une seule fois (idempotence et jeton d'approbation lié au hash du payload).
- **Priorité** : Indispensable (P0).

### EF-11 — Historique des missions et exécutions
- **Description** : Journaliser de manière structurée et consultable toutes les missions, leurs étapes, les appels d'outils, les décisions de validation humaine, les erreurs, les jetons IA consommés et les coûts estimés.
- **Critères d'acceptation** :
  - Filtrage par date, statut, type d'agent/connecteur et mot-clé.
  - Aucun secret (jeton OAuth, clé API) ni contenu sensible brut non nécessaire n'est écrit en clair dans les journaux.
  - Distinction visuelle claire entre proposition IA, autorisation humaine et exécution effective.
- **Priorité** : Indispensable (P0).

### EF-12 — Configuration du fournisseur IA
- **Description** : Permettre à l'utilisateur de choisir et paramétrer son fournisseur IA (fournisseur, modèle, endpoint éventuel si modèle local, plafonds de jetons/coût quotidien et par mission, activation/désactivation de la transmission de certains contextes) et de tester la connectivité.
- **Critères d'acceptation** :
  - Aucune clé API n'est stockée en clair dans SQLite ni dans les logs ; elles sont conservées via l'abstraction `SecretStore` adossée au **Keyring Linux** (comportement *fail-closed* si indisponible, cf. `H-03` validée / `ADR-011`).
  - Les fonctionnalités déterministes (tâches manuelles, rappels, historique, recherche locale de documents) restent opérationnelles même sans fournisseur IA configuré.
  - Un mode « test de connexion » envoie un prompt minimal non sensible.
- **Priorité** : Indispensable (P0).

---

## 4. Exigences non fonctionnelles (ENF)

| ID | Catégorie | Exigence |
|----|-----------|----------|
| **ENF-01** | Confidentialité & localité | Écoute réseau strictement limitée à `127.0.0.1` (aucune exposition `0.0.0.0`). Aucune télémétrie sortante vers des tiers. |
| **ENF-02** | Sécurité | Application stricte de la séparation Proposition IA / Autorisation humaine / Permission applicative / Exécution effective. Détails dans [07 — Sécurité et permissions](./07_SECURITE_ET_PERMISSIONS.md). |
| **ENF-03** | Fiabilité | Persistance SQLite en mode WAL avec transactions atomiques et contraintes d'intégrité référentielle activées (`PRAGMA foreign_keys = ON`). |
| **ENF-04** | Résilience | Le moteur interne de rappels est autonome vis-à-vis des pannes réseau ou IA. Les appels externes possèdent des timeouts explicites et une politique de retry bornée. |
| **ENF-05** | Maîtrise des coûts | Comptabilisation systématique des jetons d'entrée/sortie et blocage automatique si le plafond par mission ou journalier est atteint. |
| **ENF-06** | Sauvegarde & portabilité | Procédure de sauvegarde cohérente (base SQLite via API backup + dossier documents + manifeste SHA-256) et procédure de restauration documentée et testée. |
| **ENF-07** | Maintenabilité | Code typé (Python `typing` / Pydantic), architecture modulaire découplée, couverture de tests automatisés conforme à [08 — Stratégie de tests](./08_STRATEGIE_DE_TESTS.md). |
| **ENF-08** | Performance locale | Réponses locales (tâches, rappels, historique, recherche FTS) visées < 300 ms en usage courant sur un poste personnel standard. Les appels IA et Google sont asynchrones et non bloquants. |
| **ENF-09** | Observabilité locale | Journaux structurés JSON locaux avec rotation de fichiers et masquage automatique des secrets (redaction). |
| **ENF-10** | Compatibilité OS | **Linux** est le système cible principal validé (`H-08`) ; les chemins locaux suivent les conventions XDG/Linux via abstraction afin de préserver la portabilité ultérieure. |

---

## 5. Décisions d'arbitrage J0 et hypothèses encore ouvertes

| ID | Sujet | Décision / Options | Statut |
|----|-------|-------------------|--------|
| **H-01** | Technologie d'interface utilisateur (frontend) | **React 19 / Vite / TypeScript** conservé comme frontend local (aucune logique métier sensible dans le frontend ; cf. [ADR-010](./adr/ADR-010-frontend-react-vite-typescript.md)) | **Validée (J0)** |
| **H-02** | Mécanisme de notifications système OS | Notification **in-app SQLite** comme source de vérité + adaptateur Linux optionnel `notify-send` en `exec` sans shell (`shell=False`, timeout borné, `skipped`/`failed` non bloquant) ; cf. [ADR-013](./adr/ADR-013-notifications-inapp-et-adaptateur-linux.md) | **Proposée (`L2.0`) — en attente de validation** |
| **H-03** | Coffre de secrets local | Abstraction `SecretStore` avec **Keyring Linux** comme implémentation principale ; comportement **fail-closed** si le Keyring est indisponible (cf. [ADR-011](./adr/ADR-011-coffre-secrets-keyring-linux.md)) | **Validée (J0)** |
| **H-04** | Chiffrement au repos de SQLite et des documents | **SQLite standard protégé par permissions OS (`0o700`/`0o600`)** retenu pour le MVP (secrets isolés dans Keyring Linux ; chiffrement disque OS LUKS recommandé) | **Validée (`L1.8`)** |
| **H-05** | OCR pour PDF scannés et images | Non requis au MVP (PDF natifs uniquement) vs OCR local optionnel (ex. Tesseract) | Ouverte |
| **H-06** | Fournisseur IA initial par défaut | **OpenRouter** comme premier fournisseur IA prévu, derrière l'architecture multi-fournisseurs `LLMProviderConnector` (aucune intégration IA en `L1` ; cf. [ADR-006](./adr/ADR-006-fournisseur-ia-configurable.md)) | **Validée (J0)** |
| **H-07** | Ordonnanceur interne de rappels | **`asyncio` natif avec échéances persistées dans SQLite** (zéro dépendance supplémentaire, sans `APScheduler`, horloge injectable) ; cf. [ADR-012](./adr/ADR-012-ordonnanceur-rappels-asyncio.md) | **Proposée (`L2.0`) — en attente de validation** |
| **H-08** | Système d'exploitation principal de l'utilisateur | **Linux** retenu comme système cible principal | **Validée (J0)** |
| **H-09** | Packaging local final | Script de lancement Python/uv vs binaire desktop / Tauri en phase ultérieure | Ouverte |

---

## 6. Références croisées

- La liaison complète **Exigence → Composant → Données → Permissions → Tests → Jalon** figure dans [Matrice de traçabilité](./MATRICE_TRACABILITE.md).
- Les cas d'utilisation détaillés et règles métier figurent dans [02 — Analyse fonctionnelle](./02_ANALYSE_FONCTIONNELLE.md).
