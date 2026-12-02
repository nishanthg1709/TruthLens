"""Comprehensive unit and integration tests for Phase 3 Audio Forensics."""

from __future__ import annotations

import hashlib
import os
import tempfile
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.errors import ValidationFailedError
from app.models.schemas import AudioAnalyzeResponse
from app.services.audio_signal import ACOUSTIC_BANDS, compute_waveform_analysis
from app.services.audio_validation import (
    check_audio_container_signature,
    validate_audio_bytes,
)
from tests.conftest import make_audio_bytes


def test_audio_container_signatures():
    """Verify container magic byte identification across formats."""
    # WAV
    wav_bytes = make_audio_bytes(duration=0.1, fmt="wav")
    assert check_audio_container_signature(wav_bytes) == "wav"

    # FLAC
    flac_bytes = make_audio_bytes(duration=0.1, fmt="flac")
    assert check_audio_container_signature(flac_bytes) == "flac"

    # OGG
    ogg_bytes = make_audio_bytes(duration=0.1, fmt="ogg")
    assert check_audio_container_signature(ogg_bytes) == "ogg"

    # MP3
    mp3_bytes = make_audio_bytes(duration=0.1, fmt="mp3")
    assert check_audio_container_signature(mp3_bytes) == "mp3"

    # Unrecognized
    assert check_audio_container_signature(b"NOT_AUDIO_DATA_AT_ALL") is None


def test_analyze_audio_success_wav(client: TestClient):
    """Test successful end-to-end audio forensic analysis with a standard WAV file."""
    audio = make_audio_bytes(duration=1.5, sample_rate=44100, frequency=440.0, amplitude=0.6)

    response = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("tone_440hz.wav", audio, "audio/wav")},
    )

    assert response.status_code == 200
    data = response.json()

    assert data["success"] is True
    assert data["application"] == "TruthLens"
    assert data["module"] == "audio_forensics"
    assert data["analysis_id"].startswith("aud_")

    # Audio properties
    props = data["audio_properties"]
    assert props["format"] == "wav"
    assert props["codec"] == "pcm_s16le"
    assert props["sample_rate"] == 44100
    assert props["channels"] == 1
    assert props["duration_seconds"] > 1.4
    assert "00:01" in props["duration_formatted"]
    assert props["size_bytes"] == len(audio)

    # Integrity
    expected_hash = hashlib.sha256(audio).hexdigest()
    assert data["integrity"]["sha256"] == expected_hash
    assert data["integrity"]["integrity_status"] == "UNVERIFIED"

    # Waveform
    wave = data["waveform_analysis"]
    assert 0.5 < wave["peak_amplitude"] < 0.7
    assert -5.0 < wave["peak_dbfs"] < -3.0
    assert -8.0 < wave["rms_dbfs"] < -6.0
    assert wave["crest_factor_db"] > 2.0
    assert wave["is_clipping_detected"] is False
    assert len(wave["downsampled_envelope"]) == 150

    # Frequency analysis
    freq = data["frequency_analysis"]
    # 440 Hz dominant tone
    assert 400.0 < freq["dominant_frequency_hz"] < 480.0
    assert len(freq["frequency_bands"]) == 7
    assert len(freq["spectrum_envelope"]) == 48

    # Temporal analysis
    temp = data["temporal_analysis"]
    assert temp["total_segments_evaluated"] >= 2
    assert temp["active_segments_count"] >= 1
    assert len(temp["segments"]) == temp["total_segments_evaluated"]

    # Quality indicators
    quality = data["quality_indicators"]
    assert quality["distortion_risk"] == "LOW"
    assert -96.0 <= quality["noise_floor_dbfs"] <= 0.0
    assert quality["noise_floor_dbfs"] <= wave["rms_dbfs"] + 0.5

    # Assessment & disclosures
    assert data["assessment"]["status"] == "COMPLETE"
    assert data["assessment"]["clipping_detected"] is False
    assert len(data["assessment"]["limitations"]) >= 3
    assert len(data["disclosures"]) >= 3
    assert data["processing_duration_ms"] > 0

    # Calibrated band power verification: 440 Hz is strictly in Low-mid (250 - 500 Hz)
    low_mid_band = next(b for b in freq["frequency_bands"] if b["band_name"] == "Low-mid")
    assert low_mid_band["energy_percentage"] > 90.0
    # For A=0.6, 20*log10(0.6) = -4.44 dBFS under AES17 calibration
    assert -5.0 < low_mid_band["energy_dbfs"] < -4.0


