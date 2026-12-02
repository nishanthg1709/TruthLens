"""Authenticated Text & Context Notes forensic analysis endpoint (Phase 5)."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile

from app.api.routes.analyze import read_upload_bounded
from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.errors import ValidationFailedError
from app.core.request_limits import AnalysisProtection
from app.models.schemas import TextAnalyzeResponse
from app.services.text_analysis import analyze_text_forensics
from app.services.text_validation import validate_pasted_text, validate_text_bytes

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["text-analyze"])


def _run_text_analysis_sync(
    *,
    file_bytes: bytes | None,
    filename: str | None,
    content_type: str | None,
    pasted_text: str | None,
    client_sha256: str | None,
    source_label: str | None,
    claimed_timestamp: str | None,
    claimed_context: str | None,
    settings: Settings,
) -> TextAnalyzeResponse:
    """Validate and analyze text synchronously inside a worker thread."""
    if file_bytes is not None:
        validated = validate_text_bytes(
            file_bytes,
            filename=filename,
            declared_content_type=content_type,
            settings=settings,
        )
    elif pasted_text is not None:
        validated = validate_pasted_text(pasted_text, settings=settings)
    else:
        raise ValidationFailedError(
            "Provide either a UTF-8 .txt file upload or pasted text.",
            code="empty_input",
        )

    return analyze_text_forensics(
        validated,
        client_sha256=client_sha256,
        source_label=source_label,
        claimed_timestamp=claimed_timestamp,
        claimed_context=claimed_context,
    )


def _release_slot_after_worker(
    protection: AnalysisProtection,
    worker: asyncio.Task[TextAnalyzeResponse],
) -> None:
    try:
        if not worker.cancelled():
            worker.exception()
    finally:
        protection.release_analysis()


@router.post("/analyze/text", response_model=TextAnalyzeResponse)
async def analyze_text(
    request: Request,
    file: UploadFile | None = File(default=None),
    text: str | None = Form(default=None),
    client_sha256: str | None = Form(default=None),
    source_label: str | None = Form(default=None),
    claimed_timestamp: str | None = Form(default=None),
    claimed_context: str | None = Form(default=None),
    _current_user: AuthenticatedUser = Depends(get_current_user),
) -> TextAnalyzeResponse:
    """Validate pasted text or a UTF-8 TXT file and return Phase 5 text forensic analysis."""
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
        if file is not None and text is not None:
            await file.close()
            raise ValidationFailedError(
                "Provide either a TXT file upload or pasted text, not both.",
                code="ambiguous_text_input",
            )

        if file is None and text is None:
            raise ValidationFailedError(
                "No text input or TXT file provided.",
                code="empty_input",
            )

        file_bytes: bytes | None = None
        filename: str | None = None
        content_type: str | None = None

        if file is not None:
            filename = file.filename
            content_type = file.content_type
            try:
                file_bytes = await read_upload_bounded(file, settings.max_text_upload_bytes)
            finally:
                await file.close()

        worker = asyncio.create_task(
            asyncio.to_thread(
                _run_text_analysis_sync,
                file_bytes=file_bytes,
                filename=filename,
                content_type=content_type,
                pasted_text=text,
                client_sha256=client_sha256,
                source_label=source_label,
                claimed_timestamp=claimed_timestamp,
                claimed_context=claimed_context,
                settings=settings,
            )
        )

        try:
            return await asyncio.wait_for(
                asyncio.shield(worker),
                timeout=settings.text_analysis_timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            worker.add_done_callback(
                lambda finished: _release_slot_after_worker(protection, finished)
            )
            slot_owned_by_request = False
            raise HTTPException(
                status_code=503,
                detail="Text analysis exceeded the server processing time limit.",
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
