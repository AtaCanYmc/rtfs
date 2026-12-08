from __future__ import annotations

import asyncio
import json
import os
import re
from collections import Counter, OrderedDict
from collections.abc import Awaitable, Callable, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal, cast

from rtfs.core.aggregator import ScriptAggregator, parse_file
from rtfs.core.cache import CacheBackend, make_cache_key
from rtfs.core.cache.base import make_ast_cache_key
from rtfs.core.client import render_document
from rtfs.core.exceptions import ResourceLimitError
from rtfs.core.models import Action, Dialogue, ScriptDocument
from rtfs.core.models_v2 import v1_to_v2, validate_ast_v2
from rtfs.exporters.breakdown_exp import compute_breakdown
from rtfs.exporters.fdx_exp import export_fdx
from rtfs.exporters.fountain_exp import export_fountain
from rtfs.exporters.stats_exp import compute_stats
from rtfs.parsers.base import normalize_character_name

MAX_SCENE_RANGE = 10
DEFAULT_MAX_CACHED_DOCS = 32
DEFAULT_MAX_RESPONSE_BYTES = 64 * 1024
ProgressCallback = Callable[[float, float | None, str], Awaitable[None]]


def truncate_to_byte_budget(
    text: str,
    max_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
) -> tuple[str, bool]:
    """Truncate UTF-8 text to fit within max_bytes without splitting multi-byte chars."""
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text, False
    truncated = encoded[:max_bytes].decode("utf-8", errors="ignore")
    return truncated, True


def format_tool_error(exc: Exception, request_id: str | None = None) -> dict[str, Any]:
    """Return a standardized structured MCP tool error payload."""
    return {
        "error": {
            "code": type(exc).__name__,
            "message": str(exc),
            "request_id": request_id,
        }
    }


_STOPWORDS = frozenset(
    {
        "that",
        "this",
        "with",
        "from",
        "they",
        "them",
        "their",
        "there",
        "here",
        "what",
        "when",
        "where",
        "which",
        "will",
        "would",
        "could",
        "should",
        "have",
        "into",
        "about",
        "your",
        "just",
        "like",
        "then",
        "than",
        "over",
        "back",
        "down",
        "away",
        "around",
    }
)


def _start_span(name: str, attrs: dict[str, Any] | None = None) -> AbstractContextManager[Any]:
    try:
        from opentelemetry import trace  # type: ignore[import-not-found]
    except ImportError:
        return nullcontext()
    return cast(
        AbstractContextManager[Any],
        trace.get_tracer("rtfs.mcp").start_as_current_span(name, attributes=attrs or {}),
    )


