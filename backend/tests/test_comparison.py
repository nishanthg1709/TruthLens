"""Comprehensive tests for Phase 6 Evidence Comparison (backend + API)."""

from __future__ import annotations

import hashlib
import unicodedata

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.models.schemas import (
    EvidenceCompareRequest,
    EvidencePayloadItem,
)
from app.services.comparison import compare_evidence_items
from app.services.text_analysis import analyze_text_forensics
from app.services.text_validation import validate_pasted_text


def _img_payload(
    *,
    ev_id: str,
    sha256: str,
    dhash: str | None = "a5a55a5af0f00f0f",
    width: int = 1280,
    height: int = 720,
    make: str | None = "Nikon",
    software: str | None = None,
) -> EvidencePayloadItem:
    return EvidencePayloadItem(
        evidence_id=ev_id,
        media_type="image",
        file_name=f"{ev_id}.jpg",
        sha256=sha256,
        image_analysis={
            "success": True,
            "application": "TruthLens",
            "module": "image_forensics",
            "image_properties": {
                "filename": f"{ev_id}.jpg",
                "format": "JPEG",
                "mime_type": "image/jpeg",
                "size_bytes": 50_000,
                "size_readable": "48.8 KB",
                "width": width,
                "height": height,
                "aspect_ratio": round(width / height, 2),
                "pixel_count": width * height,
                "mode": "RGB",
                "has_transparency": False,
                "perceptual_hash": dhash,
            },
            "sha256": sha256,
            "analyses": [
                {
                    "name": "metadata",
                    "status": "completed",
                    "summary": "EXIF parsed",
                    "details": {
                        "exif_present": True,
                        "camera_make": make,
                        "camera_model": "D850",
                        "capture_datetime": "2026:11:18 17:48:00",
                        "software": software,
                    },
                }
            ],
            "assessment": {"status": "COMPLETE", "summary": "OK", "limitations": []},
        },
    )


def _vid_payload(
    *,
    ev_id: str,
    sha256: str,
    duration: float = 10.0,
    fps: float = 30.0,
    resolution: str = "1920x1080",
    width: int = 1920,
    height: int = 1080,
    frame_hash: str = "a5a55a5af0f00f0f",
    include_frames: bool = True,
) -> EvidencePayloadItem:
    frames = (
        [
            {
                "frame_index": 0,
                "timestamp_seconds": 0.0,
                "timestamp_formatted": "00:00.00",
                "thumbnail_data_url": "data:image/jpeg;base64,abc",
                "mean_luminance": 120.0,
                "contrast_std": 40.0,
                "dynamic_range": [10, 240],
                "color_balance": {"r": 120.0, "g": 120.0, "b": 120.0},
                "perceptual_hash": frame_hash,
                "is_duplicate_of_index": None,
            }
        ]
        if include_frames
        else []
    )
    return EvidencePayloadItem(
        evidence_id=ev_id,
        media_type="video",
        file_name=f"{ev_id}.mp4",
        sha256=sha256,
        video_analysis={
            "success": True,
            "application": "TruthLens",
            "module": "video_forensics",
            "video_properties": {
                "container_format": "mp4",
                "video_codec": "h264",
                "resolution": resolution,
                "width": width,
                "height": height,
                "aspect_ratio": "16:9",
                "duration_seconds": duration,
                "duration_formatted": "00:10",
                "fps": fps,
                "frame_count": int(duration * fps),
                "size_bytes": 100_000,
                "size_readable": "97.7 KB",
                "has_audio": True,
                "tags": {},
            },
            "integrity": {
                "sha256": sha256,
                "integrity_status": "VERIFIED",
                "statement": "Verified",
            },
            "sampled_frames": frames,
            "temporal_analysis": {
                "total_transitions_evaluated": 2,
                "scene_cuts_detected": 1,
                "frozen_intervals_detected": 0,
                "average_frame_delta": 12.0,
                "max_frame_delta": 35.0,
                "transitions": [],
                "summary": "Nominal",
            },
            "assessment": {
                "status": "COMPLETE",
                "summary": "OK",
                "scene_transition_count": 1,
                "frozen_frame_count": 0,
                "duplicate_frame_count": 0,
                "limitations": [],
            },
            "disclosures": [],
        },
    )


