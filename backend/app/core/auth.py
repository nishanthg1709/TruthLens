"""Firebase ID-token verification for protected API routes."""

from __future__ import annotations

import binascii
import json
import os
import threading
from dataclasses import dataclass
from typing import Any

from fastapi import Header, HTTPException

from app.core.config import get_settings

_APP_NAME = "truthlens-auth"
_APP_LOCK = threading.Lock()
_AUTH_REQUEST_LOCK = threading.Lock()
_AUTH_REQUEST: Any | None = None
_FIREBASE_ISSUER_PREFIX = "https://securetoken.google.com/"


class InvalidFirebaseToken(Exception):
    """Raised when Firebase rejects an ID token."""


class ExpiredFirebaseToken(InvalidFirebaseToken):
    """Raised when Firebase rejects an expired ID token."""


class FirebaseAuthUnavailable(Exception):
    """Raised when Firebase token verification cannot be configured."""


@dataclass(frozen=True)
class AuthenticatedUser:
    """Identity established exclusively by a verified Firebase ID token."""

    uid: str


def firebase_project_id() -> str | None:
    settings = get_settings()
    return settings.firebase_project_id or os.environ.get("GOOGLE_CLOUD_PROJECT")


def get_firebase_admin_app(project_id: str | None = None) -> Any:
    """Initialize Firebase Admin lazily using Application Default Credentials."""
    project_id = project_id or firebase_project_id()
    if not project_id:
        raise FirebaseAuthUnavailable("FIREBASE_PROJECT_ID is not configured.")

    try:
        import firebase_admin
        from firebase_admin import credentials
    except ImportError as exc:
        raise FirebaseAuthUnavailable("Firebase Admin SDK is not installed.") from exc

    with _APP_LOCK:
        try:
            app = firebase_admin.get_app(_APP_NAME)
        except ValueError:
            try:
                app = firebase_admin.initialize_app(
                    credentials.ApplicationDefault(),
                    options={"projectId": project_id},
                    name=_APP_NAME,
                )
            except Exception as exc:
                raise FirebaseAuthUnavailable(
                    "Firebase Admin credentials could not be initialized."
                ) from exc

        if app.project_id and app.project_id != project_id:
            raise FirebaseAuthUnavailable(
                "Firebase Admin is initialized for a different project."
            )
        return app


def _get_firebase_auth_request() -> Any:
    """Return a shared, HTTP-cached transport Request for Google certificate fetches."""
    global _AUTH_REQUEST
    with _AUTH_REQUEST_LOCK:
        if _AUTH_REQUEST is not None:
            return _AUTH_REQUEST
        try:
            import requests
            from cachecontrol import CacheControl
            from google.auth.transport.requests import Request
        except ImportError as exc:
            raise FirebaseAuthUnavailable(
                "Google ID-token verification dependencies are not installed."
            ) from exc

        cached_session = CacheControl(requests.Session())
        _AUTH_REQUEST = Request(session=cached_session)
        return _AUTH_REQUEST


def check_firebase_auth_ready(project_id: str | None = None) -> str:
    """Verify Firebase public-certificate authentication prerequisites without secrets."""
    resolved_project_id = (project_id or firebase_project_id() or "").strip()
    if not resolved_project_id:
        raise FirebaseAuthUnavailable("FIREBASE_PROJECT_ID is not configured.")

    try:
        from google.oauth2 import id_token  # noqa: F401
    except ImportError as exc:
        raise FirebaseAuthUnavailable(
            "Google ID-token verification library is not installed."
        ) from exc

    _get_firebase_auth_request()
    return resolved_project_id


def verify_firebase_id_token(token: str, project_id: str) -> dict[str, Any]:
    """Verify signature, expiry, issuer, audience, and subject via Google public certs."""
    resolved_project_id = project_id.strip() if isinstance(project_id, str) else ""
    if not resolved_project_id:
        raise FirebaseAuthUnavailable("FIREBASE_PROJECT_ID is not configured.")

    if not isinstance(token, str) or not token.strip():
        raise InvalidFirebaseToken("Firebase rejected the ID token.")

    try:
        import requests
        from google.auth import exceptions as google_auth_exceptions
        from google.oauth2 import id_token
    except ImportError as exc:
        raise FirebaseAuthUnavailable(
            "Google ID-token verification dependencies are not installed."
        ) from exc

    auth_request = _get_firebase_auth_request()

    try:
        claims = id_token.verify_firebase_token(
            token.strip(),
            auth_request,
            audience=resolved_project_id,
        )
    except (google_auth_exceptions.TransportError, requests.RequestException, OSError) as exc:
        raise FirebaseAuthUnavailable(
            "Firebase token verification certificates are unavailable."
        ) from exc
    except json.JSONDecodeError as exc:
        raise FirebaseAuthUnavailable(
            "Firebase token verification certificates could not be parsed."
        ) from exc
    except google_auth_exceptions.GoogleAuthError as exc:
        if (
            isinstance(exc, google_auth_exceptions.InvalidValue)
            and "expired" in str(exc).lower()
        ):
            raise ExpiredFirebaseToken("Firebase ID token has expired.") from exc
        raise InvalidFirebaseToken("Firebase rejected the ID token.") from exc
    except (binascii.Error, ValueError) as exc:
        raise InvalidFirebaseToken("Firebase rejected the ID token.") from exc

    sub = claims.get("sub")
    aud = claims.get("aud")
    iss = claims.get("iss")
    expected_issuer = f"{_FIREBASE_ISSUER_PREFIX}{resolved_project_id}"

    if not isinstance(sub, str) or not sub:
        raise InvalidFirebaseToken("Firebase ID token is missing a valid subject claim.")
    if aud != resolved_project_id:
        raise InvalidFirebaseToken("Firebase ID token has an invalid audience.")
    if iss != expected_issuer:
        raise InvalidFirebaseToken("Firebase ID token has an invalid issuer.")

    normalized_claims = dict(claims)
    existing_uid = normalized_claims.get("uid")
    if not isinstance(existing_uid, str) or not existing_uid:
        normalized_claims["uid"] = sub

    return normalized_claims


def get_current_user(
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> AuthenticatedUser:
    """Require a verified Firebase bearer token and derive its UID from claims."""
    if not authorization:
        raise HTTPException(
            status_code=401,
            detail="A Firebase bearer token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    scheme, separator, token = authorization.partition(" ")
    if (
        not separator
        or scheme.lower() != "bearer"
        or not token.strip()
        or any(character.isspace() for character in token.strip())
    ):
        raise HTTPException(
            status_code=401,
            detail="Authorization must use Bearer token format.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    project_id = firebase_project_id()
    if not project_id:
        raise HTTPException(status_code=503, detail="Firebase authentication is not configured.")

    try:
        claims = verify_firebase_id_token(token.strip(), project_id)
    except InvalidFirebaseToken as exc:
        raise HTTPException(
            status_code=401,
            detail="Firebase ID token is invalid, expired, or revoked.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except FirebaseAuthUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail="Firebase token verification is temporarily unavailable.",
        ) from exc

    uid = claims.get("uid") or claims.get("sub")
    if not isinstance(uid, str) or not uid:
        raise HTTPException(
            status_code=401,
            detail="Firebase ID token does not contain a valid user identity.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if claims.get("email_verified") is not True:
        raise HTTPException(status_code=403, detail="A verified email address is required.")

    return AuthenticatedUser(uid=uid)
