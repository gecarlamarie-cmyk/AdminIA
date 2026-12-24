# 00 — Vision du projet AdminIA

> **Statut du document** : Figé (`J0`) — aligné sur l'état du socle `L1.8`
> **Version** : 1.1.0
> **Date** : 24 décembre 2026
> **État du développement** : Socle technique `L1` implémenté (`L1.1`–`L1.8`, en attente de validation finale de `L1`) ; lots métier `L2`–`L7` non démarrés

---

## 1. Résumé exécutif

**AdminIA** est une application personnelle d'assistant IA généraliste exécutée **localement sur l'ordinateur de l'utilisateur**. Elle centralise l'organisation quotidienne (tâches, rappels, agenda, messagerie, documents) derrière une interface conversationnelle unique, tout en garantissant une **autonomie strictement supervisée** et la souveraineté complète des données.

AdminIA n'est ni un service SaaS hébergé publiquement, ni un agent autonome agissant sans contrôle. C'est un poste de travail intelligent, local, déterministe sur ses mécanismes critiques (rappels, permissions, traçabilité), et extensible grâce à une architecture modulaire en Python / FastAPI.

---

## 2. Problème adressé

Un utilisateur individuel gère son quotidien dans des outils fragmentés :

- **Emails (Gmail)** contenant des demandes, échéances, factures et pièces jointes à trier.
- **Calendrier (Google Calendar)** regroupant rendez-vous et disponibilités.
- **Documents locaux** (PDF, bureautique, notes, justificatifs) dispersés et difficiles à recouper.
- **Tâches et rappels personnels** souvent oubliés ou déconnectés du contexte des emails et des documents.

Les assistants cloud généralistes exposent ces données personnelles à des tiers, mélangent souvent lecture et actions risquées, et ne fournissent pas un moteur fiable de suivi personnel ancré dans l'ordinateur de l'utilisateur.

---

## 3. Vision et proposition de valeur

AdminIA propose un **assistant personnel de confiance** fondé sur cinq piliers :

1. **Souveraineté locale** : toutes les données structurées, l'historique, les documents importés et les jetons d'accès restent sur la machine locale. Seuls les appels explicitement nécessaires à la génération IA ou aux API Google sortent vers le réseau.
2. **Autonomie supervisée** : l'IA propose, analyse, résume et prépare des plans d'action. Aucune action sensible ne s'exécute sans validation humaine et contrôle applicatif côté backend.
3. **Fiabilité déterministe** : les rappels, notifications locales, permissions et journaux d'exécution fonctionnent **indépendamment du modèle IA**. Un fournisseur IA indisponible ou lent n'empêche jamais le déclenchement d'un rappel.
4. **Indépendance vis-à-vis du fournisseur IA** : le fournisseur LLM (cloud ou local) est configurable via une couche d'abstraction. Aucun verrouillage fournisseur n'est imposé.
5. **Simplicité évolutive** : l'architecture MVP privilégie des briques éprouvées et légères (Python, FastAPI, SQLite, orchestrateur maison) plutôt que des frameworks lourds prématurés.

---

## 4. Utilisateur cible

