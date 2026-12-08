from __future__ import annotations

import asyncio
import resource
import time

from rtfs.core.cache import MemoryCacheBackend
from rtfs.core.cache.base import make_ast_cache_key
from rtfs.core.models import RawScript, ScriptMetadata
from rtfs.parsers.fountain import FountainParser


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, int(round((p / 100.0) * (len(sorted_vals) - 1))))
    return sorted_vals[idx]


def _make_fountain_pages(pages: int) -> str:
    scene_block = (
        "INT. OFFICE - DAY\n\n"
        "ALICE walks across the room and checks the server logs.\n\n"
        "ALICE\nWe need to bound the cache before it OOMs.\n\n"
        "BOB\nAgreed. Let's ship LRU eviction.\n\n"
    )
    return scene_block * max(1, pages * 2)


async def _run_benchmarks() -> None:
    parser = FountainParser()
    print("=== Multi-Page Fountain Parse Benchmark ===")
    for pages in (1, 10, 50, 120, 300):
        payload = _make_fountain_pages(pages)
        raw = RawScript(
            content=payload,
            content_type="fountain",
            source_url=f"https://example.com/{pages}.fountain",
            metadata=ScriptMetadata(
                title=f"Doc-{pages}", source="bench", url="https://example.com"
            ),
        )
        latencies: list[float] = []
        iters = 5 if pages >= 120 else 15
        for _ in range(iters):
            t0 = time.perf_counter()
            doc = parser.parse(raw)
            latencies.append((time.perf_counter() - t0) * 1000.0)
        latencies.sort()
        print(
            f"  {pages:3d} pages ({len(doc.scenes):3d} scenes): "
            f"p50={_percentile(latencies, 50):.2f}ms "
            f"p95={_percentile(latencies, 95):.2f}ms "
            f"p99={_percentile(latencies, 99):.2f}ms"
        )

    print("=== Cold vs Warm Cache & Concurrent Hit Rate ===")
    cache = MemoryCacheBackend(default_ttl=60, max_entries=64, max_bytes=8 * 1024 * 1024)
    key = make_ast_cache_key("bench", "https://example.com/Script?v=1")
    sample_doc = parser.parse(
        RawScript(
            content=_make_fountain_pages(10),
            content_type="fountain",
            source_url="https://example.com/Script?v=1",
            metadata=ScriptMetadata(title="Warm", source="bench", url="https://example.com"),
        )
    )
    encoded = sample_doc.model_dump_json().encode("utf-8")

    t0 = time.perf_counter()
    miss = await cache.get(key)
    cold_ms = (time.perf_counter() - t0) * 1000.0
    assert miss is None
    await cache.set(key, encoded)

    warm_latencies: list[float] = []
    for _ in range(100):
        t0 = time.perf_counter()
        hit = await cache.get(key)
        warm_latencies.append((time.perf_counter() - t0) * 1000.0)
        assert hit is not None
    warm_latencies.sort()

    # Event-loop responsiveness check during concurrent cache reads
    loop_lags: list[float] = []

    async def _probe_loop() -> None:
        for _ in range(10):
            s = time.perf_counter()
            await asyncio.sleep(0.001)
            loop_lags.append(((time.perf_counter() - s) - 0.001) * 1000.0)

    await asyncio.gather(_probe_loop(), *(cache.get(key) for _ in range(50)))
    max_lag_ms = max(loop_lags) if loop_lags else 0.0
    rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(
        f"  cold_get={cold_ms:.4f}ms, warm_p50={_percentile(warm_latencies, 50):.4f}ms, "
        f"warm_p95={_percentile(warm_latencies, 95):.4f}ms, "
        f"hit_rate={cache.metrics.hit_rate:.2%}, max_loop_lag={max_lag_ms:.2f}ms, "
        f"peak_rss={rss_kb}"
    )
    await cache.close()


if __name__ == "__main__":
    asyncio.run(_run_benchmarks())
