from __future__ import annotations

import os
import subprocess
import sys

import pytest

from rtfs.core.models import RawScript, ScriptDocument, ScriptMetadata
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueSegment,
    DialogueV2,
    InlineSpan,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
    SourceSpan,
)
from rtfs.core.revision import (
    LineageCompatibilityError,
    SemanticDiffConfig,
    SemanticDiffError,
    SnapshotValidationError,
    semantic_diff,
)
from rtfs.exporters.v2 import export_fdx_v2
from rtfs.identity import (
    IdentityDecision,
    IdentityEngine,
    NormalizationConfig,
    SceneMatchingConfig,
)
from rtfs.parsers.fdx_v2 import FdxParserV2
from rtfs.parsers.fountain_v2 import FountainParserV2

BEATS = (
    "Copper gears clatter against the casing.",
    "Ivory shutters rattle beside the balcony.",
    "Blue curtains fall across the stage.",
    "Amber lamps flicker above the rafters.",
    "Marble tiles crack beneath the piano.",
    "Paper cranes drift through the skylight.",
)


def scene(index: int, *beats: str, heading: str | None = None) -> SceneV2:
    return SceneV2(
        id=f"scene-{index}",
        scene_number=index + 1,
        heading=heading or f"INT. ROOM {index} - DAY",
        elements=[ActionV2(id=f"action-{index}-{j}", text=text) for j, text in enumerate(beats)],
    )


def document(*scenes: SceneV2) -> ScriptDocumentV2:
    return ScriptDocumentV2(
        metadata=ScriptMetadataV2(title="Kettle", source="test", url=""), scenes=list(scenes)
    )


def fountain(text: str) -> ScriptDocumentV2:
    return (
        FountainParserV2()
        .parse_v2(
            RawScript(
                content=text,
                content_type="fountain",
                metadata=ScriptMetadata(title="Kettle", source="test", url=""),
            )
        )
        .document
    )


def test_native_empty_and_provenance(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: object) -> None:
        pytest.fail("v1 projection was called")

    monkeypatch.setattr("rtfs.core.models_v2.v2_to_v1", fail)
    before = document()
    after = before.model_copy(deep=True)
    after.metadata.url = "elsewhere"
    assert semantic_diff(before, after).summary.unchanged == {"document": 1}
    with pytest.raises(SemanticDiffError, match="ScriptDocumentV2"):
        semantic_diff(
            ScriptDocument(metadata=ScriptMetadata(title="v1", source="test", url="")), after
        )
    before = document(scene(0, *BEATS))
    after = before.model_copy(deep=True)
    after.scenes[0].id = "different-scene-id"
    after.scenes[0].elements[0].id = "different-element-id"
    after.scenes[0].elements[0].span = SourceSpan(page=10, bbox=(1.0, 2.0, 3.0, 4.0))
    assert not semantic_diff(before, after).changes


def test_cross_format_equivalence() -> None:
    before = fountain("INT. KITCHEN - DAY\n\nA nickel kettle rocks on the stove.")
    rendered = export_fdx_v2(before)
    after = (
        FdxParserV2()
        .parse_v2(
            RawScript(
                content=rendered.content,
                content_type="fdx",
                metadata=ScriptMetadata(title="Kettle", source="test", url=""),
            )
        )
        .document
    )
    result = semantic_diff(before, after)
    assert not result.changes, result.model_dump_json()
    assert result.status == "complete"


@pytest.mark.parametrize("reverse", [False, True])
def test_scene_insertion_and_deletion_preserve_relative_order(reverse: bool) -> None:
    a = document(scene(0, *BEATS[:2]), scene(1, *BEATS[2:4]))
    b = document(a.scenes[0], scene(2, *BEATS[4:]), a.scenes[1])
    result = semantic_diff(b, a) if reverse else semantic_diff(a, b)
    assert [change.kind for change in result.changes] == ["removed" if reverse else "added"]
    assert result.changes[0].entity == "scene"


