from __future__ import annotations

import json
from pathlib import Path

from rtfs.benchmark.models import BenchmarkReport
from rtfs.benchmark.runner import compare_reports, run_benchmark
from rtfs.core.aggregator import ScriptAggregator
from rtfs.core.models import RawScript, ScriptMetadata
from rtfs.core.models_v2 import ActionV2, DialogueV2, TransitionV2
from rtfs.parsers.html_v2 import HtmlScreenplayParserV2
from rtfs.parsers.transcript_v2 import TranscriptParserV2


def _meta(title: str = "Test", fmt: str = "screenplay") -> ScriptMetadata:
    return ScriptMetadata(
        title=title,
        media_type="movie",
        source="local",
        format="transcript" if fmt == "transcript" else "screenplay",
        url="",
    )


def test_native_html_v2_structured_inline_entities_and_noise_exclusion() -> None:
    html_src = """<!DOCTYPE html>
<html>
<head>
  <title>Neon Lab</title>
  <meta name="author" content="Ada Lovelace">
  <style>.x{color:red}</style>
</head>
<body>
  <nav class="navbar"><a href="/home">HOME</a></nav>
  <div class="ad-banner">BUY NOW</div>
  <script>alert("xss")</script>
  <div hidden>HIDDEN SECRET</div>
  <p class="scene-heading">INT. LAB - NIGHT</p>
  <p class="action">Alice inspects <b>glowing</b> &amp; <i>humming</i> consoles.</p>
  <p class="action">Silence.</p>
  <p class="action">Silence.</p>
  <p class="character">ALICE</p>
  <p class="parenthetical">(quietly)</p>
  <p class="dialogue">It is <u>working</u> and <del>broken</del>.</p>
  <p class="transition">CUT TO:</p>
  <footer>Copyright 2026</footer>
</body>
</html>"""
    raw = RawScript(content=html_src, content_type="html", metadata=_meta("Neon Lab"))
    res = HtmlScreenplayParserV2().parse_v2(raw)

    assert res.native_v2 is True
    assert res.parser_name == "HtmlScreenplayParserV2"
    assert not any(d.code == "v1_adapter_used" for d in res.diagnostics)
    assert len(res.document.scenes) == 1
    sc = res.document.scenes[0]
    assert sc.heading == "INT. LAB - NIGHT"
    assert sc.span is not None
    # Verify noise excluded
    full_dump = res.document.model_dump_json()
    assert "BUY NOW" not in full_dump
    assert "HIDDEN SECRET" not in full_dump
    assert "alert(" not in full_dump
    assert "Copyright 2026" not in full_dump
    # Verify repeated identical paragraphs preserved
    actions = [e for e in sc.elements if isinstance(e, ActionV2)]
    assert len(actions) == 3
    assert actions[1].text == "Silence."
    assert actions[2].text == "Silence."
    # Verify inline spans
    assert any(sp.bold for sp in actions[0].inline_spans)
    assert any(sp.italic for sp in actions[0].inline_spans)
    dlg = next(e for e in sc.elements if isinstance(e, DialogueV2))
    assert dlg.character == "ALICE"
    assert dlg.parentheticals == ["quietly"]
    assert any(sp.underline for sp in dlg.inline_spans)
    assert any(sp.strike for sp in dlg.inline_spans)
    assert any(isinstance(e, TransitionV2) and e.text == "CUT TO:" for e in sc.elements)
    # Deterministic serialization
    res2 = HtmlScreenplayParserV2().parse_v2(raw)
    assert res.document.model_dump_json() == res2.document.model_dump_json()


def test_native_html_v2_malformed_and_html_wrapped_transcript() -> None:
    malformed = (
        "<html><body><p class='scene-heading'>EXT. ROOF - DAY"
        "<p class='action'>Wind.<p class='character'>BOB<p class='dialogue'>Hi!"
    )
    res = HtmlScreenplayParserV2().parse_v2(
        RawScript(content=malformed, content_type="html", metadata=_meta())
    )
    assert res.native_v2 is True
    assert len(res.document.scenes) == 1
    assert res.document.scenes[0].heading == "EXT. ROOF - DAY"

    wrapped_tx = (
        "<html><body><div class='full-script'>"
        "<p>ALICE: Hello.</p><p>BOB: Hi.</p></div></body></html>"
    )
    tx_res = HtmlScreenplayParserV2().parse_v2(
        RawScript(content=wrapped_tx, content_type="html", metadata=_meta())
    )
    assert tx_res.native_v2 is True
    assert any(d.code == "html_transcript_normalized_spans_omitted" for d in tx_res.diagnostics)
    for sc in tx_res.document.scenes:
        assert sc.span is None
        for el in sc.elements:
            assert el.span is None


