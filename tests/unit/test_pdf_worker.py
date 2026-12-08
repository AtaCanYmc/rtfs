from __future__ import annotations

import asyncio
import time

import pymupdf
import pytest

from rtfs.core.aggregator import ScriptAggregator
from rtfs.core.exceptions import ParseError, ResourceLimitError
from rtfs.core.models import RawScript, ScriptMetadata, SearchResult
from rtfs.mcp.service import MCPService
from rtfs.parsers.pdf.worker import PdfWorkerManager
from rtfs.providers.base import BaseProvider


def _slow_worker(raw_path: str, out_path: str, err_path: str) -> None:
    time.sleep(5.0)


def _crashing_worker(raw_path: str, out_path: str, err_path: str) -> None:
    raise SystemExit(137)


def _make_sample_pdf_raw() -> RawScript:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "INT. ISOLATED LAB - DAY")
    page.insert_text((72, 130), "Alice tests the worker process.")
    pdf_bytes = doc.tobytes()
    doc.close()
    return RawScript(
        content=pdf_bytes,
        content_type="pdf",
        source_url="https://example.com/worker.pdf",
        metadata=ScriptMetadata(title="Worker", source="pdf", url="https://example.com/worker.pdf"),
    )


@pytest.mark.asyncio
async def test_pdf_worker_parses_valid_pdf_in_isolated_process() -> None:
    raw = _make_sample_pdf_raw()
    mgr = PdfWorkerManager(max_workers=1, timeout=15.0)
    try:
        doc = await mgr.parse(raw)
        assert len(doc.scenes) == 1
        assert "ISOLATED LAB" in doc.scenes[0].heading
        assert len(mgr._active_procs) == 0
    finally:
        await mgr.close()


@pytest.mark.asyncio
async def test_pdf_worker_timeout_terminates_process() -> None:
    raw = _make_sample_pdf_raw()
    mgr = PdfWorkerManager(max_workers=1, timeout=0.2, worker_target=_slow_worker)
    try:
        with pytest.raises(ResourceLimitError, match="timed out"):
            await mgr.parse(raw)
        assert len(mgr._active_procs) == 0
    finally:
        await mgr.close()


@pytest.mark.asyncio
async def test_pdf_worker_crash_reports_parse_error_and_recovers() -> None:
    raw = _make_sample_pdf_raw()
    crash_mgr = PdfWorkerManager(max_workers=1, timeout=5.0, worker_target=_crashing_worker)
    try:
        with pytest.raises(ParseError, match="Isolated PDF worker failed"):
            await crash_mgr.parse(raw)
    finally:
        await crash_mgr.close()

    good_mgr = PdfWorkerManager(max_workers=1, timeout=15.0)
    try:
        doc = await good_mgr.parse(raw)
        assert len(doc.scenes) == 1
    finally:
        await good_mgr.close()


@pytest.mark.asyncio
async def test_pdf_worker_cancellation_and_queue_saturation() -> None:
    raw = _make_sample_pdf_raw()
    mgr = PdfWorkerManager(max_workers=1, max_pending=1, timeout=5.0, worker_target=_slow_worker)
    try:
        t1 = asyncio.create_task(mgr.parse(raw))
        await asyncio.sleep(0.05)
        with pytest.raises(ResourceLimitError, match="saturated"):
            await mgr.parse(raw)
        t1.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t1
        assert len(mgr._active_procs) == 0
    finally:
        await mgr.close()