- **Profil unique (MVP)** : utilisateur individuel gérant sa vie personnelle et/ou administrative quotidienne sur un ordinateur personnel.
- **Mono-compte Google (MVP)** : un seul compte Google connecté en lecture seule (Gmail + Google Calendar).
- **Compétences techniques** : installation locale guidée (ultérieurement via scripts et documentation d'installation) ; usage quotidien accessible via une interface simple sans ligne de commande.

---

## 5. Décisions fonctionnelles définitives

| # | Domaine | Décision validée |
|---|---------|------------------|
| D1 | Nature du produit | Application personnelle d'assistant IA généraliste |
| D2 | Messagerie | Google Gmail (lecture seule au MVP) |
| D3 | Calendrier | Google Calendar (lecture seule au MVP) |
| D4 | Rappels | Moteur interne AdminIA (indépendant de l'IA) |
| D5 | Déploiement | Ordinateur local (mono-poste, loopback uniquement) |
| D6 | Backend | Python avec FastAPI |
| D7 | Développement ultérieur | Assisté par GitHub Copilot Agent |
| D8 | Usage | Utilisation personnelle (mono-utilisateur) |
| D9 | Niveau d'autonomie | Autonomie supervisée par l'utilisateur |
| D10 | Documents | Gestion documentaire intégrée (importation locale et analyse) |
| D11 | Intelligence artificielle | Fournisseur IA configurable |

---

## 6. Objectifs mesurables du MVP

| Objectif | Indicateur de succès |
|----------|---------------------|
| Centraliser la lecture du quotidien | L'utilisateur obtient un briefing quotidien combinant agenda, emails récents, tâches et rappels dus |
| Fiabiliser les rappels | 100 % des rappels arrivés à échéance déclenchent une notification locale même sans connexion internet ni appel IA |
| Maîtriser le risque d'action | 0 action de modification/suppression sur Gmail ou Google Calendar dans le MVP ; 100 % des actions soumises à validation passent par un contrôle backend indépendant du LLM |
| Tracer les exécutions | 100 % des missions agentiques et décisions de validation sont consultables dans l'historique local |
| Contrôler les coûts IA | Un budget/plafond configurable bloque les appels excessifs avant l'envoi de requêtes payantes |
| Garantir la réversibilité | Sauvegarde et restauration locales vérifiées sur SQLite et répertoire documentaire |

---

## 7. Principes directeurs (garde-fous)

- **Lecture avant écriture** : le MVP exploite Gmail et Calendar exclusivement en lecture seule.
- **Échec sûr (Fail-Closed)** : en cas d'ambiguïté de permission, de jeton expiré ou de réponse IA malformée, le backend refuse l'action.
- **Données externes non fiables** : le contenu des emails, invitations calendrier et documents importés est toujours traité comme de la donnée brute potentiellement hostile (protection contre la prompt injection).
- **Sobriété d'architecture** : pas de PostgreSQL, pas de LangGraph, pas de Kubernetes, pas de base vectorielle externe imposés dans le MVP.
- **Conception avant code** : aucune ligne de code applicatif n'est produite tant que le dossier de conception n'est pas validé explicitement par l'utilisateur.

---

## 8. Non-objectifs du projet (MVP)

AdminIA MVP n'a pas pour objectif de :

- Remplacer un client email complet ou envoyer automatiquement des emails.
- Modifier ou supprimer des événements Google Calendar.
- Exécuter des workflows autonomes sans supervision humaine.
- Gérer plusieurs comptes Google ou plusieurs utilisateurs simultanés.
- Effectuer des automatisations financières, bancaires ou de paiement.
- Être exposé sur Internet ou hébergé sur un serveur public.

---

## 9. Glossaire

| Terme | Définition |
|-------|------------|
| **Mission** | Demande utilisateur ou déclenchement planifié pris en charge par l'orchestrateur central, pouvant comporter une ou plusieurs étapes |
| **Proposition IA** | Action ou résultat structuré suggéré par un modèle IA ; n'a aucune autorité d'exécution |
| **Autorisation humaine** | Décision explicite de l'utilisateur (`approuver`, `refuser`, `modifier`) sur une proposition en attente |
| **Permission applicative** | Règle déterministe appliquée par le backend définissant ce qu'un composant ou connecteur a le droit de faire |
| **Exécution effective** | Appel réel d'un outil ou d'une écriture locale après double vérification (autorisation humaine si requise + permission applicative) |
| **Agent spécialisé** | Module logiciel borné (ex. Gmail, Calendar, Documents, Organisation) invoqué par l'orchestrateur avec des outils et permissions limités |
| **Connecteur** | Adaptateur technique encapsulant l'accès à un service externe (Gmail API, Calendar API, fournisseur IA) |
| **Rappel interne** | Échéance déterministe persistée en base SQLite et surveillée par le moteur local de rappels indépendamment de l'IA |

---

## 10. Documents associés

- [01 — Cahier des charges](./01_CAHIER_DES_CHARGES.md)
- [02 — Analyse fonctionnelle](./02_ANALYSE_FONCTIONNELLE.md)
- [03 — Architecture fonctionnelle](./03_ARCHITECTURE_FONCTIONNELLE.md)
- [04 — Architecture technique](./04_ARCHITECTURE_TECHNIQUE.md)
- [05 — Modèle de données](./05_MODELE_DONNEES.md)
- [06 — Moteur d'agent et orchestrateur](./06_MOTEUR_AGENT.md)
- [07 — Sécurité et permissions](./07_SECURITE_ET_PERMISSIONS.md)
- [08 — Stratégie de tests](./08_STRATEGIE_DE_TESTS.md)
- [09 — Roadmap](./09_ROADMAP.md)
- [10 — Connecteurs Google](./10_CONNECTEURS_GOOGLE.md)
- [Matrice de traçabilité](./MATRICE_TRACABILITE.md)
- [Décisions d'architecture (ADR)](./adr/README.md)
