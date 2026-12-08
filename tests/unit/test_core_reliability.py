from __future__ import annotations

from pathlib import Path

import pytest

from rtfs.core.aggregator import ScriptAggregator, TranscriptPolicy
from rtfs.core.cache import MemoryCacheBackend
from rtfs.core.client import RTFSClient
from rtfs.core.exceptions import (
    ProviderError,
    ScriptNotFoundError,
    UnsupportedFormatError,
)
from rtfs.core.models import RawScript, ScriptMetadata, SearchResult
from rtfs.providers.base import BaseProvider


class _StubProvider(BaseProvider):
    def __init__(
        self,
        name: str,
        results: list[SearchResult] | Exception,
        raw: RawScript | None = None,
    ) -> None:
        self.name = name
        self._results = results
        self._raw = raw

    async def search(self, query: str) -> list[SearchResult]:
        if isinstance(self._results, Exception):
            raise self._results
        return list(self._results)

    async def fetch_raw(self, result: SearchResult) -> RawScript:
        assert self._raw is not None
        return self._raw


@pytest.mark.asyncio
async def test_shared_cache_ownership_preserved_on_close() -> None:
    shared_cache = MemoryCacheBackend()
    await shared_cache.set("k", b"v")

    agg = ScriptAggregator(cache=shared_cache, providers={})
    await agg.close()

    assert await shared_cache.get("k") == b"v"
    await shared_cache.close()


@pytest.mark.asyncio
async def test_transcript_policy_matrix() -> None:
    transcript_res = SearchResult(
        title="Matrix",
        url="https://subslikescript.com/matrix",
        source="subslikescript",
        format="transcript",
    )
    raw = RawScript(
        content=b"ALICE\nHello.\n",
        content_type="text",
        source_url=transcript_res.url,
        metadata=ScriptMetadata(title="Matrix", source="subslikescript", url=transcript_res.url),
    )
    agg = ScriptAggregator(
        cache="memory://",
        providers={
            "imsdb": _StubProvider("imsdb", []),
            "subslikescript": _StubProvider("subslikescript", [transcript_res], raw=raw),
        },
    )
    try:
        # NEVER: blocks transcript even when screenplay providers return nothing
        with pytest.raises(ScriptNotFoundError):
            await agg.get("Matrix", transcript_policy=TranscriptPolicy.NEVER)

        # FALLBACK: uses transcript when screenplay providers return nothing
        doc = await agg.get("Matrix", transcript_policy=TranscriptPolicy.FALLBACK)
        assert doc.metadata.title == "Matrix"

        # INCLUDE: searches transcript immediately
        results = await agg.search("Matrix", transcript_policy=TranscriptPolicy.INCLUDE)
        assert len(results) == 1
        assert results[0].source == "subslikescript"
    finally:
        await agg.close()


@pytest.mark.asyncio
async def test_all_provider_failure_vs_no_match() -> None:
    agg_fail = ScriptAggregator(
        cache="memory://",
        providers={"imsdb": _StubProvider("imsdb", RuntimeError("boom"))},
    )
    try:
        with pytest.raises(ProviderError, match="All providers failed"):
            await agg_fail.get("Anything", transcript_policy=TranscriptPolicy.NEVER)
    finally:
        await agg_fail.close()

    agg_empty = ScriptAggregator(
        cache="memory://",
        providers={"imsdb": _StubProvider("imsdb", [])},
    )
    try:
        with pytest.raises(ScriptNotFoundError):
            await agg_empty.get("Anything", transcript_policy=TranscriptPolicy.NEVER)
    finally:
        await agg_empty.close()


@pytest.mark.asyncio
async def test_duplicate_candidates_and_remake_year_resolution() -> None:
    r1 = SearchResult(title="Dune", year=1984, url="https://imsdb.com/dune-1984", source="imsdb")
    r2 = SearchResult(title="Dune", year=2021, url="https://imsdb.com/dune-2021", source="imsdb")
    dup = SearchResult(title="Dune", year=2021, url="https://imsdb.com/dune-2021", source="imsdb")

    agg = ScriptAggregator(
        cache="memory://",
        providers={"imsdb": _StubProvider("imsdb", [r1, r2, dup])},
    )
    try:
        results = await agg.search("Dune 2021")
        assert len(results) == 2
        assert results[0].year == 2021
    finally:
        await agg.close()


@pytest.mark.asyncio
async def test_batch_export_existing_file_preservation_and_cancellation(tmp_path: Path) -> None:
    queries_file = tmp_path / "queries.txt"
    queries_file.write_text("Alpha\nBeta\n", encoding="utf-8")

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    existing = out_dir / "alpha.fountain"
    existing.write_text("KEEP ME", encoding="utf-8")

    raw_a = RawScript(
        content="INT. ROOM - DAY\n\nBOB\nHi.\n",
        content_type="fountain",
        source_url="https://imsdb.com/alpha",
        metadata=ScriptMetadata(title="Alpha", source="imsdb", url="https://imsdb.com/alpha"),
    )
    res_a = SearchResult(title="Alpha", url="https://imsdb.com/alpha", source="imsdb")

    agg = ScriptAggregator(
        cache="memory://",
        providers={"imsdb": _StubProvider("imsdb", [res_a], raw=raw_a)},
    )
    client = RTFSClient(aggregator=agg)
    try:
        results = await client.batch_export(queries_file, out_dir, overwrite=False)
        assert any(not r.ok and "overwrite=False" in r.detail for r in results)
        assert existing.read_text(encoding="utf-8") == "KEEP ME"

        # Cancellation test: break out of iterator early
        agen = client.iter_batch_export(queries_file, out_dir, overwrite=True)
        first = await agen.__anext__()
        assert first.ok
        await agen.aclose()
    finally:
        await client.close()
        await agg.close()


def test_exception_backward_compatibility() -> None:
    assert issubclass(ScriptNotFoundError, LookupError)
    assert issubclass(UnsupportedFormatError, ValueError)
    with pytest.raises(LookupError):
        raise ScriptNotFoundError("missing")
    with pytest.raises(ValueError):
        raise UnsupportedFormatError("bad fmt")
