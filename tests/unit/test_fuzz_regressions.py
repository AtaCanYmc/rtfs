"""Minimal cases for bugs first found by tests/fuzz."""

from __future__ import annotations

from pathlib import Path

import pytest

from rtfs.core.aggregator import ScriptAggregator, parse_file_v2
from rtfs.core.exceptions import ParseError
from rtfs.core.models import RawScript, ScriptMetadata
from rtfs.core.revision import pipeline
from rtfs.exporters.v2 import export_json_v2, load_json_v2

CORPUS = Path(__file__).resolve().parents[2] / "benchmarks" / "corpus" / "fixtures"


def _raw(content: bytes | str, content_type: str) -> RawScript:
    metadata = ScriptMetadata(title="T", source="local", url="file:///t")
    return RawScript(content=content, content_type=content_type, metadata=metadata)  # type: ignore[arg-type]


def test_pdf_document_json_round_trips_into_the_revision_pipeline() -> None:
    """JSON has no tuples, so strict validation used to reject every PDF bbox."""
    doc = parse_file_v2(CORPUS / "en_standard.pdf").document
    payload = export_json_v2(doc).content
    assert '"bbox"' in payload
    assert load_json_v2(payload) == doc
    assert pipeline.init_identity(payload, lineage_id="script", revision_id="r1")
    assert pipeline.diff(payload, payload)


# Opens, but its page tree has no pages, so MuPDF fails only when pages are read.
BROKEN_PAGE_TREE = (
    b"%PDF-1.7\n1 0 obj\n<</Type/Catalog/Pages 2 0 R>>\nendobj\n"
    b"2 0 obj\n<</Type/Pages/Count 1>>\nendobj\ntrailer\n<</Root 1 0 R>>\n%%EOF\n"
)


@pytest.mark.parametrize("content", [b"", b"\x00", b"not a pdf", BROKEN_PAGE_TREE])
def test_unreadable_pdf_raises_parse_error(content: bytes) -> None:
    aggregator = ScriptAggregator(cache="none://", providers={})
    with pytest.raises(ParseError, match="Invalid PDF document"):
        aggregator.parse_raw(_raw(content, "pdf"))
    with pytest.raises(ParseError, match="Invalid PDF document"):
        aggregator.parse_raw_v2(_raw(content, "pdf"))


def test_fdx_with_unknown_encoding_raises_value_error() -> None:
    content = b'<?xml version="1.0" encoding="UUTF-8"?><FinalDraft/>'
    with pytest.raises(ValueError, match="Invalid FDX XML"):
        ScriptAggregator(cache="none://", providers={}).parse_raw(_raw(content, "fdx"))


def test_html_pre_spans_point_at_the_original_source() -> None:
    """Entities, <br>, comments and Unicode line separators must not shift later offsets."""
    source = (
        "<html><!-- \u2028 --><body><pre>\n<b>INT. A &amp B - DAY</b><br>He waits.<br />\r\n"
        "<!-- two\nlines -->She &lt;runs&gt;.\nThe end.\n</pre></body></html>"
    )
    result = ScriptAggregator(cache="none://", providers={}).parse_raw_v2(_raw(source, "html"))
    (scene,) = result.document.scenes
    found = {}
    for node, text in [(scene, scene.heading), *((el, el.text) for el in scene.elements)]:
        assert node.span is not None
        found[text] = (node.span.line_start, source[node.span.char_start : node.span.char_end])
    assert found == {
        "INT. A & B - DAY": (2, "<b>INT. A &amp B - DAY</b>"),
        "He waits.": (2, "He waits."),
        "She <runs>.": (3, "<!-- two\nlines -->She &lt;runs&gt;."),
        "The end.": (5, "The end."),
    }
