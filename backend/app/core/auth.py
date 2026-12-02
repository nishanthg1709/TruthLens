"""Firebase ID-token verification for protected API routes."""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from typing import Any

from fastapi import Header, HTTPException

from app.core.config import get_settings

_APP_NAME = "truthlens-auth"
_APP_LOCK = threading.Lock()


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


def verify_firebase_id_token(token: str, project_id: str) -> dict[str, Any]:
    """Verify signature, expiry, issuer, audience, and revocation with Firebase."""
    app = get_firebase_admin_app(project_id)
    try:
        from firebase_admin import auth, exceptions
    except ImportError as exc:
        raise FirebaseAuthUnavailable("Firebase Admin SDK is not installed.") from exc

    try:
        return auth.verify_id_token(token, app=app, check_revoked=True)
    except (
        auth.InvalidIdTokenError,
        auth.ExpiredIdTokenError,
        auth.RevokedIdTokenError,
        auth.UserDisabledError,
    ) as exc:
        raise InvalidFirebaseToken("Firebase rejected the ID token.") from exc
    except exceptions.FirebaseError as exc:
        raise FirebaseAuthUnavailable("Firebase token verification is unavailable.") from exc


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