def test_native_transcript_v2_source_spans_crlf_unicode_and_ambiguity() -> None:
    src = (
        "INT. ROOM - NIGHT\r\n"
        "\r\n"
        "[Door clicks.]\r\n"
        "ÇAĞRI (V.O.): (quietly) Check https://example.com at 12:30.\r\n"
        "Still waiting.\r\n"
        "\r\n"
        "Date: 2026-01-01\r\n"
    )
    raw = RawScript(content=src, content_type="text", metadata=_meta("Tx", "transcript"))
    res = TranscriptParserV2().parse_v2(raw)

    assert res.native_v2 is True
    assert res.parser_name == "TranscriptParserV2"
    assert not any(d.code == "v1_adapter_used" for d in res.diagnostics)
    assert len(res.document.scenes) == 1
    sc = res.document.scenes[0]
    assert sc.span is not None
    assert src[sc.span.char_start : sc.span.char_end] == "INT. ROOM - NIGHT"

    act = sc.elements[0]
    assert isinstance(act, ActionV2)
    assert act.span is not None
    assert src[act.span.char_start : act.span.char_end] == "[Door clicks.]"

    dlg = sc.elements[1]
    assert isinstance(dlg, DialogueV2)
    assert dlg.character == "ÇAĞRI"
    assert dlg.parentheticals == ["quietly"]
    assert len(dlg.segments) == 3  # parenthetical + first line + continuation line
    assert dlg.segments[0].kind == "parenthetical"
    assert dlg.segments[1].kind == "line"
    assert dlg.segments[2].kind == "line"
    assert dlg.segments[2].span is not None
    assert src[dlg.segments[2].span.char_start : dlg.segments[2].span.char_end] == "Still waiting."

    # Metadata field "Date: 2026-01-01" must NOT be classified as speaker "DATE"
    unattr = sc.elements[2]
    assert isinstance(unattr, DialogueV2)
    assert unattr.character == "UNKNOWN"
    assert any(d.code == "unidentified_speaker" for d in res.diagnostics)


def test_native_transcript_v2_synthetic_container_and_empty() -> None:
    empty_res = TranscriptParserV2().parse_v2(
        RawScript(content="   \r\n\t\n", content_type="text", metadata=_meta("Empty", "transcript"))
    )
    assert empty_res.native_v2 is True
    assert empty_res.document.scenes == []

    no_scene_res = TranscriptParserV2().parse_v2(
        RawScript(
            content="ALICE: Hello.\n", content_type="text", metadata=_meta("NoScene", "transcript")
        )
    )
    assert len(no_scene_res.document.scenes) == 1
    assert no_scene_res.document.scenes[0].heading == "TRANSCRIPT"
    assert no_scene_res.document.scenes[0].location is None
    assert no_scene_res.document.scenes[0].time_of_day is None
    assert any(d.code == "synthetic_transcript_container" for d in no_scene_res.diagnostics)


def test_aggregator_dispatch_all_five_formats_native_v2() -> None:
    agg = ScriptAggregator(cache="none://", providers={})
    fountain_res = agg.parse_raw_v2(
        RawScript(content="INT. LAB - DAY\n\nAction.\n", content_type="fountain", metadata=_meta())
    )
    fdx_res = agg.parse_raw_v2(
        RawScript(
            content=(
                '<FinalDraft DocumentType="Script" Version="5"><Content>'
                '<Paragraph Type="Scene Heading"><Text>INT. LAB - DAY</Text></Paragraph>'
                "</Content></FinalDraft>"
            ),
            content_type="fdx",
            metadata=_meta(),
        )
    )
    html_res = agg.parse_raw_v2(
        RawScript(
            content="<html><body><p class='scene-heading'>INT. LAB - DAY</p></body></html>",
            content_type="html",
            metadata=_meta(),
        )
    )
    tx_res = agg.parse_raw_v2(
        RawScript(content="ALICE: Hi.\n", content_type="text", metadata=_meta("T", "transcript"))
    )
    for r in (fountain_res, fdx_res, html_res, tx_res):
        assert r.native_v2 is True
        assert not any(d.code == "v1_adapter_used" for d in r.diagnostics)


def test_compare_reports_detects_source_page_accuracy_regression() -> None:
    base_path = Path("benchmarks/baselines/corpus-v4/ast-v2-native-only.json")
    base = BenchmarkReport.model_validate_json(base_path.read_text(encoding="utf-8"))
    assert base.mean_source_page_accuracy == 1.0

    degraded = base.model_copy(update={"mean_source_page_accuracy": 0.5})
    cmp = compare_reports(base, degraded, max_drop=0.02)
    assert cmp.passed is False
    assert any(r.metric == "mean_source_page_accuracy" for r in cmp.regressions)


def test_corpus_v4_native_only_includes_all_five_formats() -> None:
    report = run_benchmark("benchmarks/corpus", ast_version=2, require_native=True)
    assert report.corpus_version == "4.0.0"
    assert report.total_cases == 29
    formats = {c.format for c in report.cases}
    assert formats == {"fountain", "fdx", "pdf", "html", "text"}
    assert report.malformed_rejection_rate == 1.0
    assert report.mean_source_page_accuracy == 1.0
    # Verify baseline comparison passes
    base = BenchmarkReport.model_validate_json(
        Path("benchmarks/baselines/corpus-v4/ast-v2-native-only.json").read_text(encoding="utf-8")
    )
    cmp = compare_reports(base, report, max_drop=0.02)
    assert cmp.passed is True
    assert json.loads(report.model_dump_json())["corpus_version"] == "4.0.0"