def test_analyze_audio_client_sha256_verified(client: TestClient):
    """Verify bilateral SHA-256 custody verification when client hash matches."""
    audio = make_audio_bytes(duration=0.5, fmt="wav")
    expected_hash = hashlib.sha256(audio).hexdigest()

    response = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("test.wav", audio, "audio/wav")},
        data={"client_sha256": expected_hash},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["integrity"]["integrity_status"] == "VERIFIED"
    assert data["integrity"]["matches_client_hash"] is True
    assert "verified" in data["integrity"]["statement"].lower()
    assert data["assessment"]["status"] == "COMPLETE"


def test_analyze_audio_client_sha256_mismatch(client: TestClient):
    """Verify bilateral SHA-256 mismatch flags custody corruption and marks review recommended."""
    audio = make_audio_bytes(duration=0.5, fmt="wav")
    bogus_hash = "a" * 64

    response = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("test.wav", audio, "audio/wav")},
        data={"client_sha256": bogus_hash},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["integrity"]["integrity_status"] == "MISMATCH"
    assert data["integrity"]["matches_client_hash"] is False
    assert data["assessment"]["status"] == "REQUIRES_REVIEW"
    assert any("mismatch" in a.lower() for a in data["assessment"]["anomalies_detected"])


def test_analyze_audio_stereo_channels(client: TestClient):
    """Verify stereo track analysis measures channel balance and correlation."""
    stereo_audio = make_audio_bytes(duration=1.0, channels=2, fmt="wav")

    response = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("stereo.wav", stereo_audio, "audio/wav")},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["audio_properties"]["channels"] == 2
    quality = data["quality_indicators"]
    assert quality["channel_imbalance_db"] is not None
    assert quality["channel_correlation"] is not None


def test_analyze_audio_mp3_format(client: TestClient):
    """Verify MP3 container parsing and lossy compression markers."""
    mp3_audio = make_audio_bytes(duration=1.0, fmt="mp3")

    response = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("track.mp3", mp3_audio, "audio/mpeg")},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["audio_properties"]["codec"] == "mp3"
    assert data["quality_indicators"]["lossy_compression_heuristic"] is not None


def test_analyze_audio_flac_format(client: TestClient):
    """Verify lossless FLAC container parsing."""
    flac_audio = make_audio_bytes(duration=1.0, fmt="flac")

    response = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("lossless.flac", flac_audio, "audio/flac")},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["audio_properties"]["codec"] == "flac"


def test_analyze_audio_ogg_format(client: TestClient):
    """Verify Ogg Vorbis/Opus container parsing."""
    ogg_audio = make_audio_bytes(duration=1.0, fmt="ogg")

    response = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("clip.ogg", ogg_audio, "audio/ogg")},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["audio_properties"]["format"] == "ogg"


def test_clipping_detection(client: TestClient):
    """Verify digital clipping detection flags clipped samples and elevated distortion."""
    # Audio with amplitude 1.0 (clipping)
    clipped_audio = make_audio_bytes(duration=0.5, amplitude=1.0, fmt="wav")

    response = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("clipped.wav", clipped_audio, "audio/wav")},
    )

    assert response.status_code == 200
    data = response.json()
    wave = data["waveform_analysis"]
    assert wave["clipping_sample_count"] > 0
    assert wave["is_clipping_detected"] is True
    assert data["assessment"]["clipping_detected"] is True


def test_empty_audio_rejected(client: TestClient):
    """Verify empty audio uploads are rejected with 400 and empty_file code."""
    response = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("empty.wav", b"", "audio/wav")},
    )

    assert response.status_code == 400
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "empty_file"


def test_corrupt_non_audio_rejected(client: TestClient):
    """Verify corrupt random payload is rejected with 400."""
    corrupt_data = b"This is plain text pretending to be audio data" * 20

    response = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("corrupt.wav", corrupt_data, "audio/wav")},
    )

    assert response.status_code == 400
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] in ("corrupt_audio", "no_audio_stream")


