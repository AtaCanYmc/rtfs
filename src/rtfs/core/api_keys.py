"""API key rules shared by the HTTP API and the MCP HTTP transports."""

from __future__ import annotations

import hmac
import os


def parse_api_keys(raw: str | None) -> set[str]:
    if not raw:
        return set()
    return {k.strip() for k in raw.split(",") if k.strip()}


def api_keys_from_env() -> set[str]:
    """Keys from ``RTFS_API_KEYS``, or its fallback ``API_KEYS``. Empty means no authentication."""
    return parse_api_keys(os.environ.get("RTFS_API_KEYS") or os.environ.get("API_KEYS"))


def request_credential(x_api_key: str | None, authorization: str | None) -> str | None:
    """The key a request presents: ``X-API-Key`` first, then ``Authorization: Bearer``."""
    header = authorization or ""
    bearer = header[7:].strip() if header.lower().startswith("bearer ") else None
    return x_api_key or bearer


def match_api_key(provided: str | None, valid_keys: tuple[bytes, ...]) -> int | None:
    """Index of the matching key, compared in constant time."""
    if not provided:
        return None
    credential = provided.encode("utf-8")
    for index, key in enumerate(valid_keys):
        if hmac.compare_digest(credential, key):
            return index
    return None
