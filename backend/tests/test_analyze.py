"""Tests for the analyze API endpoint."""

from __future__ import annotations

import hashlib

from fastapi.testclient import TestClient

from app.models.schemas import AnalyzeResponse
from tests.conftest import make_image_bytes


def test_analyze_valid_image_structure(client: TestClient) -> None:
    data = make_image_bytes(fmt="JPEG", size=(100, 50), color=(1, 2, 3))
    response = client.post(
        "/api/v1/analyze",
        files={"file": ("example.jpg", data, "image/jpeg")},
        headers={"Authorization": "Bearer test-firebase-token"},
    )
    assert response.status_code == 200
    payload = response.json()

    # Schema validation
    model = AnalyzeResponse.model_validate(payload)

    assert model.success is True
    assert model.application == "TruthLens"
    assert model.phase == "phase_3"
    assert model.image_properties.filename == "example.jpg"
    assert model.image_properties.format == "JPEG"
    assert model.image_properties.width == 100
    assert model.image_properties.height == 50
    assert model.image_properties.pixel_count == 5000
    assert model.image_properties.aspect_ratio == 2.0
    assert model.sha256 == hashlib.sha256(data).hexdigest()

    assert len(model.analyses) == 6
    analysis_names = {a.name for a in model.analyses}
    assert analysis_names == {"metadata", "ela", "noise", "frequency", "regional", "synthesis"}

    metadata_item = next(a for a in model.analyses if a.name == "metadata")
    assert metadata_item.status == "completed"

    ela_item = next(a for a in model.analyses if a.name == "ela")
    assert ela_item.status == "completed"
    assert "mean_difference" in ela_item.metrics
    assert ela_item.details is not None

    noise_item = next(a for a in model.analyses if a.name == "noise")
    assert noise_item.status == "completed"
    assert "residual_std" in noise_item.metrics
    assert noise_item.details is not None

    frequency_item = next(a for a in model.analyses if a.name == "frequency")
    assert frequency_item.status == "completed"
    assert "spectral_centroid" in frequency_item.metrics
    assert frequency_item.details is not None

    regional_item = next(a for a in model.analyses if a.name == "regional")
    assert regional_item.status == "completed"
    assert "max_deviation_score" in regional_item.metrics
    assert regional_item.details is not None

    synthesis_item = next(a for a in model.analyses if a.name == "synthesis")
    assert synthesis_item.status == "completed"
    assert "relationship" in synthesis_item.metrics
    assert synthesis_item.details is not None

    assert model.assessment.status == "COMPLETE"
    assert len(model.assessment.summary) > 0
    assert len(model.assessment.limitations) >= 1

    # Ensure no fabricated authenticity fields.
    assert "is_fake" not in payload
    assert "is_authentic" not in payload
    assert "authenticity_score" not in payload
    assert "authenticity_percentage" not in payload


def test_analyze_invalid_file_error(client: TestClient) -> None:
    response = client.post(
        "/api/v1/analyze",
        files={"file": ("bad.jpg", b"definitely-not-an-image", "image/jpeg")},
        headers={"Authorization": "Bearer test-firebase-token"},
    )
    assert response.status_code == 400
    payload = response.json()
    assert payload["success"] is False
    assert "error" in payload
    assert payload["error"]["message"]


def test_analyze_empty_file_error(client: TestClient) -> None:
    response = client.post(
        "/api/v1/analyze",
        files={"file": ("empty.jpg", b"", "image/jpeg")},
        headers={"Authorization": "Bearer test-firebase-token"},
    )
    assert response.status_code == 400
    assert response.json()["success"] is False


def test_analyze_missing_file_error(client: TestClient) -> None:
    response = client.post(
        "/api/v1/analyze",
        headers={"Authorization": "Bearer test-firebase-token"},
    )
    assert response.status_code == 422
    assert response.json()["success"] is False


def test_png_handles_unavailable_ela_in_synthesis(client: TestClient) -> None:
    data = make_image_bytes(fmt="PNG", size=(24, 24))
    response = client.post(
        "/api/v1/analyze",
        files={"file": ("sample.png", data, "image/png")},
        headers={"Authorization": "Bearer test-firebase-token"},
    )
    payload = response.json()
    assert len(payload["analyses"]) == 6
    analysis_map = {a["name"]: a for a in payload["analyses"]}
    assert "metadata" in analysis_map
    assert "ela" in analysis_map
    assert "noise" in analysis_map
    assert "frequency" in analysis_map
    assert "regional" in analysis_map
    assert "synthesis" in analysis_map
    assert analysis_map["ela"]["status"] == "unavailable"
    assert analysis_map["noise"]["status"] == "completed"
    assert analysis_map["frequency"]["status"] == "completed"
    assert analysis_map["regional"]["status"] == "completed"
    assert analysis_map["synthesis"]["status"] == "completed"
    assert payload["assessment"]["status"] == "COMPLETE"
    assert any("not JPEG" in lim for lim in payload["assessment"]["limitations"])


