"""Video upload validation, container verification, and stream property extraction."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from app.core.config import Settings, get_settings
from app.core.errors import PayloadTooLargeError, ValidationFailedError
from app.utils.tool_paths import resolve_tool_path as _resolve_tool_path

logger = logging.getLogger(__name__)

# Standard container magic bytes / box signatures
EBML_MAGIC = b"\x1a\x45\xdf\xa3"
RIFF_MAGIC = b"RIFF"
AVI_TAG = b"AVI "
FLV_MAGIC = b"FLV\x01"


def _check_container_signature(data: bytes) -> str | None:
    """Inspect header magic bytes for known video container signatures.

    Returns the detected format label (e.g. 'mp4', 'webm', 'avi') or None if unrecognized.
    """
    if len(data) < 12:
        return None

    # WebM / Matroska
    if data.startswith(EBML_MAGIC):
        return "webm"

    # AVI
    if data.startswith(RIFF_MAGIC) and data[8:12] == AVI_TAG:
        return "avi"

    # QuickTime / ISO Base Media (MP4, MOV, M4V, 3GP)
    # Check for 'ftyp', 'moov', 'mdat', 'wide', 'skip' within first 64 bytes
    prefix = data[:128]
    if b"ftyp" in prefix or b"moov" in prefix or b"mdat" in prefix:
        if b"qt  " in prefix or b"moov" in prefix[:16]:
            return "mov"
        return "mp4"

    return None


@dataclass(frozen=True)
class ValidatedVideo:
    """Result of successful video container validation and stream inspection."""

    filename: str | None
    container_format: str
    format_long_name: str | None
    video_codec: str
    video_codec_long_name: str | None
    width: int
    height: int
    duration: float
    fps: float
    nb_frames: int
    bit_rate: int | None
    size_bytes: int
    has_audio: bool
    audio_codec: str | None
    audio_sample_rate: int | None
    audio_channels: int | None
    tags: dict[str, str]
    raw_streams: list[dict[str, Any]]
    raw_format: dict[str, Any]


def _parse_fps(rate_str: str | None) -> float:
    """Safely parse fractional or float frame-rate strings like '30/1' or '29.97'."""
    if not rate_str:
        return 30.0
    try:
        if "/" in rate_str:
            fraction = Fraction(rate_str)
            return float(fraction) if fraction.denominator != 0 else 30.0
        return float(rate_str)
    except (ValueError, ZeroDivisionError):
        return 30.0


def probe_video_structure(
    file_path: str,
    *,
    ffprobe_bin: str = "ffprobe",
    timeout_seconds: float = 12.0,
) -> dict[str, Any]:
    """Execute ffprobe in JSON mode safely using an argument array.

    Raises ValidationFailedError if the file is invalid, corrupt, or unreadable.
    """
    resolved_bin = _resolve_tool_path(ffprobe_bin)
    cmd = [
        resolved_bin,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        file_path,
    ]

    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        logger.warning("ffprobe timed out on video file.")
        raise ValidationFailedError(
            "Video inspection timed out. The file may be corrupt or excessively complex.",
            code="probe_timeout",
        ) from exc
    except FileNotFoundError as exc:
        logger.error("ffprobe executable not found: %s", resolved_bin)
        raise ValidationFailedError(
            "Video forensic tools are currently unavailable on this engine.",
            code="tool_unavailable",
        ) from exc

    if proc.returncode != 0:
        logger.info("ffprobe returned non-zero code (%d)", proc.returncode)
        raise ValidationFailedError(
            "Invalid or corrupt video container. Unable to parse media streams.",
            code="corrupt_video",
        )

    try:
        parsed: dict[str, Any] = json.loads(proc.stdout.decode("utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        logger.warning("ffprobe returned malformed JSON: %s", exc)
        raise ValidationFailedError(
            "Failed to parse video container structure.",
            code="corrupt_video",
        ) from exc

    return parsed


def validate_video_file(
    file_path: str,
    data_size: int,
    *,
    filename: str | None = None,
    settings: Settings | None = None,
) -> ValidatedVideo:
    """Validate an on-disk video file against resource and format constraints."""
    resolved_settings = settings or get_settings()

    if data_size <= 0:
        raise ValidationFailedError("Empty file rejected.", code="empty_file")

    if data_size > resolved_settings.max_video_upload_bytes:
        raise PayloadTooLargeError(
            f"The uploaded video exceeds the configured size limit ({resolved_settings.max_video_upload_bytes} bytes)."
        )

    probe_data = probe_video_structure(
        file_path,
        ffprobe_bin=resolved_settings.ffprobe_bin,
        timeout_seconds=min(15.0, float(resolved_settings.video_analysis_timeout_seconds)),
    )

    streams = probe_data.get("streams", [])
    format_info = probe_data.get("format", {})

    video_stream: dict[str, Any] | None = None
    audio_stream: dict[str, Any] | None = None

    for stream in streams:
        c_type = stream.get("codec_type")
        if c_type == "video" and video_stream is None:
            video_stream = stream
        elif c_type == "audio" and audio_stream is None:
            audio_stream = stream

    if video_stream is None:
        raise ValidationFailedError(
            "No video stream found in uploaded container.",
            code="no_video_stream",
        )

    # Resolution validation
    try:
        width = int(video_stream.get("width", 0))
        height = int(video_stream.get("height", 0))
    except (ValueError, TypeError):
        width, height = 0, 0

    if width <= 0 or height <= 0:
        raise ValidationFailedError("Invalid or missing video resolution.", code="invalid_resolution")

    if width > resolved_settings.max_video_dimension or height > resolved_settings.max_video_dimension:
        raise ValidationFailedError(
            f"Video resolution ({width}x{height}) exceeds maximum dimension limit of "
            f"{resolved_settings.max_video_dimension}px.",
            code="dimension_limit",
        )

    # Duration validation
    duration_str = format_info.get("duration") or video_stream.get("duration")
    try:
        duration = float(duration_str) if duration_str is not None else 0.0
    except (ValueError, TypeError):
        duration = 0.0

    if duration <= 0.0:
        raise ValidationFailedError("Video duration is invalid or zero.", code="invalid_duration")

    if duration > resolved_settings.max_video_duration_seconds:
        raise ValidationFailedError(
            f"Video duration ({duration:.1f}s) exceeds maximum allowed duration of "
            f"{resolved_settings.max_video_duration_seconds:.1f}s.",
            code="duration_limit",
        )

    # Frame rate & count
    fps = _parse_fps(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate"))
    if fps <= 0.0 or fps > 240.0:
        fps = 30.0

    nb_frames_str = video_stream.get("nb_frames")
    try:
        nb_frames = int(nb_frames_str) if nb_frames_str is not None else int(round(duration * fps))
    except (ValueError, TypeError):
        nb_frames = max(1, int(round(duration * fps)))

    # Bit rate
    bit_rate_str = format_info.get("bit_rate") or video_stream.get("bit_rate")
    try:
        bit_rate = int(bit_rate_str) if bit_rate_str is not None else None
    except (ValueError, TypeError):
        bit_rate = None

    # Audio details
    has_audio = audio_stream is not None
    audio_codec = audio_stream.get("codec_name") if audio_stream else None
    try:
        audio_sr = int(audio_stream.get("sample_rate", 0)) if audio_stream else None
    except (ValueError, TypeError):
        audio_sr = None
    try:
        audio_ch = int(audio_stream.get("channels", 0)) if audio_stream else None
    except (ValueError, TypeError):
        audio_ch = None

    # Clean tags
    tags: dict[str, str] = {}
    raw_tags = {**format_info.get("tags", {}), **video_stream.get("tags", {})}
    for k, v in raw_tags.items():
        if isinstance(k, str) and isinstance(v, (str, int, float)):
            # Disallow sensitive host paths or credentials
            str_val = str(v)
            if not str_val.startswith(("/", "C:\\", "\\\\")):
                tags[k.lower()] = str_val

    return ValidatedVideo(
        filename=filename,
        container_format=format_info.get("format_name", "unknown"),
        format_long_name=format_info.get("format_long_name"),
        video_codec=video_stream.get("codec_name", "unknown"),
        video_codec_long_name=video_stream.get("codec_long_name"),
        width=width,
        height=height,
        duration=duration,
        fps=round(fps, 3),
        nb_frames=nb_frames,
        bit_rate=bit_rate,
        size_bytes=data_size,
        has_audio=has_audio,
        audio_codec=audio_codec,
        audio_sample_rate=audio_sr,
        audio_channels=audio_ch,
        tags=tags,
        raw_streams=streams,
        raw_format=format_info,
    )


def validate_video_bytes(
    data: bytes,
    *,
    filename: str | None = None,
    settings: Settings | None = None,
) -> tuple[ValidatedVideo, str]:
    """Validate raw in-memory video bytes.

    Writes to a safe temporary file for probing, verifies container signature,
    and returns (ValidatedVideo, temp_file_path). Caller is responsible for
    unlinking temp_file_path when finished.
    """
    resolved_settings = settings or get_settings()

    if not data:
        raise ValidationFailedError("Empty file rejected.", code="empty_file")

    if len(data) > resolved_settings.max_video_upload_bytes:
        raise PayloadTooLargeError(
            f"The uploaded video exceeds the configured size limit ({resolved_settings.max_video_upload_bytes} bytes)."
        )

    # Check container magic signature
    detected_format = _check_container_signature(data)
    if not detected_format:
        raise ValidationFailedError(
            "Unsupported video format or unreadable container signature. Supported formats: MP4, MOV, WebM, MKV, AVI.",
            code="unsupported_format",
        )

    suffix = f".{detected_format}"
    tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
    try:
        tmp.write(data)
        tmp.flush()
        tmp_path = tmp.name
    finally:
        tmp.close()

    try:
        validated = validate_video_file(
            tmp_path,
            len(data),
            filename=filename,
            settings=resolved_settings,
        )
        return validated, tmp_path
    except Exception:
        # Guarantee cleanup on validation failure
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise
