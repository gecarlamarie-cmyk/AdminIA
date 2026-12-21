# Décisions d'architecture (ADR) — AdminIA

Ce dossier regroupe les décisions d'architecture structurantes (*Architecture Decision Records*) d'AdminIA.

> **Statut global** : Conception validée sur les décisions définitives ; **implémentation non démarrée**.

| ID | Titre | Statut |
|----|-------|--------|
| [ADR-001](./ADR-001-deploiement-local-mono-utilisateur.md) | Déploiement local mono-utilisateur sur l'ordinateur personnel | Acceptée |
| [ADR-002](./ADR-002-backend-python-fastapi.md) | Backend en Python avec FastAPI | Acceptée |
| [ADR-003](./ADR-003-persistance-locale-sqlite.md) | Persistance locale SQLite (sans PostgreSQL prématuré) | Acceptée |
| [ADR-004](./ADR-004-orchestrateur-python-interne.md) | Orchestrateur Python interne léger (sans LangGraph prématuré) | Acceptée |
| [ADR-005](./ADR-005-autonomie-supervisee-et-separation-pouvoirs.md) | Autonomie supervisée et séparation en 4 niveaux | Acceptée |
| [ADR-006](./ADR-006-fournisseur-ia-configurable.md) | Fournisseur IA configurable derrière une interface d'abstraction | Acceptée |
| [ADR-007](./ADR-007-connecteurs-google-oauth-lecture-seule.md) | Connecteurs Google Gmail & Calendar en lecture seule via OAuth 2.0 + PKCE | Acceptée |
| [ADR-008](./ADR-008-moteur-rappels-independant-ia.md) | Moteur interne de rappels et notifications indépendant de l'IA | Acceptée |
| [ADR-009](./ADR-009-gestion-documentaire-locale.md) | Gestion documentaire locale avec indexation SQLite FTS5 | Acceptée |
