"""Cross-modal forensic correlation API endpoint (Phase 4)."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.request_limits import AnalysisProtection
from app.models.schemas import CrossModalCorrelateRequest, CrossModalCorrelateResponse
from app.services.cross_modal import run_cross_modal_correlation

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["cross-modal"])


@router.post("/cross-modal/correlate", response_model=CrossModalCorrelateResponse)
async def correlate_evidence(
    request: Request,
    payload: CrossModalCorrelateRequest,
    _current_user: AuthenticatedUser = Depends(get_current_user),
) -> CrossModalCorrelateResponse:
    """Correlate multi-modal forensic observations across submitted evidence payloads.

    Performs:
    - Image <-> Video perceptual hash matching on sampled frames.
    - Video <-> Audio timeline transition alignment (cuts vs amplitude spikes).
    - Image <-> Audio metadata and temporal containment checking.
    - Incident chronology unification.
    - Unified multi-modal evidence synthesis.
    """
    protection: AnalysisProtection = request.app.state.analysis_protection

    allowed, retry_after = protection.consume_rate_limit(_current_user.uid)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Analysis request rate limit exceeded. Retry after the indicated interval.",
            headers={"Retry-After": str(retry_after)},
        )

    try:
        response = run_cross_modal_correlation(payload)
        return response
    except ValueError as val_err:
        raise HTTPException(
            status_code=400,
            detail=str(val_err),
        ) from val_err
    except Exception as exc:
        logger.exception("Cross-modal correlation failed: %s", exc)
        raise HTTPException(
            status_code=500,
            detail="Cross-modal forensic correlation failed unexpectedly.",
        ) from exc
