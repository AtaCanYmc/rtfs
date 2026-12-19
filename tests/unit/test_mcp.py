from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import pytest

from rtfs.core.aggregator import ScriptAggregator
from rtfs.core.cache import MemoryCacheBackend
from rtfs.core.http import HttpClient
from rtfs.core.models import (
    RawScript,
    ScriptMetadata,
    SearchResult,
)
from rtfs.mcp.prompts import (
    _get_jinja_env,
    build_character_study_prompt,
    build_draft_comparison_prompt,
    build_script_coverage_prompt,
    build_shot_list_prompt,
    build_table_read_prompt,
)
from rtfs.mcp.server import (
    MAX_SCENE_RANGE,
    MCPService,
    create_mcp_server,
    diff_scripts,
    get_cache_info,
    get_character_profile,
    get_production_breakdown,
    get_scenes,
    get_script_overview,
    get_script_stats,
    list_providers,
    parse_local_script,
    search_action,
    search_dialogue,
    search_scripts,
)
from rtfs.providers.base import BaseProvider


class _MockMatrixProvider(BaseProvider):
    name = "scriptslug"
    format = "screenplay"

    def __init__(self, http: HttpClient, cache: MemoryCacheBackend) -> None:
        super().__init__(http, cache)
        self.fetch_count = 0

    async def search(self, query: str) -> list[SearchResult]:
        return [
            SearchResult(
                title="The Matrix",
                year=1999,
                media_type="movie",
                source="scriptslug",
                format="screenplay",
                url="https://www.scriptslug.com/script/the-matrix-1999",
                score=100.0,
            ),
            SearchResult(
                title="The Matrix Reloaded",
                year=2003,
                media_type="movie",
                source="scriptslug",
                format="screenplay",
                url="https://www.scriptslug.com/script/the-matrix-reloaded-2003",
                score=90.0,
            ),
        ]

    async def fetch_raw(self, result: SearchResult) -> RawScript:
        self.fetch_count += 1
        # Build a 12-scene HTML fixture to test progressive disclosure and 10-scene cap
        scenes_html: list[str] = ["<pre>"]
        for idx in range(1, 13):
            loc_prefix = "INT." if idx % 2 == 1 else "EXT."
            scenes_html.append(f"<b>{loc_prefix} LOCATION {idx} - NIGHT</b>\n")
            scenes_html.append(f"Action in scene {idx}.\n")
            scenes_html.append("                    <b>MORPHEUS</b>\n")
            scenes_html.append(f"          Welcome to scene {idx}, Neo. Take the red pill.\n")
            scenes_html.append("                    <b>NEO (V.O.)</b>\n")
            scenes_html.append("              (whispering)\n")
            scenes_html.append(f"          Whoa in scene {idx}.\n")
        scenes_html.append("</pre>")

        return RawScript(
            content="\n".join(scenes_html),
            content_type="html",
            metadata=ScriptMetadata(
                title="The Matrix",
                year=1999,
                media_type="movie",
                writers=["Lilly Wachowski", "Lana Wachowski"],
                source="scriptslug",
                format="screenplay",
                url=result.url,
            ),
        )


def _build_test_service() -> tuple[MCPService, _MockMatrixProvider]:
    http = HttpClient()
    cache = MemoryCacheBackend()
    provider = _MockMatrixProvider(http, cache)
    agg = ScriptAggregator(
        http=http,
        cache=cache,
        providers={"scriptslug": provider},
    )
    return MCPService(aggregator=agg), provider


async def test_mcp_missing_dependency_raises_helpful_importerror(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "mcp", None)
    monkeypatch.setitem(sys.modules, "mcp.server", None)
    monkeypatch.setitem(sys.modules, "mcp.server.fastmcp", None)

    with pytest.raises(
        ImportError,
        match=r"MCP server requires the mcp extra: pip install pyrtfs\[mcp\]",
    ):
        create_mcp_server(cache="memory://")


async def test_mcp_read_only_omits_filesystem_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeFastMCP:
        def __init__(self, name: str, host: str = "127.0.0.1", port: int = 8000) -> None:
            self.name = name
            self.host = host
            self.port = port
            self.tools: dict[str, object] = {}

        def tool(self):
            def register(fn):
                self.tools[fn.__name__] = fn
                return fn

            return register

        def resource(self, _uri: str):
            def register(fn):
                return fn

            return register

        def prompt(self):
            def register(fn):
                return fn

            return register

    package = types.ModuleType("mcp")
    package.__path__ = []  # type: ignore[attr-defined]
    server_module = types.ModuleType("mcp.server")
    server_module.__path__ = []  # type: ignore[attr-defined]
    fastmcp_module = types.ModuleType("mcp.server.fastmcp")
    fastmcp_module.FastMCP = FakeFastMCP  # type: ignore[attr-defined]
    fastmcp_module.Context = object  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "mcp", package)
    monkeypatch.setitem(sys.modules, "mcp.server", server_module)
    monkeypatch.setitem(sys.modules, "mcp.server.fastmcp", fastmcp_module)

    full = create_mcp_server(cache="memory://")
    read_only = create_mcp_server(cache="memory://", read_only=True)

    filesystem_tools = {
        "parse_local_script",
        "diff_scripts",
        "compare_filmography",
        "find_recurring_motifs",
    }
    assert filesystem_tools <= set(full.tools)
    assert not (set(read_only.tools) & filesystem_tools)
    assert "search_scripts" in read_only.tools
    assert len(read_only.tools) == len(full.tools) - len(filesystem_tools)


