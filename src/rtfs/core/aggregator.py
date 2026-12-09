from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from enum import StrEnum
from importlib.metadata import entry_points
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from rtfs.core.cache import CacheBackend, create_cache
from rtfs.core.exceptions import (
    ProviderError,
    ScriptNotFoundError,
    UnsupportedFormatError,
)
from rtfs.core.http import HttpClient, host_matches
from rtfs.core.models import (
    Dialogue,
    RawScript,
    Scene,
    ScriptDocument,
    ScriptMetadata,
    SearchResult,
)
from rtfs.core.models_v2 import ParseDiagnostic, ParseResult, v1_to_v2
from rtfs.parsers.base import BaseParser, normalize_character_name
from rtfs.parsers.fdx import FdxParser
from rtfs.parsers.fountain import FountainParser
from rtfs.parsers.html_screenplay import HtmlScreenplayParser
from rtfs.parsers.pdf.worker import PdfWorkerManager
from rtfs.parsers.pdf_screenplay import PdfScreenplayParser
from rtfs.parsers.transcript import TranscriptParser
from rtfs.providers.base import BaseProvider, compute_title_similarity
from rtfs.providers.imsdb import IMSDbProvider
from rtfs.providers.scriptslug import ScriptSlugProvider
from rtfs.providers.subslikescript import SubsLikeScriptProvider
from rtfs.providers.tvwriting import TVWritingProvider

SOURCE_PRIORITY_BONUS: dict[str, float] = {
    "scriptslug": 12.0,  # PDF screenplay
    "tvwriting": 12.0,  # PDF screenplay
    "imsdb": 7.0,  # HTML screenplay
    "subslikescript": 0.0,  # Fallback transcript
}

SCENE_RANGE_RE = re.compile(r"^\s*(\d+)(?:\s*-\s*(\d+))?\s*$")
_QUERY_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
_QUERY_SE_EP_RE = re.compile(r"\bs(\d{1,2})e(\d{1,2})\b", re.IGNORECASE)
_PDF_PARSE_SEM = asyncio.Semaphore(1)


class TranscriptPolicy(StrEnum):
    """Explicit policy controlling transcript provider (subslikescript) usage."""

    NEVER = "never"
    FALLBACK = "fallback"
    INCLUDE = "include"


@dataclass
class ProviderOutcome:
    """Structured outcome for a single provider during search."""

    provider: str
    ok: bool
    result_count: int = 0
    error: str | None = None
    error_type: str | None = None


@dataclass
class SearchDiagnostics:
    """Observable diagnostics for a multi-provider search."""

    query: str
    outcomes: list[ProviderOutcome] = field(default_factory=list)

    @property
    def all_failed(self) -> bool:
        return bool(self.outcomes) and all(not o.ok for o in self.outcomes)

    @property
    def partial_failure(self) -> bool:
        return any(not o.ok for o in self.outcomes) and any(o.ok for o in self.outcomes)


EXTENSION_TO_CONTENT_TYPE: dict[str, Literal["html", "pdf", "text", "fdx", "fountain"]] = {
    ".pdf": "pdf",
    ".fdx": "fdx",
    ".fountain": "fountain",
    ".xml": "fdx",
    ".html": "html",
    ".htm": "html",
    ".txt": "text",
}


def parse_scene_range(spec: str) -> tuple[int, int]:
    """Parse 'N' or 'start-end' into a 1-indexed inclusive (start, end) tuple."""
    m = SCENE_RANGE_RE.match(spec)
    if not m:
        raise ValueError(
            f"Invalid scene range '{spec}'. Expected a positive integer 'N' or range 'start-end'."
        )
    start = int(m.group(1))
    end = int(m.group(2)) if m.group(2) is not None else start
    if start < 1 or end < start:
        raise ValueError(
            f"Invalid scene range '{spec}': scene numbers must be >= 1 and end >= start."
        )
    return start, end


