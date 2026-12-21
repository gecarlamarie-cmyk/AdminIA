# AdminIA

> **Statut actuel : Lot `L1` en cours (`L1.1`, `L1.2`, `L1.3` et `L1.4` terminés ; `L1.4` en attente de validation explicite avant `L1.5`).**
> Socle technique local Python/FastAPI opérationnel sur `127.0.0.1` (`64/64` tests `pytest` verts, couverture `92 %`). Aucune fonctionnalité métier, aucune intégration IA/OpenRouter et aucune connexion Google n'est encore démarrée. Voir [CONTEXT.md](./CONTEXT.md) et [CHANGELOG.md](./CHANGELOG.md) pour la reprise.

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
| Déploiement | Ordinateur local **Linux** uniquement (`127.0.0.1`, `H-08`) |
| Frontend | **React 19 / Vite / TypeScript** local, sans logique métier sensible (`H-01`) |
| Backend | **Python avec FastAPI** (backend unique, **sans coexistence Express**) |
| Persistance | SQLite local (WAL, `foreign_keys = ON`, migrations versionnées, FTS5) — sans PostgreSQL prématuré |
| Secrets | Abstraction `SecretStore` + **Keyring Linux** (*fail-closed* si indisponible, `H-03`) |
| Orchestrateur | Moteur Python interne à machine d'états — sans LangGraph prématuré |
| Autonomie | Autonomie strictement supervisée par l'utilisateur |
| Documents | Gestion documentaire locale intégrée |
| IA | Architecture multi-fournisseurs, **OpenRouter** comme 1re intégration prévue (`H-06`, hors `L1`) |
| Rappels | Moteur indépendant de l'IA ; comparaison `asyncio` / `APScheduler` reportée à `L2` (`H-07`) |
| Développement futur | GitHub Copilot Agent (lot `L1` uniquement après validation explicite de `J0`) |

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
| [docs/adr/README.md](./docs/adr/README.md) | Décisions d'architecture (`ADR-001` à `ADR-011`) |
| [backend/README.md](./backend/README.md) | Installation Linux, configuration `ADMINIA_*`, lancement, arrêt et tests du backend |
| [CONTEXT.md](./CONTEXT.md) | État de reprise, résultats de tests et reste à faire (`L1.5`, `L1.6`, `L2`–`L7`) |
| [CHANGELOG.md](./CHANGELOG.md) | Historique chronologique des livraisons (`J0`, `L1.1`–`L1.4`) |
| [.github/copilot-instructions.md](./.github/copilot-instructions.md) | Règles impératives et prompts par lot pour GitHub Copilot Agent |

---

## Utilisation du dépôt

1. Consulter [CONTEXT.md](./CONTEXT.md) pour voir l'état exact d'avancement et les tâches restantes avant de reprendre.
2. Suivre [backend/README.md](./backend/README.md) pour installer, configurer, lancer et tester le backend local (`127.0.0.1`).
3. Respecter les portes de validation : chaque sous-lot doit être validé explicitement avant de démarrer le suivant (`L1.4` en attente de validation avant `L1.5`).

> **Note sécurité** : ne jamais commiter de clés API, jetons OAuth, fichiers `credentials.json`, bases SQLite locales ou documents personnels dans ce dépôt.
