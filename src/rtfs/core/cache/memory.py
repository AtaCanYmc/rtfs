from __future__ import annotations

import time
from collections import OrderedDict
from dataclasses import dataclass

from rtfs.core.cache.base import CacheInfo


@dataclass
class CacheMetrics:
    """Observable hit/miss/eviction/latency/error counters for cache backends."""

    hits: int = 0
    misses: int = 0
    evictions: int = 0
    errors: int = 0
    total_get_ms: float = 0.0
    total_set_ms: float = 0.0

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return self.hits / total if total else 0.0


class MemoryCacheBackend:
    """Bounded in-memory bytes cache with LRU eviction, byte budget, and monotonic TTL."""

    def __init__(
        self,
        default_ttl: int | None = None,
        *,
        max_entries: int = 1024,
        max_bytes: int = 64 * 1024 * 1024,
    ) -> None:
        self.default_ttl = default_ttl
        self.max_entries = max(1, max_entries)
        self.max_bytes = max(1, max_bytes)
        self._store: OrderedDict[str, tuple[bytes, float | None]] = OrderedDict()
        self._current_bytes = 0
        self.metrics = CacheMetrics()

    def _delete_entry(self, key: str) -> None:
        entry = self._store.pop(key, None)
        if entry is not None:
            self._current_bytes -= len(entry[0])

    def _prune_expired(self) -> None:
        now = time.monotonic()
        expired = [
            key
            for key, (_, expires_at) in self._store.items()
            if expires_at is not None and now >= expires_at
        ]
        for key in expired:
            self._delete_entry(key)

    async def get(self, key: str) -> bytes | None:
        t0 = time.perf_counter()
        entry = self._store.get(key)
        if entry is None:
            self.metrics.misses += 1
            self.metrics.total_get_ms += (time.perf_counter() - t0) * 1000.0
            return None
        value, expires_at = entry
        if expires_at is not None and time.monotonic() >= expires_at:
            self._delete_entry(key)
            self.metrics.misses += 1
            self.metrics.total_get_ms += (time.perf_counter() - t0) * 1000.0
            return None
        self._store.move_to_end(key)
        self.metrics.hits += 1
        self.metrics.total_get_ms += (time.perf_counter() - t0) * 1000.0
        return value

    async def set(self, key: str, value: bytes, ttl: int | None = None) -> None:
        t0 = time.perf_counter()
        if len(value) > self.max_bytes:
            self.metrics.total_set_ms += (time.perf_counter() - t0) * 1000.0
            return
        effective_ttl = self.default_ttl if ttl is None else ttl
        expires_at = time.monotonic() + effective_ttl if effective_ttl is not None else None
        if key in self._store:
            self._delete_entry(key)
        self._store[key] = (value, expires_at)
        self._current_bytes += len(value)
        while len(self._store) > self.max_entries or self._current_bytes > self.max_bytes:
            _, (evicted_val, _) = self._store.popitem(last=False)
            self._current_bytes -= len(evicted_val)
            self.metrics.evictions += 1
        self.metrics.total_set_ms += (time.perf_counter() - t0) * 1000.0

    async def delete(self, key: str) -> None:
        self._delete_entry(key)

    async def clear(self) -> None:
        self._store.clear()
        self._current_bytes = 0

    async def info(self) -> CacheInfo:
        self._prune_expired()
        return CacheInfo(
            backend="memory",
            location=None,
            entries=len(self._store),
            size_bytes=self._current_bytes,
        )

    async def close(self) -> None:
        await self.clear()
