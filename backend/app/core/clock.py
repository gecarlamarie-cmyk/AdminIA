"""Horloge injectable et conversions temporelles IANA/UTC strictes (AdminIA L2.3 / T-07)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.time_utils import format_utc_iso, parse_utc_iso, utc_now

AmbiguousTimePolicy = Literal["reject", "first"]


class Clock(Protocol):
    """Contrat d'horloge métier injectable (UTC conscient) pour des tests déterministes."""

    def now_utc(self) -> datetime: ...


class SystemClock:
    """Horloge système de production retournant l'instant courant en UTC."""

    def now_utc(self) -> datetime:
        return utc_now()


def validate_timezone(tz_name: str) -> ZoneInfo:
    """Valide un identifiant de fuseau horaire IANA via `zoneinfo`."""
    if not isinstance(tz_name, str):
        raise ValueError("Le fuseau horaire doit être une chaîne IANA.")
    clean = tz_name.strip()
    if not clean:
        raise ValueError("Le fuseau horaire IANA ne peut pas être vide.")
    try:
        return ZoneInfo(clean)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Fuseau horaire IANA inconnu ou invalide : {tz_name!r}.") from exc


def _parse_local_datetime(raw: str | datetime) -> datetime:
    if isinstance(raw, datetime):
        return raw
    if not isinstance(raw, str):
        raise ValueError("La date/heure locale doit être une chaîne ISO-8601 ou un datetime.")
    text = raw.strip()
    if not text:
        raise ValueError("La date/heure locale ne peut pas être vide.")
    if text.endswith("Z"):
        text = f"{text[:-1]}+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"Format de date/heure locale invalide : {raw!r}.") from exc


def local_to_utc_iso(
    local_value: str | datetime,
    tz_name: str,
    *,
    ambiguous_policy: AmbiguousTimePolicy = "reject",
) -> str:
    """Convertit un instant local dans un fuseau IANA vers UTC ISO-8601 canonique.

    Règles DST :
    - Heure inexistante (passage à l'heure d'été) : **toujours rejetée** (jamais de glissement silencieux).
    - Heure ambiguë (retour à l'heure d'hiver) : rejetée par défaut (`ambiguous_policy="reject"`),
      ou résolue sur la première occurrence (`fold=0`) si `ambiguous_policy="first"`.
    """
    tz = validate_timezone(tz_name)
    dt = _parse_local_datetime(local_value)

    if dt.tzinfo is not None and dt.utcoffset() is not None:
        return format_utc_iso(dt)

    naive = dt.replace(microsecond=0)
    candidate_0 = naive.replace(tzinfo=tz, fold=0)
    candidate_1 = naive.replace(tzinfo=tz, fold=1)

    utc_0 = candidate_0.astimezone(timezone.utc)
    utc_1 = candidate_1.astimezone(timezone.utc)

    # Heure inexistante : l'aller-retour UTC -> local ne redonne pas l'heure murale demandée.
    roundtrip_0 = utc_0.astimezone(tz).replace(tzinfo=None)
    if roundtrip_0 != naive:
        raise ValueError(
            f"Heure locale inexistante (transition d'heure d'été) dans {tz_name!r} : "
            f"{naive.isoformat()}."
        )

    # Heure ambiguë : deux instants UTC distincts correspondent à la même heure murale.
    if utc_0 != utc_1:
        if ambiguous_policy == "reject":
            raise ValueError(
                f"Heure locale ambiguë (retour d'heure d'hiver) dans {tz_name!r} : "
                f"{naive.isoformat()}. Fournir un horodatage UTC explicite ou un décalage."
            )
        if ambiguous_policy != "first":
            raise ValueError(f"Politique DST invalide : {ambiguous_policy!r}.")

    return format_utc_iso(utc_0)


def utc_to_local_iso(utc_iso: str, tz_name: str) -> str:
    """Convertit un instant UTC ISO-8601 canonique vers l'heure locale IANA avec décalage."""
    tz = validate_timezone(tz_name)
    utc_dt = parse_utc_iso(utc_iso)
    return utc_dt.astimezone(tz).isoformat()
