from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any

from pydantic import BaseModel, ConfigDict

from rtfs.providers.base import BaseProvider


class ProviderIndexEntry(BaseModel):
    model_config = ConfigDict(strict=True)

    name: str
    package: str
    entry_point: str
    format: str
    homepage: str
    sha256: str


class CommunityProviderIndex(BaseModel):
    model_config = ConfigDict(strict=True)

    schema_version: str = "1.0"
    providers: list[ProviderIndexEntry]
    signature_sha256: str


def sign_index_payload(providers: list[ProviderIndexEntry]) -> str:
    """Compute a deterministic canonical SHA-256 signature for provider entries."""
    canonical = json.dumps(
        [p.model_dump(mode="json") for p in providers],
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def verify_provider_index(index: CommunityProviderIndex) -> bool:
    """Verify the community provider index signature in constant time."""
    expected = sign_index_payload(index.providers)
    return hmac.compare_digest(index.signature_sha256, expected)


async def probe_provider_health(
    provider: BaseProvider,
    sample_query: str = "Matrix",
) -> dict[str, Any]:
    """Run a non-destructive health probe against a provider's search method."""
    t0 = time.perf_counter()
    try:
        results = await provider.search(sample_query)
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        return {
            "name": provider.name,
            "ok": True,
            "result_count": len(results),
            "latency_ms": latency_ms,
            "error": None,
        }
    except Exception as exc:
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        return {
            "name": provider.name,
            "ok": False,
            "result_count": 0,
            "latency_ms": latency_ms,
            "error": str(exc),
        }
