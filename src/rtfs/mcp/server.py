# No `from __future__ import annotations` here: FastMCP injects the request context only into a
# parameter annotated with the real `Context` class, and that class is imported lazily below.
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from rtfs.core.api_keys import api_keys_from_env
from rtfs.core.cache import CacheBackend
from rtfs.mcp.auth import ApiKeyMiddleware
from rtfs.mcp.prompts import (
    build_character_study_prompt,
    build_draft_comparison_prompt,
    build_script_coverage_prompt,
    build_shot_list_prompt,
    build_table_read_prompt,
)
from rtfs.mcp.service import (
    DEFAULT_MAX_CACHED_DOCS,
    MAX_SCENE_RANGE,
    MCPService,
    ProgressCallback,
)


def _import_fastmcp() -> Any:
    try:
        from mcp.server.fastmcp import FastMCP  # type: ignore[import-not-found, attr-defined]
    except ImportError as exc:
        raise ImportError("MCP server requires the mcp extra: pip install pyrtfs[mcp]") from exc
    return FastMCP


_default_service: MCPService | None = None


def _get_service(cache: CacheBackend | str | None = None) -> MCPService:
    global _default_service
    if _default_service is None:
        _default_service = MCPService(cache=cache)
    return _default_service


async def search_scripts(
    query: str,
    source: str = "all",
    allow_transcript: bool = False,
    limit: int = 10,
    service: MCPService | None = None,
) -> list[dict[str, Any]]:
    """Search across active screenplay providers and return concise metadata."""
    svc = service or _get_service()
    return await svc.search_scripts(
        query=query,
        source=source,
        allow_transcript=allow_transcript,
        limit=limit,
    )


async def get_script_overview(
    query_or_url: str,
    source: str | None = None,
    service: MCPService | None = None,
) -> dict[str, Any]:
    """Fetch and parse a script, returning its structural map, top characters, and scene index."""
    svc = service or _get_service()
    return await svc.get_script_overview(query_or_url=query_or_url, source=source)


async def get_scenes(
    query_or_url: str,
    start_scene: int,
    end_scene: int | None = None,
    format: Literal["fountain", "json", "fdx", "txt"] = "fountain",
    source: str | None = None,
    service: MCPService | None = None,
) -> str | dict[str, Any]:
    """Return a single scene or inclusive scene range (max 10 scenes per call)."""
    svc = service or _get_service()
    return await svc.get_scenes(
        query_or_url=query_or_url,
        start_scene=start_scene,
        end_scene=end_scene,
        format=format,
        source=source,
    )


async def search_dialogue(
    query_or_url: str,
    character: str | None = None,
    keyword: str | None = None,
    limit: int = 30,
    source: str | None = None,
    service: MCPService | None = None,
) -> list[dict[str, Any]]:
    """Filter dialogue turns in a script by character name and/or keyword."""
    svc = service or _get_service()
    return await svc.search_dialogue(
        query_or_url=query_or_url,
        character=character,
        keyword=keyword,
        limit=limit,
        source=source,
    )


async def search_action(
    query_or_url: str,
    keyword: str,
    limit: int = 30,
    source: str | None = None,
    service: MCPService | None = None,
) -> list[dict[str, Any]]:
    """Search action lines in a script by keyword."""
    svc = service or _get_service()
    return await svc.search_action(
        query_or_url=query_or_url,
        keyword=keyword,
        limit=limit,
        source=source,
    )


async def get_character_profile(
    query_or_url: str,
    character: str,
    sample_limit: int = 5,
    source: str | None = None,
    service: MCPService | None = None,
) -> dict[str, Any]:
    """Return turns, word count, scene appearances, modifiers, and co-occurring characters."""
    svc = service or _get_service()
    return await svc.get_character_profile(
        query_or_url=query_or_url,
        character=character,
        sample_limit=sample_limit,
        source=source,
    )


async def get_script_stats(
    query_or_url: str,
    source: str | None = None,
    service: MCPService | None = None,
) -> dict[str, Any]:
    """Compute scene breakdown, INT/EXT ratio, dialogue-to-action ratio, and character stats."""
    svc = service or _get_service()
    return await svc.get_script_stats(query_or_url=query_or_url, source=source)