def test_modified_and_reordered_identity_and_ancestry() -> None:
    a = document(scene(0, *BEATS[:3]), scene(1, *BEATS[3:]))
    b = document(a.scenes[1].model_copy(deep=True), a.scenes[0].model_copy(deep=True))
    b.scenes[1].external_scene_number = "22A"
    c = b.model_copy(deep=True)
    c.metadata.writers = ["İpek"]
    engine = IdentityEngine()
    root = engine.initialize(a, lineage_id="kettle", revision_id="A")
    middle = engine.advance(a, b, base_snapshot=root, target_revision_id="B").snapshot
    assert middle
    tip = engine.advance(b, c, base_snapshot=middle, target_revision_id="C").snapshot
    assert tip
    original = (
        a.model_dump_json(),
        c.model_dump_json(),
        root.model_dump_json(),
        tip.model_dump_json(),
    )
    result = semantic_diff(a, c, before_snapshot=root, after_snapshot=tip)
    assert result.mode == "identity"
    assert result.summary.counts == {
        "document.modified": 1,
        "metadata": 1,
        "scene.modified": 1,
        "scene.reordered": 2,
    }
    moved = next(change for change in result.changes if change.kind == "reordered")
    assert moved.before[0].logical_id == moved.after[0].logical_id
    assert moved.score is None
    assert original == (
        a.model_dump_json(),
        c.model_dump_json(),
        root.model_dump_json(),
        tip.model_dump_json(),
    )
    assert (
        result.model_dump_json()
        == semantic_diff(a, c, before_snapshot=root, after_snapshot=tip).model_dump_json()
    )
    with pytest.raises(SnapshotValidationError, match="bind"):
        semantic_diff(b, c, before_snapshot=root, after_snapshot=tip)
    sibling = engine.advance(a, a, base_snapshot=root, target_revision_id="D").snapshot
    assert sibling
    with pytest.raises(LineageCompatibilityError, match="ancestor"):
        semantic_diff(a, c, before_snapshot=sibling, after_snapshot=tip)
    with pytest.raises(SemanticDiffError, match="both"):
        semantic_diff(a, c, before_snapshot=root)


def test_alias_literal_and_nested_ordering() -> None:
    before = document(scene(0, *BEATS))
    turn = DialogueV2(
        id="speaker",
        character="ALICE (V.O.)",
        segments=[
            DialogueSegment(kind="parenthetical", text="(softly)"),
            DialogueSegment(kind="line", text="The silver kettle waits by the stove."),
            DialogueSegment(kind="line", text="Move the green tray away from the window."),
        ],
    )
    before.scenes[0].elements.append(turn)
    after = before.model_copy(deep=True)
    target = after.scenes[0].elements[-1]
    assert isinstance(target, DialogueV2)
    target.character = "Alice Cooper (O.S.)"
    target.segments = [target.segments[0], target.segments[2], target.segments[1]]
    result = semantic_diff(
        before,
        after,
        config=SemanticDiffConfig(
            scene=SceneMatchingConfig(
                normalization=NormalizationConfig("tolerant", aliases={"Alice Cooper": "Alice"})
            )
        ),
    )
    cue = next(c for c in result.changes if c.entity == "scene_element" and c.kind == "modified")
    assert cue.speaker_key_agrees is True
    assert [(f.field, f.before, f.after) for f in cue.fields] == [
        ("cue", "ALICE (V.O.)", "Alice Cooper (O.S.)"),
        ("modifiers", ["V.O."], ["O.S."]),
    ]
    assert result.summary.counts["dialogue_segment.reordered"] == 2
    assert result.summary.counts["dialogue"] == 1


def test_formatting_with_equivalent_runs() -> None:
    a = document(scene(0, *BEATS))
    action = a.scenes[0].elements[0]
    assert isinstance(action, ActionV2)
    action.inline_spans = [InlineSpan(text=action.text, bold=True)]
    b = a.model_copy(deep=True)
    formatted = b.scenes[0].elements[0]
    assert isinstance(formatted, ActionV2)
    formatted.inline_spans = [
        InlineSpan(text=action.text[:6], bold=True),
        InlineSpan(text=action.text[6:], bold=True),
    ]
    assert semantic_diff(a, b).changes == ()
    formatted.inline_spans[-1].italic = True
    result = semantic_diff(a, b)
    assert result.summary.counts["formatting"] == 1
    assert result.changes[0].fields[0].field == "inline"