async def test_mcp_context_is_injected_and_not_in_tool_schemas(tmp_path: Path) -> None:
    pytest.importorskip("mcp.server.fastmcp")
    from mcp.shared.memory import create_connected_server_and_client_session as connect
    from mcp.types import CreateMessageResult, TextContent

    script = tmp_path / "scene.fountain"
    script.write_text("INT. ROOM - DAY\n\nALICE\nHello.\n", encoding="utf-8")
    service, _ = _build_test_service()
    server = create_mcp_server(service=service)
    progress: list[tuple[float, float | None, str | None]] = []

    async def on_progress(value: float, total: float | None, message: str | None) -> None:
        progress.append((value, total, message))

    async def sample(_context, params) -> CreateMessageResult:
        assert params.maxTokens == 50
        return CreateMessageResult(
            role="assistant", content=TextContent(type="text", text="Recommend."), model="fake"
        )

    async with connect(server._mcp_server) as client:
        for tool in (await client.list_tools()).tools:
            assert "ctx" not in tool.inputSchema["properties"], tool.name
        parsed = await client.call_tool(
            "parse_local_script", {"path": str(script)}, progress_callback=on_progress
        )
        assert not parsed.isError
        assert [value for value, _, _ in progress] == [0.0, 100.0]
        # This client does not support sampling, so the tool hands the prompt back.
        fallback = await client.call_tool("sample_coverage", {"query_or_url": "The Matrix"})
        assert json.loads(fallback.content[0].text)["sampled"] is False

    async with connect(server._mcp_server, sampling_callback=sample) as client:
        sampled = await client.call_tool(
            "sample_coverage", {"query_or_url": "The Matrix", "max_tokens": 50}
        )
        assert json.loads(sampled.content[0].text) == {"sampled": True, "coverage": "Recommend."}
    await service.close()


async def test_mcp_search_scripts() -> None:
    service, _ = _build_test_service()
    results = await search_scripts("Matrix", limit=1, service=service)
    assert len(results) == 1
    assert results[0]["title"] == "The Matrix"
    assert results[0]["year"] == 1999
    assert results[0]["source"] == "scriptslug"
    await service.close()


async def test_mcp_get_script_overview_and_ast_caching() -> None:
    service, provider = _build_test_service()
    overview = await get_script_overview("The Matrix", service=service)

    assert overview["metadata"]["title"] == "The Matrix"
    assert overview["total_scenes"] == 12
    assert len(overview["scene_index"]) == 12
    assert overview["scene_index"][0] == {
        "scene_number": 1,
        "heading": "INT. LOCATION 1 - NIGHT",
    }
    assert len(overview["top_characters"]) == 2
    assert overview["top_characters"][0]["character"] in {"MORPHEUS", "NEO"}
    # Ensure full dialogue lines are NOT dumped in overview
    assert "red pill" not in str(overview)

    # Subsequent tool call reuses cached parsed AST without re-fetching from provider
    assert provider.fetch_count == 1
    scene_text = await get_scenes("The Matrix", start_scene=1, end_scene=2, service=service)
    assert provider.fetch_count == 1
    assert isinstance(scene_text, str)
    assert "INT. LOCATION 1 - NIGHT" in scene_text
    assert "EXT. LOCATION 2 - NIGHT" in scene_text
    assert "LOCATION 3" not in scene_text

    await service.close()


async def test_mcp_get_scenes_range_cap_and_json_format() -> None:
    service, _ = _build_test_service()

    # Requesting > 10 scenes raises a descriptive ValueError
    with pytest.raises(ValueError, match=f"maximum of {MAX_SCENE_RANGE} scenes"):
        await get_scenes("The Matrix", start_scene=1, end_scene=11, service=service)

    # Requesting invalid range raises ValueError
    with pytest.raises(ValueError, match="Invalid scene range"):
        await get_scenes("The Matrix", start_scene=5, end_scene=3, service=service)

    # JSON format returns structured scene objects
    payload = await get_scenes(
        "The Matrix",
        start_scene=3,
        end_scene=4,
        format="json",
        service=service,
    )
    assert isinstance(payload, dict)
    assert payload["start_scene"] == 3
    assert payload["end_scene"] == 4
    assert payload["total_scenes_in_script"] == 12
    assert len(payload["scenes"]) == 2

    await service.close()