def _aud_payload(
    *,
    ev_id: str,
    sha256: str,
    duration: float = 5.0,
    sample_rate: int = 44100,
    rms_dbfs: float = -18.0,
    centroid: float = 950.0,
    spikes: int = 1,
) -> EvidencePayloadItem:
    return EvidencePayloadItem(
        evidence_id=ev_id,
        media_type="audio",
        file_name=f"{ev_id}.wav",
        sha256=sha256,
        audio_analysis={
            "success": True,
            "application": "TruthLens",
            "module": "audio_forensics",
            "analysis_id": f"aud_{ev_id}",
            "audio_properties": {
                "filename": f"{ev_id}.wav",
                "format": "wav",
                "codec": "pcm_s16le",
                "sample_rate": sample_rate,
                "channels": 1,
                "channel_layout": "mono",
                "bit_depth": 16,
                "bit_rate_bps": 705600,
                "duration_seconds": duration,
                "duration_formatted": "00:05.00",
                "size_bytes": 441000,
                "size_readable": "441 KB",
                "tags": {},
            },
            "integrity": {
                "sha256": sha256,
                "integrity_status": "VERIFIED",
                "statement": "OK",
            },
            "waveform_analysis": {
                "peak_amplitude": 0.5,
                "peak_dbfs": -6.0,
                "rms_amplitude": 0.12,
                "rms_dbfs": rms_dbfs,
                "crest_factor_db": 12.0,
                "dynamic_range_db": 60.0,
                "clipping_sample_count": 0,
                "clipping_percentage": 0.0,
                "is_clipping_detected": False,
                "silence_sample_count": 0,
                "silence_percentage": 0.0,
                "zero_crossing_rate": 0.03,
                "downsampled_envelope": [0.1, 0.4, 0.2],
            },
            "frequency_analysis": {
                "spectral_centroid_hz": centroid,
                "spectral_rolloff_hz": 2400.0,
                "spectral_bandwidth_hz": 500.0,
                "spectral_flatness": 0.05,
                "dominant_frequency_hz": 440.0,
                "frequency_bands": [
                    {
                        "band_name": "Mid",
                        "frequency_range_hz": [500.0, 2000.0],
                        "energy_percentage": 75.0,
                        "energy_dbfs": -12.0,
                    }
                ],
                "spectrum_envelope": [0.1, 0.5, 0.2],
            },
            "temporal_analysis": {
                "total_segments_evaluated": 5,
                "active_segments_count": 5,
                "silent_segments_count": 0,
                "amplitude_spikes_detected": spikes,
                "max_step_delta_db": 4.0,
                "segments": [],
                "summary": "OK",
            },
            "quality_indicators": {
                "noise_floor_dbfs": -70.0,
                "distortion_risk": "LOW",
                "summary": "Low risk",
            },
            "assessment": {
                "status": "COMPLETE",
                "summary": "OK",
                "clipping_detected": False,
                "spikes_detected": spikes,
                "anomalies_detected": [],
                "limitations": [],
            },
            "disclosures": [],
            "processing_duration_ms": 10.0,
        },
    )


def _txt_payload(ev_id: str, text: str, settings: Settings) -> EvidencePayloadItem:
    validated = validate_pasted_text(text, settings=settings)
    res = analyze_text_forensics(validated)
    return EvidencePayloadItem(
        evidence_id=ev_id,
        media_type="text",
        file_name=f"{ev_id}.txt",
        sha256=res.provenance.original_bytes_sha256,
        analysis_id=res.analysis_id,
        text_analysis=res,
    )


# ---------------------------------------------------------------------------
# Same-Modality Comparison Tests
# ---------------------------------------------------------------------------


def test_image_to_image_exact_match_and_differences() -> None:
    # Exact byte + dHash match
    req_match = EvidenceCompareRequest(
        evidence_a=_img_payload(ev_id="imgA", sha256="a" * 64, dhash="a5a55a5af0f00f0f"),
        evidence_b=_img_payload(ev_id="imgB", sha256="a" * 64, dhash="a5a55a5af0f00f0f"),
    )
    res_match = compare_evidence_items(req_match)
    assert res_match.comparison_kind == "IMAGE_IMAGE"
    assert res_match.status == "MATCH_OBSERVED"
    assert res_match.integrity.sha256_equal is True
    assert res_match.metrics["dhash_hamming_distance"] == 0
    assert res_match.metrics["dhash_bit_agreement"] == 1.0

    # Differing hashes + EXIF software + dimensions
    req_diff = EvidenceCompareRequest(
        evidence_a=_img_payload(ev_id="imgA", sha256="a" * 64, dhash="a5a55a5af0f00f0f", width=1920, height=1080),
        evidence_b=_img_payload(ev_id="imgB", sha256="b" * 64, dhash="0f0ff0f05a5aa5a5", width=800, height=800, software="GIMP"),
    )
    res_diff = compare_evidence_items(req_diff)
    assert res_diff.status == "DIFFERENCES_OBSERVED"
    assert res_diff.integrity.sha256_equal is False
    assert res_diff.metrics["exact_dimensions_match"] is False
    assert any(r.attribute == "EXIF Software Tag" and r.relation == "DIFFERENT" for r in res_diff.attribute_rows)


