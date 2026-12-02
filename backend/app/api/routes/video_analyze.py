"""Video forensic analysis endpoint."""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile

from app.api.routes.analyze import read_upload_bounded
from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.errors import ValidationFailedError
from app.core.request_limits import AnalysisProtection
from app.models.schemas import VideoAnalyzeResponse
from app.services.hashing import compute_sha256
from app.services.video_frames import sample_and_analyze_frames
from app.services.video_metadata import build_video_properties
from app.services.video_synthesis import (
    build_video_assessment,
    build_video_integrity,
    get_video_disclosures,
)
from app.services.video_temporal import analyze_temporal_continuity
from app.services.video_validation import validate_video_bytes

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["video-analyze"])


def _analyze_video_data(
    data: bytes,
    filename: str | None,
    client_sha256: str | None,
    sample_count: int | None,
    settings: Settings,
) -> VideoAnalyzeResponse:
    """Run video decoding, frame extraction, and temporal analysis synchronously in a worker thread."""
    digest = compute_sha256(data)
    validated, tmp_path = validate_video_bytes(
        data,
        filename=filename,
        settings=settings,
    )

    try:
        properties = build_video_properties(validated)
        count = (
            sample_count
            if sample_count and 3 <= sample_count <= 24
            else settings.video_default_sample_count
        )
        frames, arrays = sample_and_analyze_frames(
            tmp_path,
            validated.duration,
            sample_count=count,
            ffmpeg_bin=settings.ffmpeg_bin,
        )
        temporal = analyze_temporal_continuity(frames, arrays)
        integrity = build_video_integrity(digest, client_sha256)
        assessment = build_video_assessment(properties, integrity, frames, temporal)
        disclosures = get_video_disclosures()

        return VideoAnalyzeResponse(
            success=True,
            application="TruthLens",
            module="video_forensics",
            video_properties=properties,
            integrity=integrity,
            sampled_frames=frames,
            temporal_analysis=temporal,
            assessment=assessment,
            disclosures=disclosures,
        )
    finally:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _release_slot_after_worker(
    protection: AnalysisProtection,
    worker: asyncio.Task[VideoAnalyzeResponse],
) -> None:
    try:
        if not worker.cancelled():
            worker.exception()
    finally:
        protection.release_analysis()


@router.post("/analyze/video", response_model=VideoAnalyzeResponse)
async def analyze_video(
    request: Request,
    file: UploadFile = File(...),
    client_sha256: str | None = Form(default=None),
    sample_count: int | None = Form(default=None),
    _current_user: AuthenticatedUser = Depends(get_current_user),
) -> VideoAnalyzeResponse:
    """Validate an uploaded video and return Phase 2 video forensic analysis results.

    Evaluates container integrity, stream characteristics, deterministic frame samples,
    visual differences (MAD/MSE), and temporal continuity.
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
            data = await read_upload_bounded(file, settings.max_video_upload_bytes)
        finally:
            await file.close()

        if not data:
            raise ValidationFailedError("Empty file rejected.", code="empty_file")

        worker = asyncio.create_task(
            asyncio.to_thread(
                _analyze_video_data,
                data,
                file.filename,
                client_sha256,
                sample_count,
                settings,
            )
        )

        try:
            return await asyncio.wait_for(
                asyncio.shield(worker),
                timeout=settings.video_analysis_timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            worker.add_done_callback(
                lambda finished: _release_slot_after_worker(protection, finished)
            )
            slot_owned_by_request = False
            raise HTTPException(
                status_code=503,
                detail="Video analysis exceeded the server processing time limit.",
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