async def get_production_breakdown(
    query_or_url: str,
    source: str | None = None,
    service: MCPService | None = None,
) -> dict[str, Any]:
    """Compute production breakdown (locations, INT/EXT, character continuity, ~1pg/min)."""
    svc = service or _get_service()
    return await svc.get_production_breakdown(query_or_url=query_or_url, source=source)


async def parse_local_script(
    path: str,
    ocr: bool = False,
    progress_callback: ProgressCallback | None = None,
    service: MCPService | None = None,
) -> dict[str, Any]:
    """Parse a local screenplay file offline, cache its AST, and return its overview."""
    svc = service or _get_service()
    return await svc.parse_local_script(path=path, ocr=ocr, progress_callback=progress_callback)


async def search_scenes_semantic(
    query_or_url: str,
    query: str,
    top_k: int = 5,
    source: str | None = None,
    service: MCPService | None = None,
) -> list[dict[str, Any]]:
    """Semantic scene search, capped at 10 scenes."""
    svc = service or _get_service()
    return await svc.search_scenes_semantic(
        query_or_url=query_or_url,
        query=query,
        top_k=top_k,
        source=source,
    )


async def diff_scripts(
    query_or_url_a: str,
    query_or_url_b: str,
    source_a: str | None = None,
    source_b: str | None = None,
    service: MCPService | None = None,
) -> str:
    """Compare two scripts at the scene and normalized dialogue level."""
    svc = service or _get_service()
    return await svc.diff_scripts(
        query_or_url_a=query_or_url_a,
        query_or_url_b=query_or_url_b,
        source_a=source_a,
        source_b=source_b,
    )


async def list_providers(service: MCPService | None = None) -> list[dict[str, Any]]:
    """List active screenplay providers and their primary format."""
    svc = service or _get_service()
    return await svc.list_providers()


async def compare_filmography(
    queries_or_paths: Sequence[str],
    source: str | None = None,
    service: MCPService | None = None,
) -> dict[str, Any]:
    """Compare pacing, INT/EXT, and dialogue ratios across multiple scripts."""
    svc = service or _get_service()
    return await svc.compare_filmography(queries_or_paths=queries_or_paths, source=source)


async def find_recurring_motifs(
    queries_or_paths: Sequence[str],
    min_scripts: int = 2,
    top_n: int = 20,
    source: str | None = None,
    service: MCPService | None = None,
) -> dict[str, Any]:
    """Find recurring lexical motifs across multiple scripts."""
    svc = service or _get_service()
    return await svc.find_recurring_motifs(
        queries_or_paths=queries_or_paths,
        min_scripts=min_scripts,
        top_n=top_n,
        source=source,
    )


async def get_cache_info(service: MCPService | None = None) -> dict[str, Any]:
    """Return cache backend diagnostics and in-memory AST cache usage."""
    svc = service or _get_service()
    return await svc.get_cache_info()