def test_image_to_image_degenerate_dhash_returns_inconclusive() -> None:
    req = EvidenceCompareRequest(
        evidence_a=_img_payload(ev_id="imgA", sha256="a" * 64, dhash="0000000000000000"),
        evidence_b=_img_payload(ev_id="imgB", sha256="b" * 64, dhash="ffffffffffffffff"),
    )
    res = compare_evidence_items(req)
    assert res.status == "INCONCLUSIVE"
    assert res.metrics["dhash_classification"] == "INCONCLUSIVE"
    assert any("INCONCLUSIVE" in obs for obs in res.observations)


def test_video_to_video_comparison_compatible_and_missing_frames() -> None:
    req_sim = EvidenceCompareRequest(
        evidence_a=_vid_payload(ev_id="vidA", sha256="a" * 64, duration=10.0, fps=30.0, frame_hash="a5a55a5af0f00f0f"),
        evidence_b=_vid_payload(ev_id="vidB", sha256="b" * 64, duration=12.5, fps=24.0, frame_hash="a5a55a5af0f00f0e"),
    )
    res_sim = compare_evidence_items(req_sim)
    assert res_sim.comparison_kind == "VIDEO_VIDEO"
    assert res_sim.status == "SIMILARITY_OBSERVED"
    assert res_sim.metrics["duration_delta_seconds"] == 2.5
    assert res_sim.metrics["fps_delta"] == 6.0
    assert res_sim.metrics["compatible_for_frame_comparison"] is True
    assert res_sim.metrics["closest_sampled_frame_pair"]["hamming_distance"] == 1

    # Degenerate / incompatible frames -> frame check explicitly INCONCLUSIVE
    req_inc = EvidenceCompareRequest(
        evidence_a=_vid_payload(ev_id="vidA", sha256="a" * 64, include_frames=False),
        evidence_b=_vid_payload(ev_id="vidB", sha256="b" * 64, resolution="1280x720", width=1280, height=720),
    )
    res_inc = compare_evidence_items(req_inc)
    assert res_inc.metrics["compatible_for_frame_comparison"] is False
    assert any("INCONCLUSIVE" in obs for obs in res_inc.observations)


def test_audio_to_audio_comparison_signals_and_deltas() -> None:
    req = EvidenceCompareRequest(
        evidence_a=_aud_payload(ev_id="audA", sha256="a" * 64, duration=5.0, sample_rate=44100, rms_dbfs=-18.0, centroid=950.0, spikes=1),
        evidence_b=_aud_payload(ev_id="audB", sha256="b" * 64, duration=7.5, sample_rate=48000, rms_dbfs=-10.0, centroid=1850.0, spikes=4),
    )
    res = compare_evidence_items(req)
    assert res.comparison_kind == "AUDIO_AUDIO"
    assert res.status == "DIFFERENCES_OBSERVED"
    assert res.metrics["duration_delta_seconds"] == 2.5
    assert res.metrics["sample_rate_match"] is False
    assert res.metrics["rms_dbfs_delta"] == 8.0
    assert res.metrics["spectral_centroid_delta_hz"] == 900.0
    assert any("speaker identity" in lim.lower() for lim in res.limitations)


