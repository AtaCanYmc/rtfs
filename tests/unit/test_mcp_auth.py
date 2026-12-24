from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import Any

import pytest

from rtfs.mcp import server
from rtfs.mcp.auth import ApiKeyMiddleware


async def _status(headers: list[tuple[bytes, bytes]]) -> tuple[int, dict[bytes, bytes]]:
    async def app(scope: Any, receive: Any, send: Any) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    middleware = ApiKeyMiddleware(app, ["team-a", "team-b"])
    await middleware({"type": "http", "headers": headers}, None, send)
    return sent[0]["status"], dict(sent[0]["headers"])


@pytest.mark.parametrize(
    "header",
    [
        (b"authorization", b"Bearer team-a"),
        (b"authorization", b"bearer team-b"),
        (b"x-api-key", b"team-b"),
    ],
)
async def test_request_with_a_valid_key_reaches_the_server(header: tuple[bytes, bytes]) -> None:
    assert (await _status([header]))[0] == 200


@pytest.mark.parametrize(
    "headers",
    [
        [],
        [(b"authorization", b"Bearer wrong")],
        [(b"authorization", b"Bearer ")],
        [(b"authorization", b"Basic team-a")],
        [(b"x-api-key", b"team-a,team-b")],
        [(b"x-api-key", b"\xff")],
    ],
)
async def test_request_without_a_valid_key_gets_401(headers: list[tuple[bytes, bytes]]) -> None:
    status, response_headers = await _status(headers)
    assert status == 401
    assert response_headers[b"www-authenticate"] == b"Bearer"


async def test_lifespan_passes_through() -> None:
    seen: list[str] = []

    async def app(scope: Any, receive: Any, send: Any) -> None:
        seen.append(scope["type"])

    await ApiKeyMiddleware(app, ["key"])({"type": "lifespan"}, None, None)
    assert seen == ["lifespan"]


def test_middleware_refuses_an_empty_key_list() -> None:
    with pytest.raises(ValueError, match="at least one API key"):
        ApiKeyMiddleware(None, [])


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record how the server starts, without opening a port."""
    calls: list[str] = []

    def http_app(name: str) -> Any:
        def add_middleware(cls: type, api_keys: set[str]) -> None:
            assert cls is ApiKeyMiddleware
            calls.append(f"{name} keys={sorted(api_keys)}")

        return lambda: SimpleNamespace(add_middleware=add_middleware)

    fake = SimpleNamespace(
        run=lambda transport: calls.append(f"open {transport}"),
        streamable_http_app=http_app("streamable-http"),
        sse_app=http_app("sse"),
        settings=SimpleNamespace(log_level="INFO"),
    )
    monkeypatch.setattr(server, "create_mcp_server", lambda **_: fake)
    uvicorn = SimpleNamespace(run=lambda app, **kwargs: calls.append(kwargs["host"]))
    monkeypatch.setitem(sys.modules, "uvicorn", uvicorn)
    monkeypatch.delenv("RTFS_API_KEYS", raising=False)
    monkeypatch.delenv("API_KEYS", raising=False)
    return calls


@pytest.mark.parametrize("transport", ["sse", "streamable-http"])
def test_http_transports_require_the_configured_keys(
    served: list[str], monkeypatch: pytest.MonkeyPatch, transport: Any
) -> None:
    monkeypatch.setenv("RTFS_API_KEYS", "b, a")
    server.run_mcp_server(transport=transport, host="0.0.0.0")
    assert served == [f"{transport} keys=['a', 'b']", "0.0.0.0"]


def test_stdio_ignores_the_keys(served: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RTFS_API_KEYS", "a")
    server.run_mcp_server(transport="stdio")
    assert served == ["open stdio"]


@pytest.mark.parametrize(("host", "warns"), [("0.0.0.0", True), ("127.0.0.1", False)])
def test_public_server_without_keys_warns(
    served: list[str], capsys: pytest.CaptureFixture[str], host: str, warns: bool
) -> None:
    server.run_mcp_server(transport="streamable-http", host=host)
    captured = capsys.readouterr()
    assert served == ["open streamable-http"]
    assert captured.out == ""
    assert ("RTFS_API_KEYS" in captured.err) is warns


async def test_real_http_app_checks_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """The app FastMCP builds, with its session manager running, behind the middleware."""
    pytest.importorskip("mcp.server.fastmcp")
    import httpx

    mcp = server.create_mcp_server(cache="none://", host="0.0.0.0")
    app = mcp.streamable_http_app()
    app.add_middleware(ApiKeyMiddleware, api_keys={"secret"})
    request = {
        "json": {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0"},
            },
        },
        "headers": {"Accept": "application/json, text/event-stream"},
    }
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test") as client,
    ):
        assert (await client.post("/mcp", **request)).status_code == 401
        client.headers["Authorization"] = "Bearer secret"
        response = await client.post("/mcp", **request)
        assert response.status_code == 200
        assert '"serverInfo"' in response.text
