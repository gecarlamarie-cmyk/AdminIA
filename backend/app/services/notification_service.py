"""Service de notifications in-app et orchestration du canal secondaire OS (L2.4 / T-09, T-10).

Garanties (ADR-013 / H-02) :
- La notification in-app SQLite est la **source de vérité obligatoire**.
- La livraison OS est exécutée **après** le commit SQLite via un adaptateur optionnel.
- Aucun échec, timeout ou absence de démon D-Bus ne peut perdre une notification ni bloquer
  les notifications suivantes.
- Politique anti-rafale : par défaut, au plus `max_os_per_batch=1` notification OS est tentée
  lors d'un lot de rattrapage (la plus récente) ; les autres passent à `skipped` en restant
  intégralement consultables in-app.
- Les données personnelles (`title`, `body`) ne sont jamais journalisées ni écrites en audit.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

from app.connectors.notifications.base import (
    DeliveryResult,
    NoopNotificationAdapter,
    NotificationDeliveryAdapter,
    NotificationPayload,
)
from app.core.clock import Clock, SystemClock
from app.core.logging import get_logger
from app.core.permissions import PermissionAction, PermissionPolicy
from app.core.time_utils import format_utc_iso
from app.db.connection import DatabaseManager, close_connection, open_connection, transaction
from app.repositories.audit_repository import append_audit_event
from app.repositories.notification_repository import (
    NotificationRecord,
    count_notifications,
    get_notification_by_id,
    list_notifications,
    mark_all_notifications_read,
    mark_notification_read,
    update_os_delivery_status,
)
from app.schemas.notifications import (
    NotificationFilter,
    NotificationListResponse,
    NotificationRead,
)
from app.services.reminder_worker import CommittedNotification

logger = get_logger("notifications")

DEFAULT_MAX_OS_PER_BATCH = 1


class NotificationError(RuntimeError):
    """Erreur métier générique du service de notifications."""


class NotificationNotFoundError(NotificationError):
    """Levée lorsqu'une notification demandée est introuvable."""


class NotificationValidationError(NotificationError):
    """Levée lorsqu'un paramètre de notification est invalide."""


def _record_to_read(record: NotificationRecord) -> NotificationRead:
    return NotificationRead(
        id=record.id,
        kind=record.kind,  # type: ignore[arg-type]
        title=record.title,
        body=record.body,
        reference_type=record.reference_type,  # type: ignore[arg-type]
        reference_id=record.reference_id,
        idempotency_key=record.idempotency_key,
        os_delivery_status=record.os_delivery_status,  # type: ignore[arg-type]
        is_read=record.is_read,
        read_at=record.read_at,
        created_at=record.created_at,
    )


def _validate_notification_id(notification_id: str) -> str:
    clean = notification_id.strip() if isinstance(notification_id, str) else ""
    if not clean:
        raise NotificationValidationError("L'identifiant de notification ne peut pas être vide.")
    return clean