def test_oversized_audio_rejected(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    """Verify audio exceeding max_audio_upload_bytes is rejected with 413."""
    # Test with small size limit of 1000 bytes
    audio = make_audio_bytes(duration=0.5, fmt="wav")
    assert len(audio) > 1000

    tiny_settings = Settings(
        max_audio_upload_bytes=1000,
        firebase_project_id="truthlens-test-project",
    )
    monkeypatch.setattr("app.api.routes.audio_analyze.get_settings", lambda: tiny_settings)
    monkeypatch.setattr("app.services.audio_validation.get_settings", lambda: tiny_settings)

    response = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("large.wav", audio, "audio/wav")},
    )

    assert response.status_code == 413


def test_duration_limit_exceeded(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    """Verify audio exceeding max_audio_duration_seconds is rejected with 400."""
    audio = make_audio_bytes(duration=2.0, fmt="wav")

    short_duration_settings = Settings(
        max_audio_duration_seconds=1.0,
        firebase_project_id="truthlens-test-project",
    )
    monkeypatch.setattr("app.api.routes.audio_analyze.get_settings", lambda: short_duration_settings)
    monkeypatch.setattr("app.services.audio_validation.get_settings", lambda: short_duration_settings)

    response = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("long.wav", audio, "audio/wav")},
    )

    assert response.status_code == 400
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "duration_limit_exceeded"


def test_unauthenticated_audio_request_rejected():
    """Verify audio endpoint rejects unauthenticated requests."""
    from app.main import create_app

    app = create_app()
    with TestClient(app) as unauth_client:
        response = unauth_client.post(
            "/api/v1/analyze/audio",
            files={"file": ("test.wav", b"fake", "audio/wav")},
        )
        assert response.status_code == 401


def test_invalid_bearer_token_rejected(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    """Verify audio endpoint rejects invalid bearer token."""
    from app.core import auth

    def reject_invalid_token(_token: str, _project_id: str) -> dict:
        raise auth.InvalidFirebaseToken("Firebase rejected the ID token.")

    monkeypatch.setattr(auth, "verify_firebase_id_token", reject_invalid_token)

    response = client.post(
        "/api/v1/analyze/audio",
        headers={"Authorization": "Bearer invalid-tampered-token"},
        files={"file": ("test.wav", b"fake", "audio/wav")},
    )
    assert response.status_code == 401


def test_temp_file_cleanup_on_validation_failure(settings: Settings):
    """Verify no temporary files leak when validation fails."""
    temp_dir = tempfile.gettempdir()
    initial_files = set(os.listdir(temp_dir))

    try:
        validate_audio_bytes(b"garbage-not-audio", filename="test.wav", settings=settings)
    except ValidationFailedError:
        pass

    after_files = set(os.listdir(temp_dir))
    new_files = after_files - initial_files
    # None of the new files should be .tmp or .wav from our test
    assert not any(f.endswith(".wav") or f.endswith(".tmp") for f in new_files)


def test_pure_silence(client: TestClient):
    """Verify pure digital silence (all zeros) yields 100% silence and inconclusive assessment."""
    silent_audio = make_audio_bytes(duration=1.0, frequency=0.0, amplitude=0.0, fmt="wav")

    response = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("silence.wav", silent_audio, "audio/wav")},
    )

    assert response.status_code == 200
    data = response.json()
    wave = data["waveform_analysis"]
    assert wave["peak_amplitude"] == 0.0
    assert wave["peak_dbfs"] <= -90.0
    assert wave["rms_amplitude"] == 0.0
    assert wave["rms_dbfs"] <= -90.0
    assert wave["silence_percentage"] == 100.0
    assert wave["clipping_sample_count"] == 0
    assert wave["is_clipping_detected"] is False

    assessment = data["assessment"]
    assert assessment["status"] == "INCONCLUSIVE"
    assert "zero signal energy" in assessment["summary"].lower()


