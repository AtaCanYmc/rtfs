from __future__ import annotations

import json
import math
import os
import random
import subprocess
import sys
from dataclasses import asdict, replace
from itertools import combinations
from pathlib import Path
from unittest.mock import patch

import pytest

from rtfs.core.identity import (
    ElementMatchingConfig,
    ElementOccurrence,
    SceneMatchingConfig,
    TransformationConfig,
    analyze_correspondence,
    match_elements,
)
from rtfs.core.identity.elements import _lcs
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueSegment,
    DialogueV2,
    DualDialogueGroup,
    NoteElement,
    SceneElementV2,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
)

ROOT = Path(__file__).resolve().parents[2]
LINES = (
    "Copper gears clatter against the casing.",
    "Ivory shutters rattle beside the balcony.",
    "Blue curtains fall across the stage.",
    "Amber lamps flicker above the rafters.",
    "Marble tiles crack beneath the piano.",
    "Paper cranes drift through the skylight.",
)


def _scene(i: int, *texts: str, heading: str | None = None) -> SceneV2:
    return SceneV2(
        id=f"scene-{i}",
        scene_number=i + 1,
        heading=heading or f"INT. ROOM {i} - DAY",
        elements=[ActionV2(id=f"beat-{i}-{j}", text=text) for j, text in enumerate(texts)],
    )


def _document(*scenes: SceneV2) -> ScriptDocumentV2:
    return ScriptDocumentV2(
        metadata=ScriptMetadataV2(title="Correspondence", source="local", url=""),
        scenes=list(scenes),
    )


def test_lcs_matches_independent_subsequence_oracle() -> None:
    rng = random.Random(1803)
    for _ in range(120):
        a = [rng.choice("ABC") for _ in range(rng.randrange(7))]
        b = [rng.choice("ABC") for _ in range(rng.randrange(7))]

        def subsequences(text: list[str]) -> set[tuple[str, ...]]:
            return {values for n in range(len(text) + 1) for values in combinations(text, n)}

        expected = max(map(len, subsequences(a) & subsequences(b)))
        alignment = _lcs(a, b)
        assert len(alignment) == expected
        assert all(a[i] == b[j] for i, j in alignment)
        assert all(
            i1 < i2 and j1 < j2
            for (i1, j1), (i2, j2) in zip(alignment, alignment[1:], strict=False)
        )
        assert alignment == _lcs(a, b)


def test_fixture_quality_and_hash_seed_determinism() -> None:
    command = [sys.executable, str(ROOT / "scripts" / "evaluate_element_correspondence.py")]
    results = [
        subprocess.check_output(
            command, env={**os.environ, "PYTHONHASHSEED": seed, "PYTHONIOENCODING": "utf-8"}
        )
        for seed in ("18", "930")
    ]
    assert results[0] == results[1]
    quality = json.loads(results[0])
    assert len(quality["cases"]) >= 33
    assert quality["failed_cases"] == 0
    assert all(metric["correct"] and not metric["false"] for metric in quality["metrics"].values())


def _resolve(
    doc: ScriptDocumentV2,
    ref: ElementOccurrence,
) -> SceneElementV2 | DialogueSegment:
    if ref.scene is None:
        roots = doc.preamble
    else:
        scene = doc.scenes[ref.scene.index]
        assert scene.id == ref.scene.parser_scene_id
        roots = scene.elements
    node: SceneElementV2 | DialogueSegment = roots[ref.path[0]]
    for i in ref.path[1:]:
        if isinstance(node, DualDialogueGroup):
            node = node.turns[i]
        else:
            assert isinstance(node, DialogueV2)
            node = node.segments[i]
    if isinstance(node, DialogueSegment):
        assert ref.parser_element_id is None and node.kind == ref.element_type
    else:
        assert node.id == ref.parser_element_id and node.type == ref.element_type
    return node


def test_nested_references_resolve_and_inputs_are_unchanged() -> None:
    left = _document(_scene(0, *LINES[:3]))
    left.preamble = [NoteElement(id="pre", text="Remember the brass gears.")]
    group = DualDialogueGroup(
        id="group",
        turns=[
            DialogueV2(
                id="a",
                character="ALICE",
                segments=[
                    DialogueSegment(kind="parenthetical", text="quietly"),
                    DialogueSegment(kind="line", text="The silver curtains draw slowly."),
                ],
            ),
            DialogueV2(
                id="b",
                character="BOB",
                segments=[
                    DialogueSegment(kind="line", text="The blue lantern stays outside."),
                ],
            ),
        ],
    )
    left.scenes[0].elements.append(group)
    right = left.model_copy(deep=True)
    changed = right.scenes[0].elements[-1]
    assert isinstance(changed, DualDialogueGroup)
    changed.turns.reverse()
    changed.turns[0].segments[0].text = "The blue lantern stays inside."
    original = (left.model_dump(), right.model_dump())
    result = analyze_correspondence(left, right)
    assert result == analyze_correspondence(left, right)
    assert original == (left.model_dump(), right.model_dump())
    assert len(result.scene_elements) == 1
    assert len(result.preamble.matches) == 1
    group_result = result.scene_elements[0].elements.matches[-1]
    assert group_result.content_changed and group_result.nested
    assert len(group_result.nested.matches) == 2

    scopes = [result.preamble, result.scene_elements[0].elements]
    seen_a, seen_b = set(), set()
    for scope in scopes:
        for match in scope.matches:
            assert match.base not in seen_a and match.target not in seen_b
            seen_a.add(match.base)
            seen_b.add(match.target)
            assert match.base.side == "base" and match.target.side == "target"
            _resolve(left, match.base)
            _resolve(right, match.target)
            assert match.base.element_type == match.target.element_type
            assert math.isfinite(match.similarity.score) and 0.70 <= match.similarity.score <= 1
            if match.nested is not None:
                scopes.append(match.nested)
    assert any(len(ref.path) == 3 for ref in seen_a)
    json.dumps(asdict(result), ensure_ascii=False, allow_nan=False)


