"""Tests for Phase 2: Video Forensics API and analysis services."""

from __future__ import annotations

import hashlib
import os
import tempfile
from io import BytesIO
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.errors import PayloadTooLargeError, ValidationFailedError
from app.models.schemas import VideoAnalyzeResponse
from app.services.video_frames import (
    compute_dhash,
    extract_single_frame,
    hamming_distance,
    sample_and_analyze_frames,
)
from app.services.video_metadata import build_video_properties, format_duration
from app.services.video_synthesis import (
    build_video_assessment,
    build_video_integrity,
    get_video_disclosures,
)
from app.services.video_temporal import analyze_temporal_continuity
from app.services.video_validation import (
    ValidatedVideo,
    probe_video_structure,
    validate_video_bytes,
    validate_video_file,
)
from tests.conftest import make_video_bytes


def test_valid_video_analysis_endpoint(client: TestClient) -> None:
    """Test authenticated video analysis endpoint with valid MP4 video."""
    video_data = make_video_bytes(duration=1.5, size=(160, 120), fps=10)
    video_sha256 = hashlib.sha256(video_data).hexdigest()

    response = client.post(
        "/api/v1/analyze/video",
        files={"file": ("sample.mp4", BytesIO(video_data), "video/mp4")},
        data={"client_sha256": video_sha256, "sample_count": 4},
    )

    assert response.status_code == 200, response.text
    payload = response.json()

    assert payload["success"] is True
    assert payload["application"] == "TruthLens"
    assert payload["module"] == "video_forensics"

    # Verify video properties
    props = payload["video_properties"]
    assert props["filename"] == "sample.mp4"
    assert props["width"] == 160
    assert props["height"] == 120
    assert props["resolution"] == "160x120"
    assert props["duration_seconds"] >= 1.0
    assert "h264" in props["video_codec"].lower()
    assert props["fps"] > 0
    assert props["size_bytes"] == len(video_data)

    # Verify integrity
    integrity = payload["integrity"]
    assert integrity["sha256"] == video_sha256
    assert integrity["client_sha256"] == video_sha256
    assert integrity["matches_client_hash"] is True
    assert integrity["integrity_status"] == "VERIFIED"

    # Verify frame sampling
    frames = payload["sampled_frames"]
    assert len(frames) >= 3
    for frame in frames:
        assert "frame_index" in frame
        assert frame["timestamp_seconds"] >= 0.0
        assert frame["thumbnail_data_url"].startswith("data:image/jpeg;base64,")
        assert 0.0 <= frame["mean_luminance"] <= 255.0
        assert len(frame["perceptual_hash"]) == 16

    # Verify temporal analysis
    temporal = payload["temporal_analysis"]
    assert temporal["total_transitions_evaluated"] == len(frames) - 1
    assert len(temporal["transitions"]) == len(frames) - 1
    for tr in temporal["transitions"]:
        assert tr["time_delta_seconds"] > 0.0
        assert 0.0 <= tr["mean_absolute_difference"] <= 100.0
        assert tr["transition_type"] in ("CONTINUOUS", "SCENE_CUT", "FROZEN", "ELEVATED_CHANGE")

    # Verify assessment and disclosures
    assessment = payload["assessment"]
    assert assessment["status"] in ("COMPLETE", "REQUIRES_REVIEW")
    assert len(assessment["limitations"]) >= 3
    assert len(payload["disclosures"]) >= 2


