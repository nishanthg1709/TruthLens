"""Authenticated Evidence Comparison API endpoint (Phase 6)."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import get_settings
from app.core.request_limits import AnalysisProtection
from app.models.schemas import EvidenceCompareRequest, EvidenceCompareResponse
from app.services.comparison import compare_evidence_items

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["compare"])


def _release_slot_after_worker(
    protection: AnalysisProtection,
    worker: asyncio.Task[EvidenceCompareResponse],
) -> None:
    try:
        if not worker.cancelled():
            worker.exception()
    finally:
        protection.release_analysis()


@router.post("/compare", response_model=EvidenceCompareResponse)
async def compare_evidence(
    request: Request,
    payload: EvidenceCompareRequest,
    _current_user: AuthenticatedUser = Depends(get_current_user),
) -> EvidenceCompareResponse:
    """Compare two analyzed evidence payloads (same-modality or supported cross-modal)."""
    settings = get_settings()
    protection: AnalysisProtection = request.app.state.analysis_protection

    allowed, retry_after = protection.consume_rate_limit(_current_user.uid)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Analysis request rate limit exceeded. Retry after the indicated interval.",
            headers={"Retry-After": str(retry_after)},
        )

    if not protection.try_acquire_analysis():
        raise HTTPException(
            status_code=503,
            detail="Analysis capacity is currently full. Retry shortly.",
        )

    slot_owned_by_request = True
    try:
        worker = asyncio.create_task(
            asyncio.to_thread(compare_evidence_items, payload)
        )
        try:
            return await asyncio.wait_for(
                asyncio.shield(worker),
                timeout=min(30.0, float(settings.analysis_timeout_seconds)),
            )
        except asyncio.TimeoutError as exc:
            worker.add_done_callback(
                lambda finished: _release_slot_after_worker(protection, finished)
            )
            slot_owned_by_request = False
            raise HTTPException(
                status_code=503,
                detail="Evidence comparison exceeded the server processing time limit.",
            ) from exc
        except asyncio.CancelledError:
            worker.add_done_callback(
                lambda finished: _release_slot_after_worker(protection, finished)
            )
            slot_owned_by_request = False
            raise
    except ValueError as val_err:
        raise HTTPException(status_code=400, detail=str(val_err)) from val_err
    finally:
        if slot_owned_by_request:
            protection.release_analysis()