async def test_mcp_search_dialogue_filtering() -> None:
    service, _ = _build_test_service()

    # Requires at least one of character or keyword
    with pytest.raises(ValueError, match="At least one of 'character' or 'keyword'"):
        await search_dialogue("The Matrix", service=service)

    # Filter by character (case-insensitive)
    neo_lines = await search_dialogue("The Matrix", character="neo", limit=5, service=service)
    assert len(neo_lines) == 5
    assert all(item["character"] == "NEO" for item in neo_lines)
    assert neo_lines[0]["parenthetical"] == "whispering"
    assert neo_lines[0]["modifiers"] == ["V.O."]

    # Filter by keyword (case-insensitive)
    pill_lines = await search_dialogue(
        "The Matrix",
        keyword="RED PILL",
        limit=3,
        service=service,
    )
    assert len(pill_lines) == 3
    assert all(item["character"] == "MORPHEUS" for item in pill_lines)

    # Filter by both character and keyword for specific scene
    scene_7_line = await search_dialogue(
        "The Matrix",
        character="morpheus",
        keyword="scene 7",
        service=service,
    )
    assert len(scene_7_line) == 1
    assert scene_7_line[0]["scene_number"] == 7

    await service.close()


async def test_mcp_get_script_stats_and_resource() -> None:
    service, _ = _build_test_service()
    stats = await get_script_stats("The Matrix", service=service)

    assert stats["title"] == "The Matrix"
    assert stats["total_scenes"] == 12
    assert stats["int_scenes"] == 6
    assert stats["ext_scenes"] == 6
    assert stats["int_ext_ratio"] == 1.0

    fountain_res = await service.get_full_fountain_resource("scriptslug", "the-matrix")
    assert "Title: The Matrix" in fountain_res
    assert "INT. LOCATION 1 - NIGHT" in fountain_res

    await service.close()


async def test_mcp_search_action_and_character_profile() -> None:
    service, _ = _build_test_service()

    action_hits = await search_action("The Matrix", keyword="scene 5", service=service)
    assert len(action_hits) == 1
    assert action_hits[0]["scene_number"] == 5
    assert "Action in scene 5" in action_hits[0]["text"]

    with pytest.raises(ValueError, match="non-empty"):
        await search_action("The Matrix", keyword="   ", service=service)

    profile = await get_character_profile(
        "The Matrix",
        character="neo",
        sample_limit=3,
        service=service,
    )
    assert profile["character"] == "NEO"
    assert profile["total_turns"] == 12
    assert profile["scene_count"] == 12
    assert profile["modifiers"] == ["V.O."]
    assert profile["co_occurring_characters"][0]["character"] == "MORPHEUS"
    assert len(profile["sample_lines"]) == 3

    with pytest.raises(ValueError, match="not found"):
        await get_character_profile("The Matrix", character="AGENT SMITH", service=service)

    await service.close()


async def test_mcp_production_breakdown_and_resources() -> None:
    service, _ = _build_test_service()

    breakdown = await get_production_breakdown("The Matrix", service=service)
    assert breakdown["title"] == "The Matrix"
    assert breakdown["total_scenes"] == 12
    assert len(breakdown["locations"]) == 12
    assert "MORPHEUS" in breakdown["characters"]

    overview_res = await service.get_overview_resource("scriptslug", "the-matrix")
    assert overview_res["total_scenes"] == 12

    chunk_res = await service.get_scenes_chunk_resource(
        "scriptslug",
        "the-matrix",
        offset=0,
        limit=2,
    )
    assert isinstance(chunk_res, str)
    assert "INT. LOCATION 1 - NIGHT" in chunk_res
    assert "EXT. LOCATION 2 - NIGHT" in chunk_res

    stats_res = await service.get_stats_resource("scriptslug", "the-matrix")
    assert stats_res["total_scenes"] == 12

    breakdown_res = await service.get_breakdown_resource("scriptslug", "the-matrix")
    assert breakdown_res["total_scenes"] == 12

    schema_res = service.get_schema_resource()
    assert schema_res["title"] == "ScriptDocument"
    assert "scenes" in schema_res["properties"]

    await service.close()