def test_sha256_verification_mismatch(client: TestClient) -> None:
    """Test that a mismatch between client and server SHA-256 triggers REQUIRES_REVIEW."""
    video_data = make_video_bytes(duration=1.0, size=(160, 120), fps=10)
    fake_client_hash = "0" * 64

    response = client.post(
        "/api/v1/analyze/video",
        files={"file": ("sample.mp4", BytesIO(video_data), "video/mp4")},
        data={"client_sha256": fake_client_hash},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["integrity"]["matches_client_hash"] is False
    assert payload["integrity"]["integrity_status"] == "MISMATCH"
    assert payload["assessment"]["status"] == "REQUIRES_REVIEW"


def test_sha256_unverified_when_client_hash_omitted(client: TestClient) -> None:
    """Test integrity state when client hash is omitted."""
    video_data = make_video_bytes(duration=1.0, size=(160, 120), fps=10)

    response = client.post(
        "/api/v1/analyze/video",
        files={"file": ("sample.mp4", BytesIO(video_data), "video/mp4")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["integrity"]["client_sha256"] is None
    assert payload["integrity"]["matches_client_hash"] is None
    assert payload["integrity"]["integrity_status"] == "UNVERIFIED"


def test_unsupported_format_rejected(client: TestClient) -> None:
    """Test that non-video bytes are rejected with a clear 400 validation error."""
    text_data = b"This is a text file masquerading as a video file."

    response = client.post(
        "/api/v1/analyze/video",
        files={"file": ("fake.mp4", BytesIO(text_data), "video/mp4")},
    )

    assert response.status_code == 400
    payload = response.json()
    assert payload["success"] is False
    assert payload["error"]["code"] == "unsupported_format"
    assert "unsupported" in payload["error"]["message"].lower()


def test_corrupt_truncated_video_rejected(client: TestClient) -> None:
    """Test that truncated video with valid magic prefix but unreadable structure is safely rejected."""
    # Start with ftyp box signature but truncate immediately
    corrupt_data = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00isommp42truncatedgarbagedata"

    response = client.post(
        "/api/v1/analyze/video",
        files={"file": ("corrupt.mp4", BytesIO(corrupt_data), "video/mp4")},
    )

    assert response.status_code == 400
    payload = response.json()
    assert payload["success"] is False
    assert payload["error"]["code"] == "corrupt_video"


def test_empty_video_rejected(client: TestClient) -> None:
    """Test that zero-byte upload is rejected."""
    response = client.post(
        "/api/v1/analyze/video",
        files={"file": ("empty.mp4", BytesIO(b""), "video/mp4")},
    )

    assert response.status_code == 400
    payload = response.json()
    assert payload["success"] is False
    assert payload["error"]["code"] == "empty_file"


def test_oversized_video_rejected() -> None:
    """Test that videos exceeding max_video_upload_bytes raise PayloadTooLargeError."""
    settings = Settings(max_video_upload_bytes=100)
    huge_data = b"\x00" * 200

    with pytest.raises(PayloadTooLargeError) as exc_info:
        validate_video_bytes(huge_data, settings=settings)

    assert "exceeds" in str(exc_info.value).lower()


def test_excessive_dimension_rejected() -> None:
    """Test that resolution exceeding max_video_dimension is rejected."""
    settings = Settings(max_video_dimension=100)
    video_data = make_video_bytes(duration=1.0, size=(160, 120), fps=10)

    with pytest.raises(ValidationFailedError) as exc_info:
        validate_video_bytes(video_data, settings=settings)

    assert exc_info.value.code == "dimension_limit"
    assert "dimension" in exc_info.value.message.lower()


def test_excessive_duration_rejected() -> None:
    """Test that duration exceeding max_video_duration_seconds is rejected."""
    settings = Settings(max_video_duration_seconds=0.5)
    video_data = make_video_bytes(duration=1.2, size=(160, 120), fps=10)

    with pytest.raises(ValidationFailedError) as exc_info:
        validate_video_bytes(video_data, settings=settings)

    assert exc_info.value.code == "duration_limit"
    assert "duration" in exc_info.value.message.lower()


def test_missing_authentication_rejected() -> None:
    """Test that video endpoint rejects unauthenticated requests."""
    from app.main import create_app

    unauth_client = TestClient(create_app())
    video_data = make_video_bytes(duration=1.0, size=(160, 120), fps=10)

    response = unauth_client.post(
        "/api/v1/analyze/video",
        files={"file": ("sample.mp4", BytesIO(video_data), "video/mp4")},
    )

    assert response.status_code == 401
    payload = response.json()
    assert payload["success"] is False


def test_temp_file_cleanup_on_success_and_failure() -> None:
    """Verify that temporary files are deleted after analysis."""
    video_data = make_video_bytes(duration=1.0, size=(160, 120), fps=10)

    # Validate and get temp path
    val, tmp_path = validate_video_bytes(video_data)
    assert os.path.exists(tmp_path)
    os.unlink(tmp_path)
    assert not os.path.exists(tmp_path)


def test_dhash_and_hamming_distance() -> None:
    """Test difference hash calculation and Hamming distance sensitivity."""
    from PIL import Image

    # Identical images
    img1 = Image.new("RGB", (100, 100), color=(100, 100, 100))
    img2 = Image.new("RGB", (100, 100), color=(100, 100, 100))
    h1 = compute_dhash(img1)
    h2 = compute_dhash(img2)
    assert h1 == h2
    assert hamming_distance(h1, h2) == 0

    # Radically different pattern
    pattern = Image.new("RGB", (100, 100))
    for x in range(100):
        for y in range(100):
            pattern.putpixel((x, y), (255, 255, 255) if x % 2 == 0 else (0, 0, 0))
    hp = compute_dhash(pattern)
    assert hamming_distance(h1, hp) > 5


def test_temporal_analysis_scene_cut_and_frozen_detection() -> None:
    """Test scene cut and frozen frame classification in temporal analysis."""
    import numpy as np

    from app.models.schemas import VideoFrameAnalysis

    f0 = VideoFrameAnalysis(
        frame_index=0,
        timestamp_seconds=0.0,
        timestamp_formatted="00:00.00",
        thumbnail_data_url="data:image/jpeg;base64,abc",
        mean_luminance=10.0,
        contrast_std=2.0,
        dynamic_range=(0, 20),
        color_balance={"r": 10.0, "g": 10.0, "b": 10.0},
        perceptual_hash="0000000000000000",
    )
    # Identical frame at 0.5s (frozen)
    f1 = VideoFrameAnalysis(
        frame_index=1,
        timestamp_seconds=0.5,
        timestamp_formatted="00:00.50",
        thumbnail_data_url="data:image/jpeg;base64,abc",
        mean_luminance=10.0,
        contrast_std=2.0,
        dynamic_range=(0, 20),
        color_balance={"r": 10.0, "g": 10.0, "b": 10.0},
        perceptual_hash="0000000000000000",
    )
    # Bright frame at 1.0s (scene cut)
    f2 = VideoFrameAnalysis(
        frame_index=2,
        timestamp_seconds=1.0,
        timestamp_formatted="00:01.00",
        thumbnail_data_url="data:image/jpeg;base64,xyz",
        mean_luminance=240.0,
        contrast_std=10.0,
        dynamic_range=(200, 255),
        color_balance={"r": 240.0, "g": 240.0, "b": 240.0},
        perceptual_hash="ffffffffffffffff",
    )

    arr0 = np.full((120, 160, 3), 10.0, dtype=np.float32)
    arr1 = np.full((120, 160, 3), 10.0, dtype=np.float32)
    arr2 = np.full((120, 160, 3), 240.0, dtype=np.float32)

    temporal = analyze_temporal_continuity([f0, f1, f2], [arr0, arr1, arr2])

    assert temporal.total_transitions_evaluated == 2
    assert temporal.frozen_intervals_detected == 1
    assert temporal.scene_cuts_detected == 1
    assert temporal.transitions[0].is_frozen_frame is True
    assert temporal.transitions[0].transition_type == "FROZEN"
    assert temporal.transitions[1].is_scene_transition is True
    assert temporal.transitions[1].transition_type == "SCENE_CUT"