def filter_scenes(
    doc: ScriptDocument,
    *,
    character: str | None = None,
    location: str | None = None,
    scene_range: str | tuple[int, int] | None = None,
) -> ScriptDocument:
    """Filter scenes in a ScriptDocument using logical AND across character, location, and range."""
    char_q = (
        normalize_character_name(character).lower() if character and character.strip() else None
    )
    loc_q = location.strip().lower() if location and location.strip() else None

    bounds: tuple[int, int] | None = None
    if isinstance(scene_range, str) and scene_range.strip():
        bounds = parse_scene_range(scene_range)
    elif isinstance(scene_range, tuple):
        start, end = scene_range
        if start < 1 or end < start:
            raise ValueError(f"Invalid scene_range tuple: ({start}, {end})")
        bounds = (start, end)

    if char_q is None and loc_q is None and bounds is None:
        return doc

    matched: list[Scene] = []
    for scene in doc.scenes:
        if bounds is not None and not (bounds[0] <= scene.scene_number <= bounds[1]):
            continue

        if loc_q is not None:
            loc_target = f"{scene.location or ''} {scene.heading}".lower()
            if loc_q not in loc_target:
                continue

        if char_q is not None:
            has_char = any(
                isinstance(el, Dialogue)
                and char_q in normalize_character_name(el.character).lower()
                for el in scene.elements
            )
            if not has_char:
                continue

        matched.append(scene)

    return ScriptDocument(metadata=doc.metadata, scenes=matched)


def _build_default_parsers(ocr: bool = False) -> dict[str, BaseParser]:
    ocr_hook = None
    if ocr:
        from rtfs.parsers.pdf.ocr import tesseract_ocr_hook

        ocr_hook = tesseract_ocr_hook
    return {
        "pdf": PdfScreenplayParser(ocr_hook=ocr_hook),
        "html": HtmlScreenplayParser(),
        "text": TranscriptParser(),
        "fdx": FdxParser(),
        "fountain": FountainParser(),
    }


def parse_file(
    path: str | Path,
    *,
    title: str | None = None,
    content_type: Literal["html", "pdf", "text", "fdx", "fountain"] | None = None,
    media_type: Literal["movie", "tv"] = "movie",
    ocr: bool = False,
) -> ScriptDocument:
    """Parse a local screenplay/transcript file (.pdf, .fdx, .html, .txt) without network calls."""
    file_path = Path(path)
    if not file_path.exists() or not file_path.is_file():
        raise FileNotFoundError(f"Local script file not found: {file_path}")

    resolved_type = content_type
    if resolved_type is None:
        ext = file_path.suffix.lower()
        resolved_type = EXTENSION_TO_CONTENT_TYPE.get(ext)
        if resolved_type is None:
            raise ValueError(
                f"Unsupported file extension '{ext}' for '{file_path.name}'. "
                f"Supported: {', '.join(sorted(EXTENSION_TO_CONTENT_TYPE))}"
            )

    parsers = _build_default_parsers(ocr=ocr)
    parser = parsers.get(resolved_type)
    if parser is None:
        raise ValueError(f"Unsupported content_type: {resolved_type}")

    raw_bytes = file_path.read_bytes()
    payload: bytes | str = (
        raw_bytes if resolved_type == "pdf" else raw_bytes.decode("utf-8", errors="replace")
    )

    stem_title = file_path.stem.replace("-", " ").replace("_", " ").strip()
    inferred_title = title if title is not None else ("" if resolved_type == "fdx" else stem_title)
    fmt: Literal["screenplay", "transcript"] = (
        "transcript" if resolved_type == "text" else "screenplay"
    )
    meta_title = inferred_title if resolved_type == "fdx" else (inferred_title or file_path.stem)
    meta = ScriptMetadata(
        title=meta_title,
        media_type=media_type,
        source="local",
        format=fmt,
        url=str(file_path.resolve()),
    )
    raw = RawScript(content=payload, content_type=resolved_type, metadata=meta)
    doc = parser.parse(raw)
    if not doc.metadata.title:
        doc = doc.model_copy(
            update={"metadata": doc.metadata.model_copy(update={"title": stem_title or "Untitled"})}
        )
    return doc


