from __future__ import annotations

import json
from pathlib import Path

from rtfs.core.aggregator import ScriptAggregator
from rtfs.core.models import (
    Action,
    Dialogue,
    RawScript,
    Scene,
    ScriptDocument,
    ScriptMetadata,
    Transition,
)
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueV2,
    DualDialogueGroup,
    InlineSpan,
    NoteElement,
    PageBreakElement,
    ParseResult,
    RevisionMetadata,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
    SourceSpan,
    TitlePageMetadata,
    generate_v2_json_schema,
    serialize_v2_deterministic,
    v1_to_v2,
    v2_to_v1,
    validate_ast_v2,
)


def test_v1_to_v2_and_deterministic_roundtrip() -> None:
    v1 = ScriptDocument(
        metadata=ScriptMetadata(title="Test", source="imsdb", url="https://imsdb.com/test"),
        scenes=[
            Scene(
                scene_number=1,
                heading="INT. LAB - DAY",
                elements=[
                    Action(text="A quiet lab."),
                    Dialogue(character="ALICE", parenthetical="softly", lines="Hello."),
                    Transition(text="CUT TO:"),
                ],
            )
        ],
    )
    v2 = v1_to_v2(v1)
    assert v2.schema_version == "2.0"
    assert len(v2.scenes) == 1
    assert v2.scenes[0].id == "scene-1"
    assert validate_ast_v2(v2) == []

    s1 = serialize_v2_deterministic(v2)
    s2 = serialize_v2_deterministic(ScriptDocumentV2.model_validate_json(s1))
    assert s1 == s2


def test_v2_to_v1_reports_explicit_losses() -> None:
    v2 = ScriptDocumentV2(
        metadata=ScriptMetadataV2(
            title="Rich",
            source="fountain",
            url="https://example.com/rich",
            title_page=TitlePageMetadata(title="Rich", author="Jane"),
            revisions=[RevisionMetadata(color="Blue", date="2026-01-01")],
        ),
        scenes=[
            SceneV2(
                id="s-12A",
                scene_number=12,
                external_scene_number="12A",
                heading="EXT. ROOF - NIGHT",
                elements=[
                    NoteElement(id="n1", text="Fix later"),
                    ActionV2(
                        id="a1",
                        text="Rain falls.",
                        inline_spans=[InlineSpan(text="Rain", italic=True)],
                        span=SourceSpan(page=5, line_start=10, line_end=10),
                    ),
                    DialogueV2(
                        id="d1",
                        character="BOB",
                        parentheticals=["whispering", "to himself"],
                        lines=["Almost there."],
                    ),
                    DualDialogueGroup(
                        id="dd1",
                        turns=[
                            DialogueV2(id="dd1-1", character="A", lines=["Hi"], dual=True),
                            DialogueV2(id="dd1-2", character="B", lines=["Hey"], dual=True),
                        ],
                    ),
                    PageBreakElement(id="pb1", page_number=6),
                ],
            )
        ],
    )
    assert validate_ast_v2(v2) == []
    v1, losses = v2_to_v1(v2)
    codes = {loss.code for loss in losses}
    assert "title_page_dropped" in codes
    assert "revisions_dropped" in codes
    assert "external_scene_number_dropped" in codes
    assert "note_dropped" in codes
    assert "page_break_dropped" in codes
    assert "inline_formatting_dropped" in codes
    assert "extra_parentheticals_dropped" in codes
    assert len(v1.scenes[0].elements) == 4  # action + dialogue + 2 dual turns


def test_v2_schema_snapshot_parity() -> None:
    snapshot_path = Path("docs/schema.v2.json")
    assert snapshot_path.exists()
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    assert snapshot == generate_v2_json_schema()


def test_aggregator_parse_raw_v2_returns_parse_result() -> None:
    agg = ScriptAggregator(cache="memory://", providers={})
    raw = RawScript(
        content="INT. ROOM - DAY\n\nALICE\nHi.\n",
        content_type="fountain",
        source_url="https://example.com/a.fountain",
        metadata=ScriptMetadata(title="A", source="fountain", url="https://example.com/a.fountain"),
    )
    res = agg.parse_raw_v2(raw)
    assert isinstance(res, ParseResult)
    assert res.document.schema_version == "2.0"
    assert res.completeness is None
