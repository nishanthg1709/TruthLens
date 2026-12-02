"""Image analysis endpoint (Phase 3: validation + SHA-256 + 5 forensic modules + Evidence Synthesis)."""

import asyncio
import logging
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.errors import PayloadTooLargeError, ValidationFailedError
from app.core.request_limits import AnalysisProtection
from app.models.schemas import (
    AIModelStatus,
    AnalyzeResponse,
    Assessment,
    ImageProperties,
)
from app.services.ai_model import check_ai_model_status, run_ai_detection
from app.services.cross_modal import compute_image_dhash_from_bytes
from app.services.ela import build_ela_analysis
from app.services.frequency import build_frequency_analysis
from app.services.hashing import compute_sha256
from app.services.metadata import build_metadata_analysis
from app.services.noise import build_noise_analysis
from app.services.regional import build_regional_analysis
from app.services.synthesis import build_synthesis_analysis
from app.services.validation import validate_image

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["analyze"])
UPLOAD_READ_CHUNK_BYTES = 64 * 1024


async def read_upload_bounded(file: UploadFile, max_bytes: int) -> bytes:
    """Read an upload incrementally and reject it before retaining excess bytes."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(min(UPLOAD_READ_CHUNK_BYTES, max_bytes - total + 1))
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise PayloadTooLargeError("The uploaded file exceeds the configured size limit.")
        chunks.append(chunk)
    return b"".join(chunks)


def _analyze_image_data(
    data: bytes,
    filename: str | None,
    content_type: str | None,
    settings: Settings,
) -> AnalyzeResponse:
    """Run synchronous decoding and CPU-heavy analysis outside the event loop."""
    validated = validate_image(
        data,
        filename=filename,
        declared_content_type=content_type,
        settings=settings,
    )
    digest = compute_sha256(data)
    metadata_analysis = build_metadata_analysis(data, validated.format)
    ela_analysis = build_ela_analysis(data, validated.format, quality=settings.ela_default_quality)
    noise_analysis = build_noise_analysis(data, validated.format, sigma=settings.noise_default_sigma)
    frequency_analysis = build_frequency_analysis(
        data, validated.format, max_dimension=settings.fft_max_dimension
    )
    regional_analysis = build_regional_analysis(
        data,
        validated.format,
        grid_size=(settings.regional_grid_rows, settings.regional_grid_cols),
        edge_threshold=settings.regional_edge_threshold,
        ela_analysis=ela_analysis,
        noise_analysis=noise_analysis,
    )
    dhash_val = compute_image_dhash_from_bytes(data)
    properties = ImageProperties(
        filename=validated.filename,
        format=validated.format,
        mime_type=validated.mime_type,
        size_bytes=validated.size_bytes,
        size_readable=validated.size_readable,
        width=validated.width,
        height=validated.height,
        aspect_ratio=validated.aspect_ratio,
        pixel_count=validated.pixel_count,
        mode=validated.mode,
        has_transparency=validated.has_transparency,
        perceptual_hash=dhash_val,
    )
    synthesis_analysis = build_synthesis_analysis(
        analyses=[
            metadata_analysis,
            ela_analysis,
            noise_analysis,
            frequency_analysis,
            regional_analysis,
        ],
        image_properties=properties,
        image_format=validated.format,
    )
    synthesis_summary = (
        synthesis_analysis.details.evidence_summary.synthesis_statement
        if synthesis_analysis.details and hasattr(synthesis_analysis.details, "evidence_summary")
        else "Forensic analysis and evidence synthesis completed."
    )
    synthesis_limitations = synthesis_analysis.limitations or []

    try:
        ai_model_status, _ = run_ai_detection(data, validated.format)
    except Exception as exc:
        logger.warning("Optional AI detection model execution failed gracefully: %s", exc)
        ai_model_status = AIModelStatus(
            available=False,
            status="failed",
            message="AI detection model unavailable — traditional forensic analysis is still active.",
            warning=str(exc),
        )

    return AnalyzeResponse(
        success=True,
        application="TruthLens",
        phase="phase_3",
        image_properties=properties,
        perceptual_hash=dhash_val,
        sha256=digest,
        analyses=[
            metadata_analysis,
            ela_analysis,
            noise_analysis,
            frequency_analysis,
            regional_analysis,
            synthesis_analysis,
        ],
        assessment=Assessment(
            status="COMPLETE",
            summary=synthesis_summary,
            limitations=list(synthesis_limitations),
        ),
        ai_model=ai_model_status,
        model_status=ai_model_status.message,
    )


def _release_slot_after_worker(
    protection: AnalysisProtection,
    worker: asyncio.Task[AnalyzeResponse],
) -> None:
    try:
        if not worker.cancelled():
            worker.exception()
    finally:
        protection.release_analysis()


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze_image(
    request: Request,
    file: UploadFile = File(...),
    _current_user: AuthenticatedUser = Depends(get_current_user),
) -> AnalyzeResponse:
    """Validate an uploaded image and return Phase 3 forensic analysis results.

    Phase 3 adds Evidence Aggregation & Synthesis across Metadata, Error Level Analysis (ELA),
    Noise Residual, 2D FFT Frequency Spectrum, and Spatial Consistency.
    This endpoint never invents authenticity scores or fabricated forensic findings.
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
            data = await read_upload_bounded(file, settings.max_upload_bytes)
        finally:
            await file.close()
        if not data:
            raise ValidationFailedError("Empty file rejected.", code="empty_file")

        worker = asyncio.create_task(
            asyncio.to_thread(
                _analyze_image_data,
                data,
                file.filename,
                file.content_type,
                settings,
            )
        )
        try:
            return await asyncio.wait_for(
                asyncio.shield(worker),
                timeout=settings.analysis_timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            worker.add_done_callback(
                lambda finished: _release_slot_after_worker(protection, finished)
            )
            slot_owned_by_request = False
            raise HTTPException(
                status_code=503,
                detail="Analysis exceeded the server processing time limit.",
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