def parse_file_v2(
    path: str | Path,
    *,
    title: str | None = None,
    content_type: Literal["html", "pdf", "text", "fdx", "fountain"] | None = None,
    media_type: Literal["movie", "tv"] = "movie",
) -> ParseResult:
    """Parse a local screenplay/transcript file into native AST v2 without network calls."""
    file_path = Path(path)
    if not file_path.exists() or not file_path.is_file():
        raise FileNotFoundError(f"Local script file not found: {file_path}")

    resolved_type = content_type
    if resolved_type is None:
        ext = file_path.suffix.lower()
        resolved_type = EXTENSION_TO_CONTENT_TYPE.get(ext)
        if resolved_type is None:
            raise ValueError(
                f"Unsupported file extension '{ext}' for '{file_path.name}'. "
                f"Supported: {', '.join(sorted(EXTENSION_TO_CONTENT_TYPE))}"
            )

    raw_bytes = file_path.read_bytes()
    payload: bytes | str = (
        raw_bytes if resolved_type == "pdf" else raw_bytes.decode("utf-8", errors="replace")
    )
    stem_title = file_path.stem.replace("-", " ").replace("_", " ").strip()
    inferred_title = title if title is not None else ("" if resolved_type == "fdx" else stem_title)
    fmt: Literal["screenplay", "transcript"] = (
        "transcript" if resolved_type == "text" else "screenplay"
    )
    meta_title = inferred_title if resolved_type == "fdx" else (inferred_title or file_path.stem)
    meta = ScriptMetadata(
        title=meta_title,
        media_type=media_type,
        source="local",
        format=fmt,
        url=str(file_path.resolve()),
    )
    raw = RawScript(content=payload, content_type=resolved_type, metadata=meta)
    agg = ScriptAggregator(cache="none://", providers={})
    res = agg.parse_raw_v2(raw)
    if not res.document.metadata.title:
        new_meta = res.document.metadata.model_copy(update={"title": stem_title or "Untitled"})
        res = res.model_copy(
            update={"document": res.document.model_copy(update={"metadata": new_meta})}
        )
    return res


