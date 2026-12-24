# 10 — Connecteurs Google (Gmail & Google Calendar)

> **Statut du document** : Figé (`J0`) — aligné sur l'état du socle `L1.8`
> **Version** : 1.1.0
> **Date** : 24 décembre 2026
> **État du développement** : Non démarré (prévu en `L5` ; aucune connexion Google créée, aucun identifiant enregistré)

---

## 1. Principes directeurs

- **Un seul compte Google actif** dans le MVP (`RM-01`, contrainte SQLite unique partielle sur `google_accounts.is_active = 1`).
- **Lecture seule stricte** (`gmail.readonly` et `calendar.readonly`) : aucune action d'envoi, de brouillon, de modification ou de suppression n'est autorisée ni implémentée.
- **OAuth 2.0 Desktop + PKCE (S256)** : flux standard recommandé pour les applications installées localement.
- **Aucun secret dans le dépôt, SQLite ou les logs** : la configuration client OAuth locale et les jetons utilisateur sont gérés strictement hors code source.
- **Données externes traitées comme non fiables** : sanitisation systématique avant tout passage vers un modèle IA.

---

## 2. Scopes OAuth 2.0 autorisés (liste blanche stricte)

| Scope | Usage | Obligatoire ? |
|-------|-------|---------------|
| `openid` | Identification technique du compte connecté | Oui |
| `email` | Affichage de l'adresse du compte lié dans les paramètres | Oui |
| `https://www.googleapis.com/auth/gmail.readonly` | Lecture, listage et recherche d'emails | Oui (pour l'agent Gmail) |
| `https://www.googleapis.com/auth/calendar.readonly` | Lecture des calendriers et événements | Oui (pour l'agent Calendar) |

### Scopes explicitement interdits au MVP
- `gmail.send`, `gmail.compose`, `gmail.modify`, `gmail.insert`, `gmail.labels`, `https://mail.google.com/`
- `calendar`, `calendar.events` (lecture/écriture)
- Tout scope Drive, Contacts, Tasks ou autre produit Google non prévu au MVP.

**Contrôle backend obligatoire** : dès le retour OAuth, le backend compare le champ `scope` effectivement retourné à la liste blanche. Si un scope interdit ou imprévu est présent (hors tolérance explicite stricte), la connexion est refusée et les jetons reçus sont révoqués/supprimés.

---

## 3. Flux OAuth 2.0 local (Authorization Code + PKCE)

```text
Utilisateur            Interface locale      Backend FastAPI (127.0.0.1)     Google OAuth 2.0
    |                         |                          |                          |
    |-- "Connecter Google" -->|------------------------->|                          |
    |                         |                          |-- Génère state + PKCE    |
    |                         |                          |   (code_verifier / S256) |
    |                         |                          |-- Ouvre listener loopback|
    |                         |                          |   temporaire éphémère    |
    |                         |<-- URL d'autorisation ---|                          |
    |<-- Consentement --------|---------------------------------------------------->|
    |                         |                          |                          |
    |                         |                          |<-- Callback (?code&state)|
    |                         |                          |-- Vérifie state exact    |
    |                         |                          |-- Échange code + verifier|
    |                         |                          |------------------------->|
    |                         |                          |<-- access & refresh token|
    |                         |                          |-- Vérifie scopes RO      |
    |                         |                          |-- Stocke dans SecretStore|
    |                         |                          |-- Enregistre réf. SQLite |
    |                         |<-- État "connected" -----|                          |
```

### Exigences de sécurité du flux OAuth
1. **Redirection loopback** : `http://127.0.0.1:<port_ephemere>/callback` (conformément aux recommandations OAuth 2.0 pour applications natives/desktop).
2. **PKCE obligatoire** : `code_challenge_method = S256` et `code_verifier` cryptographiquement aléatoire conservé en mémoire vive uniquement pendant la transaction (avec expiration courte, ex. 5 min).
3. **Anti-CSRF (`state`)** : valeur aléatoire haute entropie comparée en temps constant (`hmac.compare_digest`).
4. **Fermeture immédiate du callback** : le listener temporaire est détruit dès réception d'une réponse valide ou à expiration.
5. **Mode « application de test » Google Cloud** : documenter pour l'utilisateur lors de l'installation future qu'un projet Google Cloud personnel en mode « Testing » peut voir ses *refresh tokens* expirer après 7 jours (comportement normal côté Google). Le backend doit gérer cette expiration proprement (`reconnect_required`).

---

## 4. Gestion du cycle de vie des jetons

| Événement | Comportement attendu |
|-----------|---------------------|
| **Stockage** | Ensemble `{access_token, refresh_token, expires_at, scopes}` stocké dans `SecretStore` sous une clé opaque (référencée par `google_accounts.token_secret_ref`). Jamais en clair dans SQLite ni dans les logs. |
| **Utilisation** | L'agent ne manipule jamais le jeton. Seul le connecteur HTTP interne attache l'en-tête `Authorization: Bearer ...`. |
| **Rafraîchissement** | Automatique si `access_token` expire dans moins de 5 minutes. Un verrou asynchrone (`asyncio.Lock`) évite les rafraîchissements concurrents. |
| **Erreur `invalid_grant` / révocation distante** | Passage immédiat de `google_accounts.status` à `reconnect_required`, suppression des jetons locaux invalides, émission d'une notification interne `connector_warning`. |
| **Déconnexion manuelle** | 1) Appel au endpoint de révocation Google (best effort si en ligne), 2) suppression définitive dans `SecretStore`, 3) passage en statut `revoked` et désactivation (`is_active = 0`) permettant la connexion ultérieure d'un compte. |

