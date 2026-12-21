# ADR-004 — Orchestrateur Python interne léger (sans LangGraph prématuré)

- **Statut** : Acceptée
- **Date** : 21 décembre 2026
- **Références** : `06_MOTEUR_AGENT.md`, `07_SECURITE_ET_PERMISSIONS.md`

## Contexte
Le MVP nécessite un orchestrateur central pilotant quatre agents bornés (Gmail RO, Calendar RO, Documents, Organisation), avec validation humaine, contrôle strict des permissions et plafonds de coûts/étapes.

## Décision
Construire un **orchestrateur Python interne explicite** fondé sur une machine d'états finie et un registre d'outils (`ToolRegistry`). **LangGraph (ou tout autre framework d'orchestration lourd) n'est pas imposé dans le MVP.**

## Alternatives écartées
- **LangGraph / CrewAI / AutoGen dès le MVP** : ajoutent une courbe de complexité, une opacité dans le flux d'exécution, un couplage fort à des API tierces mouvantes et un risque accru de boucles ou d'appels cachés contraires aux exigences de sécurité strictes.

## Conséquences
- **Positives** : contrôle total sur chaque transition, vérification déterministe des permissions et du budget avant chaque appel, tests unitaires simples sans dépendances magiques, débogage trivial.
- **Critère de réévaluation** : réexaminer un framework de graphes uniquement si des workflows post-MVP exigent des ramifications dynamiques complexes et parallèles difficiles à maintenir en Python direct.
