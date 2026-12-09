from __future__ import annotations

import pytest

from rtfs.core.aggregator import ScriptAggregator
from rtfs.core.models import RawScript, ScriptMetadata
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueV2,
    DualDialogueGroup,
    NoteElement,
    ShotElement,
    v2_to_v1,
    validate_ast_v2,
)


def test_native_fdx_v2_parser_full_features() -> None:
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<FinalDraft DocumentType="Script" Version="5">'
        "<TitlePage><Content>"
        "<Paragraph><Text>My Script</Text></Paragraph>"
        "<Paragraph><Text>Written by</Text></Paragraph>"
        "<Paragraph><Text>Jane Doe</Text></Paragraph>"
        "</Content></TitlePage>"
        '<Revisions><Revision Color="Blue" Date="2026-01-01" Name="Blue Draft"/></Revisions>'
        "<Content>"
        '<Paragraph Type="Scene Heading" Number="12A"><Text>INT. LAB - DAY</Text></Paragraph>'
        '<Paragraph Type="Action"><Text Style="Bold+Italic">Sparks</Text>'
        "<Text> fly.</Text></Paragraph>"
        '<Paragraph Type="Shot"><Text>CLOSE ON TERMINAL</Text></Paragraph>'
        '<Paragraph Type="Character"><Text>ALICE</Text></Paragraph>'
        '<Paragraph Type="Parenthetical"><Text>(sighing)</Text></Paragraph>'
        '<Paragraph Type="Dialogue"><Text Style="Underline">First line.</Text></Paragraph>'
        '<Paragraph Type="Parenthetical"><Text>(whispering)</Text></Paragraph>'
        '<Paragraph Type="Dialogue"><Text>Second line.</Text></Paragraph>'
        "<Paragraph><DualDialogue>"
        '<Paragraph Type="Character"><Text>BOB</Text></Paragraph>'
        '<Paragraph Type="Dialogue"><Text>Left.</Text></Paragraph>'
        '<Paragraph Type="Character"><Text>CAROL</Text></Paragraph>'
        '<Paragraph Type="Dialogue"><Text>Right.</Text></Paragraph>'
        "</DualDialogue></Paragraph>"
        '<Paragraph Type="CustomBanner"><Text>Internal note</Text></Paragraph>'
        "</Content></FinalDraft>"
    )
    agg = ScriptAggregator(cache="memory://", providers={})
    raw = RawScript(
        content=xml,
        content_type="fdx",
        metadata=ScriptMetadata(title="Untitled", source="fdx", url="https://example.com/x.fdx"),
    )
    res = agg.parse_raw_v2(raw)
    assert res.native_v2 is True
    assert res.parser_name == "FdxParserV2"
    assert any(d.code == "unsupported_fdx_paragraph" for d in res.diagnostics)

    doc = res.document
    assert validate_ast_v2(doc) == []
    assert doc.metadata.title == "My Script"
    assert doc.metadata.title_page is not None
    assert doc.metadata.title_page.author == "Jane Doe"
    assert len(doc.metadata.revisions) == 1
    assert doc.metadata.revisions[0].color == "Blue"

    scene = doc.scenes[0]
    assert scene.external_scene_number == "12A"
    act = next(e for e in scene.elements if isinstance(e, ActionV2))
    assert act.inline_spans[0].bold is True
    assert act.inline_spans[0].italic is True
    assert any(isinstance(e, ShotElement) for e in scene.elements)
    assert any(isinstance(e, NoteElement) and e.text == "Internal note" for e in scene.elements)

    dlg = next(e for e in scene.elements if isinstance(e, DialogueV2))
    assert [s.kind for s in dlg.segments] == ["parenthetical", "line", "parenthetical", "line"]
    assert dlg.segments[1].inline_spans[0].underline is True

    dual = next(e for e in scene.elements if isinstance(e, DualDialogueGroup))
    assert len(dual.turns) == 2

    # Verify v2_to_v1 reports losses explicitly
    _, losses = v2_to_v1(doc)
    loss_codes = {loss.code for loss in losses}
    assert "title_page_dropped" in loss_codes
    assert "revisions_dropped" in loss_codes
    assert "external_scene_number_dropped" in loss_codes


def test_native_fountain_v2_preamble_no_synthetic_scene() -> None:
    src = "# Act One\n= Opening beat\n\nINT. ROOM - DAY\n\nALICE\n(softly)\nHi.\n"
    agg = ScriptAggregator(cache="memory://", providers={})
    raw = RawScript(
        content=src,
        content_type="fountain",
        metadata=ScriptMetadata(title="P", source="fountain", url="https://example.com/p"),
    )
    res = agg.parse_raw_v2(raw)
    assert len(res.document.preamble) == 2
    assert len(res.document.scenes) == 1
    assert res.document.scenes[0].heading == "INT. ROOM - DAY"

    _, losses = v2_to_v1(res.document)
    assert any(loss.code == "preamble_dropped" for loss in losses)


def test_native_fdx_v2_rejects_malformed_xml() -> None:
    agg = ScriptAggregator(cache="memory://", providers={})
    raw = RawScript(
        content="<FinalDraft><Content><Broken>",
        content_type="fdx",
        metadata=ScriptMetadata(title="Bad", source="fdx", url="https://example.com/bad.fdx"),
    )
    with pytest.raises(ValueError, match="Invalid FDX XML"):
        agg.parse_raw_v2(raw)
