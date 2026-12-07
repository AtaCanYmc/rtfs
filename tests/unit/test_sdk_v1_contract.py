from __future__ import annotations

import json
from pathlib import Path

import rtfs
from rtfs.core.aggregator import ScriptAggregator
from rtfs.core.cache import MemoryCacheBackend
from rtfs.core.client import RTFSClient
from rtfs.core.http import HttpClient
from rtfs.core.models import RawScript, ScriptDocument, ScriptMetadata, SearchResult
from rtfs.providers.base import BaseProvider


def test_sdk_v1_public_api_contract() -> None:
    expected_top_level = {
        "RTFSClient",
        "ScriptDocument",
        "Scene",
        "Action",
        "Dialogue",
        "Transition",
        "render_document",
    }
    for symbol in expected_top_level:
        assert hasattr(rtfs, symbol), f"Missing top-level export: {symbol}"

    expected_client_methods = {
        "search",
        "search_with_fallback",
        "get_document",
        "parse_local",
        "stats",
        "batch_export",
        "iter_batch_export",
        "inspect_cache",
        "clear_cache",
        "close",
        "__aenter__",
        "__aexit__",
    }
    for method in expected_client_methods:
        assert hasattr(RTFSClient, method), f"Missing RTFSClient method: {method}"


def test_script_document_schema_v1_parity() -> None:
    schema_path = Path(__file__).resolve().parent.parent.parent / "docs" / "schema.v1.json"
    assert schema_path.is_file()
    saved_schema = json.loads(schema_path.read_text(encoding="utf-8"))
    live_schema = ScriptDocument.model_json_schema()

    assert saved_schema["title"] == live_schema["title"] == "ScriptDocument"
    assert set(saved_schema["properties"]) == set(live_schema["properties"])
    assert set(saved_schema["$defs"]) == set(live_schema["$defs"])


class _FakeBatchProvider(BaseProvider):
    name = "scriptslug"
    format = "screenplay"

    async def search(self, query: str) -> list[SearchResult]:
        return [
            SearchResult(
                title=query,
                year=2026,
                media_type="movie",
                source="scriptslug",
                format="screenplay",
                url=f"https://www.scriptslug.com/script/{query.lower().replace(' ', '-')}",
                score=100.0,
            )
        ]

    async def fetch_raw(self, result: SearchResult) -> RawScript:
        return RawScript(
            content=f"Title: {result.title}\n\nINT. LAB - DAY\n\nALICE\nTesting {result.title}.\n",
            content_type="fountain",
            metadata=ScriptMetadata(
                title=result.title,
                year=2026,
                media_type="movie",
                source="scriptslug",
                format="screenplay",
                url=result.url,
            ),
        )


async def test_iter_batch_export_streams_results(tmp_path: Path) -> None:
    queries_file = tmp_path / "queries.txt"
    queries_file.write_text("Alpha\nBeta\nGamma\n", encoding="utf-8")
    out_dir = tmp_path / "out"

    http = HttpClient()
    cache = MemoryCacheBackend()
    agg = ScriptAggregator(
        http=http,
        cache=cache,
        providers={"scriptslug": _FakeBatchProvider(http, cache)},
    )
    async with RTFSClient(aggregator=agg) as client:
        streamed = [
            item
            async for item in client.iter_batch_export(
                queries_file,
                out_dir,
                fmt="fountain",
                concurrency=2,
            )
        ]

    assert len(streamed) == 3
    assert all(item.ok for item in streamed)
    assert {item.query for item in streamed} == {"Alpha", "Beta", "Gamma"}
    assert len(list(out_dir.glob("*.fountain"))) == 3
