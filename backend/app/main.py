"""TruthLens API application entrypoint."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import analyze, audio_analyze, compare, cross_modal, health, text_analyze, video_analyze
from app.core.body_limit import RequestBodyLimitMiddleware
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.request_limits import AnalysisProtection


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title="TruthLens API",
        version=settings.app_version,
        description=(
            "TruthLens — See beyond the image. Verify what is real.\n\n"
            "Phase 3 provides comprehensive forensic analysis and evidence aggregation, "
            "synthesizing metadata/EXIF provenance, JPEG Error Level Analysis (ELA), "
            "noise residual statistics, 2D FFT frequency domain characteristics, and "
            "regional anomaly spatial consistency. Exact GPS coordinates are withheld "
            "by default. TruthLens provides explainable statistical observations without "
            "producing speculative authenticity percentages or binary manipulation verdicts."
        ),
        docs_url="/docs",
        openapi_url="/openapi.json",
    )

    app.state.analysis_protection = AnalysisProtection(
        requests=settings.analysis_rate_limit_requests,
        window_seconds=settings.analysis_rate_limit_window_seconds,
        max_concurrent=settings.analysis_max_concurrent,
    )
    app.add_middleware(
        RequestBodyLimitMiddleware,
        max_body_bytes=settings.max_upload_bytes + settings.max_request_body_overhead_bytes,
        path_limits={
            "/api/v1/analyze": settings.max_upload_bytes
            + settings.max_request_body_overhead_bytes,
            "/api/v1/analyze/video": settings.max_video_upload_bytes
            + settings.max_request_body_overhead_bytes,
            "/api/v1/analyze/audio": settings.max_audio_upload_bytes
            + settings.max_request_body_overhead_bytes,
            "/api/v1/analyze/text": settings.max_text_upload_bytes
            + settings.max_request_body_overhead_bytes,
            "/api/v1/cross-modal/correlate": 10 * 1024 * 1024,
            "/api/v1/compare": 5 * 1024 * 1024,
        },
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(health.router)
    app.include_router(analyze.router)
    app.include_router(video_analyze.router)
    app.include_router(audio_analyze.router)
    app.include_router(text_analyze.router)
    app.include_router(cross_modal.router)
    app.include_router(compare.router)

    return app


app = create_app()
