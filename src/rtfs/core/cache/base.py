from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from typing import Protocol, runtime_checkable
from urllib.parse import urlparse, urlunparse

from rtfs.core.models import RawScript, SearchResult


@dataclass(frozen=True)
class CacheInfo:
    """Inspection summary for a cache backend."""

    backend: str
    location: str | None = None
    entries: int | None = None
    size_bytes: int | None = None


@runtime_checkable
class CacheBackend(Protocol):
    async def get(self, key: str) -> bytes | None: ...

    async def set(self, key: str, value: bytes, ttl: int | None = None) -> None: ...

    async def delete(self, key: str) -> None: ...

    async def clear(self) -> None: ...

    async def info(self) -> CacheInfo: ...

    async def close(self) -> None: ...


AST_SCHEMA_VERSION = "v1"


def canonicalize_url(url: str) -> str:
    """Normalize scheme/host to lowercase while preserving case-sensitive path and query."""
    parsed = urlparse(url.strip())
    if not parsed.scheme or not parsed.netloc:
        return url.strip()
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path,
            parsed.params,
            parsed.query,
            "",
        )
    )


def make_cache_key(namespace: str, identifier: str) -> str:
    digest = hashlib.sha256(identifier.encode("utf-8")).hexdigest()
    return f"{namespace}:{digest}"


def make_ast_cache_key(
    source: str,
    ref: str,
    *,
    schema_version: str = AST_SCHEMA_VERSION,
    parser_version: str = "1",
) -> str:
    """Build a versioned AST cache key preserving URL path/query case."""
    stripped = ref.strip()
    normalized_ref = (
        canonicalize_url(stripped)
        if stripped.startswith(("http://", "https://"))
        else stripped.lower()
    )
    return make_cache_key(f"ast:{schema_version}:p{parser_version}:{source}", normalized_ref)


def encode_search_results(results: list[SearchResult]) -> bytes:
    payload = [r.model_dump(mode="json") for r in results]
    return json.dumps(payload).encode("utf-8")


def decode_search_results(data: bytes) -> list[SearchResult]:
    payload = json.loads(data.decode("utf-8"))
    return [SearchResult.model_validate(item) for item in payload]


def encode_raw_script(raw: RawScript) -> bytes:
    is_bytes = isinstance(raw.content, bytes)
    content_str = (
        base64.b64encode(raw.content).decode("ascii")
        if isinstance(raw.content, bytes)
        else str(raw.content)
    )
    envelope = {
        "is_bytes": is_bytes,
        "content": content_str,
        "content_type": raw.content_type,
        "metadata": raw.metadata.model_dump(mode="json"),
    }
    return json.dumps(envelope).encode("utf-8")


def decode_raw_script(data: bytes) -> RawScript:
    envelope = json.loads(data.decode("utf-8"))
    content: bytes | str = (
        base64.b64decode(envelope["content"].encode("ascii"))
        if envelope["is_bytes"]
        else envelope["content"]
    )
    return RawScript.model_validate(
        {
            "content": content,
            "content_type": envelope["content_type"],
            "metadata": envelope["metadata"],
        }
    )
