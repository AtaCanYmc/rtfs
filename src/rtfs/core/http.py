from __future__ import annotations

import asyncio
import ssl
import time
from collections import defaultdict
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urljoin, urlparse

import httpcore
import httpx

from rtfs.core.network import (
    BLOCKED_HOST_SUFFIXES,
    BLOCKED_HOSTNAMES,
    AddrInfoEntry,
    DnsResolver,
    PinnedAsyncHTTPTransport,
    PinnedAsyncNetworkBackend,
    host_matches,
    is_public_ip,
    validate_public_http_url,
)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/pdf,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

MAX_RESPONSE_BYTES = 50 * 1024 * 1024  # 50 MB ceiling for PDF/HTML payloads

__all__ = [
    "AddrInfoEntry",
    "BLOCKED_HOSTNAMES",
    "BLOCKED_HOST_SUFFIXES",
    "DEFAULT_HEADERS",
    "DnsResolver",
    "HttpClient",
    "MAX_RESPONSE_BYTES",
    "PinnedAsyncHTTPTransport",
    "PinnedAsyncNetworkBackend",
    "host_matches",
    "is_public_ip",
    "validate_public_http_url",
]


class HttpClient:
    """Async HTTP client with SSRF guards, size limits, rate-limiting, and backoff retries."""

    def __init__(
        self,
        timeout: float = 20.0,
        max_retries: int = 3,
        min_interval: float = 0.25,
        backoff_base: float = 0.5,
        max_redirects: int = 5,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
        resolver: DnsResolver | None = None,
        network_backend: httpcore.AsyncNetworkBackend | None = None,
        verify: ssl.SSLContext | str | bool = True,
    ) -> None:
        self.timeout = timeout
        self.max_retries = max_retries
        self.min_interval = min_interval
        self.backoff_base = backoff_base
        self.max_redirects = max_redirects
        self.max_response_bytes = max_response_bytes
        self._resolver = resolver
        self._network_backend = network_backend
        self._verify = verify
        self._client: httpx.AsyncClient | None = None
        self._host_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._last_request: dict[str, float] = defaultdict(float)

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            transport = PinnedAsyncHTTPTransport(
                resolver=self._resolver,
                inner_backend=self._network_backend,
                verify=self._verify,
                trust_env=False,
            )
            self._client = httpx.AsyncClient(
                headers=DEFAULT_HEADERS,
                timeout=httpx.Timeout(self.timeout),
                follow_redirects=False,
                trust_env=False,
                transport=transport,
            )
        return self._client

    async def _throttle(self, url: str) -> None:
        host = urlparse(url).netloc
        # ponytail: per-host lock serializes same-host requests; fine for 4 providers.
        async with self._host_locks[host]:
            elapsed = time.monotonic() - self._last_request[host]
            if elapsed < self.min_interval:
                await asyncio.sleep(self.min_interval - elapsed)
            self._last_request[host] = time.monotonic()

    def _parse_retry_after(self, response: httpx.Response, attempt: int) -> float:
        default_delay = float(min(self.backoff_base * (2**attempt), 30.0))
        raw = response.headers.get("retry-after")
        if not raw:
            return default_delay
        stripped = raw.strip()
        if stripped.isdigit():
            return min(float(int(stripped)), 30.0)
        try:
            dt = parsedate_to_datetime(stripped)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            delta = (dt - datetime.now(UTC)).total_seconds()
            return max(0.0, min(delta, 30.0))
        except (TypeError, ValueError):
            return default_delay

    async def _read_bounded_response(self, response: httpx.Response) -> httpx.Response:
        content_len = response.headers.get("content-length")
        if content_len and content_len.strip().isdigit():
            if int(content_len.strip()) > self.max_response_bytes:
                raise ValueError(
                    f"Response Content-Length ({content_len}) exceeds limit "
                    f"({self.max_response_bytes})"
                )

        buf = bytearray()
        async for chunk in response.aiter_bytes():
            buf.extend(chunk)
            if len(buf) > self.max_response_bytes:
                raise ValueError(
                    f"Response payload ({len(buf)} bytes) exceeds limit ({self.max_response_bytes})"
                )

        return httpx.Response(
            status_code=response.status_code,
            headers=response.headers,
            content=bytes(buf),
            request=response.request,
        )

    async def request(self, method: str, url: str, **kwargs: object) -> httpx.Response:
        validate_public_http_url(url)
        client = await self._get_client()
        overall_timeout = max(self.timeout * max(1, self.max_retries), self.timeout + 0.05)
        try:
            async with asyncio.timeout(overall_timeout):
                return await self._request_with_retries(
                    client, method, url, overall_timeout, **kwargs
                )
        except TimeoutError as exc:
            raise httpx.TimeoutException(f"Overall request deadline exceeded for '{url}'") from exc

    async def _request_with_retries(
        self,
        client: httpx.AsyncClient,
        method: str,
        url: str,
        overall_timeout: float,
        **kwargs: object,
    ) -> httpx.Response:
        last_exc: Exception | None = None
        deadline = time.monotonic() + overall_timeout

        for attempt in range(self.max_retries):
            current_url = url
            current_method = method
            current_kwargs: dict[str, Any] = dict(kwargs)
            try:
                for _hop in range(self.max_redirects + 1):
                    if time.monotonic() >= deadline:
                        raise httpx.TimeoutException(
                            f"Overall request deadline exceeded for '{url}'"
                        )
                    validate_public_http_url(current_url)
                    await self._throttle(current_url)

                    if isinstance(client, httpx.AsyncClient):
                        async with client.stream(
                            current_method, current_url, **current_kwargs
                        ) as response:
                            if response.status_code in {301, 302, 303, 307, 308}:
                                location = response.headers.get("location")
                                if not location:
                                    return await self._read_bounded_response(response)
                                current_url = validate_public_http_url(
                                    urljoin(current_url, location)
                                )
                                if (
                                    response.status_code in {301, 302, 303}
                                    and current_method == "POST"
                                ):
                                    current_method = "GET"
                                    current_kwargs.pop("data", None)
                                    current_kwargs.pop("content", None)
                                continue

                            if response.status_code in {429, 500, 502, 503, 504}:
                                if attempt < self.max_retries - 1:
                                    delay = self._parse_retry_after(response, attempt)
                                    remaining = deadline - time.monotonic()
                                    if remaining <= 0:
                                        raise httpx.TimeoutException(
                                            f"Overall request deadline exceeded for '{url}'"
                                        )
                                    await asyncio.sleep(min(delay, remaining))
                                    break
                                response.raise_for_status()

                            response.raise_for_status()
                            return await self._read_bounded_response(response)
                    else:
                        response = await client.request(
                            current_method, current_url, **current_kwargs
                        )
                        if response.status_code in {301, 302, 303, 307, 308}:
                            location = response.headers.get("location")
                            if not location:
                                return await self._read_bounded_response(response)
                            current_url = validate_public_http_url(urljoin(current_url, location))
                            if response.status_code in {301, 302, 303} and current_method == "POST":
                                current_method = "GET"
                                current_kwargs.pop("data", None)
                                current_kwargs.pop("content", None)
                            continue

                        if response.status_code in {429, 500, 502, 503, 504}:
                            if attempt < self.max_retries - 1:
                                delay = self._parse_retry_after(response, attempt)
                                remaining = deadline - time.monotonic()
                                if remaining <= 0:
                                    raise httpx.TimeoutException(
                                        f"Overall request deadline exceeded for '{url}'"
                                    )
                                await asyncio.sleep(min(delay, remaining))
                                break
                            response.raise_for_status()

                        response.raise_for_status()
                        return await self._read_bounded_response(response)
                else:
                    raise httpx.TooManyRedirects(
                        f"Exceeded max_redirects ({self.max_redirects}) for '{url}'"
                    )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                if attempt < self.max_retries - 1:
                    delay = min(self.backoff_base * (2**attempt), 30.0)
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise
                    await asyncio.sleep(min(delay, remaining))

        assert last_exc is not None
        raise last_exc

    async def get_text(self, url: str, **kwargs: object) -> str:
        resp = await self.request("GET", url, **kwargs)
        return resp.text

    async def get_bytes(self, url: str, **kwargs: object) -> bytes:
        resp = await self.request("GET", url, **kwargs)
        return resp.content

    async def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()

    async def __aenter__(self) -> HttpClient:
        await self._get_client()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()
