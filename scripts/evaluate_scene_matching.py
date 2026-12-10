"""Evaluate private 18B fixtures and optionally measure synthetic scaling."""

from __future__ import annotations

import argparse
import json
import math
import statistics
import time
import tracemalloc
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import patch

from rtfs import parse_file_v2
from rtfs.core.identity import NormalizationConfig, SceneMatchingConfig, match_scenes, matching
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueSegment,
    DialogueV2,
    InlineSpan,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "identity"
PARTITIONS = ("unmatched", "ambiguous", "unresolved")


def _document(scenes: list[dict[str, Any]], side: str = "input") -> ScriptDocumentV2:
    result = []
    for i, spec in enumerate(scenes):
        elements = []
        if "action" in spec:
            spans = [InlineSpan(text=spec["action"], bold=True)] if spec.get("bold") else []
            elements.append(
                ActionV2(id=f"{side}-{i}-action", text=spec["action"], inline_spans=spans)
            )
        if "cue" in spec:
            elements.append(
                DialogueV2(
                    id=f"{side}-{i}-dialogue",
                    character=spec["cue"],
                    segments=[DialogueSegment(kind="line", text=spec["line"])],
                )
            )
        result.append(
            SceneV2(
                id=f"{side}-{i}",
                scene_number=i + 1,
                heading=spec["heading"],
                external_scene_number=spec.get("number"),
                elements=elements,
            )
        )
    return ScriptDocumentV2(
        metadata=ScriptMetadataV2(title="Development fixture", source="synthetic", url=""),
        scenes=result,
    )


def _case_documents(
    case: dict[str, Any], scenes: dict[str, Any]
) -> tuple[ScriptDocumentV2, ScriptDocumentV2]:
    if "formats" in case:
        before, after = (
            parse_file_v2(FIXTURES / f"kettle.{fmt}").document for fmt in case["formats"]
        )
        return before, after
    return (
        _document([scenes[key] for key in case["base"]], "base"),
        _document([scenes[key] for key in case["target"]], "target"),
    )


def _ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def evaluate() -> dict[str, Any]:
    fixture = json.loads((FIXTURES / "matching_cases.json").read_text(encoding="utf-8"))
    cases = []
    correct = false = expected = covered = scorable_base = 0
    ambiguous_confirmations = 0
    ambiguous_hits = ambiguous_extra = ambiguous_total = abstained = occurrences = 0
    shift_false = shift_total = reordered_hits = reordered_total = 0
    for case in fixture["cases"]:
        before, after = _case_documents(case, fixture["scenes"])
        config = SceneMatchingConfig(
            normalization=NormalizationConfig("tolerant", aliases=case.get("aliases", {})),
            **case.get("limits", {}),
        )
        result = match_scenes(before, after, config=config)
        actual = {
            "pairs": [[m.base.index, m.target.index] for m in result.matches],
            "changed": [m.base.index for m in result.matches if m.strict_content_changed],
            "reordered": [m.base.index for m in result.matches if m.relative_order_changed],
        }
        for side in ("base", "target"):
            for partition in PARTITIONS:
                items = (
                    [item for group in result.ambiguous for item in getattr(group, side)]
                    if partition == "ambiguous"
                    else getattr(result, f"{partition}_{side}")
                )
                actual[f"{partition}_{side}"] = sorted(item.index for item in items)
        diffs = {
            key: {"expected": case.get(key, []), "actual": observed}
            for key, observed in actual.items()
            if observed != case.get(key, [])
        }
        gold = {tuple(pair) for pair in case["pairs"]}
        ambiguous_left = set(case.get("ambiguous_base", []))
        ambiguous_right = set(case.get("ambiguous_target", []))
        predicted = {
            (i, j)
            for i, j in actual["pairs"]
            if i not in ambiguous_left and j not in ambiguous_right
        }
        ambiguous_confirmations += len(actual["pairs"]) - len(predicted)
        correct += len(gold & predicted)
        false += len(predicted - gold)
        expected += len(gold)
        scorable_base += (
            len(before.scenes) - len(ambiguous_left) - len(case.get("unresolved_base", []))
        )
        covered += len({i for i, _ in predicted} - set(case.get("unresolved_base", [])))
        for side, wanted in (("base", ambiguous_left), ("target", ambiguous_right)):
            got = set(actual[f"ambiguous_{side}"])
            ambiguous_hits += len(wanted & got)
            ambiguous_extra += len(got - wanted)
            ambiguous_total += len(wanted)
            abstained += len(got) + len(actual[f"unresolved_{side}"])
        occurrences += len(before.scenes) + len(after.scenes)
        if case.get("index_shift"):
            for match in result.matches:
                if (match.base.index, match.target.index) in gold and match.index_shift:
                    shift_total += 1
                    shift_false += match.relative_order_changed
        reordered_hits += len(set(case.get("reordered", [])) & set(actual["reordered"]))
        reordered_total += len(case.get("reordered", []))
        cases.append(
            {
                "name": case["name"],
                "candidate_evaluations": result.candidates.scored_pairs,
                "differences": diffs,
                **actual,
            }
        )
    return {
        "summary": {
            "cases": len(cases),
            "failed_cases": sum(bool(c["differences"]) for c in cases),
            "confirmed_correct": correct,
            "confirmed_false": false,
            "gold_pairs": expected,
            "precision": _ratio(correct, correct + false),
            "recall": _ratio(correct, expected),
            "f1": _ratio(2 * correct, correct + false + expected),
            "base_match_coverage": _ratio(covered, scorable_base),
            "base_coverage_counts": [covered, scorable_base],
            "ambiguous_confirmations": ambiguous_confirmations,
            "ambiguity_recall": _ratio(ambiguous_hits, ambiguous_total),
            "ambiguity_counts": [ambiguous_hits, ambiguous_total, ambiguous_extra],
            "abstention_rate": _ratio(abstained, occurrences),
            "abstention_counts": [abstained, occurrences],
            "index_shift_false_positives": [shift_false, shift_total],
            "relative_order_detection": [reordered_hits, reordered_total],
            "scored_candidates": sum(case["candidate_evaluations"] for case in cases),
        },
        "cases": cases,
    }


