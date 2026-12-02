"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import List, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-based settings for the TruthLens API."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    app_name: str = Field(default="TruthLens", alias="APP_NAME")
    app_version: str = Field(default="1.0.0", alias="APP_VERSION")
    debug: bool = Field(default=False, alias="DEBUG")
    environment: Literal["development", "production"] = Field(
        default="development", alias="ENVIRONMENT"
    )
    firebase_project_id: str | None = Field(default=None, alias="FIREBASE_PROJECT_ID")
    analysis_rate_limit_requests: int = Field(default=20, alias="ANALYSIS_RATE_LIMIT_REQUESTS", ge=1)
    analysis_rate_limit_window_seconds: int = Field(
        default=60, alias="ANALYSIS_RATE_LIMIT_WINDOW_SECONDS", ge=1
    )
    analysis_max_concurrent: int = Field(default=2, alias="ANALYSIS_MAX_CONCURRENT", ge=1)
    analysis_timeout_seconds: int = Field(default=90, alias="ANALYSIS_TIMEOUT_SECONDS", ge=1)
    max_request_body_overhead_bytes: int = Field(
        default=1_048_576, alias="MAX_REQUEST_BODY_OVERHEAD_BYTES", ge=1024
    )

    cors_origins: List[str] | str = Field(default_factory=list, alias="CORS_ORIGINS")

    max_upload_bytes: int = Field(default=15 * 1024 * 1024, alias="MAX_UPLOAD_BYTES", ge=1)
    max_video_upload_bytes: int = Field(
        default=50 * 1024 * 1024, alias="MAX_VIDEO_UPLOAD_BYTES", ge=1
    )
    max_video_duration_seconds: float = Field(
        default=300.0, alias="MAX_VIDEO_DURATION_SECONDS", gt=0.0
    )
    max_video_dimension: int = Field(default=4096, alias="MAX_VIDEO_DIMENSION", ge=16)
    video_analysis_timeout_seconds: int = Field(
        default=90, alias="VIDEO_ANALYSIS_TIMEOUT_SECONDS", ge=1
    )
    video_default_sample_count: int = Field(
        default=8, alias="VIDEO_DEFAULT_SAMPLE_COUNT", ge=3, le=24
    )
    ffmpeg_bin: str = Field(default="ffmpeg", alias="FFMPEG_BIN")
    ffprobe_bin: str = Field(default="ffprobe", alias="FFPROBE_BIN")
    supported_video_formats: tuple[str, ...] = ("mp4", "mov", "webm", "mkv", "avi")

    max_audio_upload_bytes: int = Field(
        default=25 * 1024 * 1024, alias="MAX_AUDIO_UPLOAD_BYTES", ge=1
    )
    max_audio_duration_seconds: float = Field(
        default=300.0, alias="MAX_AUDIO_DURATION_SECONDS", gt=0.0
    )
    audio_analysis_timeout_seconds: int = Field(
        default=60, alias="AUDIO_ANALYSIS_TIMEOUT_SECONDS", ge=1
    )
    supported_audio_formats: tuple[str, ...] = (
        "wav",
        "mp3",
        "m4a",
        "aac",
        "ogg",
        "flac",
        "webm",
    )

    max_text_upload_bytes: int = Field(
        default=2 * 1024 * 1024, alias="MAX_TEXT_UPLOAD_BYTES", ge=1
    )
    max_text_characters: int = Field(
        default=100_000, alias="MAX_TEXT_CHARACTERS", ge=1
    )
    text_analysis_timeout_seconds: int = Field(
        default=30, alias="TEXT_ANALYSIS_TIMEOUT_SECONDS", ge=1
    )
    supported_text_formats: tuple[str, ...] = ("txt",)

    max_image_dimension: int = Field(default=12_000, alias="MAX_IMAGE_DIMENSION", ge=1)
    max_pixel_count: int = Field(
        default=40_000_000, alias="MAX_PIXEL_COUNT", ge=1, le=40_000_000
    )
    ela_default_quality: int = Field(
        default=90,
        alias="ELA_DEFAULT_QUALITY",
        ge=1,
        le=100,
    )
    noise_default_sigma: float = Field(
        default=1.0,
        alias="NOISE_DEFAULT_SIGMA",
        gt=0.0,
        le=50.0,
    )
    fft_max_dimension: int = Field(
        default=2048,
        alias="FFT_MAX_DIMENSION",
        ge=64,
        le=12_000,
    )
    regional_grid_rows: int = Field(
        default=4,
        alias="REGIONAL_GRID_ROWS",
        ge=1,
        le=16,
    )
    regional_grid_cols: int = Field(
        default=4,
        alias="REGIONAL_GRID_COLS",
        ge=1,
        le=16,
    )
    regional_edge_threshold: float = Field(
        default=15.0,
        alias="REGIONAL_EDGE_THRESHOLD",
        ge=1.0,
        le=255.0,
    )

    # Pillow format names we accept after decoding.
    supported_formats: tuple[str, ...] = ("JPEG", "PNG", "WEBP")

    @model_validator(mode="after")
    def validate_cors_origins(self) -> "Settings":
        if "*" in self.cors_origins:
            raise ValueError("CORS_ORIGINS must not contain a wildcard origin.")
        if not self.cors_origins:
            if self.environment == "production":
                raise ValueError("CORS_ORIGINS must be explicitly configured in production.")
            self.cors_origins = [
                "http://localhost:5173",
                "http://127.0.0.1:5173",
                "http://localhost:3000",
                "http://127.0.0.1:3000",
            ]
        return self

    @field_validator("debug", mode="before")
    @classmethod
    def parse_debug(cls, value: object) -> object:
        """Allow non-standard ambient debug strings like 'release' safely."""
        if isinstance(value, str):
            if value.lower() in ("true", "1", "yes", "on", "debug", "dev", "development"):
                return True
            return False
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> object:
        """Allow comma-separated CORS origins from environment strings."""
        if isinstance(value, str):
            origins = [item.strip() for item in value.split(",") if item.strip()]
            return origins
        return value


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
