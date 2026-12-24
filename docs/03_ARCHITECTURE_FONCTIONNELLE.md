# 03 — Architecture fonctionnelle

> **Statut du document** : Figé (`J0`) — aligné sur l'état du socle `L1.8`
> **Version** : 1.1.0
> **Date** : 24 décembre 2026
> **État du développement** : Socle technique `L1` implémenté (`L1.1`–`L1.8`, en attente de validation finale de `L1`) ; lots métier `L2`–`L7` non démarrés

---

## 1. Vue d'ensemble des domaines fonctionnels

AdminIA est organisé en domaines fonctionnels faiblement couplés, séparant clairement :

- les **capacités déterministes locales** (tâches, rappels, notifications, stockage documentaire, historique, permissions),
- les **capacités de raisonnement assisté par IA** (orchestration, analyse, synthèse, propositions),
- les **connecteurs externes strictement bornés** (Gmail en lecture seule, Google Calendar en lecture seule, fournisseur IA configurable).

```text
+-----------------------------------------------------------------------+
|                         INTERFACE UTILISATEUR                         |
|  Conversation | Briefing | Tâches & Rappels | Documents | Validations |
|  Historique   | Notifications | Paramètres IA & Connexion Google      |
+-----------------------------------------------------------------------+
                                   |
                                   v
+-----------------------------------------------------------------------+
|                     CONTRÔLEUR D'ACCÈS & POLITIQUE                    |
|   Validation requêtes | Permissions applicatives | Idempotence        |
+-----------------------------------------------------------------------+
          |                         |                         |
          v                         v                         v
+-------------------+   +-----------------------+   +-------------------+
| ORCHESTRATEUR     |   | SERVICES MÉTIER       |   | MOTEUR INTERNE    |
| CENTRAL & AGENTS  |   | DÉTERMINISTES         |   | DE RAPPELS        |
|                   |   |                       |   |                   |
| - Routeur/Plan    |   | - Gestion des tâches  |   | - Échéancier UTC  |
| - Agents bornés:  |   | - Organisation jour   |   | - Reprise arrêt   |
|   * Gmail (RO)    |   | - Gestion documentaire|   | - Idempotence     |
|   * Calendar (RO) |   | - Validations humaines|   | - Notifications   |
|   * Documents     |   | - Historique / Audit  |   |   locales         |
|   * Organisation  |   | - Budget & quotas IA  |   |                   |
+-------------------+   +-----------------------+   +-------------------+
          |                         |                         |
          +-------------------------+-------------------------+
                                    |
                                    v
+-----------------------------------------------------------------------+
|                       COUCHE DE PERSISTANCE LOCALE                    |
|      Base SQLite (données structurées, FTS5, audit, files d'état)     |
|      Stockage fichiers local (documents importés) + Coffre secrets    |
+-----------------------------------------------------------------------+
          |                                                   |
          v                                                   v
+-------------------------+                         +-------------------+
| CONNECTEURS GOOGLE (RO) |                         | FOURNISSEUR IA    |
| - Gmail API (readonly)  |                         | (configurable)    |
| - Calendar API (RO)     |                         | Cloud ou local    |
+-------------------------+                         +-------------------+
```

---

## 2. Description des blocs fonctionnels

### 2.1 Domaine Conversation & Interface
- **Responsabilités** : présenter les vues principales (Conversation, Organisation quotidienne, Tâches, Rappels, Documents, Validations en attente, Historique, Notifications, Paramètres) ; collecter les commandes et décisions humaines.
- **Règle d'architecture** : l'interface ne contient **aucune logique métier critique** et ne décide jamais des permissions. Elle ne fait qu'afficher l'état autorisé par le backend local.

### 2.2 Domaine Orchestration & Agents spécialisés
- **Responsabilités** : transformer une demande en mission, décomposer les étapes, invoquer les agents autorisés, collecter des contextes bornés, produire des réponses et des propositions structurées.
- **Agents du MVP** :
  1. **Agent Gmail (lecture seule)** : recherche, listage, lecture et résumé d'emails.
  2. **Agent Google Calendar (lecture seule)** : lecture d'événements, détection de conflits, disponibilité.
  3. **Agent Documents** : recherche dans l'index local, extraction d'informations clés et synthèses sur les documents sélectionnés.
  4. **Agent Organisation quotidienne** : agrégation de données provenant des tâches, rappels, agenda, emails et documents pour composer un briefing.
- **Limitation structurante** : aucun agent ne détient d'accès direct aux jetons OAuth, aux clés API, ni au système de fichiers brut. Tout passe par des outils médiatisés par le backend.

### 2.3 Domaine Gouvernance (Permissions, Validations, Budgets)
C'est le noyau de confiance d'AdminIA :
- **Politique de permissions applicatives** : catalogue déterministe de capacités autorisées (ex. `gmail.read`, `calendar.read`, `document.read`, `proposal.create`). Toute capacité hors liste blanche (`gmail.send`, `calendar.write`, etc.) est bloquée par défaut.
- **File de validation humaine** : stocke toute proposition ayant un impact d'écriture ou de modification issue de l'IA.
- **Gouverneur de budget IA** : suit la consommation par mission et par jour et coupe les appels avant dépassement.

