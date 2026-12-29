"""Contrats d'adaptateurs de livraison OS des notifications (AdminIA L2.4 / ADR-013)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

OsDeliveryResultStatus = Literal["sent", "skipped", "failed"]


@dataclass(frozen=True, slots=True)
class NotificationPayload:
    """Charge minimale transmise au canal OS secondaire (après commit SQLite)."""

    notification_id: str
    kind: str
    title: str
    body: str
    idempotency_key: str


@dataclass(frozen=True, slots=True)
class DeliveryResult:
    """Résultat normalisé d'une tentative de livraison OS (non bloquant)."""

    status: OsDeliveryResultStatus
    reason: str | None = None


class NotificationDeliveryAdapter(Protocol):
    """Protocole asynchrone pour un canal secondaire de notification système."""

    async def deliver(self, payload: NotificationPayload) -> DeliveryResult: ...


class NoopNotificationAdapter:
    """Adaptateur neutre (repli sûr sans environnement graphique ni effet de bord)."""

    async def deliver(self, payload: NotificationPayload) -> DeliveryResult:
        del payload
        return DeliveryResult(status="skipped", reason="NOOP_ADAPTER")
