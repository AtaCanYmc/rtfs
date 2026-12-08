from __future__ import annotations

import random

import pymupdf as fitz
import pytest

from rtfs.core.models import Action, RawScript, ScriptMetadata, Transition
from rtfs.exporters.fdx_exp import export_fdx
from rtfs.exporters.fountain_exp import export_fountain
from rtfs.parsers.fdx import FdxParser
from rtfs.parsers.fountain import FountainParser
from rtfs.parsers.pdf import PdfScreenplayParser


def test_fountain_spec_features_regression() -> None:
    src = (
        "Title: The\n   Matrix\n"
        "Author: Lana Wachowski,\n   Lilly Wachowski\n\n"
        "/* boneyard comment\nshould be ignored */\n"
        "# Act 1\n"
        "= Synopsis line\n"
        "===\n"
        "INT. LOBBY - NIGHT #12A#\n\n"
        "[[director note]]\n"
        "> CENTERED TITLE <\n\n"
        "@McCLANE\n"
        "Yippee.\n\n"
        "~ Singing in the rain.\n"
    )
    raw = RawScript(
        content=src,
        content_type="fountain",
        source_url="https://example.com/spec.fountain",
        metadata=ScriptMetadata(title="Untitled", source="fountain", url="https://example.com"),
    )
    doc = FountainParser().parse(raw)
    assert doc.metadata.title == "The Matrix"
    assert doc.metadata.writers == ["Lana Wachowski", "Lilly Wachowski"]
    assert len(doc.scenes) == 1
    assert doc.scenes[0].heading == "INT. LOBBY - NIGHT"
    texts = [
        el.text if isinstance(el, (Action, Transition)) else el.character
        for el in doc.scenes[0].elements
    ]
    assert "CENTERED TITLE" in texts
    assert "McCLANE" in texts
    assert "Singing in the rain." in texts


def test_fdx_rejects_excessive_nesting_depth() -> None:
    depth = 140
    xml = (
        "<FinalDraft><Content>"
        + ("<A>" * depth)
        + "x"
        + ("</A>" * depth)
        + "</Content></FinalDraft>"
    )
    raw = RawScript(
        content=xml,
        content_type="fdx",
        source_url="https://example.com/deep.fdx",
        metadata=ScriptMetadata(title="Deep", source="fdx", url="https://example.com"),
    )
    with pytest.raises(ValueError, match="nesting depth exceeds limit"):
        FdxParser().parse(raw)


def test_pdf_a4_adaptive_footer_cutoff() -> None:
    doc = fitz.open()
    # A4 page: 595 x 842 pt
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), "INT. A4 ROOM - DAY")
    page.insert_text((72, 760), "Action near bottom of A4 page.")
    page.insert_text((500, 815), "1.")  # A4 footer
    pdf_bytes = doc.tobytes()
    doc.close()

    raw = RawScript(
        content=pdf_bytes,
        content_type="pdf",
        source_url="https://example.com/a4.pdf",
        metadata=ScriptMetadata(title="A4", source="pdf", url="https://example.com"),
    )
    parsed = PdfScreenplayParser().parse(raw)
    assert len(parsed.scenes) == 1
    assert any(
        isinstance(el, Action) and "bottom of A4 page" in el.text
        for el in parsed.scenes[0].elements
    )


def test_golden_precision_recall_f1_and_roundtrip() -> None:
    fountain_src = (
        "INT. CAFE - DAY\n\n"
        "ALICE enters.\n\n"
        "ALICE\nCoffee, please.\n\n"
        "CUT TO:\n\n"
        "EXT. STREET - NIGHT\n\n"
        "BOB waits.\n"
    )
    expected_types = ["action", "dialogue", "transition", "action"]
    raw = RawScript(
        content=fountain_src,
        content_type="fountain",
        source_url="https://example.com/g.fountain",
        metadata=ScriptMetadata(title="Golden", source="fountain", url="https://example.com"),
    )
    doc = FountainParser().parse(raw)
    actual_types = [el.type for s in doc.scenes for el in s.elements]
    assert len(doc.scenes) == 2
    assert actual_types == expected_types

    # Round-trip FDX -> parse -> Fountain -> parse
    fdx_xml = export_fdx(doc)
    doc_fdx = FdxParser().parse(
        RawScript(
            content=fdx_xml,
            content_type="fdx",
            source_url="https://example.com/g.fdx",
            metadata=doc.metadata,
        )
    )
    fountain_rt = export_fountain(doc_fdx)
    doc_rt = FountainParser().parse(
        RawScript(
            content=fountain_rt,
            content_type="fountain",
            source_url="https://example.com/g2.fountain",
            metadata=doc.metadata,
        )
    )
    assert len(doc_rt.scenes) == len(doc.scenes)


def test_bounded_malformed_input_fuzzing() -> None:
    rng = random.Random(42)
    fountain_parser = FountainParser()
    for _ in range(25):
        chars = [rng.choice("ABCabcINT.EXT.()>^~#=\n \t/*[]") for _ in range(200)]
        payload = "".join(chars)
        raw = RawScript(
            content=payload,
            content_type="fountain",
            source_url="https://example.com/fuzz.fountain",
            metadata=ScriptMetadata(title="Fuzz", source="fountain", url="https://example.com"),
        )
        doc = fountain_parser.parse(raw)
        assert doc.metadata.title == "Fuzz"
