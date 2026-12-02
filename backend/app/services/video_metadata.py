"""Video container and codec metadata extraction service."""

from __future__ import annotations

import math
from fractions import Fraction

from app.models.schemas import VideoProperties
from app.services.video_validation import ValidatedVideo
from app.utils.image_io import format_bytes


def format_duration(seconds: float) -> str:
    """Format duration in seconds to standard MM:SS.SS display."""
    if seconds < 0:
        return "00:00.00"
    minutes = int(seconds // 60)
    secs = seconds % 60
    return f"{minutes:02d}:{secs:05.2f}"


def calculate_aspect_ratio(width: int, height: int) -> str:
    """Calculate common aspect ratio string (e.g. 16:9, 4:3, or custom)."""
    if width <= 0 or height <= 0:
        return "unknown"
    gcd = math.gcd(width, height)
    aspect_w = width // gcd
    aspect_h = height // gcd

    # Match standard ratios within close approximation
    ratio_val = width / height
    if abs(ratio_val - 16 / 9) < 0.02:
        return "16:9"
    if abs(ratio_val - 4 / 3) < 0.02:
        return "4:3"
    if abs(ratio_val - 1.0) < 0.01:
        return "1:1"
    if abs(ratio_val - 9 / 16) < 0.02:
        return "9:16"
    if abs(ratio_val - 21 / 9) < 0.03:
        return "21:9"

    if aspect_w <= 32 and aspect_h <= 32:
        return f"{aspect_w}:{aspect_h}"
    return f"{width}:{height}"


def build_video_properties(validated: ValidatedVideo) -> VideoProperties:
    """Convert ValidatedVideo into the standardized VideoProperties schema."""
    return VideoProperties(
        filename=validated.filename,
        container_format=validated.container_format,
        format_long_name=validated.format_long_name,
        video_codec=validated.video_codec,
        video_codec_long_name=validated.video_codec_long_name,
        resolution=f"{validated.width}x{validated.height}",
        width=validated.width,
        height=validated.height,
        aspect_ratio=calculate_aspect_ratio(validated.width, validated.height),
        duration_seconds=round(validated.duration, 3),
        duration_formatted=format_duration(validated.duration),
        fps=validated.fps,
        frame_count=validated.nb_frames,
        bit_rate_bps=validated.bit_rate,
        size_bytes=validated.size_bytes,
        size_readable=format_bytes(validated.size_bytes),
        has_audio=validated.has_audio,
        audio_codec=validated.audio_codec,
        audio_sample_rate=validated.audio_sample_rate,
        audio_channels=validated.audio_channels,
        tags=validated.tags,
    )
