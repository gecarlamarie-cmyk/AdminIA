# AdminIA

> **Statut actuel : Conception finalisée — Aucune implémentation démarrée.**
> Ce dépôt contient exclusivement le dossier de conception fonctionnelle et technique d'AdminIA. Le développement (assisté par GitHub Copilot Agent) ne commencera qu'après **validation explicite** de l'utilisateur (jalon `J0`).

---

## Présentation

**AdminIA** est une application personnelle d'assistant IA généraliste exécutée **localement sur l'ordinateur de l'utilisateur**. Elle réunit dans un environnement souverain et supervisé :

- l'organisation quotidienne (tâches, rappels internes indépendants de l'IA, notifications locales, briefing du jour),
- la consultation sécurisée en **lecture seule** de **Google Gmail** et **Google Calendar** (compte unique),
- l'importation et l'analyse **documentaire locale**,
- un **orchestrateur central** sobre et traçable avec **validation humaine obligatoire**,
- un **fournisseur IA configurable** (cloud ou local).

---

## Décisions validées

| Domaine | Décision |
|---------|----------|
| Nature | Application personnelle d'assistant IA généraliste (mono-utilisateur) |
| Messagerie | Google Gmail (lecture seule au MVP) |
| Calendrier | Google Calendar (lecture seule au MVP) |
| Rappels | Moteur interne AdminIA, déterministe et indépendant de l'IA |
| Déploiement | Ordinateur local uniquement (`127.0.0.1`) |
| Backend | Python avec FastAPI |
| Persistance | SQLite local (WAL, FTS5) — sans PostgreSQL prématuré |
| Orchestrateur | Moteur Python interne à machine d'états — sans LangGraph prématuré |
| Autonomie | Autonomie strictement supervisée par l'utilisateur |
| Documents | Gestion documentaire locale intégrée |
| IA | Fournisseur IA configurable derrière une abstraction dédiée |
| Développement futur | GitHub Copilot Agent (après validation explicite de `J0`) |

---

## Périmètre du MVP

### Inclus
1. Interface conversationnelle
2. Orchestrateur central
3. Gestion des tâches
4. Moteur interne de rappels
5. Notifications locales
6. Agent Gmail en lecture seule
7. Agent Google Calendar en lecture seule
8. Organisation quotidienne
9. Importation et analyse documentaire
10. Validation humaine
11. Historique des missions et exécutions
12. Configuration du fournisseur IA

### Explicitement exclus du MVP
- Envoi automatique d'emails
- Modification et suppression d'événements Google Calendar
- Agents autonomes sans supervision
- Gestion de plusieurs comptes Google
- Automatisations financières
- Hébergement public

---

## Index de la documentation

| Document | Contenu |
|----------|---------|
| [docs/00_VISION_PROJET.md](./docs/00_VISION_PROJET.md) | Vision, objectifs, décisions définitives, glossaire |
| [docs/01_CAHIER_DES_CHARGES.md](./docs/01_CAHIER_DES_CHARGES.md) | Exigences fonctionnelles (`EF`), non fonctionnelles (`ENF`), exclusions (`EX`), hypothèses ouvertes (`H`) |
| [docs/02_ANALYSE_FONCTIONNELLE.md](./docs/02_ANALYSE_FONCTIONNELLE.md) | Acteurs, cas d'utilisation (`CU`), règles métier (`RM`), cycles de vie |
| [docs/03_ARCHITECTURE_FONCTIONNELLE.md](./docs/03_ARCHITECTURE_FONCTIONNELLE.md) | Domaines, frontières de confiance, chaîne en 4 niveaux |
| [docs/04_ARCHITECTURE_TECHNIQUE.md](./docs/04_ARCHITECTURE_TECHNIQUE.md) | Architecture locale FastAPI, SQLite, connecteurs, rappels, documents, sauvegardes |
| [docs/05_MODELE_DONNEES.md](./docs/05_MODELE_DONNEES.md) | Dictionnaire SQLite complet, index, politique de rétention |
| [docs/06_MOTEUR_AGENT.md](./docs/06_MOTEUR_AGENT.md) | Orchestrateur Python, registre d'outils, anti-boucles, anti-prompt injection |
| [docs/07_SECURITE_ET_PERMISSIONS.md](./docs/07_SECURITE_ET_PERMISSIONS.md) | Séparation des 4 niveaux, matrice de permissions, analyse des 9 menaces |
| [docs/08_STRATEGIE_DE_TESTS.md](./docs/08_STRATEGIE_DE_TESTS.md) | Pyramide de tests et catalogue `T-01` à `T-26` |
| [docs/09_ROADMAP.md](./docs/09_ROADMAP.md) | Jalons `J0` à `J7` et horizons post-MVP |
| [docs/10_CONNECTEURS_GOOGLE.md](./docs/10_CONNECTEURS_GOOGLE.md) | OAuth 2.0 Desktop + PKCE, scopes RO stricts, gestion des jetons, API Gmail & Calendar |
| [docs/MATRICE_TRACABILITE.md](./docs/MATRICE_TRACABILITE.md) | Traçabilité Exigences ↔ Composants ↔ Données ↔ Permissions ↔ Tests ↔ Jalons |
| [docs/adr/README.md](./docs/adr/README.md) | Décisions d'architecture (`ADR-001` à `ADR-009`) |
| [.github/copilot-instructions.md](./.github/copilot-instructions.md) | Règles impératives et prompts de développement par jalon pour GitHub Copilot Agent |

---

## Utilisation du dépôt

Avant toute phase de développement :
1. Relire le dossier de conception et arbitrer les hypothèses ouvertes listées dans [`docs/01_CAHIER_DES_CHARGES.md`](./docs/01_CAHIER_DES_CHARGES.md) (notamment `H-01` interface utilisateur, `H-03` coffre de secrets, `H-06` fournisseur IA initial, `H-08` OS cible).
2. Donner une **validation explicite** pour autoriser le démarrage du jalon `J1`.
3. Respecter les instructions et portes de validation définies dans [`.github/copilot-instructions.md`](./.github/copilot-instructions.md).

> **Note sécurité** : ne jamais commiter de clés API, jetons OAuth, fichiers `credentials.json`, bases SQLite locales ou documents personnels dans ce dépôt.
