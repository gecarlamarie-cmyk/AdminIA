"""Route technique de santé du backend local AdminIA."""

from __future__ import annotations

import time
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict

router = APIRouter(prefix="/api/v1", tags=["health"])


class HealthResponse(BaseModel):
    """Réponse minimale sans donnée sensible ni chemin système interne."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]
    service: Literal["adminia-backend"]
    version: str
    environment: Literal["local", "test"]
    host: str
    uptime_seconds: float


@router.get("/health", response_model=HealthResponse, summary="Vérifier l'état du backend")
async def get_health(request: Request) -> HealthResponse:
    """Retourne l'état technique minimal du backend local."""
    settings = request.app.state.settings
    started_at: float = request.app.state.started_at
    uptime = max(0.0, time.monotonic() - started_at)
    return HealthResponse(
        status="ok",
        service="adminia-backend",
        version=settings.app_version,
        environment=settings.environment,
        host=settings.host,
        uptime_seconds=round(uptime, 3),
    )
