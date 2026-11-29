"""Tests for Firebase authentication on the HTTP API."""

from __future__ import annotations

from inspect import signature

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core import auth
from tests.conftest import make_image_bytes


def install_claims(
    monkeypatch: pytest.MonkeyPatch,
    claims: dict[str, object] | Exception,
) -> None:
    monkeypatch.setattr(auth, "firebase_project_id", lambda: "truthlens-test-project")

    def fake_verify(_token: str, _project_id: str) -> dict[str, object]:
        if isinstance(claims, Exception):
            raise claims
        return claims

    monkeypatch.setattr(auth, "verify_firebase_id_token", fake_verify)


def test_missing_bearer_token_is_rejected(client: TestClient) -> None:
    response = client.post("/api/v1/analyze", headers={"Authorization": ""})
    assert response.status_code == 401
    assert response.json()["success"] is False


@pytest.mark.parametrize("authorization", ["Basic abc", "Bearer", "Bearer token with spaces"])
def test_malformed_bearer_token_is_rejected(
    client: TestClient,
    authorization: str,
) -> None:
    response = client.post(
        "/api/v1/analyze",
        headers={"Authorization": authorization},
    )
    assert response.status_code == 401


@pytest.mark.parametrize(
    "exception",
    [
        auth.InvalidFirebaseToken("invalid"),
        auth.ExpiredFirebaseToken("expired"),
    ],
    ids=["invalid-token", "expired-token"],
)
def test_invalid_or_expired_firebase_token_is_rejected(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    exception: Exception,
) -> None:
    install_claims(monkeypatch, exception)
    response = client.post(
        "/api/v1/analyze",
        headers={"Authorization": "Bearer rejected-token"},
    )
    assert response.status_code == 401


def test_unverified_firebase_user_is_forbidden(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_claims(
        monkeypatch,
        {"uid": "user-1", "sub": "user-1", "email_verified": False},
    )
    response = client.post(
        "/api/v1/analyze",
        headers={"Authorization": "Bearer unverified-token"},
    )
    assert response.status_code == 403


def test_verified_user_can_analyze_image(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_claims(
        monkeypatch,
        {"uid": "verified-user", "sub": "verified-user", "email_verified": True},
    )
    image = make_image_bytes(fmt="JPEG", size=(20, 20))
    response = client.post(
        "/api/v1/analyze",
        files={"file": ("sample.jpg", image, "image/jpeg")},
        headers={"Authorization": "Bearer valid-token"},
    )
    assert response.status_code == 200
    assert response.json()["success"] is True
    assert "sha256" in response.json()


def test_authenticated_uid_comes_only_from_verified_token_claims(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_claims(
        monkeypatch,
        {"uid": "claim-owner", "sub": "claim-owner", "email_verified": True},
    )
    user = auth.get_current_user("Bearer valid-token")
    assert user.uid == "claim-owner"
    assert set(signature(auth.get_current_user).parameters) == {"authorization"}


def test_public_health_and_readiness_endpoints(client: TestClient) -> None:
    health_response = client.get("/health")
    readiness_response = client.get("/ready")

    assert health_response.status_code == 200
    assert health_response.json()["status"] == "healthy"
    assert readiness_response.status_code == 200
    assert readiness_response.json() == {
        "status": "partial",
        "process_status": "healthy",
        "analysis_status": "available",
        "authentication_status": "configured_unverified",
        "protected_analysis_ready": False,
    }
    assert "credential" not in readiness_response.text.lower()
    assert "token" not in readiness_response.text.lower()


def test_readiness_unavailable_without_firebase_configuration(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api.routes import health

    monkeypatch.setattr(
        health,
        "get_firebase_admin_app",
        lambda _project_id: (_ for _ in ()).throw(auth.FirebaseAuthUnavailable("not configured")),
    )
    response = client.get("/ready")
    assert response.status_code == 503


def test_readiness_reports_admin_initialization_failure_without_details(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api.routes import health

    monkeypatch.setattr(
        health,
        "get_firebase_admin_app",
        lambda _project_id: (_ for _ in ()).throw(
            auth.FirebaseAuthUnavailable("private credential details")
        ),
    )
    response = client.get("/ready")
    assert response.status_code == 503
    assert "private credential details" not in response.text
