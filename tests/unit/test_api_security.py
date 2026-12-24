from __future__ import annotations

import pytest

from rtfs.api.server import (
    _render_prometheus_metrics,
    _SlidingWindowLimiter,
    create_app,
)
from rtfs.core.api_keys import match_api_key, parse_api_keys


def test_parse_and_verify_api_keys() -> None:
    keys = parse_api_keys("key-1, key-2 , ")
    assert keys == {"key-1", "key-2"}
    assert match_api_key("key-1", (b"key-1", b"key-2")) == 0
    assert match_api_key("wrong", (b"key-1",)) is None
    assert match_api_key(None, (b"key-1",)) is None


def test_authenticated_rate_limit_is_per_key_across_header_types() -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    app = create_app(cache_url="none://", api_keys={"key-1", "key-2"}, rate_limit=1)
    with TestClient(app) as client:
        assert client.get("/docs", headers={"X-API-Key": "invalid"}).status_code == 401
        assert client.get("/docs", headers={"X-API-Key": "key-1"}).status_code == 200
        assert client.get("/docs", headers={"Authorization": "Bearer key-1"}).status_code == 429
        assert client.get("/docs", headers={"Authorization": "Bearer key-2"}).status_code == 200


def test_sliding_window_limiter_enforces_quota() -> None:
    limiter = _SlidingWindowLimiter(max_requests=2, window_seconds=60.0)
    assert limiter.allow("1.2.3.4", now=100.0) is True
    assert limiter.allow("1.2.3.4", now=101.0) is True
    assert limiter.allow("1.2.3.4", now=102.0) is False
    # Different client is unaffected
    assert limiter.allow("5.6.7.8", now=102.0) is True
    # Window expires
    assert limiter.allow("1.2.3.4", now=161.0) is True


def test_render_prometheus_metrics_format() -> None:
    text = _render_prometheus_metrics({("GET", "/health", 200): 3}, rate_limited=1)
    assert "# TYPE rtfs_http_requests_total counter" in text
    assert 'rtfs_http_requests_total{method="GET",path="/health",status="200"} 3' in text
    assert "rtfs_http_rate_limited_total 1" in text


def test_api_security_edge_cases() -> None:
    assert parse_api_keys(None) == set()
    unlimited = _SlidingWindowLimiter(max_requests=0)
    assert unlimited.allow("1.2.3.4") is True