def test_text_to_text_normalization_unicode_and_whitespace(settings: Settings) -> None:
    nfd_text = unicodedata.normalize("NFD", "Café status: nominal.\r\n")
    nfc_text = unicodedata.normalize("NFC", "Café status: nominal.\n")

    req_norm = EvidenceCompareRequest(
        evidence_a=_txt_payload("txtA", nfd_text, settings),
        evidence_b=_txt_payload("txtB", nfc_text, settings),
        text_content_a=nfd_text,
        text_content_b=nfc_text,
    )
    res_norm = compare_evidence_items(req_norm)
    assert res_norm.comparison_kind == "TEXT_TEXT"
    assert res_norm.integrity.sha256_equal is False
    assert res_norm.metrics["exact_text_match"] is False

    # Same line ending, differing NFD vs NFC -> raw bytes differ while NFC-normalized SHA-256 matches!
    nfd_same_lf = unicodedata.normalize("NFD", "Café status: nominal.\n")
    req_nfc_match = EvidenceCompareRequest(
        evidence_a=_txt_payload("txtA", nfd_same_lf, settings),
        evidence_b=_txt_payload("txtB", nfc_text, settings),
        text_content_a=nfd_same_lf,
        text_content_b=nfc_text,
    )
    res_nfc_match = compare_evidence_items(req_nfc_match)
    assert res_nfc_match.status == "SIMILARITY_OBSERVED"
    assert res_nfc_match.integrity.sha256_equal is False
    assert res_nfc_match.metrics["nfc_normalized_hash_match"] is True
    assert res_nfc_match.metrics["nfc_text_match"] is True

    # Invisible Unicode & BiDi differences
    req_uni = EvidenceCompareRequest(
        evidence_a=_txt_payload("txtA", "Plain\u200b message\u202e.", settings),
        evidence_b=_txt_payload("txtB", "Plain message.", settings),
        text_content_a="Plain\u200b message\u202e.",
        text_content_b="Plain message.",
    )
    res_uni = compare_evidence_items(req_uni)
    assert res_uni.status == "DIFFERENCES_OBSERVED"
    assert res_uni.metrics["unicode_delta"]["invisible_a"] == 1
    assert res_uni.metrics["unicode_delta"]["bidi_a"] == 1
    assert len(res_uni.metrics["diff_hunks"]) > 0


# ---------------------------------------------------------------------------
# Cross-Modal Reuse, Validation & Authentication Tests
# ---------------------------------------------------------------------------


def test_cross_modal_supported_and_unsupported_pairs(settings: Settings) -> None:
    # Supported Image <-> Video reuse
    req_iv = EvidenceCompareRequest(
        evidence_a=_img_payload(ev_id="imgA", sha256="a" * 64, dhash="a5a55a5af0f00f0f"),
        evidence_b=_vid_payload(ev_id="vidB", sha256="b" * 64, frame_hash="a5a55a5af0f00f0f"),
    )
    res_iv = compare_evidence_items(req_iv)
    assert res_iv.comparison_kind == "CROSS_MODAL"
    assert res_iv.cross_modal_result is not None
    assert res_iv.status == "SIMILARITY_OBSERVED"

    # Unsupported Text <-> Image must remain INCONCLUSIVE
    req_ti = EvidenceCompareRequest(
        evidence_a=_txt_payload("txtA", "Caption claiming event at noon.", settings),
        evidence_b=_img_payload(ev_id="imgB", sha256="b" * 64),
    )
    res_ti = compare_evidence_items(req_ti)
    assert res_ti.comparison_kind == "CROSS_MODAL"
    assert res_ti.status == "INCONCLUSIVE"
    assert any("INCONCLUSIVE" in obs for obs in res_ti.observations)


def test_compare_endpoint_auth_and_validation(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import auth

    payload = {
        "evidence_a": _img_payload(ev_id="imgA", sha256="a" * 64).model_dump(),
        "evidence_b": _img_payload(ev_id="imgB", sha256="b" * 64).model_dump(),
    }

    # Authenticated request succeeds
    res_ok = client.post("/api/v1/compare", json=payload)
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert body["success"] is True
    assert body["module"] == "evidence_comparison"
    assert body["comparison_kind"] == "IMAGE_IMAGE"

    # Duplicate evidence_id rejected (422)
    dup_payload = {
        "evidence_a": _img_payload(ev_id="same", sha256="a" * 64).model_dump(),
        "evidence_b": _img_payload(ev_id="same", sha256="b" * 64).model_dump(),
    }
    res_dup = client.post("/api/v1/compare", json=dup_payload)
    assert res_dup.status_code == 422

    # Missing analysis payload rejected (422)
    missing_payload = {
        "evidence_a": {"evidence_id": "x1", "media_type": "image", "file_name": "a.jpg", "sha256": "a" * 64},
        "evidence_b": _img_payload(ev_id="imgB", sha256="b" * 64).model_dump(),
    }
    res_missing = client.post("/api/v1/compare", json=missing_payload)
    assert res_missing.status_code == 422

    # Unauthenticated request rejected (401)
    res_unauth = client.post("/api/v1/compare", headers={"Authorization": ""}, json=payload)
    assert res_unauth.status_code == 401

    # Invalid token rejected (401)
    def reject_token(_token: str, _project_id: str) -> dict:
        raise auth.InvalidFirebaseToken("Firebase rejected the ID token.")

    monkeypatch.setattr(auth, "verify_firebase_id_token", reject_token)
    res_bad = client.post(
        "/api/v1/compare",
        headers={"Authorization": "Bearer tampered-token"},
        json=payload,
    )
    assert res_bad.status_code == 401
