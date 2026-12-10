from __future__ import annotations

import json
import math
import os
import random
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from rtfs.core.identity import (
    STRICT,
    NormalizationConfig,
    SceneMatchingConfig,
    SceneMatchingResult,
    SimilarityWeights,
    compare_scene_features,
    extract_scene_features,
    match_scenes,
    prepare_scene_matching,
)
from rtfs.core.identity.assignment import Pair, _maximum_weight_assignment
from rtfs.core.identity.matching import _solve
from rtfs.core.models_v2 import (
    ActionV2,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
)

ROOT = Path(__file__).resolve().parents[2]


def _doc(*excerpts: tuple[str, str | None]) -> ScriptDocumentV2:
    return ScriptDocumentV2(
        metadata=ScriptMetadataV2(title="Scene test", source="local", url=""),
        scenes=[
            SceneV2(
                id=f"scene-{i}",
                scene_number=i + 1,
                heading=heading,
                elements=[ActionV2(id=f"action-{i}", text=text)] if text is not None else [],
            )
            for i, (heading, text) in enumerate(excerpts)
        ],
    )


def _assert_partition(result: SceneMatchingResult, base: int, target: int) -> None:
    for side, count in (("base", base), ("target", target)):
        found = [
            *(getattr(match, side).index for match in result.matches),
            *(scene.index for group in result.ambiguous for scene in getattr(group, side)),
            *(scene.index for scene in getattr(result, f"unmatched_{side}")),
            *(scene.index for scene in getattr(result, f"unresolved_{side}")),
        ]
        assert sorted(found) == list(range(count))


def _exhaustive(
    base: tuple[int, ...], target: tuple[int, ...], weights: dict[Pair, float]
) -> float:
    if not base:
        return 0
    left, rest = base[0], base[1:]
    values = [_exhaustive(rest, target, weights)]
    for right in target:
        if (left, right) in weights:
            remaining = tuple(j for j in target if j != right)
            values.append(weights[left, right] + _exhaustive(rest, remaining, weights))
    return max(values)


def test_global_assignment_beats_greedy_and_does_not_maximize_cardinality() -> None:
    scores = {(0, 0): 0.95, (0, 1): 0.90, (1, 0): 0.89, (1, 1): 0.60}
    eligible = {pair: score for pair, score in scores.items() if score >= 0.70}
    output = _solve(eligible, SceneMatchingConfig())
    assert output.selected == {(0, 1), (1, 0)}
    assert output.report.objective == pytest.approx(1.79)
    assert output.report.optimal_for_retained_graph
    assert output.report.components_solved == 1
    assert not output.unstable
    scores = {(0, 0): 0.95, (0, 1): 0.40, (1, 0): 0.40}
    assert _maximum_weight_assignment((0, 1), (0, 1), scores) == ((0, 0),)


def test_assignment_matches_exhaustive_oracle_on_sparse_rectangular_graphs() -> None:
    rng = random.Random(5018)
    for n in range(5):
        for m in range(5):
            base = tuple(range(n))
            target = tuple(range(m))
            for _ in range(8):
                weights = {
                    (i, j): rng.choice((0.1, 0.4, 0.7, 0.9))
                    for i in base
                    for j in target
                    if rng.random() < 0.60
                }
                expected = _exhaustive(base, target, weights)
                actual = _maximum_weight_assignment(base, target, weights)
                assert all(edge in weights for edge in actual)
                assert len({i for i, _ in actual}) == len({j for _, j in actual}) == len(actual)
                assert sum(weights[pair] for pair in actual) == pytest.approx(expected)
                if actual:
                    excluded = actual[0]
                    alternative = _maximum_weight_assignment(
                        base, target, weights, excluded=excluded
                    )
                    allowed = {edge: weight for edge, weight in weights.items() if edge != excluded}
                    assert all(edge in allowed for edge in alternative)
                    assert sum(allowed[pair] for pair in alternative) == pytest.approx(
                        _exhaustive(base, target, allowed)
                    )


