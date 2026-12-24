"""API key check for the MCP HTTP transports."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from rtfs.core.api_keys import match_api_key, request_credential


class ApiKeyMiddleware:
    """Pure ASGI middleware, so streamed MCP responses pass through unbuffered."""

    def __init__(self, app: Any, api_keys: Iterable[str]) -> None:
        self.app = app
        self.valid_keys = tuple(key.encode("utf-8") for key in api_keys)
        if not self.valid_keys:
            raise ValueError("ApiKeyMiddleware needs at least one API key")

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":  # lifespan; the MCP transports serve no WebSocket
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        credential = request_credential(headers.get("x-api-key"), headers.get("authorization"))
        if match_api_key(credential, self.valid_keys) is not None:
            await self.app(scope, receive, send)
            return
        body = b'{"detail":"Invalid or missing API key"}'
        response_headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
            (b"www-authenticate", b"Bearer"),
        ]
        await send({"type": "http.response.start", "status": 401, "headers": response_headers})
        await send({"type": "http.response.body", "body": body})