class MCPService:
    """Progressive-disclosure screenplay tools with bounded LRU ScriptDocument caching."""

    def __init__(
        self,
        aggregator: ScriptAggregator | None = None,
        cache: CacheBackend | str | None = None,
        max_cached_docs: int = DEFAULT_MAX_CACHED_DOCS,
        allowed_roots: Sequence[str | Path] | None = None,
        read_only: bool = False,
    ) -> None:
        self._owns_aggregator = aggregator is None
        self.aggregator = aggregator or ScriptAggregator(cache=cache)
        self._max_cached_docs = max(1, max_cached_docs)
        self.read_only = read_only
        if allowed_roots is None:
            env_roots = os.environ.get("RTFS_MCP_ALLOWED_ROOTS", "").strip()
            roots: Sequence[str | Path] | None = (
                [r for r in env_roots.split(os.pathsep) if r.strip()] if env_roots else None
            )
        else:
            roots = allowed_roots
        self._allowed_roots: tuple[Path, ...] | None = (
            tuple(Path(r).expanduser().resolve() for r in roots) if roots is not None else None
        )
        # Bounded in-process LRU AST cache so consecutive tool calls never re-parse
        # and long-running SSE/HTTP servers stay within a fixed memory budget.
        self._parsed_docs: OrderedDict[str, ScriptDocument] = OrderedDict()
        self._inflight: dict[str, asyncio.Task[ScriptDocument]] = {}

    async def __aenter__(self) -> MCPService:
        return self

    async def __aexit__(self, *_args: Any) -> None:
        await self.close()

    def _cache_get(self, key: str) -> ScriptDocument | None:
        doc = self._parsed_docs.get(key)
        if doc is not None:
            self._parsed_docs.move_to_end(key)
        return doc

    def _cache_put(self, key: str, doc: ScriptDocument) -> None:
        if key in self._parsed_docs:
            self._parsed_docs.move_to_end(key)
        self._parsed_docs[key] = doc
        while len(self._parsed_docs) > self._max_cached_docs:
            self._parsed_docs.popitem(last=False)

    def _validate_local_path(self, raw_path: str) -> Path:
        if self.read_only:
            raise PermissionError("Local filesystem access is disabled in read-only mode.")
        resolved = Path(raw_path.strip()).expanduser().resolve()
        if self._allowed_roots is not None and not any(
            resolved.is_relative_to(root) for root in self._allowed_roots
        ):
            raise PermissionError(f"Access denied: '{raw_path}' is outside allowed_roots.")
        return resolved

    async def _resolve_document(
        self,
        query_or_url: str,
        source: str | None = None,
        ocr: bool = False,
    ) -> ScriptDocument:
        raw_ref = query_or_url.strip()
        if self.read_only:
            if not raw_ref.startswith(("http://", "https://")) and (
                raw_ref.startswith(("/", "./", "../", "~"))
                or Path(raw_ref).suffix.lower()
                in {".pdf", ".fdx", ".fountain", ".xml", ".html", ".htm", ".txt"}
            ):
                raise PermissionError("Local filesystem access is disabled in read-only mode.")
        else:
            candidate_path = Path(raw_ref).expanduser()
            if candidate_path.is_file():
                resolved = self._validate_local_path(raw_ref)
                stat = resolved.stat()
                local_key = make_cache_key(
                    "local",
                    f"{resolved}:{stat.st_mtime_ns}:{int(ocr)}",
                )
                cached = self._cache_get(local_key)
                if cached is not None:
                    return cached
                doc = await asyncio.to_thread(parse_file, resolved, ocr=ocr)
                self._cache_put(local_key, doc)
                return doc

        effective_source = source or "all"
        doc_key = make_ast_cache_key(effective_source, raw_ref)

        cached = self._cache_get(doc_key)
        if cached is not None:
            return cached

        inflight = self._inflight.get(doc_key)
        if inflight is not None:
            return await asyncio.shield(inflight)

        async def _fetch_and_cache() -> ScriptDocument:
            try:
                cached_ast = await self.aggregator.cache.get(doc_key)
                if cached_ast is not None:
                    try:
                        doc = ScriptDocument.model_validate_json(cached_ast.decode("utf-8"))
                        self._cache_put(doc_key, doc)
                        return doc
                    except Exception:
                        await self.aggregator.cache.delete(doc_key)
            except Exception:
                pass

            doc = await self.aggregator.get(raw_ref, source=effective_source)
            try:
                await self.aggregator.cache.set(
                    doc_key,
                    doc.model_dump_json().encode("utf-8"),
                )
            except Exception:
                pass
            self._cache_put(doc_key, doc)
            return doc

        task = asyncio.create_task(_fetch_and_cache())
        self._inflight[doc_key] = task

        def _cleanup_inflight(done_task: asyncio.Task[ScriptDocument]) -> None:
            if self._inflight.get(doc_key) is done_task:
                self._inflight.pop(doc_key, None)

        task.add_done_callback(_cleanup_inflight)
        return await asyncio.shield(task)

    async def _resolve_resource_slug(self, source: str, slug: str) -> ScriptDocument:
        query = slug.replace("-", " ").strip()
        return await self._resolve_document(query, source=source)

    @staticmethod
    def _build_overview(doc: ScriptDocument) -> dict[str, Any]:
        stats = compute_stats(doc, top_n=15)
        meta = doc.metadata
        return {
            "metadata": {
                "title": meta.title,
                "year": meta.year,
                "media_type": meta.media_type,
                "writers": meta.writers,
                "source": meta.source,
                "format": meta.format,
                "url": meta.url,
            },
            "total_scenes": len(doc.scenes),
            "top_characters": [
                {
                    "character": c.character,
                    "dialogue_turns": c.dialogue_turns,
                    "word_count": c.word_count,
                }
                for c in stats.top_characters
            ],
            "scene_index": [
                {
                    "scene_number": s.scene_number,
                    "heading": s.heading,
                }
                for s in doc.scenes
            ],
        }

    async def search_scripts(
        self,
        query: str,
        source: str = "all",
        allow_transcript: bool = False,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        capped = max(1, min(limit, 50))
        results = await self.aggregator.search(
            query,
            source=source,
            allow_transcript=allow_transcript,
        )
        return [
            {
                "title": r.title,
                "year": r.year,
                "media_type": r.media_type,
                "source": r.source,
                "format": r.format,
                "url": r.url,
            }
            for r in results[:capped]
        ]

    async def get_script_overview(
        self,
        query_or_url: str,
        source: str | None = None,
    ) -> dict[str, Any]:
        doc = await self._resolve_document(query_or_url, source=source)
        return self._build_overview(doc)

    async def get_parse_diagnostics(
        self,
        query_or_url: str,
        source: str | None = None,
    ) -> dict[str, Any]:
        doc_v1 = await self._resolve_document(query_or_url, source=source)
        doc_v2 = v1_to_v2(doc_v1)
        errors = validate_ast_v2(doc_v2)
        return {
            "schema_version": doc_v2.schema_version,
            "total_scenes": len(doc_v2.scenes),
            "validation_errors": errors,
            "valid": len(errors) == 0,
        }

    async def get_scenes_paginated(
        self,
        query_or_url: str,
        start_scene: int = 1,
        page_size: int = MAX_SCENE_RANGE,
        format: Literal["fountain", "json", "fdx", "txt"] = "fountain",
        source: str | None = None,
        max_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
    ) -> dict[str, Any]:
        """Paginate scenes at scene boundaries enforcing UTF-8 byte budget on `content`.

        Raises ResourceLimitError if a single scene exceeds `max_bytes` so content is
        never silently truncated or lost.
        """
        if start_scene < 1:
            raise ValueError("start_scene must be >= 1")
        if page_size < 1:
            raise ValueError("page_size must be >= 1")
        if max_bytes < 1:
            raise ValueError("max_bytes must be >= 1")
        effective_max_bytes = (
            min(max_bytes, DEFAULT_MAX_RESPONSE_BYTES) if self.read_only else max_bytes
        )
        capped_size = min(page_size, MAX_SCENE_RANGE)
        doc = await self._resolve_document(query_or_url, source=source)
        total = len(doc.scenes)

        def _render_slice(s: int, e: int) -> str | dict[str, Any]:
            sliced = doc.scenes[s - 1 : e] if total > 0 and s <= total else []
            if format == "json":
                return {
                    "metadata": doc.metadata.model_dump(mode="json"),
                    "start_scene": s,
                    "end_scene": e,
                    "total_scenes_in_script": total,
                    "scenes": [sc.model_dump(mode="json") for sc in sliced],
                }
            subset = doc.model_copy(update={"scenes": sliced})
            return render_document(subset, format)

        if total == 0 or start_scene > total:
            return {
                "content": _render_slice(start_scene, start_scene),
                "start_scene": start_scene,
                "end_scene": start_scene,
                "total_scenes": total,
                "next_cursor": None,
                "has_more": False,
                "truncated": False,
            }

        end_scene = min(total, start_scene + capped_size - 1)

        def _encoded_size(val: str | dict[str, Any]) -> int:
            if isinstance(val, str):
                return len(val.encode("utf-8"))
            return len(json.dumps(val, ensure_ascii=False).encode("utf-8"))

        payload = _render_slice(start_scene, end_scene)
        while end_scene > start_scene and _encoded_size(payload) > effective_max_bytes:
            end_scene -= 1
            payload = _render_slice(start_scene, end_scene)

        if _encoded_size(payload) > effective_max_bytes:
            raise ResourceLimitError(
                f"Single scene {start_scene} serialized as '{format}' "
                f"({_encoded_size(payload)} bytes) exceeds max_bytes ({effective_max_bytes})."
            )
        has_more = end_scene < total
        return {
            "content": payload,
            "start_scene": start_scene,
            "end_scene": end_scene,
            "total_scenes": total,
            "next_cursor": end_scene + 1 if has_more else None,
            "has_more": has_more,
            "truncated": False,
        }

    async def get_scenes(
        self,
        query_or_url: str,
        start_scene: int,
        end_scene: int | None = None,
        format: Literal["fountain", "json", "fdx", "txt"] = "fountain",
        source: str | None = None,
    ) -> str | dict[str, Any]:
        target_end = start_scene if end_scene is None else end_scene
        if start_scene < 1 or target_end < start_scene:
            raise ValueError(
                f"Invalid scene range: start_scene={start_scene}, end_scene={target_end}. "
                "Scene numbers are 1-indexed and end_scene must be >= start_scene."
            )

        requested_count = target_end - start_scene + 1
        if requested_count > MAX_SCENE_RANGE:
            raise ValueError(
                f"Requested {requested_count} scenes ({start_scene}..{target_end}), "
                f"which exceeds the maximum of {MAX_SCENE_RANGE} scenes per call. "
                "Fetch a smaller range to protect context window limits."
            )

        doc = await self._resolve_document(query_or_url, source=source)
        total = len(doc.scenes)
        selected = [s for s in doc.scenes if start_scene <= s.scene_number <= target_end]
        if not selected:
            raise ValueError(
                f"No scenes found in range {start_scene}..{target_end} (script has {total} scenes)."
            )

        sliced_doc = ScriptDocument(metadata=doc.metadata, scenes=selected)
        if format == "json":
            return {
                "metadata": sliced_doc.metadata.model_dump(mode="json"),
                "start_scene": selected[0].scene_number,
                "end_scene": selected[-1].scene_number,
                "total_scenes_in_script": total,
                "scenes": [s.model_dump(mode="json") for s in selected],
            }
        if format == "fdx":
            return export_fdx(sliced_doc)
        if format == "txt":
            return render_document(sliced_doc, "txt")
        return export_fountain(sliced_doc)

    async def search_dialogue(
        self,
        query_or_url: str,
        character: str | None = None,
        keyword: str | None = None,
        limit: int = 30,
        source: str | None = None,
    ) -> list[dict[str, Any]]:
        char_filter = normalize_character_name(character).lower() if character else ""
        kw_filter = (keyword or "").strip().lower()
        if not char_filter and not kw_filter:
            raise ValueError("At least one of 'character' or 'keyword' must be provided.")

        capped = max(1, min(limit, 100))
        doc = await self._resolve_document(query_or_url, source=source)
        matches: list[dict[str, Any]] = []

        for scene in doc.scenes:
            for elem in scene.elements:
                if not isinstance(elem, Dialogue):
                    continue
                norm_char = normalize_character_name(elem.character).lower()
                if char_filter and char_filter not in norm_char:
                    continue
                if kw_filter and kw_filter not in elem.lines.lower():
                    continue
                matches.append(
                    {
                        "scene_number": scene.scene_number,
                        "heading": scene.heading,
                        "character": elem.character,
                        "modifiers": elem.modifiers,
                        "parenthetical": elem.parenthetical,
                        "lines": elem.lines,
                    }
                )
                if len(matches) >= capped:
                    return matches

        return matches

    async def search_action(
        self,
        query_or_url: str,
        keyword: str,
        limit: int = 30,
        source: str | None = None,
    ) -> list[dict[str, Any]]:
        kw_filter = keyword.strip().lower()
        if not kw_filter:
            raise ValueError("'keyword' must be a non-empty string.")

        capped = max(1, min(limit, 100))
        doc = await self._resolve_document(query_or_url, source=source)
        matches: list[dict[str, Any]] = []

        for scene in doc.scenes:
            for elem in scene.elements:
                if not isinstance(elem, Action):
                    continue
                if kw_filter not in elem.text.lower():
                    continue
                matches.append(
                    {
                        "scene_number": scene.scene_number,
                        "heading": scene.heading,
                        "text": elem.text,
                    }
                )
                if len(matches) >= capped:
                    return matches

        return matches

    async def get_character_profile(
        self,
        query_or_url: str,
        character: str,
        sample_limit: int = 5,
        source: str | None = None,
    ) -> dict[str, Any]:
        target_char = normalize_character_name(character)
        if not target_char:
            raise ValueError("'character' must be a non-empty string.")

        doc = await self._resolve_document(query_or_url, source=source)
        total_turns = 0
        word_count = 0
        scene_numbers: list[int] = []
        modifiers: set[str] = set()
        co_occurring: Counter[str] = Counter()
        sample_lines: list[dict[str, Any]] = []
        capped_samples = max(1, min(sample_limit, 20))

        for scene in doc.scenes:
            scene_chars: set[str] = set()
            matched_in_scene = False
            for elem in scene.elements:
                if not isinstance(elem, Dialogue):
                    continue
                norm = normalize_character_name(elem.character)
                scene_chars.add(norm)
                if norm == target_char:
                    matched_in_scene = True
                    total_turns += 1
                    word_count += len(elem.lines.split())
                    modifiers.update(elem.modifiers)
                    if len(sample_lines) < capped_samples:
                        sample_lines.append(
                            {
                                "scene_number": scene.scene_number,
                                "heading": scene.heading,
                                "lines": elem.lines,
                            }
                        )
            if matched_in_scene:
                scene_numbers.append(scene.scene_number)
                for other in scene_chars:
                    if other != target_char:
                        co_occurring[other] += 1

        if total_turns == 0:
            raise ValueError(f"Character '{character}' not found in '{doc.metadata.title}'.")

        return {
            "character": target_char,
            "title": doc.metadata.title,
            "total_turns": total_turns,
            "word_count": word_count,
            "scene_count": len(scene_numbers),
            "scene_numbers": scene_numbers,
            "modifiers": sorted(modifiers),
            "co_occurring_characters": [
                {"character": name, "shared_scenes": count}
                for name, count in co_occurring.most_common(10)
            ],
            "sample_lines": sample_lines,
        }

    async def get_script_stats(
        self,
        query_or_url: str,
        source: str | None = None,
    ) -> dict[str, Any]:
        doc = await self._resolve_document(query_or_url, source=source)
        stats = compute_stats(doc, top_n=15)
        return asdict(stats)

    async def get_production_breakdown(
        self,
        query_or_url: str,
        source: str | None = None,
    ) -> dict[str, Any]:
        doc = await self._resolve_document(query_or_url, source=source)
        return asdict(compute_breakdown(doc))

    async def parse_local_script(
        self,
        path: str,
        ocr: bool = False,
        progress_callback: ProgressCallback | None = None,
    ) -> dict[str, Any]:
        resolved = self._validate_local_path(path)
        if not resolved.is_file():
            raise FileNotFoundError(f"Local screenplay file not found: {path}")
        if progress_callback is not None:
            await progress_callback(0.0, 100.0, f"Parsing {resolved.name} (ocr={ocr})")
        with _start_span("rtfs.mcp.parse_local_script", {"file": resolved.name, "ocr": ocr}):
            doc = await self._resolve_document(str(resolved), ocr=ocr)
        if progress_callback is not None:
            await progress_callback(
                100.0,
                100.0,
                f"Parsed {len(doc.scenes)} scenes from {resolved.name}",
            )
        return self._build_overview(doc)

    async def search_scenes_semantic(
        self,
        query_or_url: str,
        query: str,
        top_k: int = 5,
        source: str | None = None,
    ) -> list[dict[str, Any]]:
        from rtfs.core.semantic import search_scenes_semantic as _semantic_search

        capped = max(1, min(top_k, MAX_SCENE_RANGE))
        doc = await self._resolve_document(query_or_url, source=source)
        return _semantic_search(doc, query, top_k=capped)

    async def diff_scripts(
        self,
        query_or_url_a: str,
        query_or_url_b: str,
        source_a: str | None = None,
        source_b: str | None = None,
    ) -> str:
        from rtfs.core.diff import diff_documents

        doc_a = await self._resolve_document(query_or_url_a, source=source_a)
        doc_b = await self._resolve_document(query_or_url_b, source=source_b)
        return diff_documents(doc_a, doc_b) or "No scene or dialogue differences found."

    async def list_providers(self) -> list[dict[str, Any]]:
        return [{"name": p.name, "format": p.format} for p in self.aggregator.providers.values()]

    async def compare_filmography(
        self,
        queries_or_paths: Sequence[str],
        source: str | None = None,
    ) -> dict[str, Any]:
        if len(queries_or_paths) < 2:
            raise ValueError("compare_filmography requires at least 2 scripts.")
        with _start_span("rtfs.mcp.compare_filmography", {"count": len(queries_or_paths)}):
            summaries: list[dict[str, Any]] = []
            for item in queries_or_paths:
                doc = await self._resolve_document(item, source=source)
                st = compute_stats(doc, top_n=5)
                bd = compute_breakdown(doc)
                summaries.append(
                    {
                        "title": doc.metadata.title,
                        "total_scenes": st.total_scenes,
                        "int_ext_ratio": st.int_ext_ratio,
                        "dialogue_to_action_ratio": st.dialogue_to_action_ratio,
                        "estimated_minutes": bd.total_estimated_minutes,
                        "top_characters": [c.character for c in st.top_characters],
                    }
                )
            n = len(summaries)
            return {
                "scripts": summaries,
                "averages": {
                    "avg_scenes": round(sum(s["total_scenes"] for s in summaries) / n, 2),
                    "avg_int_ext_ratio": round(sum(s["int_ext_ratio"] for s in summaries) / n, 2),
                    "avg_dialogue_to_action_ratio": round(
                        sum(s["dialogue_to_action_ratio"] for s in summaries) / n, 2
                    ),
                    "avg_estimated_minutes": round(
                        sum(s["estimated_minutes"] for s in summaries) / n, 2
                    ),
                },
            }

    async def find_recurring_motifs(
        self,
        queries_or_paths: Sequence[str],
        min_scripts: int = 2,
        top_n: int = 20,
        source: str | None = None,
    ) -> dict[str, Any]:
        if len(queries_or_paths) < 2:
            raise ValueError("find_recurring_motifs requires at least 2 scripts.")
        with _start_span("rtfs.mcp.find_recurring_motifs", {"count": len(queries_or_paths)}):
            per_script_counts: list[tuple[str, Counter[str]]] = []
            for item in queries_or_paths:
                doc = await self._resolve_document(item, source=source)
                counts: Counter[str] = Counter()
                for scene in doc.scenes:
                    for el in scene.elements:
                        text = (
                            el.text
                            if isinstance(el, Action)
                            else el.lines
                            if isinstance(el, Dialogue)
                            else ""
                        )
                        for tok in re.findall(r"[a-z]{4,}", text.lower()):
                            if tok not in _STOPWORDS:
                                counts[tok] += 1
                per_script_counts.append((doc.metadata.title, counts))

            doc_freq: Counter[str] = Counter()
            total_freq: Counter[str] = Counter()
            script_map: dict[str, list[str]] = {}
            for title, counts in per_script_counts:
                for term, cnt in counts.items():
                    doc_freq[term] += 1
                    total_freq[term] += cnt
                    script_map.setdefault(term, []).append(title)

            motifs = [
                {
                    "term": term,
                    "script_count": sc_cnt,
                    "total_occurrences": total_freq[term],
                    "scripts": script_map[term],
                }
                for term, sc_cnt in doc_freq.most_common()
                if sc_cnt >= min_scripts
            ][: max(1, top_n)]
            return {"motifs": motifs}

    async def get_cache_info(self) -> dict[str, Any]:
        info = asdict(await self.aggregator.cache.info())
        info["in_memory_ast_count"] = len(self._parsed_docs)
        info["in_memory_ast_capacity"] = self._max_cached_docs
        return info

    # ------------------------------------------------------------------
    # Resource helpers
    # ------------------------------------------------------------------

    async def get_full_fountain_resource(self, source: str, slug: str) -> str:
        doc = await self._resolve_resource_slug(source=source, slug=slug)
        return export_fountain(doc)

    async def get_overview_resource(self, source: str, slug: str) -> dict[str, Any]:
        doc = await self._resolve_resource_slug(source=source, slug=slug)
        return self._build_overview(doc)

    async def get_scenes_chunk_resource(
        self,
        source: str,
        slug: str,
        offset: int,
        limit: int,
    ) -> str | dict[str, Any]:
        query = slug.replace("-", " ").strip()
        start = max(1, offset + 1)
        end = max(start, offset + max(1, limit))
        return await self.get_scenes(
            query_or_url=query,
            start_scene=start,
            end_scene=end,
            source=source,
        )

    async def get_stats_resource(self, source: str, slug: str) -> dict[str, Any]:
        doc = await self._resolve_resource_slug(source=source, slug=slug)
        return asdict(compute_stats(doc, top_n=15))

    async def get_breakdown_resource(self, source: str, slug: str) -> dict[str, Any]:
        doc = await self._resolve_resource_slug(source=source, slug=slug)
        return asdict(compute_breakdown(doc))

    @staticmethod
    def get_schema_resource() -> dict[str, Any]:
        return ScriptDocument.model_json_schema()

    async def close(self) -> None:
        self._parsed_docs.clear()
        if self._owns_aggregator:
            await self.aggregator.close()