def test_legacy_dialogue_summaries_have_paths_and_ordered_segments_take_precedence() -> None:
    legacy = DialogueV2(id="legacy", character="ALICE", parentheticals=["calmly"], lines=["Hello."])
    modern = DialogueV2(
        id="modern",
        character="ALICE",
        lines=["Obsolete"],
        parentheticals=["Obsolete"],
        segments=[
            DialogueSegment(kind="parenthetical", text="calmly"),
            DialogueSegment(kind="line", text="Hello."),
        ],
    )
    left, right = _scene(0), _scene(0)
    left.elements = [legacy]
    right.elements = [modern]
    result = match_elements(left, right)
    assert not result.matches[0].content_changed
    assert result.matches[0].nested
    assert [
        (m.base.path, m.target.path, m.base.element_type) for m in result.matches[0].nested.matches
    ] == [((0, 0), (0, 0), "parenthetical"), ((0, 1), (0, 1), "line")]


def test_repeated_dual_turns_remain_ambiguous() -> None:
    turns = [
        DialogueV2(id=f"turn-{i}", character="ALICE", lines=["Take the silver key."])
        for i in range(2)
    ]
    scene = _scene(0)
    scene.elements = [DualDialogueGroup(id="group", turns=turns)]
    result = match_elements(scene, scene)
    assert len(result.matches) == 1 and result.matches[0].nested
    assert not result.matches[0].nested.matches
    assert len(result.matches[0].nested.ambiguous) == 4


def test_bound_scene_evidence_reuse_and_reject_mismatch() -> None:
    left = _document(_scene(0, *LINES[:3]))
    right = _document(_scene(0, *LINES[:3]))
    result = analyze_correspondence(left, right)
    with patch("rtfs.core.identity.correspondence.match_scenes", side_effect=AssertionError):
        assert analyze_correspondence(left, right, scene_evidence=result.scene_evidence) == result
    other = _document(_scene(0, *LINES[3:]))
    with pytest.raises(ValueError, match="incompatible"):
        analyze_correspondence(left, other, scene_evidence=result.scene_evidence)
    with pytest.raises(ValueError, match="incompatible"):
        analyze_correspondence(
            left,
            right,
            scene_evidence=result.scene_evidence,
            scene_config=SceneMatchingConfig(minimum_score=0.8),
        )
    invalid = replace(result.scene_evidence, result=replace(result.scenes, matches=()))
    with pytest.raises(ValueError, match="occurrences"):
        analyze_correspondence(left, right, scene_evidence=invalid)


def test_scope_limit_reports_remaining_refs_without_expanding_them() -> None:
    scene = _scene(0, *(["Repeated entry."] * 100))
    result = match_elements(scene, scene, config=ElementMatchingConfig(max_elements_per_scope=3))
    assert result.limit == "element_scope_limit"
    assert len(result.unresolved_base) == len(result.unresolved_target) == 3
    assert result.unresolved_base_omitted == result.unresolved_target_omitted == 97
    assert not result.unmatched_base and not result.unmatched_target


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({"max_pair_evaluations": 2}, "element_candidate_limit"),
        ({"max_feature_nodes": 4}, "element_feature_limit"),
        ({"max_feature_chars": 155}, "element_text_limit"),
    ],
)
def test_aggregate_budgets_leave_later_scopes_unresolved(
    options: dict[str, int], expected: str
) -> None:
    doc = _document(_scene(0, *LINES[:2]), _scene(1, *LINES[2:4]))
    config = ElementMatchingConfig(**options)
    result = analyze_correspondence(doc, doc, element_config=config)
    assert len(result.scene_elements) == 2
    assert expected in result.diagnostics
    failed = result.scene_elements[-1].elements
    assert failed.limit == expected
    assert len(failed.unresolved_base) == len(failed.unresolved_target) == 2
    assert not failed.unmatched_base and not failed.unmatched_target
    assert result.work.feature_nodes <= config.max_feature_nodes
    assert result.work.feature_chars <= config.max_feature_chars
    assert result.work.pair_evaluations <= config.max_pair_evaluations