async def test_mcp_parse_local_script_and_diff_scripts(tmp_path: Path) -> None:
    draft_a = tmp_path / "draft_a.fountain"
    draft_b = tmp_path / "draft_b.fountain"
    draft_a.write_text(
        "Title: Local Test\n\nINT. ROOM - DAY\n\nALICE\nHello world.\n",
        encoding="utf-8",
    )
    draft_b.write_text(
        "Title: Local Test\n\nINT. ROOM - DAY\n\nALICE\nHello revised world.\n",
        encoding="utf-8",
    )

    service, _ = _build_test_service()

    overview = await parse_local_script(str(draft_a), service=service)
    assert overview["metadata"]["title"] == "Local Test"
    assert overview["total_scenes"] == 1

    txt_scene = await get_scenes(str(draft_a), start_scene=1, format="txt", service=service)
    assert isinstance(txt_scene, str)
    assert "Hello world." in txt_scene

    diff_out = await diff_scripts(str(draft_a), str(draft_b), service=service)
    assert "Hello" in diff_out

    with pytest.raises(FileNotFoundError):
        await parse_local_script(str(tmp_path / "missing.fountain"), service=service)

    await service.close()


async def test_mcp_providers_cache_info_and_lru_eviction(tmp_path: Path) -> None:
    http = HttpClient()
    cache = MemoryCacheBackend()
    provider = _MockMatrixProvider(http, cache)
    agg = ScriptAggregator(http=http, cache=cache, providers={"scriptslug": provider})
    service = MCPService(aggregator=agg, max_cached_docs=2)

    providers = await list_providers(service=service)
    assert providers == [{"name": "scriptslug", "format": "screenplay"}]

    for i in range(3):
        p = tmp_path / f"s{i}.fountain"
        p.write_text(f"INT. ROOM {i} - DAY\n\nAction {i}.\n", encoding="utf-8")
        await parse_local_script(str(p), service=service)

    info = await get_cache_info(service=service)
    assert info["in_memory_ast_count"] == 2
    assert info["in_memory_ast_capacity"] == 2

    await service.close()


def test_mcp_prompts_render() -> None:
    assert "get_script_overview" in build_script_coverage_prompt("The Matrix")
    assert "NEO" in build_table_read_prompt("The Matrix", "NEO", 1, 3)
    assert "get_production_breakdown" in build_shot_list_prompt("The Matrix", 1, 4)
    assert "diff_scripts" in build_draft_comparison_prompt("v1.fountain", "v2.fountain")
    assert "get_character_profile" in build_character_study_prompt("The Matrix", "TRINITY")


def test_mcp_prompts_missing_jinja2_raises_helpful_importerror(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _get_jinja_env.cache_clear()
    monkeypatch.setitem(sys.modules, "jinja2", None)
    try:
        with pytest.raises(
            ImportError,
            match=r"MCP prompts require jinja2: pip install pyrtfs\[mcp\]",
        ):
            build_script_coverage_prompt("The Matrix")
    finally:
        _get_jinja_env.cache_clear()


async def test_mcp_allowed_roots_sandboxing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allowed_dir = tmp_path / "allowed"
    forbidden_dir = tmp_path / "forbidden"
    allowed_dir.mkdir()
    forbidden_dir.mkdir()

    ok_file = allowed_dir / "ok.fountain"
    bad_file = forbidden_dir / "bad.fountain"
    ok_file.write_text("INT. ROOM - DAY\n\nAction.\n", encoding="utf-8")
    bad_file.write_text("INT. VAULT - NIGHT\n\nSecret.\n", encoding="utf-8")

    service = MCPService(cache="memory://", allowed_roots=[allowed_dir])
    overview = await parse_local_script(str(ok_file), service=service)
    assert overview["total_scenes"] == 1

    with pytest.raises(PermissionError, match="outside allowed_roots"):
        await parse_local_script(str(bad_file), service=service)

    with pytest.raises(PermissionError, match="outside allowed_roots"):
        await get_scenes(str(bad_file), start_scene=1, service=service)

    await service.close()

    monkeypatch.setenv("RTFS_MCP_ALLOWED_ROOTS", str(allowed_dir))
    env_service = MCPService(cache="memory://")
    with pytest.raises(PermissionError, match="outside allowed_roots"):
        await parse_local_script(str(bad_file), service=env_service)
    await env_service.close()


async def test_mcp_parse_local_script_emits_progress(tmp_path: Path) -> None:
    script = tmp_path / "progress.fountain"
    script.write_text("INT. LAB - DAY\n\nTesting progress.\n", encoding="utf-8")

    events: list[tuple[float, float | None, str]] = []

    async def _on_progress(progress: float, total: float | None, message: str) -> None:
        events.append((progress, total, message))

    service = MCPService(cache="memory://")
    overview = await parse_local_script(
        str(script),
        progress_callback=_on_progress,
        service=service,
    )
    assert overview["total_scenes"] == 1
    assert len(events) == 2
    assert events[0][0] == 0.0
    assert events[1][0] == 100.0
    assert "progress.fountain" in events[1][2]
    await service.close()
