from __future__ import annotations

from rtfs.core.aggregator import ScriptAggregator
from rtfs.core.models import RawScript, ScriptMetadata
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueV2,
    DualDialogueGroup,
    LyricElement,
    NoteElement,
    PageBreakElement,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
    SectionElement,
    SourceSpan,
    SynopsisElement,
    serialize_v2_deterministic,
    validate_ast_v2,
)


def test_native_fountain_v2_preserves_spans_crlf_and_rich_elements() -> None:
    src = (
        "Title: Native Test\r\n"
        "Author: Jane Doe\r\n"
        "\r\n"
        "# Act One\r\n"
        "= Opening beat\r\n"
        "===\r\n"
        "INT. LAB - NIGHT #12A#\r\n"
        "\r\n"
        "[[director note]]\r\n"
        "She looks *very* **focused**.\r\n"
        "\r\n"
        "~ Singing softly.\r\n"
        "\r\n"
        "ALICE\r\n"
        "(sighing)\r\n"
        "Hello.\r\n"
        "(whispering)\r\n"
        "Are you there?\r\n"
        "\r\n"
        "BOB ^\r\n"
        "Right here.\r\n"
    )
    raw = RawScript(
        content=src,
        content_type="fountain",
        metadata=ScriptMetadata(title="Untitled", source="fountain", url="https://example.com/n"),
    )
    agg = ScriptAggregator(cache="memory://", providers={})
    res = agg.parse_raw_v2(raw)

    assert res.native_v2 is True
    assert res.parser_name == "FountainParserV2"
    assert res.completeness is None
    assert res.confidence is None

    doc = res.document
    assert doc.metadata.title == "Native Test"
    assert doc.metadata.title_page is not None
    assert doc.metadata.title_page.author == "Jane Doe"
    assert validate_ast_v2(doc) == []

    # Verify deterministic serialization
    assert serialize_v2_deterministic(doc) == serialize_v2_deterministic(
        agg.parse_raw_v2(raw).document
    )

    # Check rich elements and exact CRLF source spans
    all_els = list(doc.preamble) + [el for s in doc.scenes for el in s.elements]
    assert any(isinstance(e, SectionElement) and e.level == 1 for e in all_els)
    assert any(isinstance(e, SynopsisElement) for e in all_els)
    assert any(isinstance(e, PageBreakElement) for e in all_els)
    assert any(isinstance(e, NoteElement) for e in all_els)
    assert any(isinstance(e, LyricElement) for e in all_els)

    lab_scene = next(s for s in doc.scenes if s.external_scene_number == "12A")
    assert lab_scene.span is not None
    assert lab_scene.span.char_start is not None and lab_scene.span.char_end is not None
    assert src[lab_scene.span.char_start : lab_scene.span.char_end] == "INT. LAB - NIGHT #12A#"

    act = next(e for e in lab_scene.elements if isinstance(e, ActionV2))
    assert any(sp.italic for sp in act.inline_spans)
    assert any(sp.bold for sp in act.inline_spans)

    dual = next(e for e in lab_scene.elements if isinstance(e, DualDialogueGroup))
    assert len(dual.turns) == 2
    assert dual.turns[0].parentheticals == ["sighing", "whispering"]


def test_v1_adapter_explicitly_marked_for_non_native_formats() -> None:
    agg = ScriptAggregator(cache="memory://", providers={})
    raw = RawScript(
        content="ALICE: Hello.\n",
        content_type="text",
        metadata=ScriptMetadata(title="T", source="text", url="https://example.com/t"),
    )
    res = agg.parse_raw_v2(raw)
    assert res.native_v2 is True
    assert res.parser_name == "TranscriptParserV2"
    assert not any(d.code == "v1_adapter_used" for d in res.diagnostics)


def test_validate_ast_v2_catches_nested_duplicate_ids_and_bad_spans() -> None:
    doc = ScriptDocumentV2(
        metadata=ScriptMetadataV2(title="Bad", source="fountain", url="https://example.com/b"),
        scenes=[
            SceneV2(
                id="s1",
                scene_number=1,
                heading="INT. A - DAY",
                span=SourceSpan(line_start=5, line_end=2, bbox=(10.0, 10.0, 5.0, 20.0)),
                elements=[
                    DualDialogueGroup(
                        id="dd1",
                        turns=[
                            DialogueV2(id="dup", character="A", lines=["Hi"], dual=True),
                            DialogueV2(id="dup", character="B", lines=["Hey"], dual=True),
                        ],
                    )
                ],
            )
        ],
    )
    errs = validate_ast_v2(doc)
    assert any("Invalid line span" in e for e in errs)
    assert any("Invalid bbox" in e for e in errs)
    assert any("Duplicate nested turn id" in e for e in errs)
