# ADR-003 — Persistance locale SQLite (sans PostgreSQL prématuré)

- **Statut** : Acceptée
- **Date** : 21 décembre 2026
- **Références** : `04_ARCHITECTURE_TECHNIQUE.md`, `05_MODELE_DONNEES.md`

## Contexte
AdminIA a besoin d'une base relationnelle fiable pour stocker tâches, rappels, missions, validations humaines, audit, configuration non sensible et recherche plein texte documentaire sur un poste unique.

## Décision
Utiliser **SQLite 3** (fichier local unique en mode **WAL**, `PRAGMA foreign_keys = ON`, `busy_timeout`, et extension **FTS5**) pour toute la persistance structurée du MVP. **PostgreSQL n'est pas retenu pour le MVP.**

## Alternatives écartées
- **PostgreSQL local / Docker** : impose l'installation, la sécurisation, la maintenance et la sauvegarde d'un service serveur externe inutilement lourd pour un usage mono-utilisateur local.
- **Fichiers JSON plats** : pas de transactions ACID, faible fiabilité face aux écritures concurrentes (API + worker rappels), pas de contraintes d'intégrité ni de recherche FTS.

## Conséquences
- **Positives** : zéro dépendance serveur, transactions atomiques, sauvegardes cohérentes natives (`sqlite3.backup()`), FTS5 intégré, portabilité totale.
- **Chiffrement au repos (`H-04`, validée en `L1.8`)** : SQLite standard protégé par permissions OS strictes (`0o700` répertoires, `0o600` fichiers). Les secrets API/OAuth restent strictement hors base (Keyring Linux, `ADR-011`). Le chiffrement disque complet au niveau OS (ex. LUKS) est recommandé pour la protection contre le vol physique.
- **Critère de réévaluation** : envisager PostgreSQL uniquement si AdminIA devient multi-utilisateurs, serveur distant ou dépasse les capacités de concurrence de SQLite.
