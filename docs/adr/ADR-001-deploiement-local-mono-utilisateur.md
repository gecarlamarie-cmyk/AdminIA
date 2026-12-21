# ADR-001 — Déploiement local mono-utilisateur

- **Statut** : Acceptée
- **Date** : 21 décembre 2026
- **Références** : `00_VISION_PROJET.md`, `04_ARCHITECTURE_TECHNIQUE.md`, `07_SECURITE_ET_PERMISSIONS.md`

## Contexte
AdminIA est une application personnelle manipulant des emails, des agendas, des tâches privées et des documents sensibles. L'utilisateur exige le contrôle total de ses données et exclut tout hébergement public au MVP.

## Décision
Déployer AdminIA exclusivement **en local sur l'ordinateur personnel de l'utilisateur**, en mode **mono-utilisateur**, avec un serveur HTTP lié strictement à l'adresse de bouclage **`127.0.0.1`**.

## Alternatives écartées
- **Hébergement cloud / VPS public** : expose une surface d'attaque réseau importante, impose une authentification multi-utilisateurs, un reverse proxy TLS et un hébergement payant (exclu par EX-06).
- **Architecture multi-tenant** : complexité inutile pour un usage strictement personnel.

## Conséquences
- **Positives** : souveraineté des données, surface réseau minimale, absence de coût d'infrastructure serveur, fonctionnement hors ligne des fonctions locales.
- **Contraintes** : les rappels nécessitent que la machine soit allumée (compensé par la reprise des rappels `missed` au redémarrage). L'API doit tout de même protéger contre les risques locaux (CORS strict, validation `Host`, verrou de processus unique).
