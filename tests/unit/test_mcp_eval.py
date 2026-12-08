from __future__ import annotations

from pathlib import Path

import pytest

from rtfs.core.aggregator import ScriptAggregator
from rtfs.core.models import RawScript, ScriptMetadata, SearchResult
from rtfs.mcp.service import MCPService, format_tool_error, truncate_to_byte_budget
from rtfs.providers.base import BaseProvider


class _EvalProvider(BaseProvider):
    name = "imsdb"

    def __init__(self) -> None:
        pass

    async def search(self, query: str) -> list[SearchResult]:
        return [
            SearchResult(
                title="Inception",
                year=2010,
                url="https://imsdb.com/Inception",
                source="imsdb",
            )
        ]

    async def fetch_raw(self, result: SearchResult) -> RawScript:
        scenes = "\n\n".join(f"INT. DREAM {i} - NIGHT\n\nCOBB\nLevel {i}." for i in range(1, 16))
        return RawScript(
            content=scenes,
            content_type="fountain",
            source_url=result.url,
            metadata=ScriptMetadata(title="Inception", source="imsdb", url=result.url),
        )


@pytest.mark.asyncio
async def test_mcp_multi_turn_agent_workflow_eval(tmp_path: Path) -> None:
    agg = ScriptAggregator(cache="memory://", providers={"imsdb": _EvalProvider()})
    svc = MCPService(aggregator=agg, read_only=True)
    try:
        # Turn 1: Search & select screenplay
        results = await svc.search_scripts("Inception")
        assert len(results) == 1
        assert results[0]["title"] == "Inception"

        # Turn 2: Overview (scene index + top characters)
        overview = await svc.get_script_overview("Inception")
        assert overview["total_scenes"] == 15

        # Turn 3: Paginated scene retrieval within budget
        page1 = await svc.get_scenes_paginated("Inception", start_scene=1, page_size=10)
        assert page1["has_more"] is True
        assert page1["next_cursor"] == 11
        assert page1["truncated"] is False

        page2 = await svc.get_scenes_paginated(
            "Inception", start_scene=page1["next_cursor"], page_size=10
        )
        assert page2["has_more"] is False
        assert page2["next_cursor"] is None

        # Turn 4: Parse diagnostics
        diag = await svc.get_parse_diagnostics("Inception")
        assert diag["schema_version"] == "2.0"
        assert diag["valid"] is True

        # Policy enforcement: read-only blocks local file
        secret = tmp_path / "secret.fountain"
        secret.write_text("INT. SECRET - DAY\n", encoding="utf-8")
        with pytest.raises(PermissionError):
            await svc.get_script_overview(str(secret))
    finally:
        await svc.close()
        await agg.close()


def test_mcp_byte_budget_and_structured_error() -> None:
    text, truncated = truncate_to_byte_budget("hello world", max_bytes=5)
    assert text == "hello"
    assert truncated is True

    err = format_tool_error(ValueError("bad input"), request_id="req-123")
    assert err["error"]["code"] == "ValueError"
    assert err["error"]["request_id"] == "req-123"