def test_analyze_jpeg_includes_all_visualizations(client: TestClient) -> None:
    data = make_image_bytes(fmt="JPEG", size=(40, 40), color=(50, 100, 150))
    response = client.post(
        "/api/v1/analyze",
        files={"file": ("test.jpg", data, "image/jpeg")},
        headers={"Authorization": "Bearer test-firebase-token"},
    )
    assert response.status_code == 200
    payload = response.json()
    ela_item = next(a for a in payload["analyses"] if a["name"] == "ela")
    assert ela_item["status"] == "completed"
    assert ela_item["details"] is not None
    assert ela_item["details"]["difference_image_data_url"].startswith("data:image/png;base64,")
    assert ela_item["metrics"]["mean_difference"] >= 0.0
    assert len(ela_item["details"]["regional_metrics"]) > 0

    noise_item = next(a for a in payload["analyses"] if a["name"] == "noise")
    assert noise_item["status"] == "completed"
    assert noise_item["details"] is not None
    assert noise_item["details"]["visualization_data_url"].startswith("data:image/png;base64,")
    assert noise_item["metrics"]["residual_std"] >= 0.0
    assert "std" in noise_item["details"]["regional_metrics"][0]
    assert "variance" not in noise_item["details"]["regional_metrics"][0]

    freq_item = next(a for a in payload["analyses"] if a["name"] == "frequency")
    assert freq_item["status"] == "completed"
    assert freq_item["details"] is not None
    assert freq_item["details"]["visualization_data_url"].startswith("data:image/png;base64,")
    assert freq_item["metrics"]["spectral_centroid"] >= 0.0

    reg_item = next(a for a in payload["analyses"] if a["name"] == "regional")
    assert reg_item["status"] == "completed"
    assert reg_item["details"] is not None
    assert reg_item["details"]["visualization_data_url"].startswith("data:image/png;base64,")
    assert reg_item["metrics"]["max_deviation_score"] >= 0.0

    synth_item = next(a for a in payload["analyses"] if a["name"] == "synthesis")
    assert synth_item["status"] == "completed"
    assert synth_item["details"] is not None
    assert "evidence_summary" in synth_item["details"]