---

## 5. Contrat du connecteur Gmail API (lecture seule)

### Opérations utilisées
- `users.messages.list` : listage avec filtre de recherche (`q`), `maxResults` borné (défaut 20, plafond 50), `pageToken`.
- `users.messages.get` : récupération d'un message (`format=metadata` pour le tri/listage ; `format=full` uniquement à la demande ciblée).
- `users.threads.get` : récupération d'un fil de discussion borné.
- `users.labels.list` : lecture des libellés existants pour enrichir les filtres.

### Règles de sanitisation et minimisation
- **Priorité au texte brut (`text/plain`)**. Si seul `text/html` est présent : extraction sécurisée du texte lisible après suppression des balises `<script>`, `<style>`, commentaires HTML, pixels de suivi et éléments invisibles.
- **Troncature bornée** : plafond de caractères par email avant envoi au fournisseur IA (configurable, ex. 8 000 caractères).
- **Pièces jointes** : uniquement la liste des métadonnées (nom, type MIME, taille). **Aucun téléchargement automatique** ; une pièce jointe n'est importée dans le module documentaire que sur action explicite de l'utilisateur (`source_kind = 'gmail_attachment_manual'`).
- **Pas de réplication intégrale** : AdminIA n'aspire pas toute la boîte mail dans SQLite.

---

## 6. Contrat du connecteur Google Calendar API (lecture seule)

### Opérations utilisées
- `calendarList.list` : découverte des calendriers visibles du compte.
- `events.list` : récupération d'événements sur une fenêtre bornée (`timeMin`, `timeMax`, max 31 jours par requête standard, `singleEvents=true` pour déplier les récurrences, `orderBy=startTime`).
- `events.get` : détail d'un événement unique.

### Normalisation et règles métier
- **Événements sur la journée entière (`all-day`)** : traités explicitement comme dates locales `YYYY-MM-DD` (sans décalage parasite dû à UTC).
- **Événements horodatés** : convertis en UTC en interne et réaffichés dans le fuseau horaire IANA de l'utilisateur (`user_timezone`).
- **Calcul de créneaux libres et détection de conflits** : effectués de façon **déterministe en Python** (jamais confiés au calcul mental du LLM).
- **Descriptions d'événements et invitations externes** : traitées comme données non fiables (`<untrusted_data source="calendar">`) car n'importe qui peut envoyer une invitation contenant du texte malveillant.

---

## 7. Résilience, quotas et erreurs

| Code / Situation | Traitement |
|------------------|------------|
| Timeout réseau | Timeout HTTP explicite (ex. 10–15 s) |
| `429 Too Many Requests` / `500`–`504` | Max 2 retries avec *exponential backoff* + jitter |
| `401 Unauthorized` | Un seul essai de rafraîchissement de jeton ; si échec → `reconnect_required` |
| `403 Insufficient Permissions` | Pas de retry ; journalisation `permission.denied`, alerte utilisateur |
| Réseau coupé | Retour structuré `CONNECTOR_OFFLINE` sans bloquer les autres fonctions locales |