def test_assignment_budget_preserves_unresolved_competing_duplicates() -> None:
    base = _scene(0, *([LINES[0]] * 10))
    result = analyze_correspondence(
        _document(base),
        _document(base),
        element_config=ElementMatchingConfig(max_assignment_work=1),
    )
    assert result.scene_elements[0].elements.limit == "element_assignment_limit"
    assert len(result.scene_elements[0].elements.unresolved_base) == 10
    assert result.work.assignment_work <= 1


def test_nested_scope_budget_reports_child_occurrences_without_unmatching_parent() -> None:
    scene = _scene(0)
    scene.elements = [
        DialogueV2(id=str(i), character=cue, lines=[line])
        for i, (cue, line) in enumerate(zip(("ANA", "BOB"), LINES[:2], strict=True))
    ]
    result = analyze_correspondence(
        _document(scene),
        _document(scene),
        element_config=ElementMatchingConfig(max_nested_scopes=1),
    )
    parent = result.scene_elements[0].elements
    assert len(parent.matches) == 2
    assert parent.matches[1].nested and parent.matches[1].nested.limit == "nested_scope_limit"
    assert result.work.nested_scopes == 1


def test_split_coverage_preserves_scene_evidence_and_each_occurrence_is_used_once() -> None:
    before = _document(_scene(0, *LINES, heading="INT. THEATER - NIGHT"))
    after = _document(
        _scene(0, *LINES[:4], heading="INT. THEATER - NIGHT"),
        _scene(1, *LINES[4:], heading="EXT. GARDEN - DAY"),
    )
    result = analyze_correspondence(before, after)
    (split,) = result.transformations
    assert split.kind == "split" and split.anchor is not None
    assert split.anchor == (result.scenes.matches[0].base, result.scenes.matches[0].target)
    assert [ref.index for ref in result.scenes.unmatched_target] == [1]
    assert split.base_coverage == split.target_coverage == split.ordered_fraction == 1
    assert len({match.base for match in split.elements}) == len(split.elements) == 6
    assert len({match.target for match in split.elements}) == 6
    for match in split.elements:
        _resolve(before, match.base)
        _resolve(after, match.target)


def test_adjacent_reversal_is_not_a_split_and_alignment_budget_is_explicit() -> None:
    before = _document(_scene(0, *LINES))
    reversed_fragments = _document(_scene(8, *LINES[3:]), _scene(9, *LINES[:3]))
    assert not analyze_correspondence(before, reversed_fragments).transformations
    altered = "Amber lamps blink above the rafters."
    after = _document(_scene(8, *LINES[:3]), _scene(9, altered, *LINES[4:]))
    full = analyze_correspondence(before, after)
    assert len(full.transformations) == 1 and full.work.transformation_alignment_cells > 1
    partial = analyze_correspondence(
        before, after, transformation_config=TransformationConfig(max_alignment_cells=1)
    )
    assert not partial.transformations and not partial.transformation_complete
    assert "transformation_alignment_limit" in partial.diagnostics
    assert partial.scenes == full.scenes


def test_transformation_enumeration_budget_is_bounded() -> None:
    base = _document(_scene(0, *LINES))
    target = _document(
        _scene(2, *LINES[:3]), _scene(3, *LINES[3:]), _scene(4, *LINES[:3]), _scene(5, *LINES[3:])
    )
    result = analyze_correspondence(
        base, target, transformation_config=TransformationConfig(max_probes=1)
    )
    assert result.work.transformation_probes == 1
    assert not result.transformation_complete
    assert "transformation_probe_limit" in result.diagnostics


@pytest.mark.parametrize("value", [0, -1, float("nan"), float("inf")])
def test_invalid_transformation_coverage_rejected(value: float) -> None:
    with pytest.raises(ValueError):
        TransformationConfig(minimum_coverage=value)


def test_repeated_segments_without_unique_context_stay_ambiguous() -> None:
    left = _scene(0)
    left.elements = [DialogueV2(id="d", character="ANA", lines=["Hello there.", "Hello there."])]
    right = left.model_copy(deep=True)
    result = match_elements(left, right)
    nested = result.matches[0].nested
    assert nested and not nested.matches
    assert len(nested.ambiguous) == 4


def test_same_dual_speakers_with_wholly_different_dialogue_are_unmatched() -> None:
    left, right = _scene(0), _scene(0)
    for scene, texts in ((left, LINES[:2]), (right, LINES[4:])):
        scene.elements = [
            DualDialogueGroup(
                id="g",
                turns=[
                    DialogueV2(id=cue, character=cue, lines=[line])
                    for cue, line in zip(("ANA", "BOB"), texts, strict=True)
                ],
            )
        ]
    result = match_elements(left, right)
    assert result.unmatched_base[0].element_type == "dual_dialogue"
    assert result.unmatched_target[0].element_type == "dual_dialogue"
    assert not result.matches
