"""Tests for bounded request ingestion and process-local analysis protection."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.core.body_limit import RequestBodyLimitMiddleware
from app.core.config import Settings
from app.core.request_limits import AnalysisProtection
from app.main import create_app
from tests.conftest import make_image_bytes


def test_streamed_body_limit_handles_missing_and_understated_content_length() -> None:
    async def exercise(headers: list[tuple[bytes, bytes]]) -> list[dict]:
        responses: list[dict] = []
        messages = iter(
            [
                {"type": "http.request", "body": b"ab", "more_body": True},
                {"type": "http.request", "body": b"cd", "more_body": False},
            ]
        )

        async def receive() -> dict:
            return next(messages)

        async def send(message: dict) -> None:
            responses.append(message)

        async def downstream(_scope: dict, limited_receive, _send) -> None:
            while (await limited_receive())["type"] == "http.request":
                pass

        middleware = RequestBodyLimitMiddleware(downstream, max_body_bytes=3)
        await middleware(
            {
                "type": "http",
                "method": "POST",
                "path": "/api/v1/analyze",
                "headers": headers,
            },
            receive,
            send,
        )
        return responses

    for headers in ([], [(b"content-length", b"2")], [(b"content-length", b"invalid")]):
        response = asyncio.run(exercise(headers))
        assert response[0]["status"] == 413
        assert b"request_body_too_large" in response[1]["body"]


def test_declared_oversized_request_is_rejected_before_body_read() -> None:
    async def exercise() -> list[dict]:
        responses: list[dict] = []

        async def receive() -> dict:
            raise AssertionError("oversized declared body should be rejected without reading")

        async def send(message: dict) -> None:
            responses.append(message)

        async def downstream(_scope: dict, _receive, _send) -> None:
            raise AssertionError("oversized declared body must not reach FastAPI")

        middleware = RequestBodyLimitMiddleware(downstream, max_body_bytes=3)
        await middleware(
            {
                "type": "http",
                "method": "POST",
                "path": "/api/v1/analyze",
                "headers": [(b"content-length", b"4")],
            },
            receive,
            send,
        )
        return responses

    response = asyncio.run(exercise())
    assert response[0]["status"] == 413
    assert b"request_body_too_large" in response[1]["body"]


def test_rate_limit_is_per_uid_and_expires() -> None:
    protection = AnalysisProtection(
        requests=1,
        window_seconds=10,
        max_concurrent=1,
    )

    assert protection.consume_rate_limit("uid-a", now=100) == (True, 0)
    rejected, retry = protection.consume_rate_limit("uid-a", now=101)
    assert rejected is False
    assert retry == 9
    assert protection.consume_rate_limit("uid-b", now=101) == (True, 0)
    assert protection.consume_rate_limit("uid-a", now=110) == (True, 0)


def test_concurrency_gate_releases_after_exceptions() -> None:
    protection = AnalysisProtection(
        requests=10,
        window_seconds=60,
        max_concurrent=1,
    )
    assert protection.try_acquire_analysis()
    assert not protection.try_acquire_analysis()
    try:
        raise RuntimeError("processing failed")
    except RuntimeError:
        protection.release_analysis()

    assert protection.active_analyses == 0
    assert protection.try_acquire_analysis()
    protection.release_analysis()


def test_cors_origins_require_explicit_non_wildcard_production_configuration() -> None:
    development = Settings(environment="development", cors_origins=[])
    assert "http://localhost:5173" in development.cors_origins

    production = Settings(
        environment="production",
        cors_origins=["https://frontend.example.test"],
    )
    assert production.cors_origins == ["https://frontend.example.test"]

    with pytest.raises(ValueError, match="explicitly configured"):
        Settings(environment="production", cors_origins=[])
    with pytest.raises(ValueError, match="wildcard"):
        Settings(environment="production", cors_origins=["*"])


def test_asgi_multipart_body_limit_precedes_route_and_allows_bounded_upload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core import auth

    image = make_image_bytes(fmt="PNG", size=(1, 1))
    settings = Settings(
        firebase_project_id="truthlens-test-project",
        max_upload_bytes=len(image),
        max_request_body_overhead_bytes=1024,
        cors_origins=["http://localhost:5173"],
    )
    monkeypatch.setattr("app.core.config.get_settings", lambda: settings)
    monkeypatch.setattr("app.main.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.routes.health.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.routes.analyze.get_settings", lambda: settings)
    monkeypatch.setattr(auth, "firebase_project_id", lambda: settings.firebase_project_id)
    monkeypatch.setattr(
        auth,
        "verify_firebase_id_token",
        lambda _token, _project_id: {
            "uid": "asgi-test-user",
            "sub": "asgi-test-user",
            "email_verified": True,
        },
    )
    monkeypatch.setattr(
        "app.api.routes.health.check_firebase_auth_ready",
        lambda project_id=None: project_id or settings.firebase_project_id,
    )

    app = create_app()
    route_entries: list[str] = []
    original_consume = app.state.analysis_protection.consume_rate_limit

    def track_route_entry(uid: str) -> tuple[bool, int]:
        route_entries.append(uid)
        return original_consume(uid)

    monkeypatch.setattr(app.state.analysis_protection, "consume_rate_limit", track_route_entry)

    boundary = b"truthlens-test-boundary"

    def make_multipart(extra_data: bytes = b"") -> bytes:
        body = (
            b"--" + boundary + b"\r\n"
            b'Content-Disposition: form-data; name="file"; filename="sample.png"\r\n'
            b"Content-Type: image/png\r\n\r\n"
            + image
            + b"\r\n"
        )
        if extra_data:
            body += (
                b"--" + boundary + b"\r\n"
                b'Content-Disposition: form-data; name="extra"\r\n\r\n'
                + extra_data
                + b"\r\n"
            )
        return body + b"--" + boundary + b"--\r\n"

    async def send_asgi_request(body: bytes, content_length: bytes | None) -> tuple[int, bytes]:
        messages = iter(
            [
                {
                    "type": "http.request",
                    "body": body[offset : offset + 97],
                    "more_body": offset + 97 < len(body),
                }
                for offset in range(0, len(body), 97)
            ]
        )
        response_messages: list[dict] = []
        request_headers = [
            (b"content-type", b"multipart/form-data; boundary=" + boundary),
            (b"authorization", b"Bearer test-token"),
        ]
        if content_length is not None:
            request_headers.append((b"content-length", content_length))

        async def receive() -> dict:
            try:
                return next(messages)
            except StopIteration:
                return {"type": "http.disconnect"}

        async def send(message: dict) -> None:
            response_messages.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/v1/analyze",
            "raw_path": b"/api/v1/analyze",
            "query_string": b"",
            "root_path": "",
            "headers": request_headers,
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }
        await app(scope, receive, send)
        status = next(message["status"] for message in response_messages if message["type"] == "http.response.start")
        response_body = b"".join(
            message.get("body", b"")
            for message in response_messages
            if message["type"] == "http.response.body"
        )
        return status, response_body

    oversized_body = make_multipart(b"x" * (settings.max_request_body_overhead_bytes + 512))
    for understated_length in (None, b"1"):
        status, response_body = asyncio.run(
            send_asgi_request(oversized_body, understated_length)
        )
        assert status == 413, response_body
        assert b'"success":false' in response_body
        assert b'"code":"request_body_too_large"' in response_body
    assert route_entries == []

    valid_status, valid_body = asyncio.run(send_asgi_request(make_multipart(), None))
    assert valid_status == 200
    assert b'"success":true' in valid_body
    assert route_entries == ["asgi-test-user"]

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 200


def test_all_post_analysis_routes_have_body_size_bounds() -> None:
    app = create_app()
    # Build ASGI middleware stack so user_middleware options are populated
    app.build_middleware_stack()
    limit_middleware = next(
        m for m in app.user_middleware if m.cls is RequestBodyLimitMiddleware
    )
    path_limits = limit_middleware.kwargs["path_limits"]
    for route_path in (
        "/api/v1/analyze",
        "/api/v1/analyze/video",
        "/api/v1/analyze/audio",
        "/api/v1/analyze/text",
        "/api/v1/cross-modal/correlate",
        "/api/v1/compare",
    ):
        assert route_path in path_limits
        assert path_limits[route_path] > 0
