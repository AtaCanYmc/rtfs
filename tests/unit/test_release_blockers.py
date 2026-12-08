from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

import httpx
import pytest

from rtfs.core.aggregator import ScriptAggregator
from rtfs.core.http import HttpClient
from rtfs.core.models import RawScript, ScriptMetadata, SearchResult
from rtfs.mcp.server import create_mcp_server
from rtfs.mcp.service import MCPService
from rtfs.providers.base import BaseProvider


def test_mcp_non_loopback_host_omits_local_tools() -> None:
    pytest.importorskip("mcp.server.fastmcp")
    mcp = create_mcp_server(cache="memory://", host="0.0.0.0", read_only=False)
    tools = set(mcp._tool_manager._tools.keys())
    assert "parse_local_script" not in tools
    assert "diff_scripts" not in tools


@pytest.mark.asyncio
async def test_mcp_paginated_enforces_byte_budget_for_json_and_fdx() -> None:
    class _BigProvider(BaseProvider):
        name = "imsdb"

        def __init__(self) -> None:
            pass

        async def search(self, query: str) -> list[SearchResult]:
            return [SearchResult(title="Big", url="https://imsdb.com/Big", source="imsdb")]

        async def fetch_raw(self, result: SearchResult) -> RawScript:
            scenes = "\n\n".join(
                f"INT. ROOM {i} - DAY\n\nALICE\n" + ("word " * 80) for i in range(1, 6)
            )
            return RawScript(
                content=scenes,
                content_type="fountain",
                source_url=result.url,
                metadata=ScriptMetadata(title="Big", source="imsdb", url=result.url),
            )

    agg = ScriptAggregator(cache="memory://", providers={"imsdb": _BigProvider()})
    svc = MCPService(aggregator=agg, read_only=True)
    try:
        page = await svc.get_scenes_paginated(
            "Big", start_scene=1, page_size=5, format="json", max_bytes=1200
        )
        raw_content = page["content"]
        encoded = (
            raw_content.encode("utf-8")
            if isinstance(raw_content, str)
            else json.dumps(raw_content).encode("utf-8")
        )
        assert len(encoded) <= 1200
        assert page["has_more"] is True
        assert page["next_cursor"] is not None

        fdx_page = await svc.get_scenes_paginated(
            "Big", start_scene=1, page_size=5, format="fdx", max_bytes=1500
        )
        assert isinstance(fdx_page["content"], str)
        assert len(fdx_page["content"].encode("utf-8")) <= 1500
        assert fdx_page["content"].strip().endswith("</FinalDraft>")
    finally:
        await svc.close()
        await agg.close()


@pytest.mark.asyncio
async def test_http_client_enforces_hard_deadline_during_slow_stream() -> None:
    class _SlowDripStream(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            for _ in range(20):
                await asyncio.sleep(0.05)
                yield b"x" * 16

    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=_SlowDripStream())

    client = HttpClient(timeout=0.15, max_retries=1, min_interval=0.0)
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(_handler))
    try:
        with pytest.raises((httpx.TimeoutException, TimeoutError)):
            await client.get_bytes("https://example.com/slow")
    finally:
        await client.close()
