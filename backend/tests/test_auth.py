"""Tests for Firebase authentication on the HTTP API."""

from __future__ import annotations

import base64
import datetime as dt
import json
import time
from inspect import signature
from typing import Any

import pytest
import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient
from google.auth import exceptions as google_auth_exceptions
from google.auth.transport.requests import Request as GoogleAuthRequest

from app.core import auth
from tests.conftest import make_image_bytes

TEST_PROJECT_ID = "confident-baton-b5gvv"
TEST_KEY_ID = "test-kid-1"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _generate_keypair_and_cert_pem() -> tuple[rsa.RSAPrivateKey, bytes]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = dt.datetime.now(dt.timezone.utc)
    subject = issuer = x509.Name(
        [x509.NameAttribute(NameOID.COMMON_NAME, "securetoken.system.gserviceaccount.com")]
    )
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=7))
        .sign(private_key, hashes.SHA256())
    )
    return private_key, cert.public_bytes(serialization.Encoding.PEM)


def _sign_jwt(
    payload: dict[str, Any],
    private_key: rsa.RSAPrivateKey,
    *,
    kid: str = TEST_KEY_ID,
    alg: str = "RS256",
) -> str:
    header = {"alg": alg, "typ": "JWT", "kid": kid}
    signing_input = (
        f"{_b64url(json.dumps(header, separators=(',', ':')).encode('utf-8'))}."
        f"{_b64url(json.dumps(payload, separators=(',', ':')).encode('utf-8'))}"
    ).encode("ascii")
    sig = private_key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return f"{signing_input.decode('ascii')}.{_b64url(sig)}"


def _base_firebase_claims(*, project_id: str = TEST_PROJECT_ID) -> dict[str, Any]:
    now = int(time.time())
    return {
        "iss": f"https://securetoken.google.com/{project_id}",
        "aud": project_id,
        "auth_time": now - 10,
        "user_id": "firebase-uid-123",
        "sub": "firebase-uid-123",
        "iat": now - 10,
        "exp": now + 3600,
        "email": "analyst@example.com",
        "email_verified": True,
        "firebase": {"sign_in_provider": "password"},
    }


class _FakeCertResponse:
    def __init__(self, status: int, data: bytes) -> None:
        self.status = status
        self.data = data


class _FakeCertTransport:
    def __init__(
        self,
        response: _FakeCertResponse | None = None,
        error: Exception | None = None,
    ) -> None:
        self._response = response
        self._error = error
        self.requested_urls: list[str] = []

    def __call__(
        self,
        url: str,
        method: str = "GET",
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> _FakeCertResponse:
        assert method == "GET"
        self.requested_urls.append(url)
        if self._error is not None:
            raise self._error
        assert self._response is not None
        return self._response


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
        "check_firebase_auth_ready",
        lambda _project_id=None: (_ for _ in ()).throw(
            auth.FirebaseAuthUnavailable("not configured")
        ),
    )
    response = client.get("/ready")
    assert response.status_code == 503


def test_readiness_reports_auth_configuration_failure_without_details(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api.routes import health

    monkeypatch.setattr(
        health,
        "check_firebase_auth_ready",
        lambda _project_id=None: (_ for _ in ()).throw(
            auth.FirebaseAuthUnavailable("private credential details")
        ),
    )
    response = client.get("/ready")
    assert response.status_code == 503
    assert "private credential details" not in response.text


def test_readiness_succeeds_without_service_account_key_when_project_id_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import Settings
    from app.main import create_app

    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.setenv("FIREBASE_PROJECT_ID", TEST_PROJECT_ID)
    configured = Settings(firebase_project_id=TEST_PROJECT_ID)
    monkeypatch.setattr("app.core.config.get_settings", lambda: configured)
    monkeypatch.setattr("app.main.get_settings", lambda: configured)
    monkeypatch.setattr("app.api.routes.health.get_settings", lambda: configured)
    monkeypatch.setattr(auth, "get_settings", lambda: configured)

    with TestClient(create_app()) as unpatched_client:
        response = unpatched_client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "partial",
        "process_status": "healthy",
        "analysis_status": "available",
        "authentication_status": "configured_unverified",
        "protected_analysis_ready": False,
    }