class NotificationService:
    """Gestion des notifications in-app et livraison optionnelle vers le canal OS."""

    def __init__(
        self,
        db_manager: DatabaseManager,
        *,
        os_adapter: NotificationDeliveryAdapter | None = None,
        permission_policy: PermissionPolicy | None = None,
        clock: Clock | None = None,
        max_os_per_batch: int | None = DEFAULT_MAX_OS_PER_BATCH,
    ) -> None:
        if max_os_per_batch is not None and max_os_per_batch < 0:
            raise ValueError("max_os_per_batch ne peut pas être négatif.")
        self._db_manager = db_manager
        self._os_adapter: NotificationDeliveryAdapter = os_adapter or NoopNotificationAdapter()
        self._permission_policy = permission_policy or PermissionPolicy()
        self._clock = clock or SystemClock()
        self._max_os_per_batch = max_os_per_batch

    def _now_iso(self) -> str:
        return format_utc_iso(self._clock.now_utc())

    def get_notification(self, notification_id: str) -> NotificationRead:
        """Retourne une notification par identifiant ou lève `NotificationNotFoundError`."""
        self._permission_policy.require(PermissionAction.NOTIFICATION_READ)
        clean_id = _validate_notification_id(notification_id)
        with self._db_manager.connection() as conn:
            record = get_notification_by_id(conn, clean_id)
        if record is None:
            raise NotificationNotFoundError(f"Notification introuvable : {clean_id}.")
        return _record_to_read(record)

    def list_notifications(
        self,
        filters: NotificationFilter | None = None,
    ) -> NotificationListResponse:
        """Liste les notifications locales avec le total et le compteur non lu."""
        self._permission_policy.require(PermissionAction.NOTIFICATION_READ)
        active = filters or NotificationFilter()

        with self._db_manager.connection() as conn:
            rows = list_notifications(
                conn,
                unread_only=active.unread_only,
                kinds=active.kinds,
                reference_type=active.reference_type,
                reference_id=active.reference_id,
                limit=active.limit,
                offset=active.offset,
            )
            total = count_notifications(
                conn,
                unread_only=active.unread_only,
                kinds=active.kinds,
                reference_type=active.reference_type,
                reference_id=active.reference_id,
            )
            unread_count = count_notifications(conn, unread_only=True)

        return NotificationListResponse(
            items=[_record_to_read(row) for row in rows],
            total=total,
            unread_count=unread_count,
            limit=active.limit,
            offset=active.offset,
        )

    def count_unread(self) -> int:
        """Retourne le nombre de notifications non lues."""
        self._permission_policy.require(PermissionAction.NOTIFICATION_READ)
        with self._db_manager.connection() as conn:
            return count_notifications(conn, unread_only=True)

    def mark_as_read(self, notification_id: str) -> NotificationRead:
        """Marque une notification comme lue (idempotent : préserve `read_at`)."""
        self._permission_policy.require(PermissionAction.NOTIFICATION_WRITE)
        clean_id = _validate_notification_id(notification_id)
        now_iso = self._now_iso()

        with self._db_manager.connection() as conn:
            with transaction(conn):
                current = get_notification_by_id(conn, clean_id)
                if current is None:
                    raise NotificationNotFoundError(f"Notification introuvable : {clean_id}.")
                if current.is_read:
                    return _record_to_read(current)
                changed = mark_notification_read(
                    conn,
                    notification_id=clean_id,
                    read_at=now_iso,
                )
                if changed:
                    append_audit_event(
                        conn,
                        actor="user",
                        event_type="notification.read",
                        target_type="notification",
                        target_id=clean_id,
                        metadata={"kind": current.kind},
                        created_at=now_iso,
                    )
                updated = get_notification_by_id(conn, clean_id)
                assert updated is not None

        logger.info(
            "Notification marquée comme lue.",
            extra={
                "event": "notification.read",
                "context": {"notification_id": clean_id, "kind": updated.kind},
            },
        )
        return _record_to_read(updated)

    def mark_all_as_read(self) -> int:
        """Marque toutes les notifications non lues comme lues et retourne le nombre modifié."""
        self._permission_policy.require(PermissionAction.NOTIFICATION_WRITE)
        now_iso = self._now_iso()

        with self._db_manager.connection() as conn:
            with transaction(conn):
                updated_count = mark_all_notifications_read(conn, read_at=now_iso)
                if updated_count > 0:
                    append_audit_event(
                        conn,
                        actor="user",
                        event_type="notification.read_all",
                        target_type="notification",
                        target_id=None,
                        metadata={"updated_count": updated_count},
                        created_at=now_iso,
                    )

        if updated_count > 0:
            logger.info(
                "Notifications marquées comme lues.",
                extra={
                    "event": "notification.read_all",
                    "context": {"updated_count": updated_count},
                },
            )
        return updated_count

    async def dispatch_os_delivery(
        self,
        items: Sequence[CommittedNotification],
    ) -> dict[str, str]:
        """Tente la livraison OS *après commit* sans jamais compromettre les données in-app.

        Retourne un mapping `{notification_id: os_delivery_status}`.
        """
        if not items:
            return {}

        # Anti-rafale : si un plafond par lot est défini, seules les plus récentes tentent l'OS.
        if self._max_os_per_batch is None:
            eligible_ids = {item.notification_id for item in items}
        elif self._max_os_per_batch == 0:
            eligible_ids = set()
        else:
            eligible_ids = {item.notification_id for item in items[-self._max_os_per_batch :]}

        statuses: dict[str, str] = {}
        for item in items:
            if item.notification_id not in eligible_ids:
                result = DeliveryResult(status="skipped", reason="BATCH_COALESCED")
            else:
                payload = NotificationPayload(
                    notification_id=item.notification_id,
                    kind=item.kind,
                    title=item.title,
                    body=item.body,
                    idempotency_key=item.idempotency_key,
                )
                try:
                    raw_result = await self._os_adapter.deliver(payload)
                    if raw_result.status in ("sent", "skipped", "failed"):
                        result = raw_result
                    else:
                        result = DeliveryResult(status="failed", reason="INVALID_ADAPTER_STATUS")
                except Exception as exc:
                    result = DeliveryResult(status="failed", reason=type(exc).__name__)

            statuses[item.notification_id] = result.status
            await asyncio.to_thread(
                self._persist_os_status,
                item.notification_id,
                result.status,
            )

            log_fn = logger.warning if result.status == "failed" else logger.info
            log_fn(
                "Livraison OS de notification traitée.",
                extra={
                    "event": "notification.os_delivery",
                    "context": {
                        "notification_id": item.notification_id,
                        "kind": item.kind,
                        "os_delivery_status": result.status,
                        "reason": result.reason or "OK",
                    },
                },
            )

        return statuses

    def _persist_os_status(self, notification_id: str, status: str) -> None:
        conn = open_connection(
            self._db_manager.db_path,
            enable_wal=False,
            require_wal=True,
        )
        try:
            with transaction(conn):
                update_os_delivery_status(
                    conn,
                    notification_id=notification_id,
                    status=status,
                )
        finally:
            close_connection(conn)
