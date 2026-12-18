import asyncio
import hmac
import os
import time
from collections import OrderedDict, defaultdict, deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as pkg_version
from typing import Any

from rtfs.core.client import RTFSClient


def _parse_api_keys(raw: str | None) -> set[str]:
    if not raw:
        return set()
    return {k.strip() for k in raw.split(",") if k.strip()}


def _match_api_key(provided: str | None, valid_keys: tuple[bytes, ...]) -> int | None:
    if not provided:
        return None
    credential = provided.encode("utf-8")
    for index, key in enumerate(valid_keys):
        if hmac.compare_digest(credential, key):
            return index
    return None


class _SlidingWindowLimiter:
    """In-memory per-client sliding-window rate limiter with bounded storage."""

    def __init__(
        self,
        max_requests: int = 60,
        window_seconds: float = 60.0,
        max_clients: int = 10_000,
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_clients = max(1, max_clients)
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()

    def allow(self, key: str, now: float | None = None) -> bool:
        if self.max_requests <= 0:
            return True
        ts = time.monotonic() if now is None else now
        if key in self._hits:
            self._hits.move_to_end(key)
            q = self._hits[key]
        else:
            if len(self._hits) >= self.max_clients:
                self._hits.popitem(last=False)
            q = deque()
            self._hits[key] = q
        cutoff = ts - self.window_seconds
        while q and q[0] <= cutoff:
            q.popleft()
        if len(q) >= self.max_requests:
            return False
        q.append(ts)
        return True


def _render_prometheus_metrics(
    counts: dict[tuple[str, str, int], int],
    rate_limited: int,
) -> str:
    lines = [
        "# HELP rtfs_http_requests_total Total HTTP requests handled by rtfs API.",
        "# TYPE rtfs_http_requests_total counter",
    ]
    for (method, path, status), val in sorted(counts.items()):
        lines.append(
            f'rtfs_http_requests_total{{method="{method}",path="{path}",status="{status}"}} {val}'
        )
    lines.extend(
        [
            "# HELP rtfs_http_rate_limited_total Total requests rejected with HTTP 429.",
            "# TYPE rtfs_http_rate_limited_total counter",
            f"rtfs_http_rate_limited_total {rate_limited}",
        ]
    )
    return "\n".join(lines) + "\n"


_KNOWN_METRIC_PATHS = frozenset(
    {
        "/health",
        "/metrics",
        "/search",
        "/parse",
        "/stats",
        "/v2/parse",
        "/v2/convert",
        "/v2/diff",
        "/v2/identity/init",
        "/v2/identity/advance",
        "/v2/patch",
        "/v2/patch/apply",
    }
)


def _normalize_metric_path(path: str) -> str:
    return path if path in _KNOWN_METRIC_PATHS else "/other"


def create_app(
    cache_url: str | None = None,
    *,
    api_keys: set[str] | None = None,
    rate_limit: int | None = None,
    metrics_public: bool | None = None,
    max_concurrency: int = 32,
) -> Any:
    """Create a FastAPI application with optional API-key auth, rate limiting, and /metrics."""
    try:
        from fastapi import FastAPI, HTTPException, Query, Request
        from fastapi.responses import JSONResponse, PlainTextResponse
        from pydantic import BaseModel, Field
    except ImportError as exc:
        raise ImportError(
            "FastAPI is required for the HTTP API server. Install with: pip install 'pyrtfs[api]'"
        ) from exc

    configured_keys = (
        api_keys
        if api_keys is not None
        else _parse_api_keys(os.environ.get("RTFS_API_KEYS") or os.environ.get("API_KEYS"))
    )
    valid_keys = tuple(key.encode("utf-8") for key in configured_keys)
    rpm = rate_limit if rate_limit is not None else int(os.environ.get("RTFS_RATE_LIMIT", "60"))
    is_metrics_public = (
        metrics_public
        if metrics_public is not None
        else os.environ.get("RTFS_METRICS_PUBLIC", "true").lower() in {"1", "true", "yes"}
    )
    limiter = _SlidingWindowLimiter(max_requests=rpm, window_seconds=60.0)
    concurrency_sem = asyncio.Semaphore(max(1, max_concurrency))
    req_counts: dict[tuple[str, str, int], int] = defaultdict(int)
    rate_limited_count = 0

    @asynccontextmanager
    async def _lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
        fastapi_app.state.rtfs_client = RTFSClient(cache=cache_url)
        try:
            yield
        finally:
            await fastapi_app.state.rtfs_client.close()

    try:
        api_version = pkg_version("pyrtfs")
    except PackageNotFoundError:
        api_version = "0.0.0"

    app = FastAPI(title="rtfs API", version=api_version, lifespan=_lifespan)

    @app.middleware("http")
    async def _auth_rate_and_metrics(request: Request, call_next: Any) -> Any:
        nonlocal rate_limited_count
        path = request.url.path
        metric_path = _normalize_metric_path(path)
        public_paths = {"/health", "/metrics"} if is_metrics_public else {"/health"}
        if path not in public_paths:
            auth_header = request.headers.get("authorization", "")
            bearer = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else None
            provided_key = request.headers.get("x-api-key") or bearer
            key_index = _match_api_key(provided_key, valid_keys)
            if valid_keys and key_index is None:
                req_counts[(request.method, metric_path, 401)] += 1
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Invalid or missing API key"},
                )

            if key_index is not None:
                client_id = f"key:{key_index}"
            else:
                client_id = f"ip:{request.client.host if request.client else 'unknown'}"
            if not limiter.allow(client_id):
                rate_limited_count += 1
                req_counts[(request.method, metric_path, 429)] += 1
                return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded"})

        response = await call_next(request)
        req_counts[(request.method, metric_path, response.status_code)] += 1
        return response

    class ParseRequest(BaseModel):
        query_or_url: str = Field(..., min_length=1, max_length=2048)
        source: str = Field(default="all", max_length=64)
        allow_transcript: bool = False

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/metrics", response_class=PlainTextResponse)
    async def metrics() -> str:
        return _render_prometheus_metrics(req_counts, rate_limited_count)

    async def _get_client(request: Request) -> tuple[RTFSClient, bool]:
        shared = getattr(request.app.state, "rtfs_client", None)
        if shared is not None:
            return shared, False
        return RTFSClient(cache=cache_url), True

    # FastAPI needs evaluated annotations for Request and the models scoped to create_app.
    @app.get("/search")
    async def search(
        request: Request,
        q: str = Query(..., min_length=1, max_length=512),
        source: str = Query(default="all", max_length=64),
        allow_transcript: bool = False,
    ) -> list[dict[str, Any]]:
        async with concurrency_sem:
            client, owns = await _get_client(request)
            try:
                results = await client.search(q, source=source, allow_transcript=allow_transcript)
                return [r.model_dump() for r in results]
            except HTTPException:
                raise
            except Exception as exc:
                raise HTTPException(status_code=500, detail="Internal server error") from exc
            finally:
                if owns:
                    await client.close()

    @app.post("/parse")
    async def parse_script(request: Request, req: ParseRequest) -> dict[str, Any]:
        async with concurrency_sem:
            client, owns = await _get_client(request)
            try:
                doc = await client.get_document(
                    req.query_or_url,
                    source=req.source,
                    allow_transcript=req.allow_transcript,
                )
                return doc.model_dump()
            except LookupError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except HTTPException:
                raise
            except Exception as exc:
                raise HTTPException(status_code=500, detail="Internal server error") from exc
            finally:
                if owns:
                    await client.close()

    @app.get("/stats")
    async def stats(
        request: Request,
        query_or_url: str = Query(..., min_length=1, max_length=2048),
        source: str = Query(default="all", max_length=64),
    ) -> dict[str, Any]:
        async with concurrency_sem:
            client, owns = await _get_client(request)
            try:
                res = await client.stats(query_or_url, source=source)
                return asdict(res)
            except LookupError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except HTTPException:
                raise
            except Exception as exc:
                raise HTTPException(status_code=500, detail="Internal server error") from exc
            finally:
                if owns:
                    await client.close()

    class ParseV2Request(BaseModel):
        content: str = Field(..., min_length=1, max_length=2_000_000)
        content_type: str = Field(..., pattern="^(fountain|fdx|html|text)$")
        title: str = Field(default="Untitled", max_length=256)

    class ConvertV2Request(BaseModel):
        content: str = Field(..., min_length=1, max_length=2_000_000)
        content_type: str = Field(..., pattern="^(fountain|fdx|html|text)$")
        target_format: str = Field(..., pattern="^(json|fountain|fdx|txt)$")
        strict: bool = False
        title: str = Field(default="Untitled", max_length=256)

    @app.post("/v2/parse")
    async def parse_script_v2(req: ParseV2Request) -> dict[str, Any]:
        from rtfs.core.aggregator import ScriptAggregator
        from rtfs.core.models import RawScript, ScriptMetadata

        async with concurrency_sem:
            agg = ScriptAggregator(cache="none://", providers={})
            try:
                raw = RawScript(
                    content=req.content,
                    content_type=req.content_type,  # type: ignore[arg-type]
                    metadata=ScriptMetadata(
                        title=req.title,
                        media_type="movie",
                        source="api",
                        format="transcript" if req.content_type == "text" else "screenplay",
                        url="",
                    ),
                )
                p_res = agg.parse_raw_v2(raw)
                return p_res.model_dump(mode="json")
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            finally:
                await agg.close()

    @app.post("/v2/convert")
    async def convert_script_v2(req: ConvertV2Request) -> dict[str, Any]:
        from rtfs.core.aggregator import ScriptAggregator
        from rtfs.core.models import RawScript, ScriptMetadata
        from rtfs.exporters.v2 import (
            StrictExportError,
            export_fdx_v2,
            export_fountain_v2,
            export_json_v2,
            export_txt_v2,
        )

        async with concurrency_sem:
            agg = ScriptAggregator(cache="none://", providers={})
            try:
                raw = RawScript(
                    content=req.content,
                    content_type=req.content_type,  # type: ignore[arg-type]
                    metadata=ScriptMetadata(
                        title=req.title,
                        media_type="movie",
                        source="api",
                        format="transcript" if req.content_type == "text" else "screenplay",
                        url="",
                    ),
                )
                p_res = agg.parse_raw_v2(raw)
                if req.target_format == "json":
                    exp = export_json_v2(p_res.document)
                elif req.target_format == "fountain":
                    exp = export_fountain_v2(p_res.document, strict=req.strict)
                elif req.target_format == "fdx":
                    exp = export_fdx_v2(p_res.document, strict=req.strict)
                else:
                    exp = export_txt_v2(p_res.document, strict=req.strict)
                return exp.model_dump(mode="json")
            except StrictExportError as exc:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "error": str(exc),
                        "losses": [loss.model_dump(mode="json") for loss in exc.losses],
                    },
                ) from exc
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            finally:
                await agg.close()

    # Semantic revision (Milestone 19D). Documents are AST v2 JSON objects (for example the
    # "document" field of /v2/parse); snapshots and patches are the JSON these endpoints return.
    JsonObject = dict[str, Any]

    class DiffV2Request(BaseModel):
        before: JsonObject
        after: JsonObject
        before_snapshot: JsonObject | None = None
        after_snapshot: JsonObject | None = None

    class IdentityInitRequest(BaseModel):
        document: JsonObject
        lineage_id: str = Field(..., min_length=1, max_length=128)
        revision_id: str = Field(..., min_length=1, max_length=128)

    class IdentityAdvanceRequest(BaseModel):
        snapshot: JsonObject
        before: JsonObject
        after: JsonObject
        revision_id: str = Field(..., min_length=1, max_length=128)
        decisions: list[JsonObject] | None = None

    class PatchCompileRequest(BaseModel):
        before: JsonObject
        after: JsonObject
        before_snapshot: JsonObject
        after_snapshot: JsonObject

    class PatchApplyRequest(BaseModel):
        patch: JsonObject
        document: JsonObject
        snapshot: JsonObject
        target_format: str = Field(default="json", pattern="^(json|fountain|fdx|txt)$")
        strict: bool = False

    async def _revision(call: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
        from rtfs.core.revision.pipeline import error_payload

        async with concurrency_sem:
            try:
                result: dict[str, Any] = await asyncio.to_thread(call, *args, **kwargs)
                return result
            except ValueError as exc:
                detail = error_payload(exc)
                status = 409 if detail["status"] == "conflict" else 422
                raise HTTPException(status_code=status, detail=detail) from exc

    @app.post("/v2/diff")
    async def diff_v2(req: DiffV2Request) -> dict[str, Any]:
        from rtfs.core.revision import pipeline

        return await _revision(
            pipeline.diff,
            req.before,
            req.after,
            before_snapshot=req.before_snapshot,
            after_snapshot=req.after_snapshot,
        )

    @app.post("/v2/identity/init")
    async def identity_init_v2(req: IdentityInitRequest) -> dict[str, Any]:
        from rtfs.core.revision import pipeline

        return await _revision(
            pipeline.init_identity,
            req.document,
            lineage_id=req.lineage_id,
            revision_id=req.revision_id,
        )

    @app.post("/v2/identity/advance")
    async def identity_advance_v2(req: IdentityAdvanceRequest) -> dict[str, Any]:
        from rtfs.core.revision import pipeline

        return await _revision(
            pipeline.advance_identity,
            req.snapshot,
            req.before,
            req.after,
            revision_id=req.revision_id,
            decisions=req.decisions,
        )

    @app.post("/v2/patch")
    async def compile_patch_v2(req: PatchCompileRequest) -> dict[str, Any]:
        from rtfs.core.revision import pipeline

        return await _revision(
            pipeline.compile_patch,
            req.before,
            req.after,
            before_snapshot=req.before_snapshot,
            after_snapshot=req.after_snapshot,
        )

    @app.post("/v2/patch/apply")
    async def apply_patch_v2(req: PatchApplyRequest) -> dict[str, Any]:
        from rtfs.core.revision import pipeline

        return await _revision(
            pipeline.apply_patch,
            req.patch,
            req.document,
            snapshot=req.snapshot,
            target_format=req.target_format,
            strict=req.strict,
        )

    return app
