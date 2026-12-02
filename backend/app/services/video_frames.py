"""Deterministic frame sampling and image-level forensic metric extraction."""

from __future__ import annotations

import base64
import logging
import subprocess
from io import BytesIO
from typing import Any

import numpy as np
from PIL import Image

from app.models.schemas import VideoFrameAnalysis
from app.services.video_metadata import format_duration
from app.services.video_validation import _resolve_tool_path

logger = logging.getLogger(__name__)


def compute_dhash(image: Image.Image) -> str:
    """Compute an 8x8 difference hash (dHash) as a 16-character hexadecimal string."""
    # Resize to 9x8 grayscale
    resized = image.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    pixels = np.asarray(resized, dtype=np.int32)
    # Compare adjacent pixels across rows: 8 columns of comparisons per 8 rows = 64 bits
    diff = pixels[:, 1:] > pixels[:, :-1]
    # Pack 64 booleans into integer and format as 16-hex
    bit_string = "".join("1" if b else "0" for b in diff.flatten())
    hash_val = int(bit_string, 2)
    return f"{hash_val:016x}"


def hamming_distance(hex1: str, hex2: str) -> int:
    """Compute bitwise Hamming distance between two hexadecimal hashes."""
    try:
        val1 = int(hex1, 16)
        val2 = int(hex2, 16)
        return bin(val1 ^ val2).count("1")
    except ValueError:
        return 64


def generate_thumbnail_data_url(image: Image.Image, max_dimension: int = 400) -> str:
    """Generate a compact JPEG base64 data URL for client-side rendering."""
    thumb = image.copy()
    thumb.thumbnail((max_dimension, max_dimension), Image.Resampling.BILINEAR)
    buffer = BytesIO()
    thumb.save(buffer, format="JPEG", quality=80, optimize=True)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


def extract_single_frame(
    file_path: str,
    timestamp_seconds: float,
    *,
    ffmpeg_bin: str = "ffmpeg",
    timeout_seconds: float = 6.0,
) -> Image.Image | None:
    """Extract a single frame as a PIL Image at the given timestamp using ffmpeg."""
    resolved_bin = _resolve_tool_path(ffmpeg_bin)
    # Use -ss before -i for fast seek
    cmd = [
        resolved_bin,
        "-v",
        "error",
        "-ss",
        f"{timestamp_seconds:.3f}",
        "-i",
        file_path,
        "-vframes",
        "1",
        "-f",
        "image2pipe",
        "-vcodec",
        "png",
        "-",
    ]

    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout_seconds,
            check=False,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        logger.warning("Frame extraction failed or timed out at %fs: %s", timestamp_seconds, exc)
        return None

    if proc.returncode != 0 or not proc.stdout:
        # Fall back to slower seek (-i before -ss) if accurate seek failed
        fallback_cmd = [
            resolved_bin,
            "-v",
            "error",
            "-i",
            file_path,
            "-ss",
            f"{timestamp_seconds:.3f}",
            "-vframes",
            "1",
            "-f",
            "image2pipe",
            "-vcodec",
            "png",
            "-",
        ]
        try:
            fallback_proc = subprocess.run(
                fallback_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout_seconds,
                check=False,
            )
            if fallback_proc.returncode == 0 and fallback_proc.stdout:
                proc = fallback_proc
            else:
                return None
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return None

    try:
        img = Image.open(BytesIO(proc.stdout)).convert("RGB")
        return img
    except Exception as exc:
        logger.warning("Failed to decode extracted frame image: %s", exc)
        return None


def calculate_sample_timestamps(duration: float, count: int) -> list[float]:
    """Calculate deterministic, evenly distributed sampling timestamps."""
    if count <= 0:
        return []
    if count == 1:
        return [round(duration * 0.5, 3)]

    # Guard margins to avoid seeking prior to 0.0 or past EOF
    if duration <= 0.6:
        step = duration / (count + 1)
        return [round(step * (i + 1), 3) for i in range(count)]

    start = 0.05
    end = max(start + 0.1, duration - 0.05)
    interval = (end - start) / (count - 1)
    return [round(start + i * interval, 3) for i in range(count)]


def sample_and_analyze_frames(
    file_path: str,
    duration: float,
    *,
    sample_count: int = 8,
    ffmpeg_bin: str = "ffmpeg",
) -> tuple[list[VideoFrameAnalysis], list[np.ndarray]]:
    """Sample frames deterministically across video duration and compute metrics.

    Returns:
        (sampled_frame_models, standardized_rgb_arrays_for_temporal_analysis)
    """
    timestamps = calculate_sample_timestamps(duration, sample_count)
    frame_analyses: list[VideoFrameAnalysis] = []
    frame_arrays: list[np.ndarray] = []
    known_hashes: list[tuple[int, str]] = []

    for idx, t in enumerate(timestamps):
        img = extract_single_frame(file_path, t, ffmpeg_bin=ffmpeg_bin)
        if img is None:
            continue

        # Standardized 160x120 array for temporal comparison
        comp_img = img.resize((160, 120), Image.Resampling.BILINEAR)
        comp_arr = np.asarray(comp_img, dtype=np.float32)
        frame_arrays.append(comp_arr)

        # Full-res (or original) array for statistical metrics
        arr = np.asarray(img, dtype=np.float32)
        gray = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
        mean_lum = float(np.mean(gray))
        contrast_std = float(np.std(gray))
        dynamic_range = (int(np.min(gray)), int(np.max(gray)))
        color_balance = {
            "r": round(float(np.mean(arr[:, :, 0])), 2),
            "g": round(float(np.mean(arr[:, :, 1])), 2),
            "b": round(float(np.mean(arr[:, :, 2])), 2),
        }

        dhash_val = compute_dhash(img)

        # Duplicate check against earlier frames (Hamming distance <= 2)
        duplicate_of: int | None = None
        for earlier_idx, earlier_hash in known_hashes:
            if hamming_distance(dhash_val, earlier_hash) <= 2:
                duplicate_of = earlier_idx
                break
        known_hashes.append((idx, dhash_val))

        thumbnail_url = generate_thumbnail_data_url(img)

        analysis = VideoFrameAnalysis(
            frame_index=idx,
            timestamp_seconds=t,
            timestamp_formatted=format_duration(t),
            thumbnail_data_url=thumbnail_url,
            mean_luminance=round(mean_lum, 2),
            contrast_std=round(contrast_std, 2),
            dynamic_range=dynamic_range,
            color_balance=color_balance,
            perceptual_hash=dhash_val,
            is_duplicate_of_index=duplicate_of,
        )
        frame_analyses.append(analysis)

    return frame_analyses, frame_arrays