def test_full_and_half_scale_sinusoids(client: TestClient):
    """Verify calibrated AES17 frequency band levels: ~0.00 dBFS for full-scale and ~-6.02 dBFS for half-scale."""
    # Full-scale 1000 Hz tone (Mid band: 500-2000 Hz)
    full_scale = make_audio_bytes(duration=1.0, frequency=1000.0, amplitude=1.0, fmt="wav")
    res_full = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("full.wav", full_scale, "audio/wav")},
    )
    assert res_full.status_code == 200
    data_full = res_full.json()
    mid_band_full = next(b for b in data_full["frequency_analysis"]["frequency_bands"] if b["band_name"] == "Mid")
    assert -0.2 <= mid_band_full["energy_dbfs"] <= 0.0
    assert mid_band_full["energy_percentage"] > 95.0
    assert 2.8 <= data_full["waveform_analysis"]["crest_factor_db"] <= 3.2

    # Half-scale 1000 Hz tone
    half_scale = make_audio_bytes(duration=1.0, frequency=1000.0, amplitude=0.5, fmt="wav")
    res_half = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("half.wav", half_scale, "audio/wav")},
    )
    assert res_half.status_code == 200
    data_half = res_half.json()
    mid_band_half = next(b for b in data_half["frequency_analysis"]["frequency_bands"] if b["band_name"] == "Mid")
    assert -6.5 <= mid_band_half["energy_dbfs"] <= -5.5
    assert mid_band_half["energy_percentage"] > 95.0
    assert 2.8 <= data_half["waveform_analysis"]["crest_factor_db"] <= 3.2


def test_known_frequency_bands(client: TestClient):
    """Verify known-frequency signals isolate energy into designated acoustic bands."""
    test_cases = [
        (50.0, "Sub-bass"),   # 20 - 60 Hz
        (150.0, "Bass"),       # 60 - 250 Hz
        (3000.0, "High-mid"),  # 2000 - 4000 Hz
        (10000.0, "Brilliance"), # 6000 - 20000 Hz
    ]

    for freq, expected_band in test_cases:
        audio = make_audio_bytes(duration=1.0, frequency=freq, amplitude=0.5, fmt="wav")
        res = client.post(
            "/api/v1/analyze/audio",
            files={"file": (f"{int(freq)}hz.wav", audio, "audio/wav")},
        )
        assert res.status_code == 200
        data = res.json()
        target_band = next(b for b in data["frequency_analysis"]["frequency_bands"] if b["band_name"] == expected_band)
        assert target_band["energy_percentage"] >= 80.0, f"Expected {expected_band} to hold >=80% energy for {freq} Hz, got {target_band['energy_percentage']}%"
        # Non-target bands should have minimal energy
        other_bands = [b for b in data["frequency_analysis"]["frequency_bands"] if b["band_name"] != expected_band]
        for ob in other_bands:
            assert ob["energy_percentage"] < 15.0


def test_asymmetric_stereo_imbalance(client: TestClient):
    """Verify asymmetric stereo track detects channel imbalance delta and flags review anomaly."""
    # Left = 0.8 amplitude (~-1.9 dBFS), Right = 0.05 amplitude (~-26.0 dBFS) -> ~24 dB delta
    asym_audio = make_audio_bytes(duration=1.0, channels=2, amplitude=0.8, amplitude_right=0.05, fmt="wav")

    res = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("asym.wav", asym_audio, "audio/wav")},
    )
    assert res.status_code == 200
    data = res.json()
    quality = data["quality_indicators"]
    assert quality["channel_imbalance_db"] is not None
    assert quality["channel_imbalance_db"] >= 20.0
    assert any("imbalance" in a.lower() for a in data["assessment"]["anomalies_detected"])