def test_global_alternative_flags_every_changed_edge_but_not_disconnected_match() -> None:
    weights = {
        (0, 0): 0.95,
        (0, 1): 0.90,
        (1, 0): 0.90,
        (1, 1): 0.87,
        (2, 2): 0.85,
    }
    config = SceneMatchingConfig(ambiguity_margin=0.03)
    solved = _solve(weights, config)
    assert solved.report.components_solved == 2
    assert solved.report.ambiguity_checks == 3
    assert solved.unstable == {(0, 0), (0, 1), (1, 0), (1, 1)}
    assert (2, 2) in solved.selected and (2, 2) not in solved.unstable


def test_evidence_availability_and_effective_weights() -> None:
    empty = extract_scene_features(_doc(("", "")).scenes[0])
    missing = extract_scene_features(_doc(("", None)).scenes[0])
    text = extract_scene_features(_doc(("INT. ROOM - DAY", "Blue curtains fall softly.")).scenes[0])
    empty_score = compare_scene_features(empty, empty)
    assert empty_score.score == 0
    assert not empty_score.sufficient_evidence
    assert {f.name: f.availability for f in empty_score.features} == {
        "dialogue": "both_missing",
        "action": "both_empty",
        "heading": "both_empty",
        "characters": "both_missing",
        "context": "both_missing",
    }
    for scene, availability in ((empty, "one_empty"), (missing, "one_missing")):
        score = compare_scene_features(text, scene)
        action = next(f for f in score.features if f.name == "action")
        assert action.availability == availability
        assert action.score == 0.0 and action.effective_weight > 0
    exact = compare_scene_features(text, text)
    assert exact.score == 1
    assert exact.sufficient_evidence and exact.shared_body_tokens == 4
    assert sum(f.effective_weight for f in exact.features) == pytest.approx(1.0)


def test_threshold_is_inclusive_and_below_threshold_edges_are_forbidden() -> None:
    before = _doc(("INT. ROOM - DAY", "Blue curtains fall softly."))
    after = _doc(("INT. ROOM - DAY", "Blue curtains sway softly."))
    pair = compare_scene_features(
        extract_scene_features(before.scenes[0]), extract_scene_features(after.scenes[0])
    )
    assert 0.70 <= pair.score < 1.0
    at_floor = match_scenes(before, after, config=SceneMatchingConfig(minimum_score=pair.score))
    above_floor = match_scenes(
        before, after, config=SceneMatchingConfig(minimum_score=pair.score + 0.00001)
    )
    assert len(at_floor.matches) == 1
    assert above_floor.matches == () and len(above_floor.unmatched_base) == 1
    assert above_floor.candidates.below_threshold_pairs == 1


def test_unique_exact_edge_can_abstain_when_a_modified_competitor_is_close() -> None:
    original = (
        "INT. ROOM - DAY",
        "Blue curtains fall softly beside the old brass curtain rail "
        "above a battered wooden bench.",
    )
    edited = (
        "INT. ROOM - DAY",
        "Blue curtains fell softly beside the old brass curtain rail "
        "above a battered wooden bench.",
    )
    base = _doc(original)
    target = _doc(original, edited)
    result = match_scenes(
        base, target, config=SceneMatchingConfig(weights=SimilarityWeights(context=0.0))
    )
    assert not result.matches
    assert [i.index for i in result.ambiguous[0].target] == [0, 1]
    assert {c.method for c in result.ambiguous[0].candidates} == {"exact_content", "similarity"}
    assert "alternate_assignment" in result.ambiguous[0].reasons
    _assert_partition(result, 1, 2)


def test_moved_edited_scene_found_without_neighbor_or_heading_key() -> None:
    base = _doc(
        ("INT. NORTH WING LAB - DAY", "Amira examines quartz seals inside the spectrometer."),
        *[(f"EXT. BAY {i} - NIGHT", f"herons scatter over inlet{i} at sundown") for i in range(30)],
    )
    target = base.model_copy(deep=True)
    moved = target.scenes.pop(0)
    moved.heading = "EXT. NORTH WING LAB - DAY"
    assert isinstance(moved.elements[0], ActionV2)
    moved.elements[0].text = "Amira examines quartz seals inside the spectrometer again."
    target.scenes.append(moved)
    result = match_scenes(base, target)
    match = next(match for match in result.matches if match.base.index == 0)
    assert (match.target.index, match.index_shift) == (30, 30)
    assert match.strict_content_changed and match.relative_order_changed
    assert match.candidate.method == "similarity"
    assert not result.unmatched_base and not result.unmatched_target
    _assert_partition(result, 31, 31)


