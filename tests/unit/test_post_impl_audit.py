from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest

from rtfs.core.aggregator import ScriptAggregator
from rtfs.core.http import HttpClient
from rtfs.core.models import RawScript, ScriptMetadata, SearchResult
from rtfs.mcp.service import MCPService
from rtfs.providers.base import BaseProvider


@pytest.mark.asyncio
async def test_mcp_read_only_does_not_probe_filesystem(monkeypatch: pytest.MonkeyPatch) -> None:
    called = False

    def _fail_is_file(self: Path) -> bool:
        nonlocal called
        called = True
        raise AssertionError("Path.is_file() must not be called in read_only mode")

    monkeypatch.setattr(Path, "is_file", _fail_is_file)

    class _EmptyProvider(BaseProvider):
        name = "imsdb"

        def __init__(self) -> None:
            pass

        async def search(self, query: str) -> list[SearchResult]:
            return []

        async def fetch_raw(self, result: SearchResult) -> RawScript:
            raise AssertionError("unreachable")

    agg = ScriptAggregator(cache="memory://", providers={"imsdb": _EmptyProvider()})
    svc = MCPService(aggregator=agg, read_only=True)
    try:
        with pytest.raises(PermissionError):
            await svc.get_script_overview("/etc/passwd")
        assert called is False
    finally:
        await svc.close()
        await agg.close()


@pytest.mark.asyncio
async def test_mcp_single_flight_survives_waiter_cancellation() -> None:
    started = asyncio.Event()
    release = asyncio.Event()

    class _SlowProvider(BaseProvider):
        name = "imsdb"

        def __init__(self) -> None:
            pass

        async def search(self, query: str) -> list[SearchResult]:
            return [SearchResult(title="Slow", url="https://imsdb.com/Slow", source="imsdb")]

        async def fetch_raw(self, result: SearchResult) -> RawScript:
            started.set()
            await release.wait()
            return RawScript(
                content="INT. ROOM - DAY\n\nALICE\nDone.\n",
                content_type="fountain",
                source_url=result.url,
                metadata=ScriptMetadata(title="Slow", source="imsdb", url=result.url),
            )

    agg = ScriptAggregator(cache="memory://", providers={"imsdb": _SlowProvider()})
    svc = MCPService(aggregator=agg, read_only=True)
    try:
        t1 = asyncio.create_task(svc.get_script_overview("slow"))
        await started.wait()
        t2 = asyncio.create_task(svc.get_script_overview("slow"))
        await asyncio.sleep(0)
        assert len(svc._inflight) == 1

        t1.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t1

        # Shared task must still be in _inflight until it finishes
        assert len(svc._inflight) == 1
        release.set()
        res = await t2
        assert res["total_scenes"] == 1
        await asyncio.sleep(0)
        assert len(svc._inflight) == 0
    finally:
        await svc.close()
        await agg.close()


def test_http_retry_after_parses_integer_and_http_date() -> None:
    client = HttpClient(backoff_base=0.5)
    r_int = httpx.Response(429, headers={"Retry-After": "5"})
    assert client._parse_retry_after(r_int, 0) == 5.0

    r_date = httpx.Response(429, headers={"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"})
    assert client._parse_retry_after(r_date, 0) == 0.0