def test_sample_rates_8khz_and_48khz(client: TestClient):
    """Verify 8 kHz telephony audio enforces Nyquist cutoff and 48 kHz broadcast audio evaluates full spectrum."""
    # 8 kHz sample rate (Nyquist = 4000 Hz)
    audio_8k = make_audio_bytes(duration=1.0, sample_rate=8000, frequency=500.0, amplitude=0.5, fmt="wav")
    res_8k = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("tel_8k.wav", audio_8k, "audio/wav")},
    )
    assert res_8k.status_code == 200
    data_8k = res_8k.json()
    assert data_8k["audio_properties"]["sample_rate"] == 8000
    # Bands above 4 kHz (Presence 4-6k, Brilliance 6-20k) should be clamped to 0% and -96 dBFS
    presence = next(b for b in data_8k["frequency_analysis"]["frequency_bands"] if b["band_name"] == "Presence")
    brilliance = next(b for b in data_8k["frequency_analysis"]["frequency_bands"] if b["band_name"] == "Brilliance")
    assert presence["energy_percentage"] == 0.0
    assert presence["energy_dbfs"] == -96.0
    assert brilliance["energy_percentage"] == 0.0
    assert brilliance["energy_dbfs"] == -96.0
    assert "8000 Hz" in data_8k["quality_indicators"]["lossy_compression_heuristic"]

    # 48 kHz sample rate
    audio_48k = make_audio_bytes(duration=1.0, sample_rate=48000, frequency=1000.0, amplitude=0.5, fmt="wav")
    res_48k = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("broad_48k.wav", audio_48k, "audio/wav")},
    )
    assert res_48k.status_code == 200
    assert res_48k.json()["audio_properties"]["sample_rate"] == 48000


def test_unsupported_sample_rate_rejected(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    """Verify audio with sample rate > 192,000 Hz is rejected with sample_rate_limit_exceeded."""
    audio = make_audio_bytes(duration=0.5, fmt="wav")
    # Simulate ffprobe returning 384 kHz sample rate
    from app.services import audio_validation
    original_probe = audio_validation.probe_audio_structure

    def mock_probe(file_path, **kwargs):
        data = original_probe(file_path, **kwargs)
        for s in data.get("streams", []):
            if s.get("codec_type") == "audio":
                s["sample_rate"] = "384000"
        return data

    monkeypatch.setattr(audio_validation, "probe_audio_structure", mock_probe)

    res = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("super_high.wav", audio, "audio/wav")},
    )
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "sample_rate_limit_exceeded"


def test_unsupported_channels_rejected(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    """Verify audio with channels > 8 is rejected with channel_limit_exceeded."""
    audio = make_audio_bytes(duration=0.5, fmt="wav")
    from app.services import audio_validation
    original_probe = audio_validation.probe_audio_structure

    def mock_probe(file_path, **kwargs):
        data = original_probe(file_path, **kwargs)
        for s in data.get("streams", []):
            if s.get("codec_type") == "audio":
                s["channels"] = 16
        return data

    monkeypatch.setattr(audio_validation, "probe_audio_structure", mock_probe)

    res = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("16ch.wav", audio, "audio/wav")},
    )
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "channel_limit_exceeded"


def test_very_short_audio_clips(client: TestClient):
    """Verify sub-window clips (< 4096 samples) and sub-64 samples clips are handled gracefully."""
    # Sub-window clip of 0.05s (~2205 samples at 44100 Hz)
    short_audio = make_audio_bytes(duration=0.05, frequency=1000.0, amplitude=0.5, fmt="wav")
    res_short = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("short.wav", short_audio, "audio/wav")},
    )
    assert res_short.status_code == 200
    assert res_short.json()["success"] is True

    # Micro clip of 0.001s (44 samples < 64 samples)
    micro_audio = make_audio_bytes(duration=0.001, frequency=1000.0, amplitude=0.5, fmt="wav")
    res_micro = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("micro.wav", micro_audio, "audio/wav")},
    )
    assert res_micro.status_code == 200
    assert res_micro.json()["success"] is True