@pytest.mark.parametrize(
    ("limits", "reason"),
    [
        ({"max_document_scenes": 1}, "document_scene_limit"),
        ({"max_evidence_chars_per_scene": 1}, "scene_evidence_limit"),
        ({"max_index_entries": 1}, "index_entry_limit"),
        ({"max_pair_evaluations": 1}, "pair_evaluation_limit"),
        ({"max_posting_visits": 1}, "posting_visit_limit"),
        ({"max_candidates_per_scene": 1}, "candidate_degree_limit"),
        ({"max_assignment_work": 1}, "assignment_work_limit"),
    ],
)
def test_hard_search_budgets_leave_occurrences_unresolved(
    limits: dict[str, int], reason: str
) -> None:
    config = SceneMatchingConfig(**limits)
    doc = _doc(*[("EXT. HARBOR - DAY", "Two fishing boats drift slowly.")] * 2)
    result = match_scenes(doc, doc, config=config)
    assert reason in result.diagnostics
    assert not result.matches and not result.ambiguous
    assert not result.unmatched_base and not result.unmatched_target
    assert len(result.unresolved_base) == len(result.unresolved_target) == 2
    assert result.candidates.generated_pairs <= config.max_pair_evaluations
    assert result.candidates.scored_pairs <= config.max_pair_evaluations
    assert result.candidates.posting_visits <= config.max_posting_visits
    assert result.candidates.index_entries <= config.max_index_entries
    assert result.assignment.work_units <= config.max_assignment_work
    if reason == "candidate_degree_limit":
        assert result.candidates.retained_pairs == 2 and result.candidates.pruned_pairs == 2
    _assert_partition(result, 2, 2)


def test_omitted_broad_token_posting_never_turns_unsearched_occurrences_into_deletions() -> None:
    before = _doc(
        ("INT. ROOM - DAY", "Crowds circle the courthouse."),
        ("EXT. ROAD - DAY", "Crowds circle the fountain."),
    )
    after = _doc(
        ("INT. KIOSK - NIGHT", "Crowds circle the lamppost."),
        ("EXT. PARK - NIGHT", "Crowds circle the park."),
    )
    result = match_scenes(before, after, config=SceneMatchingConfig(max_fuzzy_posting_size=1))
    assert result.candidates.omitted_fuzzy_keys > 0
    assert result.candidates.budget_exhausted
    assert result.candidates.scored_pairs == 0
    assert result.diagnostics == ("fuzzy_posting_limit",)
    assert len(result.unresolved_base) == len(result.unresolved_target) == 2
    _assert_partition(result, 2, 2)


def test_component_work_limit_leaves_an_independent_match_intact() -> None:
    repeated = ("EXT. HARBOR - DAY", "Fishing boats drift around buoys.")
    unique = ("INT. SHOP - NIGHT", "Ana counts copper coins.")
    doc = _doc(unique, repeated, repeated)
    result = match_scenes(doc, doc, config=SceneMatchingConfig(max_assignment_work=4))
    assert [(m.base.index, m.target.index) for m in result.matches] == [(0, 0)]
    assert [scene.index for scene in result.unresolved_base] == [1, 2]
    assert not result.assignment.optimal_for_retained_graph
    _assert_partition(result, 3, 3)


