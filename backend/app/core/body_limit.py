"""Bound request-body bytes before multipart parsing buffers the upload."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from starlette.responses import JSONResponse

ASGIReceive = Callable[[], Awaitable[dict[str, Any]]]
ASGISend = Callable[[dict[str, Any]], Awaitable[None]]


class RequestBodyLimitMiddleware:
    def __init__(
        self,
        app: Any,
        *,
        max_body_bytes: int,
        path_limits: dict[str, int] | None = None,
    ) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes
        self.path_limits = path_limits

    async def __call__(
        self,
        scope: dict[str, Any],
        receive: ASGIReceive,
        send: ASGISend,
    ) -> None:
        path = scope.get("path")
        limit = (
            self.path_limits.get(path)
            if self.path_limits is not None
            else (self.max_body_bytes if path == "/api/v1/analyze" else None)
        )
        if (
            scope.get("type") != "http"
            or scope.get("method") != "POST"
            or limit is None
        ):
            await self.app(scope, receive, send)
            return

        headers = scope.get("headers", [])
        content_lengths = [
            value for name, value in headers if name.lower() == b"content-length"
        ]
        if len(content_lengths) == 1:
            try:
                declared_length = int(content_lengths[0])
            except (TypeError, ValueError):
                declared_length = None
            if declared_length is not None and declared_length > limit:
                await self._send_too_large(scope, receive, send)
                return

        received_bytes = 0
        response_started = False
        request_too_large = False

        async def limited_receive() -> dict[str, Any]:
            nonlocal received_bytes, request_too_large
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > limit:
                    request_too_large = True
                    raise RequestBodyTooLarge
            return message

        async def tracked_send(message: dict[str, Any]) -> None:
            nonlocal response_started
            if request_too_large:
                return
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except RequestBodyTooLarge:
            if not response_started:
                await self._send_too_large(scope, receive, send)
            return

        if request_too_large and not response_started:
            await self._send_too_large(scope, receive, send)

    async def _send_too_large(
        self,
        scope: dict[str, Any],
        receive: ASGIReceive,
        send: ASGISend,
    ) -> None:
        response = JSONResponse(
            status_code=413,
            content={
                "success": False,
                "error": {
                    "code": "request_body_too_large",
                    "message": "The request exceeds the maximum permitted upload size.",
                },
            },
        )
        await response(scope, receive, send)


class RequestBodyTooLarge(Exception):
    """Raised when request bytes exceed the configured body limit."""