def test_lossy_compression_heuristic_guards(client: TestClient):
    """Verify uncompressed clean tone does not false-positive on lossy cutoff, and filtered noise detects cutoff."""
    # 1. Clean 440 Hz sine wave naturally lacks high frequencies (> 9 kHz).
    # Safeguard should declare lossy heuristic inconclusive rather than claiming 128 kbps MP3.
    sine_audio = make_audio_bytes(duration=1.0, frequency=440.0, amplitude=0.5, fmt="wav")
    res_sine = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("sine.wav", sine_audio, "audio/wav")},
    )
    assert res_sine.status_code == 200
    data_sine = res_sine.json()
    assert data_sine["quality_indicators"]["estimated_high_frequency_cutoff_hz"] is None
    assert "inconclusive" in data_sine["quality_indicators"]["lossy_compression_heuristic"].lower()

    # 2. Broadband noise extending to Nyquist (no cutoff)
    import io
    import numpy as np
    import wave

    sr = 44100
    n = sr
    np.random.seed(42)
    noise_full = np.random.uniform(-0.4, 0.4, n).astype(np.float32)
    buf_full = io.BytesIO()
    with wave.open(buf_full, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((noise_full * 32767).astype(np.int16).tobytes())

    res_noise = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("broadband.wav", buf_full.getvalue(), "audio/wav")},
    )
    assert res_noise.status_code == 200
    data_noise = res_noise.json()
    assert data_noise["quality_indicators"]["estimated_high_frequency_cutoff_hz"] is None
    assert "continuously up to nyquist" in data_noise["quality_indicators"]["lossy_compression_heuristic"].lower()

    # 3. Deliberately low-pass filtered broadband noise (< 15.5 kHz)
    X = np.fft.rfft(noise_full)
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    X[freqs >= 15500] = 0.0
    noise_filt = np.fft.irfft(X, n)
    buf_filt = io.BytesIO()
    with wave.open(buf_filt, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((noise_filt * 32767).clip(-32768, 32767).astype(np.int16).tobytes())

    res_filt = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("filtered_noise.wav", buf_filt.getvalue(), "audio/wav")},
    )
    assert res_filt.status_code == 200
    data_filt = res_filt.json()
    assert data_filt["quality_indicators"]["estimated_high_frequency_cutoff_hz"] == 16000.0


def test_temporal_silence_transitions_not_flagged_as_spikes(client: TestClient):
    """Verify natural conversational silence pauses and speech onsets are NOT flagged as discontinuity spikes."""
    import io
    import numpy as np
    import math
    import wave

    sr = 44100
    # 2 seconds total: 0.5s silence, 0.5s tone, 0.5s silence, 0.5s tone
    total_samples = sr * 2
    samples = np.zeros(total_samples, dtype=np.float32)

    # Active bursts (0.5 to 1.0s and 1.5 to 2.0s) at 440 Hz, amp 0.5 (~-6 dBFS)
    t = np.arange(int(0.5 * sr)) / sr
    burst = (0.5 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    samples[int(0.5 * sr) : int(1.0 * sr)] = burst
    samples[int(1.5 * sr) : int(2.0 * sr)] = burst

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((samples * 32767).astype(np.int16).tobytes())

    res = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("speech_pauses.wav", buf.getvalue(), "audio/wav")},
    )
    assert res.status_code == 200
    data = res.json()
    # Silence transitions must NOT be flagged as amplitude spikes
    assert data["temporal_analysis"]["amplitude_spikes_detected"] == 0
    assert data["assessment"]["status"] == "COMPLETE"
    assert "measured ambient noise floor" in data["temporal_analysis"]["summary"].lower()


def test_temporal_active_step_flagged_as_spike(client: TestClient):
    """Verify a genuine active-to-active step change (>= 18 dB) is detected as a candidate discontinuity."""
    import io
    import numpy as np
    import math
    import wave

    sr = 44100
    # 2 seconds total: 1.0s tone at amp 0.04 (~-31 dBFS), 1.0s tone at amp 0.8 (~-5 dBFS)
    # Both intervals are active (> -60 dBFS), transition delta is ~26 dB >= 18 dB
    total_samples = sr * 2
    samples = np.zeros(total_samples, dtype=np.float32)

    t1 = np.arange(sr) / sr
    samples[:sr] = (0.04 * np.sin(2 * np.pi * 440 * t1)).astype(np.float32)
    samples[sr:] = (0.8 * np.sin(2 * np.pi * 440 * t1)).astype(np.float32)

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((samples * 32767).astype(np.int16).tobytes())

    res = client.post(
        "/api/v1/analyze/audio",
        files={"file": ("active_step.wav", buf.getvalue(), "audio/wav")},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["temporal_analysis"]["amplitude_spikes_detected"] >= 1
    assert data["temporal_analysis"]["max_step_delta_db"] >= 18.0
