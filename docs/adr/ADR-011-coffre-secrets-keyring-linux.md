# ADR-011 — Coffre de secrets local via `SecretStore` et Keyring Linux (*fail-closed*)

- **Statut** : Acceptée (`J0`)
- **Date** : 21 décembre 2026
- **Références** : `01_CAHIER_DES_CHARGES.md` (`H-03`, `H-08`), `04_ARCHITECTURE_TECHNIQUE.md`, `07_SECURITE_ET_PERMISSIONS.md`

## Contexte
AdminIA doit conserver des secrets sensibles (clés API IA telles qu'OpenRouter dès `L4`, jetons OAuth Google dès `L5`) sur un poste personnel **Linux** (`H-08` validée) sans jamais les exposer en clair dans SQLite, les fichiers de configuration, les logs ou Git.

## Décision
1. Définir une abstraction **`SecretStore`** (`get_secret`, `set_secret`, `delete_secret`, `exists`).
2. Retenir le **Keyring Linux** comme implémentation principale (`H-03` validée).
3. Interdire formellement tout stockage de secret en clair dans SQLite, les logs, `config.json`, le frontend ou Git.
4. Imposer un comportement strictement **fail-closed** si le Keyring Linux est absent, verrouillé ou indisponible : l'opération est refusée avec une erreur explicite, **sans aucun repli silencieux vers un fichier en clair ni vers SQLite**.

## Alternatives écartées
- **Fichier `.env` ou `config.json` en clair** : expose les secrets à toute sauvegarde, lecture accidentelle ou commit Git.
- **Repli automatique non chiffré si Keyring absent** : dégrade silencieusement la sécurité et viole le principe *fail-closed*.

## Conséquences
- **Positives** : séparation claire entre données applicatives (`adminia.db`) et secrets système, exclusions naturelles des sauvegardes SQLite, protection robuste en cas d'indisponibilité du daemon de trousseau Linux.
- **Contraintes** : les tests automatisés (`T-25`) doivent injecter un double/stub de `SecretStore` pour couvrir à la fois les opérations nominales et le refus *fail-closed* lorsque le Keyring est indisponible.
