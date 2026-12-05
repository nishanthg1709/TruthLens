"""Health check endpoint."""

from fastapi import APIRouter, HTTPException

from app.core.auth import FirebaseAuthUnavailable, check_firebase_auth_ready
from app.core.config import get_settings
from app.models.schemas import HealthResponse, ReadinessResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Return basic non-sensitive service health information."""
    settings = get_settings()
    return HealthResponse(
        application=settings.app_name,
        status="healthy",
        version=settings.app_version,
    )


@router.get("/ready", response_model=ReadinessResponse)
async def readiness() -> ReadinessResponse:
    """Report analysis code and Firebase public-cert configuration without claiming live verification."""
    settings = get_settings()
    try:
        check_firebase_auth_ready(settings.firebase_project_id)
    except FirebaseAuthUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail="Image analysis authentication is not ready.",
        ) from exc

    return ReadinessResponse(
        status="partial",
        process_status="healthy",
        analysis_status="available",
        authentication_status="configured_unverified",
        protected_analysis_ready=False,
    )