def _synthetic(
    n: int, workload: str
) -> tuple[ScriptDocumentV2, ScriptDocumentV2, SceneMatchingConfig]:
    before = [
        {
            "heading": f"INT. BAY {i} - DAY",
            "action": f"probe{i} finds sample{i} near vessel{i}.",
            "cue": f"TECH{i}",
            "line": f"storing archive{i} inside locker{i}.",
        }
        for i in range(n)
    ]
    after = before.copy()
    config = SceneMatchingConfig()
    if workload == "edited":
        after = [
            {**spec, "action": f"probe{i} catalogs sample{i} near vessel{i}."}
            if i % 5 == 1
            else spec
            for i, spec in enumerate(before)
            if i % 5 != 0
        ]
        after[::4] = [
            {"heading": f"EXT. MEADOW {i} - DAY", "action": f"Thistles puncture rubber boot{i}."}
            for i in range(0, len(after), 4)
        ]
        after.extend(
            {"heading": f"EXT. DUNE {i} - DAY", "action": f"Kestrels leave sandy shelter{i}."}
            for i in range(n - len(after))
        )
    elif workload == "reordered":
        after.reverse()
    elif workload in ("repeated", "budget"):
        before = [{"heading": "EXT. HARBOR - DAY", "action": "Two fishing boats drift slowly."}] * n
        after = before.copy()
        if workload == "budget":
            config = SceneMatchingConfig(max_pair_evaluations=8)
    return _document(before, "base"), _document(after, "target"), config


def _profile_call(
    base: ScriptDocumentV2,
    target: ScriptDocumentV2,
    config: SceneMatchingConfig,
) -> tuple[dict[str, float], matching.SceneMatchingResult]:
    elapsed: dict[str, float] = dict.fromkeys(
        ("features", "discovery", "scoring", "assignment"), 0.0
    )

    def timed(name: str, fn: Callable[..., Any]) -> Callable[..., Any]:
        def call(*args: Any, **kwargs: Any) -> Any:
            start = time.perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                elapsed[name] += (time.perf_counter() - start) * 1000

        return call

    with (
        patch.object(
            matching, "prepare_scene_matching", timed("features", matching.prepare_scene_matching)
        ),
        patch.object(matching, "_discover", timed("discovery", matching._discover)),
        patch.object(matching, "_score_pairs", timed("scoring", matching._score_pairs)),
        patch.object(matching, "_solve", timed("assignment", matching._solve)),
    ):
        start = time.perf_counter()
        result = match_scenes(base, target, config=config)
        elapsed["total"] = (time.perf_counter() - start) * 1000
    return elapsed, result


def performance(repeats: int) -> list[dict[str, Any]]:
    rows = []
    for workload in ("unchanged", "edited", "reordered", "repeated", "budget"):
        for n in (10, 50, 100, 250, 500, 1000):
            base, target, config = _synthetic(n, workload)
            runs = [_profile_call(base, target, config) for _ in range(repeats)]
            result = runs[-1][1]
            values = {key: sorted(run[0][key] for run in runs) for key in runs[0][0]}
            tracemalloc.start()
            match_scenes(base, target, config=config)
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            rows.append(
                {
                    "scenes": n,
                    "workload": workload,
                    "median_ms": {key: round(statistics.median(v), 2) for key, v in values.items()},
                    "p95_ms": round(values["total"][math.ceil(repeats * 0.95) - 1], 2),
                    "peak_mib": round(peak / 2**20, 2),
                    "generated": result.candidates.generated_pairs,
                    "scored": result.candidates.scored_pairs,
                    "retained": result.candidates.retained_pairs,
                    "eligible": result.candidates.eligible_pairs,
                    "max_solver_shape": [result.assignment.max_rows, result.assignment.max_columns],
                    "confirmed": len(result.matches),
                    "unresolved": len(result.unresolved_base) + len(result.unresolved_target),
                    "diagnostics": result.diagnostics,
                }
            )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--performance", action="store_true")
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    report = evaluate()
    if args.performance:
        report["performance"] = performance(args.repeats)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(report["summary"]["failed_cases"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