def test_readiness_fails_with_503_when_firebase_project_id_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import Settings
    from app.main import create_app

    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("FIREBASE_PROJECT_ID", raising=False)
    unconfigured = Settings(firebase_project_id=None)
    monkeypatch.setattr("app.core.config.get_settings", lambda: unconfigured)
    monkeypatch.setattr("app.main.get_settings", lambda: unconfigured)
    monkeypatch.setattr("app.api.routes.health.get_settings", lambda: unconfigured)
    monkeypatch.setattr(auth, "get_settings", lambda: unconfigured)

    with TestClient(create_app()) as unpatched_client:
        response = unpatched_client.get("/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["success"] is False
    assert body["error"]["message"] == "Image analysis authentication is not ready."


def test_cached_auth_request_uses_google_transport_and_cachecontrol() -> None:
    from cachecontrol.adapter import CacheControlAdapter

    req = auth._get_firebase_auth_request()
    assert isinstance(req, GoogleAuthRequest)
    assert isinstance(req.session.get_adapter("https://www.googleapis.com"), CacheControlAdapter)
    assert auth._get_firebase_auth_request() is req


def test_verify_firebase_id_token_valid_and_maps_sub_to_uid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_key, cert_pem = _generate_keypair_and_cert_pem()
    certs_payload = json.dumps({TEST_KEY_ID: cert_pem.decode("ascii")}).encode("utf-8")
    transport = _FakeCertTransport(response=_FakeCertResponse(200, certs_payload))
    monkeypatch.setattr(auth, "_get_firebase_auth_request", lambda: transport)

    claims = _base_firebase_claims(project_id=TEST_PROJECT_ID)
    assert "uid" not in claims
    token = _sign_jwt(claims, private_key)

    verified = auth.verify_firebase_id_token(token, TEST_PROJECT_ID)
    assert verified["sub"] == "firebase-uid-123"
    assert verified["uid"] == "firebase-uid-123"
    assert verified["aud"] == TEST_PROJECT_ID
    assert verified["iss"] == f"https://securetoken.google.com/{TEST_PROJECT_ID}"
    assert transport.requested_urls == [
        "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com"
    ]


def test_verify_firebase_id_token_rejects_invalid_signature(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _trusted_key, cert_pem = _generate_keypair_and_cert_pem()
    wrong_key, _wrong_cert = _generate_keypair_and_cert_pem()
    certs_payload = json.dumps({TEST_KEY_ID: cert_pem.decode("ascii")}).encode("utf-8")
    monkeypatch.setattr(
        auth,
        "_get_firebase_auth_request",
        lambda: _FakeCertTransport(response=_FakeCertResponse(200, certs_payload)),
    )

    token = _sign_jwt(_base_firebase_claims(), wrong_key)
    with pytest.raises(auth.InvalidFirebaseToken):
        auth.verify_firebase_id_token(token, TEST_PROJECT_ID)


def test_verify_firebase_id_token_rejects_expired_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_key, cert_pem = _generate_keypair_and_cert_pem()
    certs_payload = json.dumps({TEST_KEY_ID: cert_pem.decode("ascii")}).encode("utf-8")
    monkeypatch.setattr(
        auth,
        "_get_firebase_auth_request",
        lambda: _FakeCertTransport(response=_FakeCertResponse(200, certs_payload)),
    )

    claims = _base_firebase_claims()
    claims["iat"] = int(time.time()) - 7200
    claims["exp"] = int(time.time()) - 3600
    token = _sign_jwt(claims, private_key)

    with pytest.raises(auth.ExpiredFirebaseToken):
        auth.verify_firebase_id_token(token, TEST_PROJECT_ID)


def test_verify_firebase_id_token_rejects_wrong_audience(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_key, cert_pem = _generate_keypair_and_cert_pem()
    certs_payload = json.dumps({TEST_KEY_ID: cert_pem.decode("ascii")}).encode("utf-8")
    monkeypatch.setattr(
        auth,
        "_get_firebase_auth_request",
        lambda: _FakeCertTransport(response=_FakeCertResponse(200, certs_payload)),
    )

    claims = _base_firebase_claims(project_id="other-project")
    token = _sign_jwt(claims, private_key)

    with pytest.raises(auth.InvalidFirebaseToken):
        auth.verify_firebase_id_token(token, TEST_PROJECT_ID)


def test_verify_firebase_id_token_rejects_wrong_issuer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_key, cert_pem = _generate_keypair_and_cert_pem()
    certs_payload = json.dumps({TEST_KEY_ID: cert_pem.decode("ascii")}).encode("utf-8")
    monkeypatch.setattr(
        auth,
        "_get_firebase_auth_request",
        lambda: _FakeCertTransport(response=_FakeCertResponse(200, certs_payload)),
    )

    claims = _base_firebase_claims(project_id=TEST_PROJECT_ID)
    claims["iss"] = "https://accounts.google.com"
    token = _sign_jwt(claims, private_key)

    with pytest.raises(auth.InvalidFirebaseToken):
        auth.verify_firebase_id_token(token, TEST_PROJECT_ID)


def test_verify_firebase_id_token_rejects_missing_subject(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_key, cert_pem = _generate_keypair_and_cert_pem()
    certs_payload = json.dumps({TEST_KEY_ID: cert_pem.decode("ascii")}).encode("utf-8")
    monkeypatch.setattr(
        auth,
        "_get_firebase_auth_request",
        lambda: _FakeCertTransport(response=_FakeCertResponse(200, certs_payload)),
    )

    claims = _base_firebase_claims()
    claims.pop("sub", None)
    token = _sign_jwt(claims, private_key)

    with pytest.raises(auth.InvalidFirebaseToken):
        auth.verify_firebase_id_token(token, TEST_PROJECT_ID)


@pytest.mark.parametrize(
    "malformed_token",
    ["", "not-a-jwt", "header.payload", "!!!.payload.sig", "a.b.!!!"],
)
def test_verify_firebase_id_token_rejects_malformed_token(
    monkeypatch: pytest.MonkeyPatch,
    malformed_token: str,
) -> None:
    _private_key, cert_pem = _generate_keypair_and_cert_pem()
    certs_payload = json.dumps({TEST_KEY_ID: cert_pem.decode("ascii")}).encode("utf-8")
    monkeypatch.setattr(
        auth,
        "_get_firebase_auth_request",
        lambda: _FakeCertTransport(response=_FakeCertResponse(200, certs_payload)),
    )

    with pytest.raises(auth.InvalidFirebaseToken):
        auth.verify_firebase_id_token(malformed_token, TEST_PROJECT_ID)


@pytest.mark.parametrize(
    "transport",
    [
        _FakeCertTransport(response=_FakeCertResponse(503, b"service unavailable")),
        _FakeCertTransport(error=google_auth_exceptions.TransportError("network down")),
        _FakeCertTransport(error=requests.ConnectionError("dns failure")),
        _FakeCertTransport(response=_FakeCertResponse(200, b"not-json")),
    ],
    ids=["http-503", "transport-error", "requests-error", "invalid-cert-json"],
)
def test_verify_firebase_id_token_certificate_fetch_failure_raises_unavailable(
    monkeypatch: pytest.MonkeyPatch,
    transport: _FakeCertTransport,
) -> None:
    private_key, _cert_pem = _generate_keypair_and_cert_pem()
    monkeypatch.setattr(auth, "_get_firebase_auth_request", lambda: transport)
    token = _sign_jwt(_base_firebase_claims(), private_key)

    with pytest.raises(auth.FirebaseAuthUnavailable):
        auth.verify_firebase_id_token(token, TEST_PROJECT_ID)


def test_api_accepts_real_signed_token_without_service_account_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import Settings
    from app.main import create_app

    private_key, cert_pem = _generate_keypair_and_cert_pem()
    certs_payload = json.dumps({TEST_KEY_ID: cert_pem.decode("ascii")}).encode("utf-8")
    transport = _FakeCertTransport(response=_FakeCertResponse(200, certs_payload))

    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    configured = Settings(firebase_project_id=TEST_PROJECT_ID)
    monkeypatch.setattr("app.core.config.get_settings", lambda: configured)
    monkeypatch.setattr("app.main.get_settings", lambda: configured)
    monkeypatch.setattr("app.api.routes.health.get_settings", lambda: configured)
    monkeypatch.setattr("app.api.routes.analyze.get_settings", lambda: configured)
    monkeypatch.setattr("app.services.validation.get_settings", lambda: configured)
    monkeypatch.setattr(auth, "get_settings", lambda: configured)
    monkeypatch.setattr(auth, "_get_firebase_auth_request", lambda: transport)

    token = _sign_jwt(_base_firebase_claims(project_id=TEST_PROJECT_ID), private_key)
    image = make_image_bytes(fmt="JPEG", size=(20, 20))

    with TestClient(create_app()) as real_client:
        unauth_resp = real_client.post(
            "/api/v1/analyze",
            files={"file": ("sample.jpg", image, "image/jpeg")},
        )
        assert unauth_resp.status_code == 401

        auth_resp = real_client.post(
            "/api/v1/analyze",
            files={"file": ("sample.jpg", image, "image/jpeg")},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert auth_resp.status_code == 200
        assert auth_resp.json()["success"] is True


def test_api_returns_503_when_cert_fetch_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import Settings
    from app.main import create_app

    private_key, _cert_pem = _generate_keypair_and_cert_pem()
    configured = Settings(firebase_project_id=TEST_PROJECT_ID)
    monkeypatch.setattr("app.core.config.get_settings", lambda: configured)
    monkeypatch.setattr("app.main.get_settings", lambda: configured)
    monkeypatch.setattr(auth, "get_settings", lambda: configured)
    monkeypatch.setattr(
        auth,
        "_get_firebase_auth_request",
        lambda: _FakeCertTransport(error=google_auth_exceptions.TransportError("cert outage")),
    )

    token = _sign_jwt(_base_firebase_claims(project_id=TEST_PROJECT_ID), private_key)
    image = make_image_bytes(fmt="JPEG", size=(20, 20))

    with TestClient(create_app()) as real_client:
        resp = real_client.post(
            "/api/v1/analyze",
            files={"file": ("sample.jpg", image, "image/jpeg")},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 503
