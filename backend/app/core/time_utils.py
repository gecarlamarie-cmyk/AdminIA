"""Utilitaires temporels UTC ISO-8601 partagés (bibliothèque standard uniquement)."""

from __future__ import annotations

from datetime import datetime, timezone

UTC_ISO_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def utc_now() -> datetime:
    """Retourne l'instant courant conscient en UTC (précision seconde)."""
    return datetime.now(timezone.utc).replace(microsecond=0)


def format_utc_iso(value: datetime) -> str:
    """Normalise un `datetime` conscient en chaîne canonique `YYYY-MM-DDTHH:MM:SSZ`."""
    if not isinstance(value, datetime):
        raise ValueError("La date/heure doit être une instance de datetime.")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(
            "Les dates/heures naïves (sans fuseau horaire) sont interdites : "
            "fournir un horodatage UTC ou avec décalage explicite."
        )
    return value.astimezone(timezone.utc).replace(microsecond=0).strftime(UTC_ISO_FORMAT)


def parse_utc_iso(raw: str) -> datetime:
    """Analyse une chaîne ISO-8601 avec fuseau explicite et la convertit en UTC."""
    if not isinstance(raw, str):
        raise ValueError("L'horodatage ISO-8601 doit être une chaîne de caractères.")
    text = raw.strip()
    if not text:
        raise ValueError("L'horodatage ISO-8601 ne peut pas être vide.")
    if text.endswith("Z"):
        text = f"{text[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"Format d'horodatage ISO-8601 invalide : {raw!r}.") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(
            "Les dates/heures naïves (sans fuseau horaire) sont interdites : "
            "ajouter 'Z' ou un décalage explicite."
        )
    return parsed.astimezone(timezone.utc).replace(microsecond=0)


def normalize_utc_iso(value: str | datetime) -> str:
    """Convertit un `str` ISO-8601 ou un `datetime` conscient en UTC canonique."""
    if isinstance(value, datetime):
        return format_utc_iso(value)
    if isinstance(value, str):
        return format_utc_iso(parse_utc_iso(value))
    raise ValueError("Type d'horodatage invalide (attendu : str ISO-8601 ou datetime conscient).")