def test_precomputed_policy_and_version_are_checked() -> None:
    doc = _doc(("INT. ROOM - DAY", "Blue curtains fall softly."))
    prepared = prepare_scene_matching(doc)
    assert match_scenes(prepared, doc) == match_scenes(doc, doc)
    for policy in (
        replace(prepared.tolerant, fingerprint_version="unknown"),
        replace(prepared.tolerant, normalization_version="unknown"),
        replace(prepared.tolerant, config=STRICT),
    ):
        with pytest.raises(ValueError, match="incompatible fingerprint policy"):
            match_scenes(replace(prepared, tolerant=policy), doc)
    alias_config = SceneMatchingConfig(
        normalization=NormalizationConfig("tolerant", aliases={"Robert": "Bob"})
    )
    with pytest.raises(ValueError, match="incompatible fingerprint policy"):
        match_scenes(prepared, doc, config=alias_config)
    with pytest.raises(ValueError, match="inconsistent occurrences"):
        match_scenes(replace(prepared, strict_fingerprints=()), doc)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"minimum_score": float("nan")},
        {"ambiguity_margin": float("inf")},
        {"minimum_signal_score": -0.01},
        {"minimum_signals": 6},
        {"max_document_scenes": 0},
        {"max_candidates_per_scene": 1.5},
        {"max_assignment_work": -1},
        {"normalization": STRICT},
    ],
)
def test_invalid_config_is_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        SceneMatchingConfig(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"dialogue": -1},
        {"heading": float("inf")},
        {"action": float("nan")},
        {"dialogue": 0, "action": 0, "heading": 0, "characters": 0, "context": 0},
        {"dialogue": 0, "action": 0},
    ],
)
def test_invalid_similarity_weights_are_rejected(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        SimilarityWeights(**kwargs)


def test_empty_matching_and_explicit_unmatched() -> None:
    empty = _doc()
    nonempty = _doc(("INT. ROOM - DAY", "Blue curtains fall softly."))
    result = match_scenes(empty, empty)
    _assert_partition(result, 0, 0)
    result = match_scenes(empty, nonempty)
    assert [s.index for s in result.unmatched_target] == [0]
    assert result.assignment.optimal_for_retained_graph
    _assert_partition(result, 0, 1)


def test_no_input_mutation_and_matching_invariants() -> None:
    first = _doc(
        ("INT. ROOM - DAY", "Blue curtains fall softly."),
        ("EXT. FIELD - DAY", "Crows circle a towering oak."),
    )
    second = _doc(
        ("EXT. FIELD - DAY", "Crows circle a towering oak."),
        ("INT. ROOM - DAY", "Blue curtains fall softly."),
        ("EXT. SEA - NIGHT", "The bow sinks suddenly."),
    )
    raw = (first.model_dump(), second.model_dump())
    config = SceneMatchingConfig()
    result = match_scenes(first, second, config=config)
    assert result == match_scenes(first, second, config=config)
    assert raw == (first.model_dump(), second.model_dump())
    assert len(result.matches) == 2
    for match in result.matches:
        assert match.base.parser_scene_id == first.scenes[match.base.index].id
        assert match.target.parser_scene_id == second.scenes[match.target.index].id
        assert math.isfinite(match.candidate.score)
        assert config.minimum_score <= match.candidate.score <= 1
        assert match.candidate.similarity.sufficient_evidence
        assert match.relative_order_changed
    _assert_partition(result, 2, 3)


def test_independent_development_fixtures_and_hash_seed_determinism() -> None:
    command = [sys.executable, str(ROOT / "scripts" / "evaluate_scene_matching.py")]
    results = [
        subprocess.check_output(command, env={**os.environ, "PYTHONHASHSEED": seed})
        for seed in ("18", "930")
    ]
    assert results[0] == results[1]
    summary = json.loads(results[0])["summary"]
    assert summary["failed_cases"] == 0
    assert summary["gold_pairs"] > 0
    assert summary["ambiguity_counts"][0] > 0


def test_suppressed_postings_with_full_exact_coverage_remain_ambiguous() -> None:
    repeated = ("EXT. HARBOR - DAY", "Fishing boats drift around buoys.")
    doc = _doc(repeated, repeated)
    result = match_scenes(doc, doc, config=SceneMatchingConfig(max_fuzzy_posting_size=1))
    assert result.candidates.omitted_fuzzy_keys > 0
    assert result.candidates.generated_pairs == 4
    assert not result.candidates.budget_exhausted
    assert not result.unresolved_base and not result.unresolved_target
    assert len(result.ambiguous) == 1
    assert len(result.ambiguous[0].candidates) == 4
    _assert_partition(result, 2, 2)
