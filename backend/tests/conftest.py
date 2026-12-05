"""Shared pytest fixtures for TruthLens backend tests."""

from __future__ import annotations

from io import BytesIO
from typing import Iterator

import piexif
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.core.config import Settings, get_settings
from app.main import create_app


@pytest.fixture
def settings() -> Settings:
    """Return deterministic settings for tests."""
    return Settings(
        app_name="TruthLens",
        app_version="1.0.0",
        debug=False,
        firebase_project_id="truthlens-test-project",
        cors_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        max_upload_bytes=15 * 1024 * 1024,
        max_image_dimension=12_000,
        max_pixel_count=40_000_000,
    )


@pytest.fixture
def client(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """Create a TestClient with get_settings patched for deterministic config."""
    get_settings.cache_clear()
    monkeypatch.setattr("app.core.config.get_settings", lambda: settings)
    monkeypatch.setattr("app.main.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.routes.health.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.routes.analyze.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.routes.video_analyze.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.routes.audio_analyze.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.routes.text_analyze.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.routes.compare.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.routes.cross_modal.get_settings", lambda: settings)
    monkeypatch.setattr("app.core.auth.firebase_project_id", lambda: settings.firebase_project_id)
    monkeypatch.setattr("app.services.validation.get_settings", lambda: settings)
    monkeypatch.setattr("app.services.video_validation.get_settings", lambda: settings)
    monkeypatch.setattr("app.services.audio_validation.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.core.auth.verify_firebase_id_token",
        lambda _token, _project_id: {
            "uid": "test-user",
            "sub": "test-user",
            "email_verified": True,
        },
    )
    monkeypatch.setattr(
        "app.api.routes.health.check_firebase_auth_ready",
        lambda project_id=None: project_id or settings.firebase_project_id,
    )

    application = create_app()
    with TestClient(
        application,
        headers={"Authorization": "Bearer verified-test-token"},
    ) as test_client:
        yield test_client

    get_settings.cache_clear()


def make_image_bytes(
    *,
    fmt: str = "JPEG",
    size: tuple[int, int] = (64, 48),
    mode: str = "RGB",
    color: tuple[int, ...] | int = (20, 40, 60),
) -> bytes:
    """Generate an in-memory image and return encoded bytes."""
    image = Image.new(mode, size, color=color)
    buffer = BytesIO()
    save_kwargs: dict = {}
    fmt_upper = fmt.upper()
    if fmt_upper == "JPEG":
        if image.mode not in {"RGB", "L"}:
            image = image.convert("RGB")
        save_kwargs["quality"] = 90
    elif fmt_upper == "WEBP":
        if image.mode not in {"RGB", "RGBA"}:
            image = image.convert("RGB")
    image.save(buffer, format=fmt_upper, **save_kwargs)
    return buffer.getvalue()


def make_jpeg_with_exif(
    *,
    size: tuple[int, int] = (64, 48),
    make: str | None = "TestMake",
    model: str | None = "TestModel",
    software: str | None = None,
    orientation: int | None = 1,
    datetime_original: str | None = None,
    include_gps: bool = False,
) -> bytes:
    """Create a JPEG with controlled EXIF tags via piexif."""
    zeroth: dict = {}
    exif_ifd: dict = {}
    gps_ifd: dict = {}

    if make is not None:
        zeroth[piexif.ImageIFD.Make] = make.encode("utf-8")
    if model is not None:
        zeroth[piexif.ImageIFD.Model] = model.encode("utf-8")
    if software is not None:
        zeroth[piexif.ImageIFD.Software] = software.encode("utf-8")
    if orientation is not None:
        zeroth[piexif.ImageIFD.Orientation] = orientation
    if datetime_original is not None:
        encoded = datetime_original.encode("utf-8")
        zeroth[piexif.ImageIFD.DateTime] = encoded
        exif_ifd[piexif.ExifIFD.DateTimeOriginal] = encoded
        exif_ifd[piexif.ExifIFD.DateTimeDigitized] = encoded

    if include_gps:
        # Deterministic fake coordinates used only to verify privacy withholding.
        gps_ifd[piexif.GPSIFD.GPSVersionID] = (2, 3, 0, 0)
        gps_ifd[piexif.GPSIFD.GPSLatitudeRef] = b"N"
        gps_ifd[piexif.GPSIFD.GPSLatitude] = ((37, 1), (0, 1), (0, 1))
        gps_ifd[piexif.GPSIFD.GPSLongitudeRef] = b"W"
        gps_ifd[piexif.GPSIFD.GPSLongitude] = ((122, 1), (0, 1), (0, 1))

    exif_dict = {"0th": zeroth, "Exif": exif_ifd, "GPS": gps_ifd, "1st": {}, "thumbnail": None}
    exif_bytes = piexif.dump(exif_dict)

    image = Image.new("RGB", size, color=(12, 34, 56))
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=90, exif=exif_bytes)
    return buffer.getvalue()


def make_video_bytes(
    duration: float = 1.0,
    size: tuple[int, int] = (160, 120),
    fps: int = 10,
    container: str = "mp4",
) -> bytes:
    """Generate synthetic video bytes in memory using ffmpeg."""
    import shutil
    import subprocess

    resolved = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
    cmd = [
        resolved,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=duration={duration}:size={size[0]}x{size[1]}:rate={fps}",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "frag_keyframe+empty_moov+default_base_moof",
        "-f",
        container,
        "-",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    return proc.stdout


def make_audio_bytes(
    duration: float = 1.0,
    sample_rate: int = 44100,
    frequency: float = 440.0,
    channels: int = 1,
    amplitude: float = 0.5,
    fmt: str = "wav",
    amplitude_right: float | None = None,
) -> bytes:
    """Generate synthetic audio bytes in memory."""
    import math
    import shutil
    import struct
    import subprocess
    import wave

    n_samples = max(1, int(duration * sample_rate))
    wav_buf = BytesIO()
    with wave.open(wav_buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        raw_frames = bytearray()
        amp_r = amplitude if amplitude_right is None else amplitude_right
        for i in range(n_samples):
            if frequency > 0:
                val_l = int(amplitude * 32767.0 * math.sin(2.0 * math.pi * frequency * i / sample_rate))
                val_r = int(amp_r * 32767.0 * math.sin(2.0 * math.pi * frequency * i / sample_rate))
            else:
                val_l = 0
                val_r = 0
            clamped_l = max(-32768, min(32767, val_l))
            clamped_r = max(-32768, min(32767, val_r))

            if channels == 1:
                raw_frames.extend(struct.pack("<h", clamped_l))
            elif channels == 2:
                raw_frames.extend(struct.pack("<hh", clamped_l, clamped_r))
            else:
                for _ in range(channels):
                    raw_frames.extend(struct.pack("<h", clamped_l))
        wf.writeframes(raw_frames)

    wav_bytes = wav_buf.getvalue()
    fmt_lower = fmt.lower()
    if fmt_lower == "wav":
        return wav_bytes

    # Convert to other formats via ffmpeg
    resolved = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
    cmd = [
        resolved,
        "-y",
        "-f",
        "wav",
        "-i",
        "-",
        "-f",
        fmt_lower,
        "-",
    ]
    proc = subprocess.run(
        cmd,
        input=wav_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    return proc.stdout