def test_analyze_uses_configured_sigma(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import Settings
    custom = Settings(noise_default_sigma=2.5)
    monkeypatch.setattr("app.api.routes.analyze.get_settings", lambda: custom)

    data = make_image_bytes(fmt="PNG", size=(30, 30))
    response = client.post(
        "/api/v1/analyze",
        files={"file": ("test.png", data, "image/png")},
        headers={"Authorization": "Bearer test-firebase-token"},
    )
    assert response.status_code == 200
    noise_item = next(a for a in response.json()["analyses"] if a["name"] == "noise")
    assert noise_item["details"]["smoothing_sigma"] == 2.5
    assert noise_item["metrics"]["smoothing_sigma"] == 2.5


def test_upload_at_configured_byte_limit_is_accepted(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import Settings

    data = make_image_bytes(fmt="JPEG", size=(20, 20))
    settings = Settings(max_upload_bytes=len(data))
    monkeypatch.setattr("app.api.routes.analyze.get_settings", lambda: settings)

    response = client.post(
        "/api/v1/analyze",
        files={"file": ("within-limit.jpg", data, "image/jpeg")},
    )

    assert response.status_code == 200
    assert response.json()["image_properties"]["size_bytes"] == len(data)


def test_upload_over_configured_byte_limit_returns_structured_413(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import Settings
    from starlette.datastructures import UploadFile as StarletteUploadFile

    data = make_image_bytes(fmt="JPEG", size=(20, 20))
    settings = Settings(max_upload_bytes=len(data) - 1)
    monkeypatch.setattr("app.api.routes.analyze.get_settings", lambda: settings)
    closed_files: list[bool] = []
    original_close = StarletteUploadFile.close

    async def tracked_close(upload: StarletteUploadFile) -> None:
        closed_files.append(True)
        await original_close(upload)

    monkeypatch.setattr(StarletteUploadFile, "close", tracked_close)

    response = client.post(
        "/api/v1/analyze",
        files={"file": ("over-limit.jpg", data, "image/jpeg")},
    )

    assert response.status_code == 413
    assert response.json()["success"] is False
    assert response.json()["error"]["code"] == "payload_too_large"
    assert closed_files


def test_image_dimensions_are_rejected_before_full_decode(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import Settings

    settings = Settings(max_image_dimension=10, max_pixel_count=100)
    monkeypatch.setattr("app.api.routes.analyze.get_settings", lambda: settings)
    image = make_image_bytes(fmt="PNG", size=(11, 10))

    response = client.post(
        "/api/v1/analyze",
        files={"file": ("large-dimension.png", image, "image/png")},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "dimension_limit"


def test_excessive_pixel_count_is_rejected(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import Settings

    settings = Settings(max_image_dimension=100, max_pixel_count=99)
    monkeypatch.setattr("app.api.routes.analyze.get_settings", lambda: settings)
    image = make_image_bytes(fmt="PNG", size=(10, 10))

    response = client.post(
        "/api/v1/analyze",
        files={"file": ("too-many-pixels.png", image, "image/png")},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "pixel_limit"


def test_per_user_rate_limit_rejects_excess_requests_but_not_other_users(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core import auth
    from app.core.request_limits import AnalysisProtection

    monkeypatch.setattr(
        auth,
        "verify_firebase_id_token",
        lambda token, _project_id: {
            "uid": token,
            "sub": token,
            "email_verified": True,
        },
    )
    client.app.state.analysis_protection = AnalysisProtection(
        requests=1,
        window_seconds=60,
        max_concurrent=1,
    )
    files = {"file": ("invalid.jpg", b"not-image", "image/jpeg")}

    first_a = client.post(
        "/api/v1/analyze",
        files=files,
        headers={"Authorization": "Bearer uid-a"},
    )
    second_a = client.post(
        "/api/v1/analyze",
        files=files,
        headers={"Authorization": "Bearer uid-a"},
    )
    first_b = client.post(
        "/api/v1/analyze",
        files=files,
        headers={"Authorization": "Bearer uid-b"},
    )

    assert first_a.status_code == 400
    assert second_a.status_code == 429
    assert second_a.headers["retry-after"]
    assert first_b.status_code == 400


def test_analysis_timeout_keeps_capacity_slot_until_worker_finishes(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time
    from app.core.config import Settings
    from app.core.request_limits import AnalysisProtection

    settings = Settings(analysis_max_concurrent=1)
    settings.analysis_timeout_seconds = 1
    monkeypatch.setattr("app.api.routes.analyze.get_settings", lambda: settings)
    client.app.state.analysis_protection = AnalysisProtection(
        requests=10,
        window_seconds=60,
        max_concurrent=1,
    )

    def slow_analysis(*_args, **_kwargs):
        time.sleep(1.2)
        raise RuntimeError("controlled worker failure")

    monkeypatch.setattr("app.api.routes.analyze._analyze_image_data", slow_analysis)
    data = make_image_bytes(fmt="PNG", size=(10, 10))
    response = client.post(
        "/api/v1/analyze",
        files={"file": ("sample.png", data, "image/png")},
    )

    assert response.status_code == 503
    assert client.app.state.analysis_protection.active_analyses == 1
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 200
    time.sleep(0.3)
    assert client.app.state.analysis_protection.active_analyses == 0


def test_analyze_jpeg_with_exif_gps_strips_coordinates_and_identifies_camera(
    client: TestClient,
) -> None:
    from tests.conftest import make_jpeg_with_exif

    data = make_jpeg_with_exif(
        make="Canon",
        model="EOS R5",
        software="Digital Photo Professional",
        include_gps=True,
    )
    response = client.post(
        "/api/v1/analyze",
        files={"file": ("canon-sample.jpg", data, "image/jpeg")},
        headers={"Authorization": "Bearer test-firebase-token"},
    )
    assert response.status_code == 200
    payload = response.json()
    metadata_item = next(a for a in payload["analyses"] if a["name"] == "metadata")
    assert metadata_item["status"] == "completed"
    details = metadata_item["details"]
    assert details["camera_make"] == "Canon"
    assert details["camera_model"] == "EOS R5"
    assert details["exif_present"] is True
    assert details["gps_present"] is True
    # Confirm exact GPS coordinates are NEVER exposed in response payload
    assert "latitude" not in details
    assert "longitude" not in details
    assert "coordinates" not in details
    assert "gps_latitude" not in details
    assert "gps_longitude" not in details
    # Coordinate values must not appear in observations
    for obs in metadata_item["observations"]:
        assert "deg" not in obs.lower()
        assert "°" not in obs


def test_analyze_webp_image_handling(client: TestClient) -> None:
    data = make_image_bytes(fmt="WEBP", size=(64, 64), color=(120, 80, 200))
    response = client.post(
        "/api/v1/analyze",
        files={"file": ("sample.webp", data, "image/webp")},
        headers={"Authorization": "Bearer test-firebase-token"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["image_properties"]["format"] == "WEBP"

    analysis_map = {a["name"]: a for a in payload["analyses"]}
    assert analysis_map["ela"]["status"] == "unavailable"
    assert analysis_map["noise"]["status"] == "completed"
    assert analysis_map["frequency"]["status"] == "completed"
    assert analysis_map["regional"]["status"] == "completed"
    assert analysis_map["synthesis"]["status"] == "completed"
    assert payload["assessment"]["status"] == "COMPLETE"