def transformations(kind: str) -> tuple[ScriptDocumentV2, ScriptDocumentV2]:
    single = document(scene(0, *BEATS, heading="INT. THEATER - NIGHT"))
    fragments = document(
        scene(0, *BEATS[:4], heading="INT. THEATER - NIGHT"),
        scene(1, *BEATS[4:], heading="EXT. GARDEN - DAY"),
    )
    return (single, fragments) if kind == "split" else (fragments, single)


@pytest.mark.parametrize("kind", ["split", "merge"])
def test_candidate_and_accepted_lineage_structure(kind: str) -> None:
    a, b = transformations(kind)
    result = semantic_diff(a, b)
    assert not result.changes
    assert result.status == "unresolved"
    assert result.candidates[0].kind == kind
    engine = IdentityEngine()
    root = engine.initialize(a, lineage_id="kettle", revision_id="A")
    stage = engine.advance(a, b, base_snapshot=root, target_revision_id="B")
    (pending,) = stage.pending
    choice = IdentityDecision(
        kind="accept_transformation",
        context_key=stage.context_key,
        candidate_index=0,
        continuation=(pending.target if kind == "split" else pending.base)[0],
    )
    tip = engine.advance(
        a, b, base_snapshot=root, target_revision_id="B", decisions=(choice,)
    ).snapshot
    assert tip
    report = semantic_diff(a, b, before_snapshot=root, after_snapshot=tip)
    structural = next(change for change in report.changes if change.kind == kind)
    assert structural.structure and structural.structure.relationship.continuation_id
    assert report.summary.counts["scene_element.reparented"] == 2
    assert report.summary.counts.get("scene.added", 0) == 0
    assert report.summary.counts.get("scene.removed", 0) == 0


def test_ambiguity_budget_and_report_limit() -> None:
    a = document(scene(0, *BEATS), scene(1, *BEATS, heading="INT. ROOM 0 - DAY"))
    b = a.model_copy(deep=True)
    assert not semantic_diff(a, b).changes
    assert semantic_diff(a, b).summary.ambiguous_occurrences == 4
    b.metadata.title = "New title"
    bounded = semantic_diff(
        a, b, config=SemanticDiffConfig(scene=SceneMatchingConfig(max_pair_evaluations=1))
    )
    assert [change.entity for change in bounded.changes] == ["document"]
    assert bounded.summary.unresolved_occurrences > 0
    assert bounded.status == "partial"
    compact = semantic_diff(document(), b, config=SemanticDiffConfig(max_changes=0))
    assert not compact.changes
    assert compact.summary.change_records == compact.summary.omitted_changes >= 1


def test_unicode_text_offsets_and_limits() -> None:
    before = document()
    after = document()
    before.metadata.title = "I\u0307pek 😺\r\nno no no"
    after.metadata.title = "İpek 🐈\nno artık no!"
    field = semantic_diff(before, after).changes[0].fields[0]
    assert field.before == "İpek 😺\nno no no"
    assert field.after == after.metadata.title
    assert [edit.kind for edit in field.text_changes] == ["replace", "replace", "insert"]
    stops = (0, 0)
    for edit in field.text_changes:
        i, j = edit.before_range
        k, m = edit.after_range
        assert isinstance(field.before, str) and isinstance(field.after, str)
        assert stops[0] <= i <= j <= len(field.before)
        assert stops[1] <= k <= m <= len(field.after)
        assert field.before[i:j] == edit.before and field.after[k:m] == edit.after
        stops = j, m
    assert field.text_changes[0].before_range == (5, 6)
    bounded = semantic_diff(before, after, config=SemanticDiffConfig(max_text_work=0))
    assert bounded.status == "complete"
    assert bounded.changes[0].fields[0].text_detail == "omitted"
    assert bounded.summary.omitted_text_details == 1


def test_hashseed_determinism() -> None:
    command = """
from rtfs.core.revision import semantic_diff
from rtfs.core.models_v2 import *
m = ScriptMetadataV2(title='Title', url='', source='test')
a = ScriptDocumentV2(metadata=m, preamble=[NoteElement(id='n', text='Brew the chamomile tea.')])
b = a.model_copy(deep=True)
b.preamble[0].text = 'Brew the chamomile tea twice.'
b.metadata.title_page = TitlePageMetadata(extra={name: name for name in {'Name', 'Date', 'Artist'}})
print(semantic_diff(a, b).model_dump_json())
"""
    outputs = [
        subprocess.check_output(
            [sys.executable, "-c", command], env={**os.environ, "PYTHONHASHSEED": seed}
        )
        for seed in ("1", "991")
    ]
    assert outputs[0] == outputs[1]


