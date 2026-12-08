from __future__ import annotations

from pathlib import Path

import pymupdf as fitz

from rtfs.core.models import Action, Dialogue, RawScript, ScriptMetadata, Transition
from rtfs.exporters.fdx_exp import export_fdx
from rtfs.parsers.fdx import FdxParser
from rtfs.parsers.fountain import FountainParser
from rtfs.parsers.html_screenplay import HtmlScreenplayParser
from rtfs.parsers.pdf_screenplay import PdfScreenplayParser

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def _meta(fmt: str = "screenplay") -> ScriptMetadata:
    return ScriptMetadata(
        title="Golden Test",
        year=2026,
        media_type="movie",
        source="local",
        format=fmt,  # type: ignore[arg-type]
        url="file://golden",
    )


def test_golden_fountain_edge_cases() -> None:
    content = (
        "Title: Golden Fountain\n\n"
        "INT. CAFE - DAY\n\n"
        "Rain taps the glass.\n\n"
        "ALICE (V.O.)\n"
        "(quietly)\n"
        "We start here.\n\n"
        "BOB ^\n"
        "At the exact same time.\n\n"
        "CUT TO:\n\n"
        "DIŞ. SOKAK - GECE\n\n"
        "AYŞE\n"
        "Devam ediyoruz.\n"
    )
    doc = FountainParser().parse(
        RawScript(content=content, content_type="fountain", metadata=_meta())
    )
    assert len(doc.scenes) == 2
    assert doc.scenes[0].heading == "INT. CAFE - DAY"
    assert isinstance(doc.scenes[0].elements[0], Action)
    d1 = doc.scenes[0].elements[1]
    d2 = doc.scenes[0].elements[2]
    assert isinstance(d1, Dialogue) and d1.character == "ALICE (V.O.)"
    assert d1.parenthetical == "quietly"
    assert isinstance(d2, Dialogue) and d2.character == "BOB" and d2.dual is True
    assert isinstance(doc.scenes[0].elements[3], Transition)
    assert doc.scenes[1].heading == "DIŞ. SOKAK - GECE"


def test_golden_fdx_dual_dialogue_and_roundtrip() -> None:
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<FinalDraft DocumentType="Script" Version="5">\n'
        "  <Content>\n"
        '    <Paragraph Type="Scene Heading"><Text>INT. LAB - NIGHT</Text></Paragraph>\n'
        '    <Paragraph Type="Action"><Text>Sparks fly.</Text></Paragraph>\n'
        '    <Paragraph Type="Character"><Text>ADA</Text></Paragraph>\n'
        '    <Paragraph Type="Dialogue"><Text>Ready?</Text></Paragraph>\n'
        '    <Paragraph Type="Character">'
        "<DualDialogue><Text>MAX</Text></DualDialogue></Paragraph>\n"
        '    <Paragraph Type="Dialogue">'
        "<DualDialogue><Text>Always.</Text></DualDialogue></Paragraph>\n"
        "  </Content>\n"
        "</FinalDraft>\n"
    )
    doc = FdxParser().parse(RawScript(content=xml, content_type="fdx", metadata=_meta()))
    assert len(doc.scenes) == 1
    exported = export_fdx(doc)
    reparsed = FdxParser().parse(RawScript(content=exported, content_type="fdx", metadata=_meta()))
    assert len(reparsed.scenes) == 1
    assert reparsed.scenes[0].heading == "INT. LAB - NIGHT"


def test_golden_html_imsdb_fixture() -> None:
    html = (FIXTURES_DIR / "sample_imsdb.html").read_text(encoding="utf-8")
    doc = HtmlScreenplayParser().parse(
        RawScript(content=html, content_type="html", metadata=_meta())
    )
    assert len(doc.scenes) >= 1
    assert any(isinstance(el, Dialogue) for scene in doc.scenes for el in scene.elements)


def test_golden_pdf_parser_header_footer_and_elements() -> None:
    pdf = fitz.open()
    page = pdf.new_page(width=612, height=792)
    page.insert_text((500, 30), "1.", fontsize=12)  # header cutoff y0 < 50
    page.insert_text((72, 100), "INT. BUNKER - DAY", fontsize=12)
    page.insert_text((72, 130), "A siren wails.", fontsize=12)
    page.insert_text((250, 160), "COMMANDER", fontsize=12)
    page.insert_text((180, 180), "Lock the blast doors.", fontsize=12)
    page.insert_text((280, 760), "(CONTINUED)", fontsize=12)  # footer cutoff y1 > 740
    pdf_bytes = pdf.tobytes()
    pdf.close()

    doc = PdfScreenplayParser().parse(
        RawScript(content=pdf_bytes, content_type="pdf", metadata=_meta())
    )
    assert len(doc.scenes) == 1
    assert doc.scenes[0].heading == "INT. BUNKER - DAY"
    assert any(
        isinstance(el, Dialogue) and el.character == "COMMANDER" for el in doc.scenes[0].elements
    )
