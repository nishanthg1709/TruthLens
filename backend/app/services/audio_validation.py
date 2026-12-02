"""Audio upload validation, container verification, and stream property extraction."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings, get_settings
from app.core.errors import PayloadTooLargeError, ValidationFailedError
from app.utils.tool_paths import resolve_tool_path as _resolve_tool_path

logger = logging.getLogger(__name__)

# Standard container magic bytes
RIFF_MAGIC = b"RIFF"
WAVE_TAG = b"WAVE"
FLAC_MAGIC = b"fLaC"
OGG_MAGIC = b"OggS"
ID3_MAGIC = b"ID3"
EBML_MAGIC = b"\x1a\x45\xdf\xa3"


def check_audio_container_signature(data: bytes) -> str | None:
    """Inspect header magic bytes for known audio container signatures.

    Returns the detected format label (e.g. 'wav', 'mp3', 'flac', 'ogg', 'm4a', 'webm') or None if unrecognized.
    """
    if len(data) < 4:
        return None

    # WAV
    if len(data) >= 12 and data.startswith(RIFF_MAGIC) and data[8:12] == WAVE_TAG:
        return "wav"

    # FLAC
    if data.startswith(FLAC_MAGIC):
        return "flac"

    # OGG / Opus / Vorbis
    if data.startswith(OGG_MAGIC):
        return "ogg"

    # MP3 with ID3v2 tag
    if data.startswith(ID3_MAGIC):
        return "mp3"

    # MP3 sync word (MPEG-1/2 Audio Layer 3)
    if len(data) >= 2 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0:
        # Check layer bits (bits 1, 2 of second byte): 01 = Layer III, 10 = Layer II, 11 = Layer I
        layer = (data[1] >> 1) & 0x03
        if layer == 1:  # Layer 3
            return "mp3"
        if (data[1] & 0xF6) in (0xF0, 0xF2):  # AAC ADTS header
            return "aac"

    # ISO BMFF / MP4 / M4A
    prefix = data[:128]
    if b"ftyp" in prefix:
        if b"M4A " in prefix or b"M4B " in prefix or b"mp42" in prefix or b"isom" in prefix:
            return "m4a"
        return "mp4"

    # WebM / Matroska audio
    if data.startswith(EBML_MAGIC):
        return "webm"

    return None


@dataclass(frozen=True)
class ValidatedAudio:
    """Result of successful audio container validation and stream inspection."""

    filename: str | None
    container_format: str
    format_long_name: str | None
    audio_codec: str
    audio_codec_long_name: str | None
    sample_rate: int
    channels: int
    channel_layout: str
    bit_depth: int | None
    bit_rate: int | None
    duration: float
    size_bytes: int
    tags: dict[str, str]
    raw_streams: list[dict[str, Any]]
    raw_format: dict[str, Any]


def probe_audio_structure(
    file_path: str,
    *,
    ffprobe_bin: str = "ffprobe",
    timeout_seconds: float = 15.0,
) -> dict[str, Any]:
    """Execute ffprobe in an isolated subprocess to safely parse container and stream structures."""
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
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        logger.warning("ffprobe timed out on audio file: %s", file_path)
        raise ValidationFailedError(
            "Audio analysis timed out while inspecting container structure.",
            code="probe_timeout",
        ) from exc
    except FileNotFoundError as exc:
        logger.error("ffprobe executable not found: %s", resolved_bin)
        raise ValidationFailedError(
            "Audio forensic tools are currently unavailable on this engine.",
            code="tool_unavailable",
        ) from exc

    if proc.returncode != 0:
        logger.info("ffprobe returned non-zero code (%d) for audio file", proc.returncode)
        raise ValidationFailedError(
            "Invalid or corrupt audio container. Unable to parse media streams.",
            code="corrupt_audio",
        )

    try:
        parsed: dict[str, Any] = json.loads(proc.stdout.decode("utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        logger.warning("ffprobe returned malformed JSON: %s", exc)
        raise ValidationFailedError(
            "Failed to parse audio container structure.",
            code="corrupt_audio",
        ) from exc

    return parsed


def validate_audio_file(
    file_path: str,
    data_size: int,
    *,
    filename: str | None = None,
    settings: Settings | None = None,
) -> ValidatedAudio:
    """Validate an on-disk audio file against resource and format constraints."""
    resolved_settings = settings or get_settings()

    if data_size <= 0:
        raise ValidationFailedError("Empty file rejected.", code="empty_file")

    if data_size > resolved_settings.max_audio_upload_bytes:
        raise PayloadTooLargeError(
            f"The uploaded audio exceeds the configured size limit ({resolved_settings.max_audio_upload_bytes} bytes)."
        )

    probe_data = probe_audio_structure(
        file_path,
        ffprobe_bin=resolved_settings.ffprobe_bin,
        timeout_seconds=min(15.0, float(resolved_settings.audio_analysis_timeout_seconds)),
    )

    streams = probe_data.get("streams", [])
    format_info = probe_data.get("format", {})

    audio_stream: dict[str, Any] | None = None
    for stream in streams:
        if stream.get("codec_type") == "audio" and audio_stream is None:
            audio_stream = stream
            break

    if not audio_stream:
        raise ValidationFailedError(
            "The submitted file does not contain a valid audio stream.",
            code="no_audio_stream",
        )

    # Validate duration
    duration = 0.0
    duration_str = audio_stream.get("duration") or format_info.get("duration")
    if duration_str:
        try:
            duration = float(duration_str)
        except (ValueError, TypeError):
            duration = 0.0

    if duration > resolved_settings.max_audio_duration_seconds:
        raise ValidationFailedError(
            f"Audio duration ({duration:.1f}s) exceeds maximum allowed "
            f"({resolved_settings.max_audio_duration_seconds:.1f}s).",
            code="duration_limit_exceeded",
        )

    # Validate sample rate
    try:
        sample_rate = int(audio_stream.get("sample_rate", 0))
    except (ValueError, TypeError):
        sample_rate = 0

    if sample_rate <= 0:
        raise ValidationFailedError(
            "Invalid audio stream: sample rate could not be determined.",
            code="invalid_audio_stream",
        )

    if sample_rate > 192_000:
        raise ValidationFailedError(
            f"Audio sample rate ({sample_rate} Hz) exceeds the maximum allowed limit of 192,000 Hz.",
            code="sample_rate_limit_exceeded",
        )

    # Validate channels
    try:
        channels = int(audio_stream.get("channels", 1))
    except (ValueError, TypeError):
        channels = 1

    if channels <= 0 or channels > 8:
        raise ValidationFailedError(
            f"Audio channel count ({channels}) exceeds the maximum supported limit (1 to 8 channels).",
            code="channel_limit_exceeded",
        )

    channel_layout = str(audio_stream.get("channel_layout", "stereo" if channels == 2 else "mono"))

    # Bit depth (bits_per_raw_sample or bits_per_sample)
    bit_depth: int | None = None
    raw_depth = audio_stream.get("bits_per_raw_sample") or audio_stream.get("bits_per_sample")
    if raw_depth:
        try:
            depth_int = int(raw_depth)
            if depth_int > 0:
                bit_depth = depth_int
        except (ValueError, TypeError):
            bit_depth = None

    # Bit rate
    bit_rate: int | None = None
    raw_br = audio_stream.get("bit_rate") or format_info.get("bit_rate")
    if raw_br:
        try:
            br_val = int(raw_br)
            if br_val > 0:
                bit_rate = br_val
        except (ValueError, TypeError):
            bit_rate = None

    container_format = format_info.get("format_name", "audio").split(",")[0].strip()
    format_long_name = format_info.get("format_long_name")
    audio_codec = audio_stream.get("codec_name", "unknown")
    audio_codec_long_name = audio_stream.get("codec_long_name")

    # Extract tags safely
    raw_tags = format_info.get("tags", {})
    if not isinstance(raw_tags, dict):
        raw_tags = {}
    stream_tags = audio_stream.get("tags", {})
    if isinstance(stream_tags, dict):
        raw_tags = {**stream_tags, **raw_tags}

    sanitized_tags: dict[str, str] = {}
    for k, v in raw_tags.items():
        if isinstance(k, str) and isinstance(v, (str, int, float)):
            clean_key = k.lower().strip()[:64]
            clean_val = str(v).strip()[:256]
            if clean_key and clean_val:
                sanitized_tags[clean_key] = clean_val

    return ValidatedAudio(
        filename=filename,
        container_format=container_format,
        format_long_name=format_long_name,
        audio_codec=audio_codec,
        audio_codec_long_name=audio_codec_long_name,
        sample_rate=sample_rate,
        channels=channels,
        channel_layout=channel_layout,
        bit_depth=bit_depth,
        bit_rate=bit_rate,
        duration=max(0.0, duration),
        size_bytes=data_size,
        tags=sanitized_tags,
        raw_streams=streams,
        raw_format=format_info,
    )


def validate_audio_bytes(
    data: bytes,
    *,
    filename: str | None = None,
    settings: Settings | None = None,
) -> tuple[ValidatedAudio, str]:
    """Validate in-memory bytes and write to a secure temporary file.

    Returns the ValidatedAudio dataclass and absolute path to the temporary file.
    The caller is strictly responsible for unlinking the temporary file when processing completes.
    """
    resolved_settings = settings or get_settings()

    if not data:
        raise ValidationFailedError("Empty file rejected.", code="empty_file")

    if len(data) > resolved_settings.max_audio_upload_bytes:
        raise PayloadTooLargeError(
            f"Uploaded audio ({len(data)} bytes) exceeds the size limit ({resolved_settings.max_audio_upload_bytes} bytes)."
        )

    # Check container signatures
    detected_sig = check_audio_container_signature(data)

    # Derive safe suffix
    suffix = ".tmp"
    if detected_sig:
        suffix = f".{detected_sig}"
    elif filename and "." in filename:
        ext = filename.rsplit(".", 1)[-1].lower()[:8]
        if ext.isalnum():
            suffix = f".{ext}"

    tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
    tmp_path = tmp.name
    try:
        tmp.write(data)
        tmp.flush()
        tmp.close()

        validated = validate_audio_file(
            tmp_path,
            len(data),
            filename=filename,
            settings=resolved_settings,
        )
        return validated, tmp_path
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise
