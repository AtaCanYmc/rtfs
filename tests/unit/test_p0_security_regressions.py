from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from rtfs.api.server import create_app
from rtfs.core.client import RTFSClient
from rtfs.core.http import HttpClient
from rtfs.mcp.service import MCPService


@pytest.mark.asyncio
async def test_mcp_read_only_blocks_local_file_via_resolve_document(tmp_path: Path) -> None:
    secret = tmp_path / "secret.fountain"
    secret.write_text("INT. SECRET ROOM - NIGHT\n\nALICE\nTop secret.\n", encoding="utf-8")

    svc = MCPService(cache="memory://", read_only=True)
    try:
        with pytest.raises(PermissionError):
            await svc.get_script_overview(str(secret))
    finally:
        await svc.close()


@pytest.mark.asyncio
async def test_http_client_terminates_oversized_stream_early() -> None:
    chunks_sent = 0

    class _LargeStream(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            nonlocal chunks_sent
            for _ in range(100):
                chunks_sent += 1
                yield b"A" * 1024  # 1 KB per chunk, 100 KB total

    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=_LargeStream())

    transport = httpx.MockTransport(_handler)
    client = HttpClient(max_response_bytes=4096, max_retries=1)
    client._client = httpx.AsyncClient(transport=transport)
    try:
        with pytest.raises(ValueError, match="exceeds limit"):
            await client.get_bytes("https://example.com/large.txt")
        # Must terminate early, not read all 100 chunks
        assert chunks_sent < 20
    finally:
        await client.close()


def test_api_arbitrary_key_cannot_bypass_anonymous_rate_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    testclient = pytest.importorskip("fastapi.testclient")

    async def stats(self: RTFSClient, query_or_url: str, *, source: str) -> None:
        raise LookupError(query_or_url)

    monkeypatch.setattr(RTFSClient, "stats", stats)
    app = create_app(cache_url="memory://", api_keys=set(), rate_limit=2)
    client = testclient.TestClient(app)

    r1 = client.get("/health")
    assert r1.status_code == 200

    # Two requests with different arbitrary keys from the same anonymous client
    r2 = client.get("/metrics", headers={"X-API-Key": "fake-1"})
    assert r2.status_code == 200

    # Check that 3 requests to /stats with different fake keys hit 429 on the 3rd.
    for i in range(2):
        response = client.get(
            "/stats?query_or_url=nonexistent", headers={"X-API-Key": f"attacker-{i}"}
        )
        assert response.status_code == 404
    r3 = client.get("/stats?query_or_url=nonexistent", headers={"X-API-Key": "attacker-2"})
    assert r3.status_code == 429
