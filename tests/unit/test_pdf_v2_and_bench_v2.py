from __future__ import annotations

import pymupdf
from typer.testing import CliRunner

from rtfs.benchmark import run_benchmark
from rtfs.cli.main import app
from rtfs.core.aggregator import ScriptAggregator
from rtfs.core.models import RawScript, ScriptMetadata
from rtfs.core.models_v2 import ActionV2, DialogueV2, DualDialogueGroup, validate_ast_v2


def test_native_pdf_v2_emits_page_and_bbox_spans() -> None:
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 100), "INT. BRIDGE - NIGHT")
    page.insert_text((72, 130), "Monitors glow.")
    page.insert_text((200, 160), "CAPTAIN")
    page.insert_text((150, 180), "Hold position.")
    pdf_bytes = pdf.tobytes()
    pdf.close()

    agg = ScriptAggregator(cache="memory://", providers={})
    raw = RawScript(
        content=pdf_bytes,
        content_type="pdf",
        metadata=ScriptMetadata(title="Bridge", source="pdf", url="https://example.com/b.pdf"),
    )
    res = agg.parse_raw_v2(raw)
    assert res.native_v2 is True
    assert res.parser_name == "PdfScreenplayParserV2"
    assert res.completeness is None
    assert validate_ast_v2(res.document) == []

    scene = res.document.scenes[0]
    assert scene.span is not None
    assert scene.span.page == 1
    assert scene.span.bbox is not None
    assert any(isinstance(e, ActionV2) and e.span and e.span.page == 1 for e in scene.elements)
    assert any(isinstance(e, DialogueV2) and e.span and e.span.page == 1 for e in scene.elements)


def test_native_pdf_v2_empty_pdf_emits_diagnostic() -> None:
    pdf = pymupdf.open()
    pdf.new_page()
    pdf_bytes = pdf.tobytes()
    pdf.close()

    agg = ScriptAggregator(cache="memory://", providers={})
    raw = RawScript(
        content=pdf_bytes,
        content_type="pdf",
        metadata=ScriptMetadata(title="Empty", source="pdf", url="https://example.com/e.pdf"),
    )
    res = agg.parse_raw_v2(raw)
    assert res.native_v2 is True
    assert any(d.code == "pdf_no_extractable_text" for d in res.diagnostics)


def test_fountain_dual_dialogue_group_has_span() -> None:
    src = "INT. ROOM - DAY\n\nALICE\nLeft.\n\nBOB ^\nRight.\n"
    agg = ScriptAggregator(cache="memory://", providers={})
    raw = RawScript(
        content=src,
        content_type="fountain",
        metadata=ScriptMetadata(title="D", source="fountain", url="https://example.com/d"),
    )
    res = agg.parse_raw_v2(raw)
    dual = next(e for e in res.document.scenes[0].elements if isinstance(e, DualDialogueGroup))
    assert dual.span is not None
    assert dual.span.line_start == 3
    assert dual.span.line_end == 7


def test_benchmark_native_v2_mode_and_cli() -> None:
    rep = run_benchmark("benchmarks/corpus", ast_version=2, require_native=True, repeats=1)
    assert rep.ast_version == 2
    assert rep.total_cases > 0
    assert all(c.native_v2 is True for c in rep.cases if c.native_v2 is not None)

    runner = CliRunner()
    cli_res = runner.invoke(
        app, ["benchmark", "run", "--ast-version", "2", "--require-native", "--repeats", "1"]
    )
    assert cli_res.exit_code == 0
