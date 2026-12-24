"""Point d'entrée du backend local Python/FastAPI AdminIA (socle L1.2)."""

from __future__ import annotations

import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI

from app.api.health import router as health_router
from app.core.config import ALLOWED_LOOPBACK_HOST, Settings, load_settings
from app.core.logging import configure_logging, get_logger, shutdown_logging
from app.core.paths import ensure_dirs, resolve_paths
from app.core.permissions import PermissionPolicy
from app.core.process_lock import ProcessLock, ProcessLockError
from app.db.connection import DatabaseError, DatabaseManager
from app.db.migrations import apply_migrations
from app.security.file_permissions import enforce_private_permissions
from app.security.http_security import (
    HostValidationMiddleware,
    LocalOnlyMiddleware,
    SecurityHeadersMiddleware,
    StrictCORSMiddleware,
)
from app.security.linux_keyring import LinuxKeyringSecretStore

logger = get_logger("startup")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Fabrique l'application FastAPI sans acquérir le verrou ni ouvrir la base à l'import."""
    resolved_settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        paths = resolve_paths(
            app_name=resolved_settings.app_name,
            data_dir_override=resolved_settings.data_dir,
        )
        ensure_dirs(paths)
        enforce_private_permissions(paths)
        configure_logging(
            level=resolved_settings.log_level,
            log_file=paths.log_file,
            service="adminia-backend",
            version=resolved_settings.app_version,
            environment=resolved_settings.environment,
            enable_console=resolved_settings.environment == "local",
        )

        lock = ProcessLock(paths.lock_file)
        lock.acquire()
        db_manager = DatabaseManager(paths.database_file)
        try:
            db_manager.initialize()
            with db_manager.connection() as conn:
                migration_result = apply_migrations(
                    conn,
                    pre_migration_backup_dir=paths.backups_dir,
                )
            enforce_private_permissions(paths)

            application.state.settings = resolved_settings
            application.state.paths = paths
            application.state.process_lock = lock
            application.state.db_manager = db_manager
            application.state.schema_version = migration_result.current_version
            application.state.permission_policy = PermissionPolicy()
            application.state.secret_store = LinuxKeyringSecretStore(
                service_name=resolved_settings.app_name
            )
            application.state.started_at = time.monotonic()
            logger.info(
                "AdminIA backend démarré.",
                extra={
                    "event": "startup.completed",
                    "context": {
                        "host": resolved_settings.host,
                        "port": resolved_settings.port,
                        "environment": resolved_settings.environment,
                        "schema_version": migration_result.current_version,
                    },
                },
            )
            yield
        finally:
            db_manager.close()
            lock.release()
            logger.info(
                "AdminIA backend arrêté proprement.",
                extra={"event": "shutdown.completed"},
            )
            shutdown_logging()

    application = FastAPI(
        title="AdminIA Backend",
        version=resolved_settings.app_version,
        docs_url="/docs" if resolved_settings.environment == "local" else None,
        redoc_url=None,
        openapi_url="/openapi.json" if resolved_settings.environment == "local" else None,
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.permission_policy = PermissionPolicy()
    application.state.secret_store = LinuxKeyringSecretStore(
        service_name=resolved_settings.app_name
    )
    application.state.started_at = time.monotonic()

    # Ordre d'exécution effectif (le dernier ajouté est le plus externe) :
    # LocalOnly -> HostValidation -> StrictCORS -> SecurityHeaders -> routes.
    application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(
        StrictCORSMiddleware,
        allowed_origins=resolved_settings.cors_allowed_origins,
    )
    application.add_middleware(
        HostValidationMiddleware,
        allowed_hosts=resolved_settings.allowed_hosts,
    )
    application.add_middleware(LocalOnlyMiddleware)

    application.include_router(health_router)
    return application


# Instance ASGI destinée à Uvicorn (`uvicorn app.main:app --host 127.0.0.1`).
app = create_app()


def main() -> None:
    """Lance Uvicorn strictement sur 127.0.0.1 avec gestion propre des erreurs de démarrage."""
    try:
        settings = load_settings()
    except Exception as exc:
        print(f"Configuration AdminIA invalide : {exc}", file=sys.stderr)
        raise SystemExit(2) from exc

    if settings.host != ALLOWED_LOOPBACK_HOST:
        print(
            f"Exposition réseau refusée : host doit être '{ALLOWED_LOOPBACK_HOST}'.",
            file=sys.stderr,
        )
        raise SystemExit(2)

    configure_logging(
        level=settings.log_level,
        log_file=None,
        service="adminia-backend",
        version=settings.app_version,
        environment=settings.environment,
        enable_console=True,
    )

    try:
        uvicorn.run(
            create_app(settings),
            host=ALLOWED_LOOPBACK_HOST,
            port=settings.port,
            log_level=settings.log_level.lower(),
            proxy_headers=False,
        )
    except (ProcessLockError, DatabaseError, PermissionError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
    finally:
        shutdown_logging()


if __name__ == "__main__":
    main()
