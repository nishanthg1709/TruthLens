"""Audio container and stream metadata extraction service."""

from __future__ import annotations

from app.models.schemas import AudioProperties
from app.services.audio_validation import ValidatedAudio
from app.utils.image_io import format_bytes


def format_duration(seconds: float) -> str:
    """Format duration in seconds to standard MM:SS.SS display."""
    if seconds < 0:
        return "00:00.00"
    minutes = int(seconds // 60)
    secs = seconds % 60
    return f"{minutes:02d}:{secs:05.2f}"


def build_audio_properties(validated: ValidatedAudio) -> AudioProperties:
    """Convert ValidatedAudio into the standardized AudioProperties schema."""
    return AudioProperties(
        filename=validated.filename,
        format=validated.container_format,
        codec=validated.audio_codec,
        sample_rate=validated.sample_rate,
        channels=validated.channels,
        channel_layout=validated.channel_layout,
        bit_depth=validated.bit_depth,
        bit_rate_bps=validated.bit_rate,
        duration_seconds=round(validated.duration, 3),
        duration_formatted=format_duration(validated.duration),
        size_bytes=validated.size_bytes,
        size_readable=format_bytes(validated.size_bytes),
        tags=validated.tags,
    )