_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def create_mcp_server(
    cache: CacheBackend | str | None = None,
    host: str = "127.0.0.1",
    port: int = 8000,
    service: MCPService | None = None,
    allowed_roots: Sequence[str | Path] | None = None,
    read_only: bool = False,
) -> Any:
    """Create and configure the FastMCP server instance with tools, resources, and prompts.

    ``read_only=True`` omits every tool that can touch the local filesystem, which is the
    safe surface for a hosted demo endpoint.
    """
    fastmcp_cls = _import_fastmcp()
    from mcp.server.fastmcp import Context

    effective_read_only = read_only or (host not in _LOOPBACK_HOSTS)
    svc = service or MCPService(
        cache=cache,
        allowed_roots=allowed_roots,
        read_only=effective_read_only,
    )
    mcp = fastmcp_cls("rtfs", host=host, port=port)

    @mcp.tool()
    async def search_scripts(
        query: str,
        source: str = "all",
        allow_transcript: bool = False,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Search across screenplay providers and return concise metadata."""
        return await svc.search_scripts(
            query=query,
            source=source,
            allow_transcript=allow_transcript,
            limit=limit,
        )

    @mcp.tool()
    async def get_script_overview(
        query_or_url: str,
        source: str | None = None,
    ) -> dict[str, Any]:
        """Return script metadata, total scenes, top 15 characters, and the scene heading index."""
        return await svc.get_script_overview(query_or_url=query_or_url, source=source)

    @mcp.tool()
    async def get_scenes(
        query_or_url: str,
        start_scene: int,
        end_scene: int | None = None,
        format: Literal["fountain", "json", "fdx", "txt"] = "fountain",
        source: str | None = None,
    ) -> str | dict[str, Any]:
        """Fetch a single scene or range of scenes (capped at 10 scenes per call)."""
        return await svc.get_scenes(
            query_or_url=query_or_url,
            start_scene=start_scene,
            end_scene=end_scene,
            format=format,
            source=source,
        )

    @mcp.tool()
    async def get_scenes_paginated(
        query_or_url: str,
        start_scene: int = 1,
        page_size: int = MAX_SCENE_RANGE,
        format: Literal["fountain", "json", "fdx", "txt"] = "fountain",
        source: str | None = None,
    ) -> dict[str, Any]:
        """Fetch a bounded page of scenes with cursor pagination and byte-budget metadata."""
        return await svc.get_scenes_paginated(
            query_or_url=query_or_url,
            start_scene=start_scene,
            page_size=page_size,
            format=format,
            source=source,
        )

    @mcp.tool()
    async def get_parse_diagnostics(
        query_or_url: str,
        source: str | None = None,
    ) -> dict[str, Any]:
        """Return AST v2 schema version, scene count, and validation diagnostics."""
        return await svc.get_parse_diagnostics(query_or_url=query_or_url, source=source)

    @mcp.tool()
    async def search_dialogue(
        query_or_url: str,
        character: str | None = None,
        keyword: str | None = None,
        limit: int = 30,
        source: str | None = None,
    ) -> list[dict[str, Any]]:
        """Search dialogue lines by character name, keyword, or both."""
        return await svc.search_dialogue(
            query_or_url=query_or_url,
            character=character,
            keyword=keyword,
            limit=limit,
            source=source,
        )

    @mcp.tool()
    async def search_action(
        query_or_url: str,
        keyword: str,
        limit: int = 30,
        source: str | None = None,
    ) -> list[dict[str, Any]]:
        """Search action/description lines by keyword."""
        return await svc.search_action(
            query_or_url=query_or_url,
            keyword=keyword,
            limit=limit,
            source=source,
        )

    @mcp.tool()
    async def get_character_profile(
        query_or_url: str,
        character: str,
        sample_limit: int = 5,
        source: str | None = None,
    ) -> dict[str, Any]:
        """Return character dialogue stats, scene numbers, modifiers, and co-occurring cast."""
        return await svc.get_character_profile(
            query_or_url=query_or_url,
            character=character,
            sample_limit=sample_limit,
            source=source,
        )

    @mcp.tool()
    async def get_script_stats(
        query_or_url: str,
        source: str | None = None,
    ) -> dict[str, Any]:
        """Compute scene counts, INT/EXT breakdown, dialogue/action ratio, and character stats."""
        return await svc.get_script_stats(query_or_url=query_or_url, source=source)

    @mcp.tool()
    async def get_production_breakdown(
        query_or_url: str,
        source: str | None = None,
    ) -> dict[str, Any]:
        """Export production breakdown (locations, character continuity, ~1pg/min estimate)."""
        return await svc.get_production_breakdown(query_or_url=query_or_url, source=source)

    if not effective_read_only:

        @mcp.tool()
        async def parse_local_script(
            ctx: Context,
            path: str,
            ocr: bool = False,
        ) -> dict[str, Any]:
            """Parse a local .pdf, .fdx, .fountain, .xml, .html, or .txt script offline."""
            return await svc.parse_local_script(
                path=path, ocr=ocr, progress_callback=ctx.report_progress
            )

    @mcp.tool()
    async def search_scenes_semantic(
        query_or_url: str,
        query: str,
        top_k: int = 5,
        source: str | None = None,
    ) -> list[dict[str, Any]]:
        """Semantic scene search (e.g. 'argument in the rain'), capped at 10 scenes."""
        return await svc.search_scenes_semantic(
            query_or_url=query_or_url,
            query=query,
            top_k=top_k,
            source=source,
        )

    if not effective_read_only:

        @mcp.tool()
        async def diff_scripts(
            query_or_url_a: str,
            query_or_url_b: str,
            source_a: str | None = None,
            source_b: str | None = None,
        ) -> str:
            """Compare two scripts (remote or local) at the scene and normalized dialogue level."""
            return await svc.diff_scripts(
                query_or_url_a=query_or_url_a,
                query_or_url_b=query_or_url_b,
                source_a=source_a,
                source_b=source_b,
            )

    @mcp.tool()
    async def list_providers() -> list[dict[str, Any]]:
        """List active screenplay providers and their formats."""
        return await svc.list_providers()

    if not effective_read_only:

        @mcp.tool()
        async def compare_filmography(
            queries_or_paths: list[str],
            source: str | None = None,
        ) -> dict[str, Any]:
            """Compare pacing, INT/EXT, and dialogue ratios across multiple scripts."""
            return await svc.compare_filmography(queries_or_paths=queries_or_paths, source=source)

        @mcp.tool()
        async def find_recurring_motifs(
            queries_or_paths: list[str],
            min_scripts: int = 2,
            top_n: int = 20,
            source: str | None = None,
        ) -> dict[str, Any]:
            """Find recurring lexical motifs across multiple scripts."""
            return await svc.find_recurring_motifs(
                queries_or_paths=queries_or_paths,
                min_scripts=min_scripts,
                top_n=top_n,
                source=source,
            )

    @mcp.tool()
    async def sample_coverage(
        ctx: Context,
        query_or_url: str,
        max_tokens: int = 800,
    ) -> dict[str, Any]:
        """Generate screenplay coverage via MCP Sampling when supported by the client."""
        from mcp.types import (
            ClientCapabilities,
            SamplingCapability,
            SamplingMessage,
            TextContent,
        )

        overview = await svc.get_script_overview(query_or_url=query_or_url)
        prompt = build_script_coverage_prompt(overview["metadata"]["title"] or query_or_url)
        if ctx.session.check_client_capability(ClientCapabilities(sampling=SamplingCapability())):
            result = await ctx.session.create_message(
                messages=[
                    SamplingMessage(role="user", content=TextContent(type="text", text=prompt))
                ],
                max_tokens=max_tokens,
            )
            coverage = getattr(result.content, "text", None) or str(result.content)
            return {"sampled": True, "coverage": coverage}
        return {
            "sampled": False,
            "prompt": prompt,
            "note": "MCP client sampling unavailable; pass prompt to your model.",
        }

    @mcp.tool()
    async def get_cache_info() -> dict[str, Any]:
        """Return cache backend diagnostics and in-memory AST cache usage."""
        return await svc.get_cache_info()

    @mcp.tool()
    async def parse_content_v2(
        content: str,
        content_type: str = "fountain",
        title: str = "Untitled",
    ) -> dict[str, Any]:
        """Parse inline screenplay content natively into AST v2 (no filesystem access)."""
        if content_type not in {"fountain", "fdx", "html", "text"}:
            raise ValueError(f"Unsupported content_type: {content_type}")
        from rtfs.core.aggregator import ScriptAggregator
        from rtfs.core.models import RawScript, ScriptMetadata

        agg = ScriptAggregator(cache="none://", providers={})
        try:
            raw = RawScript(
                content=content,
                content_type=content_type,  # type: ignore[arg-type]
                metadata=ScriptMetadata(
                    title=title,
                    media_type="movie",
                    source="mcp",
                    format="transcript" if content_type == "text" else "screenplay",
                    url="",
                ),
            )
            return agg.parse_raw_v2(raw).model_dump(mode="json")
        finally:
            await agg.close()

    @mcp.tool()
    async def convert_content_v2(
        content: str,
        content_type: str = "fountain",
        target_format: str = "fountain",
        strict: bool = False,
        title: str = "Untitled",
    ) -> dict[str, Any]:
        """Convert inline screenplay content natively via AST v2 with typed ExportLoss reporting."""
        if content_type not in {"fountain", "fdx", "html", "text"}:
            raise ValueError(f"Unsupported content_type: {content_type}")
        if target_format not in {"json", "fountain", "fdx", "txt"}:
            raise ValueError(f"Unsupported target_format: {target_format}")
        from rtfs.core.aggregator import ScriptAggregator
        from rtfs.core.models import RawScript, ScriptMetadata
        from rtfs.exporters.v2 import (
            export_fdx_v2,
            export_fountain_v2,
            export_json_v2,
            export_txt_v2,
        )

        agg = ScriptAggregator(cache="none://", providers={})
        try:
            raw = RawScript(
                content=content,
                content_type=content_type,  # type: ignore[arg-type]
                metadata=ScriptMetadata(
                    title=title,
                    media_type="movie",
                    source="mcp",
                    format="transcript" if content_type == "text" else "screenplay",
                    url="",
                ),
            )
            p_res = agg.parse_raw_v2(raw)
            if target_format == "json":
                exp = export_json_v2(p_res.document)
            elif target_format == "fountain":
                exp = export_fountain_v2(p_res.document, strict=strict)
            elif target_format == "fdx":
                exp = export_fdx_v2(p_res.document, strict=strict)
            else:
                exp = export_txt_v2(p_res.document, strict=strict)
            return exp.model_dump(mode="json")
        finally:
            await agg.close()

    # Semantic revision tools (Milestone 19D). They take AST v2 JSON documents, identity
    # snapshots and patches as JSON strings or objects, so none of them touch the filesystem.
    async def _revision(call: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
        import asyncio

        from rtfs.core.revision.pipeline import error_payload

        try:
            result: dict[str, Any] = await asyncio.to_thread(call, *args, **kwargs)
            return result
        except ValueError as exc:
            return error_payload(exc)

    @mcp.tool()
    async def diff_v2(
        before: str | dict[str, Any],
        after: str | dict[str, Any],
        before_snapshot: str | dict[str, Any] | None = None,
        after_snapshot: str | dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Semantic diff of two AST v2 JSON documents; pass both snapshots for identity mode.

        Failures return {"status": ..., "code": ..., "error": ...} instead of raising.
        """
        from rtfs.core.revision import pipeline

        return await _revision(
            pipeline.diff,
            before,
            after,
            before_snapshot=before_snapshot,
            after_snapshot=after_snapshot,
        )

    @mcp.tool()
    async def identity_init_v2(
        document: str | dict[str, Any], lineage_id: str, revision_id: str
    ) -> dict[str, Any]:
        """Start an identity lineage for an AST v2 JSON document and return its snapshot."""
        from rtfs.core.revision import pipeline

        return await _revision(
            pipeline.init_identity, document, lineage_id=lineage_id, revision_id=revision_id
        )

    @mcp.tool()
    async def identity_advance_v2(
        snapshot: str | dict[str, Any],
        before: str | dict[str, Any],
        after: str | dict[str, Any],
        revision_id: str,
        decisions: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Advance a lineage from BEFORE to AFTER; status "pending" lists required decisions."""
        from rtfs.core.revision import pipeline

        return await _revision(
            pipeline.advance_identity,
            snapshot,
            before,
            after,
            revision_id=revision_id,
            decisions=decisions,
        )

    @mcp.tool()
    async def compile_patch_v2(
        before: str | dict[str, Any],
        after: str | dict[str, Any],
        before_snapshot: str | dict[str, Any],
        after_snapshot: str | dict[str, Any],
    ) -> dict[str, Any]:
        """Compile a semantic patch between two documents with finalized identity snapshots."""
        from rtfs.core.revision import pipeline

        return await _revision(
            pipeline.compile_patch,
            before,
            after,
            before_snapshot=before_snapshot,
            after_snapshot=after_snapshot,
        )

    @mcp.tool()
    async def apply_patch_v2(
        patch: str | dict[str, Any],
        document: str | dict[str, Any],
        snapshot: str | dict[str, Any],
        target_format: Literal["json", "fountain", "fdx", "txt"] = "json",
        strict: bool = False,
    ) -> dict[str, Any]:
        """Apply a semantic patch to its exact source revision, all or nothing.

        Returns the revised document in target_format, or status "conflict" with conflicts.
        """
        from rtfs.core.revision import pipeline

        return await _revision(
            pipeline.apply_patch,
            patch,
            document,
            snapshot=snapshot,
            target_format=target_format,
            strict=strict,
        )

    @mcp.resource("rtfs://script/{source}/{slug}/fountain")
    async def script_fountain_resource(source: str, slug: str) -> str:
        """Full Fountain screenplay text resource for a given provider source and slug."""
        return await svc.get_full_fountain_resource(source=source, slug=slug)

    @mcp.resource("rtfs://script/{source}/{slug}/overview")
    async def script_overview_resource(source: str, slug: str) -> dict[str, Any]:
        """Script metadata, top characters, and scene index resource."""
        return await svc.get_overview_resource(source=source, slug=slug)

    @mcp.resource("rtfs://script/{source}/{slug}/scenes/{offset}/{limit}")
    async def script_scenes_chunk_resource(
        source: str,
        slug: str,
        offset: int,
        limit: int,
    ) -> str | dict[str, Any]:
        """Paginated scene chunk resource for bounded-context LLM workflows."""
        return await svc.get_scenes_chunk_resource(
            source=source,
            slug=slug,
            offset=offset,
            limit=limit,
        )

    @mcp.resource("rtfs://script/{source}/{slug}/stats")
    async def script_stats_resource(source: str, slug: str) -> dict[str, Any]:
        """Scene, character, interaction matrix, and pacing analytics resource."""
        return await svc.get_stats_resource(source=source, slug=slug)

    @mcp.resource("rtfs://script/{source}/{slug}/breakdown")
    async def script_breakdown_resource(source: str, slug: str) -> dict[str, Any]:
        """Production breakdown resource (locations, cast continuity, ~1pg/min)."""
        return await svc.get_breakdown_resource(source=source, slug=slug)

    @mcp.resource("rtfs://schema/script-document")
    async def script_document_schema_resource() -> dict[str, Any]:
        """Canonical ScriptDocument JSON Schema."""
        return svc.get_schema_resource()

    @mcp.prompt()
    def script_coverage(title_or_path: str) -> str:
        """Studio-grade screenplay coverage and pacing audit workflow."""
        return build_script_coverage_prompt(title_or_path)

    @mcp.prompt()
    def table_read(
        title_or_path: str,
        character: str,
        start_scene: int = 1,
        end_scene: int = 5,
    ) -> str:
        """Interactive line-by-line table read workflow."""
        return build_table_read_prompt(
            title_or_path=title_or_path,
            character=character,
            start_scene=start_scene,
            end_scene=end_scene,
        )

    @mcp.prompt()
    def shot_list(
        title_or_path: str,
        start_scene: int = 1,
        end_scene: int = 5,
    ) -> str:
        """Pre-production stripboard and shot list generation workflow."""
        return build_shot_list_prompt(
            title_or_path=title_or_path,
            start_scene=start_scene,
            end_scene=end_scene,
        )

    @mcp.prompt()
    def draft_comparison(draft_a: str, draft_b: str) -> str:
        """Forensic screenplay draft comparison workflow."""
        return build_draft_comparison_prompt(draft_a=draft_a, draft_b=draft_b)

    @mcp.prompt()
    def character_study(title_or_path: str, character: str) -> str:
        """Deep character arc and voice study workflow."""
        return build_character_study_prompt(title_or_path=title_or_path, character=character)

    return mcp


def run_mcp_server(
    transport: Literal["stdio", "sse", "streamable-http"] = "stdio",
    host: str = "127.0.0.1",
    port: int = 8000,
    cache_url: str | None = None,
    allowed_roots: Sequence[str | Path] | None = None,
    read_only: bool = False,
) -> None:
    """Start the FastMCP server on stdio, sse, or streamable-http without polluting stdout.

    The HTTP transports require an API key when ``RTFS_API_KEYS`` is set. ``stdio`` ignores it.
    """
    mcp = create_mcp_server(
        cache=cache_url,
        host=host,
        port=port,
        allowed_roots=allowed_roots,
        read_only=read_only,
    )
    api_keys = api_keys_from_env() if transport != "stdio" else set()
    if not api_keys:
        if transport != "stdio" and host not in _LOOPBACK_HOSTS:
            print(
                f"Warning: the MCP server on {host}:{port} accepts requests without a key. "
                "Set RTFS_API_KEYS to require one.",
                file=sys.stderr,
            )
        mcp.run(transport=transport)
        return

    import uvicorn

    app = mcp.streamable_http_app() if transport == "streamable-http" else mcp.sse_app()
    app.add_middleware(ApiKeyMiddleware, api_keys=api_keys)
    uvicorn.run(app, host=host, port=port, log_level=mcp.settings.log_level.lower())


__all__ = [
    "DEFAULT_MAX_CACHED_DOCS",
    "MAX_SCENE_RANGE",
    "MCPService",
    "compare_filmography",
    "create_mcp_server",
    "diff_scripts",
    "find_recurring_motifs",
    "get_cache_info",
    "get_character_profile",
    "get_production_breakdown",
    "get_scenes",
    "get_script_overview",
    "get_script_stats",
    "list_providers",
    "parse_local_script",
    "run_mcp_server",
    "search_action",
    "search_dialogue",
    "search_scenes_semantic",
    "search_scripts",
]
