"""Audio forensic analysis endpoint."""

from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile

from app.api.routes.analyze import read_upload_bounded
from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.errors import ValidationFailedError
from app.core.request_limits import AnalysisProtection
from app.models.schemas import AudioAnalyzeResponse
from app.services.audio_metadata import build_audio_properties
from app.services.audio_signal import analyze_audio_signals
from app.services.audio_synthesis import (
    build_audio_assessment,
    build_audio_integrity,
    get_audio_disclosures,
)
from app.services.audio_validation import validate_audio_bytes
from app.services.hashing import compute_sha256

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["audio-analyze"])


def _analyze_audio_data(
    data: bytes,
    filename: str | None,
    client_sha256: str | None,
    settings: Settings,
) -> AudioAnalyzeResponse:
    """Run audio container validation and signal analysis synchronously in a worker thread."""
    start_time = time.perf_counter()
    digest = compute_sha256(data)
    validated, tmp_path = validate_audio_bytes(
        data,
        filename=filename,
        settings=settings,
    )

    try:
        properties = build_audio_properties(validated)
        waveform, freq, temporal, quality = analyze_audio_signals(
            tmp_path,
            validated,
            ffmpeg_bin=settings.ffmpeg_bin,
            timeout_seconds=min(30.0, float(settings.audio_analysis_timeout_seconds)),
        )
        integrity = build_audio_integrity(digest, client_sha256)
        assessment = build_audio_assessment(
            properties,
            integrity,
            waveform,
            freq,
            temporal,
            quality,
        )
        disclosures = get_audio_disclosures()
        analysis_id = f"aud_{uuid.uuid4().hex[:12]}"
        duration_ms = round((time.perf_counter() - start_time) * 1000.0, 2)

        return AudioAnalyzeResponse(
            success=True,
            application="TruthLens",
            module="audio_forensics",
            analysis_id=analysis_id,
            audio_properties=properties,
            integrity=integrity,
            waveform_analysis=waveform,
            frequency_analysis=freq,
            temporal_analysis=temporal,
            quality_indicators=quality,
            assessment=assessment,
            disclosures=disclosures,
            processing_duration_ms=duration_ms,
        )
    finally:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _release_slot_after_worker(
    protection: AnalysisProtection,
    worker: asyncio.Task[AudioAnalyzeResponse],
) -> None:
    try:
        if not worker.cancelled():
            worker.exception()
    finally:
        protection.release_analysis()


@router.post("/analyze/audio", response_model=AudioAnalyzeResponse)
async def analyze_audio(
    request: Request,
    file: UploadFile = File(...),
    client_sha256: str | None = Form(default=None),
    _current_user: AuthenticatedUser = Depends(get_current_user),
) -> AudioAnalyzeResponse:
    """Validate an uploaded audio file and return Phase 3 audio forensic analysis results.

    Evaluates container integrity, stream characteristics, 32-bit floating-point waveform
    dynamics, 2D spectral FFT distribution across 7 acoustic bands, temporal segment continuity,
    and lossy compression artifacts.
    """
    settings = get_settings()
    protection = request.app.state.analysis_protection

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
        try:
            data = await read_upload_bounded(file, settings.max_audio_upload_bytes)
        finally:
            await file.close()

        if not data:
            raise ValidationFailedError("Empty file rejected.", code="empty_file")

        worker = asyncio.create_task(
            asyncio.to_thread(
                _analyze_audio_data,
                data,
                file.filename,
                client_sha256,
                settings,
            )
        )

        try:
            return await asyncio.wait_for(
                asyncio.shield(worker),
                timeout=settings.audio_analysis_timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            worker.add_done_callback(
                lambda finished: _release_slot_after_worker(protection, finished)
            )
            slot_owned_by_request = False
            raise HTTPException(
                status_code=503,
                detail="Audio analysis exceeded the server processing time limit.",
            ) from exc
        except asyncio.CancelledError:
            worker.add_done_callback(
                lambda finished: _release_slot_after_worker(protection, finished)
            )
            slot_owned_by_request = False
            raise
    finally:
        if slot_owned_by_request:
            protection.release_analysis()