### 2.4 Domaine Tâches & Organisation quotidienne
- **Responsabilités** : cycle de vie complet des tâches personnelles, agrégation déterministe du tableau de bord du jour, liens traçables entre tâches et sources (email, événement, document, mission).
- **Indépendance IA** : fonctionne intégralement sans modèle IA.

### 2.5 Domaine Rappels & Notifications locales
- **Responsabilités** : stockage UTC des échéances, surveillance périodique locale, gestion des reports (`snooze`), détection des rappels manqués après extinction de la machine, émission d'alertes locales idempotentes.
- **Indépendance IA** : **séparation stricte**. Le moteur de rappels n'appelle jamais l'orchestrateur ni le fournisseur IA.

### 2.6 Domaine Gestion documentaire
- **Responsabilités** : validation de fichier à l'import, stockage local isolé sous UUID, détection de doublons (SHA-256), extraction de texte, indexation plein texte locale, recherche et mise à disposition contrôlée pour analyse IA.

### 2.7 Domaine Historique & Audit
- **Responsabilités** : journalisation immuable (append-only logique) des missions, étapes, appels d'outils, propositions IA, autorisations humaines, exécutions effectives, erreurs et coûts IA.

### 2.8 Domaine Connecteurs & Intégrations
- **Responsabilités** : isoler les protocoles externes derrière des contrats internes stables :
  - `EmailReadConnector` (implémentation MVP : Gmail API `readonly`)
  - `CalendarReadConnector` (implémentation MVP : Google Calendar API `readonly`)
  - `LLMProviderConnector` (implémentations interchangeables configurables)
  - `NotificationChannel` (in-app + système OS optionnel)
  - `SecretStore` (coffre local sécurisé)

---

## 3. Flux fonctionnels de référence

### 3.1 Chaîne de confiance en 4 niveaux (séparation obligatoire)

```text
[1. PROPOSITION IA]
   Sortie structurée du modèle (ex: créer une tâche "Relancer assurance")
   Statut : aucune autorité d'exécution
          |
          v  (création d'une approval_request figée par hash)
[2. AUTORISATION HUMAINE]
   Décision explicite de l'utilisateur (approuver / modifier / refuser)
   Statut : intention validée, toujours soumise aux règles système
          |
          v  (re-vérification backend indépendante du LLM)
[3. PERMISSION APPLICATIVE]
   Contrôle déterministe : capacité autorisée ? scope valide ?
   non expirée ? non déjà consommée ? schéma valide ?
          |
          v  (transaction SQLite atomique + clé d'idempotence)
[4. EXÉCUTION EFFECTIVE]
   Appel du service métier autorisé + écriture dans le journal d'audit
```

### 3.2 Flux « Lecture de données externes » (ex. Email → Réponse)

1. L'utilisateur demande une synthèse d'emails.
2. L'orchestrateur demande la capacité `gmail.read` au contrôleur de permissions.
3. Le connecteur Gmail lit uniquement les messages nécessaires (pagination/fenêtre bornée) avec le jeton `gmail.readonly`.
4. Le module de sanitisation retire les scripts/balises actives et marque le contenu comme `[DONNÉE EXTERNE NON FIABLE]`.
5. L'appel au fournisseur IA est précédé d'une vérification de budget et de politique de confidentialité (minimisation du contexte transmis).
6. La réponse retournée est vérifiée, reliée aux identifiants sources et enregistrée dans l'historique.

### 3.3 Flux « Rappel interne déterministe »

1. Un rappel est créé (par l'utilisateur ou après validation humaine d'une proposition IA).
2. Il est persisté en SQLite avec `trigger_at_utc` et statut `scheduled`.
3. Le moteur interne détecte l'échéance, bascule le rappel de manière atomique et crée une notification avec `idempotency_key`.
4. L'utilisateur acquitte ou reporte la notification.
5. **Aucun appel IA** n'intervient dans ce flux.

---

## 4. Frontières de confiance (Trust Boundaries)

| Frontière | Entrée | Risque principal | Contrôle fonctionnel |
|-----------|--------|------------------|---------------------|
| Utilisateur ↔ Backend local | Commandes, fichiers importés | Erreur, fichier malveillant, double clic | Validation stricte, limites de taille, idempotence |
| Backend ↔ Modèle IA | Contexte minimal ↔ Réponse/Proposition | Prompt injection, hallucination, coût excessif, fuite | Budget, minimisation contexte, validation schéma, aucune exécution directe |
| Backend ↔ Google API | Requêtes RO ↔ Emails/Événements | Contenu hostile, scopes excessifs, vol jeton | Scopes RO vérifiés, assainissement, coffre secrets |
| Backend ↔ Stockage local | Données ↔ SQLite / Fichiers | Corruption, perte, path traversal | UUID, vérification chemins, sauvegardes cohérentes |
