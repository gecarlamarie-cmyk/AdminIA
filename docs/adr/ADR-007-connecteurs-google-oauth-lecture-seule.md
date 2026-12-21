# ADR-007 — Connecteurs Google Gmail & Calendar en lecture seule (OAuth 2.0 + PKCE)

- **Statut** : Acceptée
- **Date** : 21 décembre 2026
- **Références** : `07_SECURITE_ET_PERMISSIONS.md`, `10_CONNECTEURS_GOOGLE.md`

## Contexte
AdminIA doit consulter la messagerie Google Gmail et le calendrier Google Calendar d'un unique compte personnel tout en excluant explicitement l'envoi d'emails, la modification/suppression d'événements et la gestion multi-comptes au MVP.

## Décision
1. Implémenter deux adaptateurs dédiés en **lecture seule structurelle** (`EmailReadConnector` et `CalendarReadConnector`) sans aucune méthode d'écriture.
2. Utiliser le flux **OAuth 2.0 Desktop (loopback) + PKCE (S256)** avec paramètre `state` anti-CSRF.
3. Restreindre la liste blanche des scopes à `openid`, `email`, `gmail.readonly`, `calendar.readonly`.
4. Imposer un **unique compte Google actif** en base via index unique partiel.
5. Conserver les jetons exclusivement dans `SecretStore` (jamais dans SQLite ni dans les logs).

## Alternatives écartées
- **Scopes larges lecture/écriture « pour anticiper le futur »** : augmente considérablement le risque en cas de compromission ou d'erreur logicielle et viole le principe de moindre privilège.
- **Stockage des jetons dans SQLite en clair ou un fichier `token.json` non protégé** : vulnérable au vol de jetons (exclu).

## Conséquences
- **Positives** : impossibilité technique d'envoyer un email ou de modifier un événement dans le MVP, conformité OAuth native, révocation simple.
- **Contraintes** : si une évolution post-MVP autorise des brouillons ou événements assistés, un nouvel ADR et un nouveau consentement OAuth explicite seront requis.