class ScriptAggregator:
    """Orchestrates parallel multi-provider searches, fetching, and AST parsing."""

    def __init__(
        self,
        http: HttpClient | None = None,
        cache: CacheBackend | str | None = None,
        providers: dict[str, BaseProvider] | None = None,
    ) -> None:
        self._owns_http = http is None
        self.http = http or HttpClient()
        self._owns_cache = cache is None or isinstance(cache, str)
        self.cache: CacheBackend = (
            create_cache(cache) if (cache is None or isinstance(cache, str)) else cache
        )
        if providers is not None:
            self.providers = providers
        else:
            self.providers = {
                "imsdb": IMSDbProvider(self.http, self.cache),
                "scriptslug": ScriptSlugProvider(self.http, self.cache),
                "tvwriting": TVWritingProvider(self.http, self.cache),
                "subslikescript": SubsLikeScriptProvider(self.http, self.cache),
            }
            for ep in entry_points(group="rtfs.providers"):
                cls = ep.load()
                instance = cls(self.http, self.cache)
                if isinstance(instance, BaseProvider):
                    self.providers[ep.name] = instance
        self._parsers: dict[str, BaseParser] = _build_default_parsers()
        self._pdf_worker = PdfWorkerManager()
        self.last_search_diagnostics: SearchDiagnostics | None = None

    def _select_providers(
        self,
        source: str = "all",
        allow_transcript: bool = False,
    ) -> list[BaseProvider]:
        if source != "all":
            if source not in self.providers:
                raise ValueError(f"Unknown source '{source}'. Valid: {list(self.providers)}")
            return [self.providers[source]]

        selected: list[BaseProvider] = []
        for name, provider in self.providers.items():
            if name == "subslikescript" and not allow_transcript:
                continue
            selected.append(provider)
        return selected

    async def search_with_diagnostics(
        self,
        query: str,
        source: str = "all",
        allow_transcript: bool = False,
        *,
        transcript_policy: TranscriptPolicy | None = None,
    ) -> tuple[list[SearchResult], SearchDiagnostics]:
        policy = (
            transcript_policy
            if transcript_policy is not None
            else (TranscriptPolicy.INCLUDE if allow_transcript else TranscriptPolicy.NEVER)
        )
        include_transcript = policy == TranscriptPolicy.INCLUDE
        active_providers = self._select_providers(source, include_transcript)
        tasks = [p.search(query) for p in active_providers]
        batches = await asyncio.gather(*tasks, return_exceptions=True)

        year_match = _QUERY_YEAR_RE.search(query)
        query_year = int(year_match.group(1)) if year_match else None
        se_ep_match = _QUERY_SE_EP_RE.search(query)

        ranked: list[SearchResult] = []
        seen_urls: set[str] = set()
        outcomes: list[ProviderOutcome] = []

        for provider, batch in zip(active_providers, batches, strict=True):
            if isinstance(batch, BaseException):
                outcomes.append(
                    ProviderOutcome(
                        provider=provider.name,
                        ok=False,
                        error=str(batch),
                        error_type=type(batch).__name__,
                    )
                )
                continue
            outcomes.append(
                ProviderOutcome(provider=provider.name, ok=True, result_count=len(batch))
            )
            for item in batch:
                if item.url in seen_urls:
                    continue
                seen_urls.add(item.url)
                base_similarity = compute_title_similarity(query, item.title)
                bonus = SOURCE_PRIORITY_BONUS.get(item.source, 0.0)
                if query_year is not None and item.year is not None:
                    bonus += 15.0 if item.year == query_year else -10.0
                if se_ep_match is not None:
                    if item.media_type == "tv":
                        bonus += 5.0
                    if se_ep_match.group(0).lower() in item.title.lower():
                        bonus += 15.0
                ranked.append(item.model_copy(update={"score": round(base_similarity + bonus, 2)}))

        ranked.sort(
            key=lambda r: (
                r.score,
                SOURCE_PRIORITY_BONUS.get(r.source, 0.0),
            ),
            reverse=True,
        )
        diagnostics = SearchDiagnostics(query=query, outcomes=outcomes)
        self.last_search_diagnostics = diagnostics
        return ranked, diagnostics

    async def search(
        self,
        query: str,
        source: str = "all",
        allow_transcript: bool = False,
        *,
        transcript_policy: TranscriptPolicy | None = None,
    ) -> list[SearchResult]:
        ranked, _ = await self.search_with_diagnostics(
            query,
            source=source,
            allow_transcript=allow_transcript,
            transcript_policy=transcript_policy,
        )
        return ranked

    def _result_from_url(self, url: str) -> SearchResult:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        path = parsed.path
        slug = path.rstrip("/").split("/")[-1] or "Direct Script"
        title = (
            slug.replace(".html", "")
            .replace(".pdf", "")
            .replace(".fdx", "")
            .replace("-", " ")
            .strip()
        )

        if host_matches(host, "imsdb.com"):
            source = "imsdb"
            fmt = "screenplay"
        elif host_matches(host, "scriptslug.com"):
            source = "scriptslug"
            fmt = "screenplay"
        elif host_matches(host, "sites.google.com", "drive.google.com", "docs.google.com"):
            source = "tvwriting"
            fmt = "screenplay"
        elif host_matches(host, "subslikescript.com"):
            source = "subslikescript"
            fmt = "transcript"
        else:
            source = "scriptslug" if path.lower().endswith(".pdf") else "imsdb"
            fmt = "screenplay"

        return SearchResult(
            title=title or "Script",
            url=url,
            source=source,
            media_type="tv" if source == "tvwriting" else "movie",
            format=fmt,  # type: ignore[arg-type]
            score=100.0,
        )

    def parse_raw(self, raw: RawScript) -> ScriptDocument:
        parser = self._parsers.get(raw.content_type)
        if parser is None:
            raise UnsupportedFormatError(f"Unsupported content_type: {raw.content_type}")
        return parser.parse(raw)

    def parse_raw_v2(self, raw: RawScript) -> ParseResult:
        if raw.content_type == "fountain":
            from rtfs.parsers.fountain_v2 import FountainParserV2

            return FountainParserV2().parse_v2(raw)
        if raw.content_type == "fdx":
            from rtfs.parsers.fdx_v2 import FdxParserV2

            return FdxParserV2().parse_v2(raw)
        if raw.content_type == "pdf":
            from rtfs.parsers.pdf.v2 import PdfScreenplayParserV2

            return PdfScreenplayParserV2().parse_v2(raw)
        if raw.content_type == "html":
            from rtfs.parsers.html_v2 import HtmlScreenplayParserV2

            return HtmlScreenplayParserV2().parse_v2(raw)
        if raw.content_type == "text":
            from rtfs.parsers.transcript_v2 import TranscriptParserV2

            return TranscriptParserV2().parse_v2(raw)
        parser = self._parsers.get(raw.content_type)
        if parser is None:
            raise UnsupportedFormatError(f"Unsupported content_type: {raw.content_type}")
        doc_v1 = parser.parse(raw)
        doc_v2 = v1_to_v2(doc_v1)
        return ParseResult(
            document=doc_v2,
            diagnostics=[
                ParseDiagnostic(
                    severity="info",
                    code="v1_adapter_used",
                    message=(
                        f"Format '{raw.content_type}' parsed via v1 compatibility adapter; "
                        "native v2 source spans are unavailable."
                    ),
                )
            ],
            parser_name=type(parser).__name__,
            native_v2=False,
            completeness=None,
        )

    def parse_file(
        self,
        path: str | Path,
        *,
        title: str | None = None,
        content_type: Literal["html", "pdf", "text", "fdx", "fountain"] | None = None,
        media_type: Literal["movie", "tv"] = "movie",
    ) -> ScriptDocument:
        return parse_file(
            path,
            title=title,
            content_type=content_type,
            media_type=media_type,
        )

    async def fetch_and_parse(self, result: SearchResult) -> ScriptDocument:
        provider = self.providers.get(result.source)
        if provider is None:
            raise ProviderError(
                f"No provider registered for source '{result.source}'",
                provider=result.source,
            )
        raw = await provider.fetch_raw(result)
        if raw.content_type == "pdf":
            return await self._pdf_worker.parse(raw)
        return await asyncio.to_thread(self.parse_raw, raw)

    async def fetch_and_parse_v2(self, result: SearchResult) -> ParseResult:
        """Fetch and parse into native AST v2, isolating PDFs in PdfWorkerManager."""
        provider = self.providers.get(result.source)
        if provider is None:
            raise ProviderError(
                f"No provider registered for source '{result.source}'",
                provider=result.source,
            )
        raw = await provider.fetch_raw(result)
        if raw.content_type == "pdf":
            return await self._pdf_worker.parse_v2(raw)
        return await asyncio.to_thread(self.parse_raw_v2, raw)

    async def get(
        self,
        query_or_url: str,
        source: str = "all",
        allow_transcript: bool = False,
        *,
        transcript_policy: TranscriptPolicy | None = None,
    ) -> ScriptDocument:
        if query_or_url.startswith(("http://", "https://")):
            result = self._result_from_url(query_or_url)
            return await self.fetch_and_parse(result)

        policy = (
            transcript_policy
            if transcript_policy is not None
            else (TranscriptPolicy.INCLUDE if allow_transcript else TranscriptPolicy.FALLBACK)
        )

        results, diagnostics = await self.search_with_diagnostics(
            query_or_url,
            source=source,
            transcript_policy=(
                TranscriptPolicy.INCLUDE
                if policy == TranscriptPolicy.INCLUDE
                else TranscriptPolicy.NEVER
            ),
        )
        if not results and policy == TranscriptPolicy.FALLBACK and source == "all":
            results, diagnostics = await self.search_with_diagnostics(
                query_or_url,
                source="all",
                transcript_policy=TranscriptPolicy.INCLUDE,
            )

        if not results:
            if diagnostics.all_failed:
                errors = "; ".join(
                    f"{o.provider}: {o.error}" for o in diagnostics.outcomes if not o.ok
                )
                raise ProviderError(f"All providers failed for '{query_or_url}': {errors}")
            raise ScriptNotFoundError(f"No scripts found matching '{query_or_url}'")

        last_err: Exception | None = None
        for candidate in results[:5]:
            try:
                return await self.fetch_and_parse(candidate)
            except Exception as exc:
                last_err = exc
                continue

        raise ScriptNotFoundError(
            f"Found matches for '{query_or_url}', but failed to fetch/parse: {last_err}"
        ) from last_err

    async def close(self) -> None:
        await self._pdf_worker.close()
        if self._owns_http:
            await self.http.close()
        if self._owns_cache:
            await self.cache.close()

    async def __aenter__(self) -> ScriptAggregator:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()
