"""Tests for cross-platform FFmpeg/FFprobe binary resolution and Docker/Render readiness."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.utils.tool_paths import resolve_tool_path


def test_resolve_tool_path_uses_shutil_which(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.utils.tool_paths.shutil.which", lambda name: f"/usr/bin/{name}")
    assert resolve_tool_path("ffmpeg") == "/usr/bin/ffmpeg"
    assert resolve_tool_path("ffprobe") == "/usr/bin/ffprobe"


def test_resolve_tool_path_checks_fallback_directories(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_bin = tmp_path / "ffmpeg"
    fake_bin.write_text("#!/bin/sh\nexit 0\n")
    fake_bin.chmod(0o755)

    monkeypatch.setattr("app.utils.tool_paths.shutil.which", lambda _name: None)
    assert resolve_tool_path("ffmpeg", fallback_path=str(tmp_path)) == str(fake_bin)


def test_resolve_tool_path_checks_linux_system_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    linux_bin = tmp_path / "ffprobe"
    linux_bin.write_text("#!/bin/sh\nexit 0\n")
    linux_bin.chmod(0o755)

    monkeypatch.setattr("app.utils.tool_paths.shutil.which", lambda _name: None)
    monkeypatch.setattr(
        "app.utils.tool_paths.DEFAULT_TOOL_FALLBACK_DIRS",
        (str(tmp_path), "/opt/homebrew/bin"),
    )
    assert resolve_tool_path("ffprobe", fallback_path="/nonexistent/dir") == str(linux_bin)


def test_docker_and_render_configuration_files_present_and_safe() -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    dockerfile = (backend_dir / "Dockerfile").read_text(encoding="utf-8")
    dockerignore = (backend_dir / ".dockerignore").read_text(encoding="utf-8")

    # Dockerfile installs ffmpeg (which provides both ffmpeg & ffprobe), uses non-root user, runs uvicorn
    assert "apt-get install -y --no-install-recommends ffmpeg" in dockerfile
    assert "command -v ffmpeg" in dockerfile
    assert "command -v ffprobe" in dockerfile
    assert "uvicorn app.main:app" in dockerfile
    assert "USER appuser" in dockerfile

    # .dockerignore blocks secrets/credentials from ever entering the image
    assert ".env" in dockerignore
    assert "serviceAccountKey.json" in dockerignore

    render_yaml_path = backend_dir.parent / "render.yaml"
    if render_yaml_path.exists():
        render_yaml = render_yaml_path.read_text(encoding="utf-8")
        # render.yaml points to Docker runtime with backend context
        assert "runtime: docker" in render_yaml
        assert "dockerfilePath: ./backend/Dockerfile" in render_yaml
        assert "dockerContext: ./backend" in render_yaml
        assert "healthCheckPath: /health" in render_yaml
