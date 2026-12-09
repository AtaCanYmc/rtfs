from __future__ import annotations

import pymupdf
import pytest

from rtfs.benchmark import run_benchmark
from rtfs.core.aggregator import ScriptAggregator
from rtfs.core.models import RawScript, ScriptMetadata, SearchResult
from rtfs.core.models_v2 import (
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
    SourceSpan,
    validate_ast_v2,
)
from rtfs.providers.base import BaseProvider


@pytest.mark.asyncio
async def test_aggregator_fetch_and_parse_v2_uses_isolated_pdf_worker() -> None:
    pdf = pymupdf.open()
    pg = pdf.new_page()
    pg.insert_text((72, 100), "INT. WORKER - DAY")
    pg.insert_text((72, 130), "Isolated parse.")
    pdf_bytes = pdf.tobytes()
    pdf.close()

    class _PdfProvider(BaseProvider):
        name = "scriptslug"

        def __init__(self) -> None:
            pass

        async def search(self, query: str) -> list[SearchResult]:
            return [
                SearchResult(title="W", url="https://scriptslug.com/w.pdf", source="scriptslug")
            ]

        async def fetch_raw(self, result: SearchResult) -> RawScript:
            return RawScript(
                content=pdf_bytes,
                content_type="pdf",
                metadata=ScriptMetadata(title="W", source="scriptslug", url=result.url),
            )

    agg = ScriptAggregator(cache="memory://", providers={"scriptslug": _PdfProvider()})
    try:
        res = await agg.fetch_and_parse_v2(
            SearchResult(title="W", url="https://scriptslug.com/w.pdf", source="scriptslug")
        )
        assert res.native_v2 is True
        assert res.parser_name == "PdfScreenplayParserV2"
        assert len(res.document.scenes) == 1
        assert res.document.scenes[0].span is not None
        assert res.document.scenes[0].span.page == 1
    finally:
        await agg.close()


def test_native_v2_benchmark_dual_column_pdf_passes() -> None:
    rep = run_benchmark(
        "benchmarks/corpus",
        fixture_ids={"en_pdf_dual_column"},
        ast_version=2,
        require_native=True,
        repeats=1,
    )
    assert rep.total_cases == 1
    case = rep.cases[0]
    assert case.native_v2 is True
    assert case.character_metrics is not None and case.character_metrics.f1 == 1.0
    assert case.element_micro is not None and case.element_micro.f1 == 1.0


def test_source_span_rejects_nan_and_nested_fragments() -> None:
    bad_nan = SourceSpan(page=1, bbox=(float("nan"), 0.0, 10.0, 10.0))
    nested = SourceSpan(
        page=1,
        fragments=[SourceSpan(page=1, fragments=[SourceSpan(page=1)])],
    )
    doc = ScriptDocumentV2(
        metadata=ScriptMetadataV2(title="Bad", source="pdf", url="https://example.com/b"),
        scenes=[
            SceneV2(id="s1", scene_number=1, heading="INT. A - DAY", span=bad_nan),
            SceneV2(id="s2", scene_number=2, heading="INT. B - DAY", span=nested),
        ],
    )
    errs = validate_ast_v2(doc)
    assert any("Non-finite bbox" in e for e in errs)
    assert any("Nested fragments not allowed" in e for e in errs)
