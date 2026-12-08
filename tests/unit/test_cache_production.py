from __future__ import annotations

import asyncio

import pytest

from rtfs.api.server import create_app
from rtfs.core.aggregator import ScriptAggregator
from rtfs.core.cache import MemoryCacheBackend
from rtfs.core.cache.base import canonicalize_url, make_ast_cache_key
from rtfs.core.models import RawScript, ScriptMetadata, SearchResult
from rtfs.mcp.service import MCPService
from rtfs.providers.base import BaseProvider


@pytest.mark.asyncio
async def test_memory_cache_lru_eviction_byte_budget_and_metrics() -> None:
    cache = MemoryCacheBackend(max_entries=2, max_bytes=10)
    await cache.set("a", b"1234")
    await cache.set("b", b"5678")
    # Access 'a' so 'b' becomes LRU
    assert await cache.get("a") == b"1234"
    # Adding 'c' (4 bytes) exceeds max_entries=2 and max_bytes=10 -> evicts 'b'
    await cache.set("c", b"9012")
    assert await cache.get("b") is None
    assert await cache.get("a") == b"1234"
    assert await cache.get("c") == b"9012"
    assert cache.metrics.evictions >= 1
    assert cache.metrics.hits == 3
    assert cache.metrics.misses == 1
    await cache.close()


def test_canonicalize_url_preserves_case_sensitive_path_and_query() -> None:
    url = "HTTPS://Example.COM/Scripts/Matrix?Draft=Final&v=2#top"
    canon = canonicalize_url(url)
    assert canon == "https://example.com/Scripts/Matrix?Draft=Final&v=2"

    k1 = make_ast_cache_key("imsdb", "https://example.com/Scripts/Matrix?v=A")
    k2 = make_ast_cache_key("imsdb", "https://example.com/Scripts/Matrix?v=a")
    assert k1 != k2


@pytest.mark.asyncio
async def test_mcp_single_flight_and_corruption_invalidation() -> None:
    fetch_calls = 0

    class _CountingProvider(BaseProvider):
        name = "imsdb"

        def __init__(self) -> None:
            pass

        async def search(self, query: str) -> list[SearchResult]:
            return [SearchResult(title="Matrix", url="https://imsdb.com/Matrix", source="imsdb")]

        async def fetch_raw(self, result: SearchResult) -> RawScript:
            nonlocal fetch_calls
            fetch_calls += 1
            await asyncio.sleep(0.02)
            return RawScript(
                content="INT. LAB - NIGHT\n\nNEO\nWhoa.\n",
                content_type="fountain",
                source_url=result.url,
                metadata=ScriptMetadata(title="Matrix", source="imsdb", url=result.url),
            )

    cache = MemoryCacheBackend()
    agg = ScriptAggregator(cache=cache, providers={"imsdb": _CountingProvider()})
    svc = MCPService(aggregator=agg)
    try:
        # Pre-seed corrupted AST entry
        bad_key = make_ast_cache_key("all", "matrix")
        await cache.set(bad_key, b"{corrupted json")

        docs = await asyncio.gather(
            svc.get_script_overview("matrix"),
            svc.get_script_overview("matrix"),
            svc.get_script_overview("matrix"),
        )
        assert len(docs) == 3
        assert fetch_calls == 1
    finally:
        await svc.close()
        await agg.close()
        await cache.close()


def test_fastapi_lifespan_shares_client() -> None:
    testclient = pytest.importorskip("fastapi.testclient")
    app = create_app(cache_url="memory://")
    with testclient.TestClient(app) as client:
        r = client.get("/health")
        assert r.status_code == 200
        assert hasattr(app.state, "rtfs_client")