def test_competing_transformations_remain_evidence() -> None:
    a, _ = transformations("split")
    b = document(
        scene(2, *BEATS[:3], heading="EXT. PARK - DAY"),
        scene(3, *BEATS[3:], heading="EXT. GARDEN - DAWN"),
        scene(4, *BEATS[:3], heading="EXT. PARK - DAY"),
        scene(5, *BEATS[3:], heading="EXT. GARDEN - DAWN"),
    )
    result = semantic_diff(a, b)
    assert result.conflicts
    assert len(result.candidates) == 2
    assert not result.changes


def test_legacy_parenthetical_and_line_order_are_separate() -> None:
    a = document(scene(0, *BEATS))
    spoken = DialogueV2(
        id="legacy",
        character="ALICE",
        parentheticals=["(very softly)"],
        lines=["Bring the paper cranes upstairs.", "Close the shutters beside the balcony."],
    )
    a.scenes[0].elements.append(spoken)
    b = a.model_copy(deep=True)
    ordered = b.scenes[0].elements[-1]
    assert isinstance(ordered, DialogueV2)
    ordered.segments = [
        DialogueSegment(kind="line", text=spoken.lines[0]),
        DialogueSegment(kind="parenthetical", text=spoken.parentheticals[0]),
        DialogueSegment(kind="line", text=spoken.lines[1]),
    ]
    report = semantic_diff(a, b)
    assert not report.changes
    assert {item.code for item in report.diagnostics} == {"legacy_order_unavailable"}


def test_unrelated_cues_cannot_establish_dialogue_continuity() -> None:
    a = fountain("INT. STUDIO - DAY\n\nALICE\nPull the silver lever slowly.")
    b = a.model_copy(deep=True)
    talk = b.scenes[0].elements[0]
    assert isinstance(talk, DialogueV2)
    talk.character = "BOB"
    report = semantic_diff(a, b)
    assert all(
        not (change.before and change.after and change.before[0].subtype == "dialogue")
        for change in report.changes
    )


def test_options_bound_change_bytes_and_unchanged_details() -> None:
    a = document(scene(0, *BEATS))
    b = a.model_copy(deep=True)
    b.metadata.title = "Draft"
    report = semantic_diff(
        a, b, config=SemanticDiffConfig(max_change_bytes=1, include_unchanged=True, max_unchanged=1)
    )
    assert report.status == "partial"
    assert report.changes == ()
    assert report.summary.change_records == report.summary.omitted_changes == 1
    assert sum(report.summary.unchanged.values()) == 7
    assert len(report.unchanged) == 1
    assert report.summary.omitted_unchanged == 6
    assert {item.code for item in report.diagnostics} == {"change_limit", "unchanged_detail_limit"}


@pytest.mark.parametrize("reverse", [False, True])
def test_dual_turn_addition_and_removal_are_nested(reverse: bool) -> None:
    a = fountain(
        "INT. STUDIO - DAY\n\nThe work lights flash above the rehearsal stage.\n\n"
        "ALICE\nSlide the silver lantern into the cabinet.\n\n"
        "BOB ^\nBring the folding chair beside the red curtain."
    )
    from rtfs.core.models_v2 import DualDialogueGroup

    assert any(isinstance(item, DualDialogueGroup) for item in a.scenes[0].elements)
    b = a.model_copy(deep=True)
    group = next(item for item in b.scenes[0].elements if isinstance(item, DualDialogueGroup))
    group.turns.append(
        DialogueV2(id="extra-turn", character="CHEN", lines=["Check the clock in the hall."])
    )
    engine = IdentityEngine()
    before, after = (b, a) if reverse else (a, b)
    root = engine.initialize(before, lineage_id="dual", revision_id="A")
    tip = engine.advance(before, after, base_snapshot=root, target_revision_id="B").snapshot
    assert tip
    report = semantic_diff(before, after, before_snapshot=root, after_snapshot=tip)
    kind = "removed" if reverse else "added"
    assert report.summary.counts[f"dual_turn.{kind}"] == 1
    assert f"dialogue_segment.{kind}" not in report.summary.counts
    assert not any(change.kind == "reordered" for change in report.changes)