@pytest.mark.asyncio
async def test_mcp_pagination_unicode_and_out_of_range() -> None:
    class _UnicodeProvider(BaseProvider):
        name = "imsdb"

        def __init__(self) -> None:
            pass

        async def search(self, query: str) -> list[SearchResult]:
            return [SearchResult(title="Uni", url="https://imsdb.com/Uni", source="imsdb")]

        async def fetch_raw(self, result: SearchResult) -> RawScript:
            content = "İÇ. İSTANBUL - GECE\n\nALİ\nMerhaba dünya 東京 🎬\n"
            return RawScript(
                content=content,
                content_type="fountain",
                source_url=result.url,
                metadata=ScriptMetadata(title="Uni", source="imsdb", url=result.url),
            )

    agg = ScriptAggregator(cache="memory://", providers={"imsdb": _UnicodeProvider()})
    svc = MCPService(aggregator=agg, read_only=True)
    try:
        # Out of range returns empty gracefully
        empty = await svc.get_scenes_paginated("Uni", start_scene=99, page_size=5)
        assert empty["has_more"] is False
        assert empty["next_cursor"] is None

        # Single scene exceeding tiny max_bytes raises ResourceLimitError (no silent truncation)
        with pytest.raises(ResourceLimitError):
            await svc.get_scenes_paginated("Uni", start_scene=1, format="fountain", max_bytes=10)
    finally:
        await svc.close()
        await agg.close()


@pytest.mark.asyncio
async def test_pdf_worker_close_rejects_queued_and_future_requests() -> None:
    raw = _make_sample_pdf_raw()
    mgr = PdfWorkerManager(max_workers=1, max_pending=4, timeout=5.0, worker_target=_slow_worker)
    t_active = asyncio.create_task(mgr.parse(raw))
    await asyncio.sleep(0.05)
    t_queued = asyncio.create_task(mgr.parse(raw))
    await asyncio.sleep(0.02)

    await mgr.close()
    await mgr.close()  # idempotent

    for task in (t_active, t_queued):
        with pytest.raises((RuntimeError, ParseError, asyncio.CancelledError)):
            await task

    with pytest.raises(RuntimeError, match="closed"):
        await mgr.parse(raw)
    assert len(mgr._active_procs) == 0


@pytest.mark.asyncio
async def test_same_pdf_worker_manager_recovers_after_crash() -> None:
    raw = _make_sample_pdf_raw()
    mgr = PdfWorkerManager(max_workers=1, timeout=15.0, worker_target=_crashing_worker)
    try:
        with pytest.raises(ParseError):
            await mgr.parse(raw)
        # Switch target back to real worker on the SAME manager instance
        from rtfs.parsers.pdf.worker import _pdf_worker_main

        mgr._worker_target = _pdf_worker_main
        doc = await mgr.parse(raw)
        assert len(doc.scenes) == 1
    finally:
        await mgr.close()


@pytest.mark.asyncio
async def test_mcp_pagination_json_contract_and_empty_fdx() -> None:
    class _ContractProvider(BaseProvider):
        name = "imsdb"

        def __init__(self) -> None:
            pass

        async def search(self, query: str) -> list[SearchResult]:
            return [SearchResult(title="C", url="https://imsdb.com/C", source="imsdb")]

        async def fetch_raw(self, result: SearchResult) -> RawScript:
            return RawScript(
                content="INT. A - DAY\n\nALICE\nHi.\n\nEXT. B - NIGHT\n\nBOB\nBye.\n",
                content_type="fountain",
                source_url=result.url,
                metadata=ScriptMetadata(title="C", source="imsdb", url=result.url),
            )

    agg = ScriptAggregator(cache="memory://", providers={"imsdb": _ContractProvider()})
    svc = MCPService(aggregator=agg, read_only=True)
    try:
        page = await svc.get_scenes_paginated("C", start_scene=1, page_size=1, format="json")
        content = page["content"]
        assert "metadata" in content
        assert content["start_scene"] == 1
        assert content["end_scene"] == 1
        assert content["total_scenes_in_script"] == 2
        assert len(content["scenes"]) == 1

        empty_fdx = await svc.get_scenes_paginated("C", start_scene=99, page_size=1, format="fdx")
        assert isinstance(empty_fdx["content"], str)
        assert empty_fdx["content"].strip().endswith("</FinalDraft>")
    finally:
        await svc.close()
        await agg.close()
