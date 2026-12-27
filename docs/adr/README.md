# Décisions d'architecture (ADR) — AdminIA

Ce dossier regroupe les décisions d'architecture structurantes (*Architecture Decision Records*) d'AdminIA.

> **Statut global** : Architecture cible figée (`J0`), socle `L1` validé avec réserves (`L1.8.1`), cadrage **`L2.0`** proposé (`ADR-012` / `ADR-013`, en attente de validation propriétaire avant `L2.1`).

| ID | Titre | Statut |
|----|-------|--------|
| [ADR-001](./ADR-001-deploiement-local-mono-utilisateur.md) | Déploiement local mono-utilisateur sur l'ordinateur personnel | Acceptée |
| [ADR-002](./ADR-002-backend-python-fastapi.md) | Backend unique en Python avec FastAPI (sans coexistence Express) | Acceptée (`J0`) |
| [ADR-003](./ADR-003-persistance-locale-sqlite.md) | Persistance locale SQLite (sans PostgreSQL prématuré) | Acceptée |
| [ADR-004](./ADR-004-orchestrateur-python-interne.md) | Orchestrateur Python interne léger (sans LangGraph prématuré) | Acceptée |
| [ADR-005](./ADR-005-autonomie-supervisee-et-separation-pouvoirs.md) | Autonomie supervisée et séparation en 4 niveaux | Acceptée |
| [ADR-006](./ADR-006-fournisseur-ia-configurable.md) | Fournisseur IA configurable (OpenRouter en 1re intégration prévue, hors `L1`) | Acceptée (`J0`) |
| [ADR-007](./ADR-007-connecteurs-google-oauth-lecture-seule.md) | Connecteurs Google Gmail & Calendar en lecture seule via OAuth 2.0 + PKCE | Acceptée |
| [ADR-008](./ADR-008-moteur-rappels-independant-ia.md) | Moteur interne de rappels indépendant de l'IA (complétée par `ADR-012` / `ADR-013`) | Acceptée (`J0`) |
| [ADR-009](./ADR-009-gestion-documentaire-locale.md) | Gestion documentaire locale avec indexation SQLite FTS5 | Acceptée |
| [ADR-010](./ADR-010-frontend-react-vite-typescript.md) | Frontend local React 19 / Vite / TypeScript (`H-01`) | Acceptée (`J0`) |
| [ADR-011](./ADR-011-coffre-secrets-keyring-linux.md) | Coffre de secrets `SecretStore` et Keyring Linux *fail-closed* (`H-03`, `H-08`) | Acceptée (`J0`) |
| [ADR-012](./ADR-012-ordonnanceur-rappels-asyncio.md) | Ordonnanceur interne de rappels basé sur `asyncio` natif et SQLite (`H-07`) | Proposée (`L2.0`) |
| [ADR-013](./ADR-013-notifications-inapp-et-adaptateur-linux.md) | Notifications in-app prioritaires et adaptateur Linux desktop optionnel (`H-02`) | Proposée (`L2.0`) |
