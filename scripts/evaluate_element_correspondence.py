"""Evaluate Milestone 18C correspondence fixtures and profile synthetic workloads."""

from __future__ import annotations

import argparse
import json
import math
import statistics
import time
import tracemalloc
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from functools import partial
from pathlib import Path
from typing import Any
from unittest.mock import patch

from pydantic import TypeAdapter

from rtfs import parse_file_v2
from rtfs.core.identity import (
    ElementMatchingConfig,
    ElementMatchingResult,
    NormalizationConfig,
    SceneMatchingConfig,
    analyze_correspondence,
    correspondence,
    elements,
    match_elements,
)
from rtfs.core.models_v2 import SceneElementV2, SceneV2, ScriptDocumentV2, ScriptMetadataV2

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "identity"
ADAPTER: TypeAdapter[SceneElementV2] = TypeAdapter(SceneElementV2)


def _element(spec: str | dict[str, Any], parser_id: str) -> SceneElementV2:
    def value(item: str | dict[str, Any], id_: str) -> dict[str, Any]:
        data = {"type": "action", "text": item} if isinstance(item, str) else item.copy()
        data["id"] = id_
        if data.pop("bold", False):
            data["inline_spans"] = [{"text": data["text"], "bold": True}]
        if "segments" in data:
            data["segments"] = [
                {
                    **{k: v for k, v in seg.items() if k != "bold"},
                    **(
                        {"inline_spans": [{"text": seg["text"], "bold": True}]}
                        if seg.get("bold")
                        else {}
                    ),
                }
                for seg in data["segments"]
            ]
        if "turns" in data:
            data["turns"] = [value(turn, f"{id_}-{i}") for i, turn in enumerate(data["turns"])]
        return data

    return ADAPTER.validate_python(value(spec, parser_id))


def _nodes(specs: list[Any], prefix: str) -> list[SceneElementV2]:
    return [_element(spec, f"{prefix}-{i}") for i, spec in enumerate(specs)]


def _document(specs: list[Any], side: str, mode: str) -> ScriptDocumentV2:
    doc = ScriptDocumentV2(metadata=ScriptMetadataV2(title="Fixture", source="synthetic", url=""))
    if mode == "preamble":
        doc.preamble = _nodes(specs, side)
        return doc
    if mode == "elements":
        specs = [{"heading": "INT. THEATER - NIGHT", "elements": specs}]
    doc.scenes = [
        SceneV2(
            id=f"{side}-{i}",
            scene_number=i + 1,
            heading=scene["heading"],
            elements=_nodes(scene["elements"], f"{side}-{i}"),
        )
        for i, scene in enumerate(specs)
    ]
    return doc


def _nested(result: ElementMatchingResult) -> Iterator[ElementMatchingResult]:
    for match in result.matches:
        if match.nested is not None:
            yield match.nested
            yield from _nested(match.nested)


def _observations(result: ElementMatchingResult) -> dict[str, Any]:
    matches = result.matches
    nested = list(_nested(result))
    child_matches = sorted(
        (match for scope in nested for match in scope.matches), key=lambda match: match.base.path
    )
    return {
        "pairs": [[m.base.path[0], m.target.path[0]] for m in matches],
        "changed": [m.base.path[0] for m in matches if m.content_changed],
        "formatted": [m.base.path[0] for m in matches if m.formatting_changed],
        "reordered": [m.base.path[0] for m in matches if m.relative_order_changed],
        "added": [ref.path[0] for ref in result.unmatched_target],
        "removed": [ref.path[0] for ref in result.unmatched_base],
        "ambiguous_base": sorted({edge.base.path[0] for edge in result.ambiguous}),
        "ambiguous_target": sorted({edge.target.path[0] for edge in result.ambiguous}),
        "unresolved_base": [ref.path[0] for ref in result.unresolved_base],
        "unresolved_target": [ref.path[0] for ref in result.unresolved_target],
        "nested": [[list(m.base.path), list(m.target.path)] for m in child_matches],
        "nested_changed": [list(m.base.path) for m in child_matches if m.content_changed],
        "nested_formatted": [list(m.base.path) for m in child_matches if m.formatting_changed],
        "nested_reordered": [list(m.base.path) for m in child_matches if m.relative_order_changed],
        "nested_added": [list(ref.path) for scope in nested for ref in scope.unmatched_target],
        "nested_removed": [list(ref.path) for scope in nested for ref in scope.unmatched_base],
    }


def _freeze(value: Any) -> Any:
    return tuple(map(_freeze, value)) if isinstance(value, list) else value


def _rates(counts: Counter[str]) -> dict[str, float | int | None]:
    tp, predicted, gold = (counts[key] for key in ("correct", "predicted", "gold"))
    return {
        "correct": tp,
        "predicted": predicted,
        "expected": gold,
        "false": predicted - tp,
        "precision": tp / predicted if predicted else None,
        "recall": tp / gold if gold else None,
        "f1": 2 * tp / (predicted + gold) if predicted + gold else None,
    }


def _measure(counts: Counter[str], actual: list[Any], expected: list[Any]) -> None:
    a, b = set(map(_freeze, actual)), set(map(_freeze, expected))
    counts.update(correct=len(a & b), predicted=len(a), gold=len(b))


def evaluate() -> dict[str, Any]:
    cases = json.loads((FIXTURES / "element_cases.json").read_text(encoding="utf-8"))
    metrics: dict[str, Counter[str]] = {
        key: Counter() for key in ("element", "segment", "added", "removed", "split", "merge")
    }
    stats: Counter[str] = Counter()
    observations = []
    for case in cases:
        mode = case["mode"]
        normalization = NormalizationConfig("tolerant", aliases=case.get("aliases", {}))
        config = ElementMatchingConfig(normalization=normalization, **case.get("limits", {}))
        if mode == "cross_format":
            before = parse_file_v2(FIXTURES / "kettle.fountain").document
            after = parse_file_v2(FIXTURES / "kettle.fdx").document
        else:
            before = _document(case["base"], "base", mode)
            after = _document(case["target"], "target", mode)
        if mode == "elements":
            result = match_elements(before.scenes[0], after.scenes[0], config=config)
        else:
            analysis = analyze_correspondence(
                before,
                after,
                element_config=config,
                scene_config=SceneMatchingConfig(normalization=normalization),
            )
            if mode == "document":
                actual = {
                    "transformations": [
                        [c.kind, [r.index for r in c.base], [r.index for r in c.target]]
                        for c in analysis.transformations
                    ],
                    "conflicts": [list(group) for group in analysis.transformation_conflicts],
                    "anchor": any(c.anchor is not None for c in analysis.transformations),
                }
                for kind in ("split", "merge"):
                    _measure(
                        metrics[kind],
                        [a for a in actual["transformations"] if a[0] == kind],
                        [a for a in case["transformations"] if a[0] == kind],
                    )
                stats["conflict_cases"] += bool(actual["conflicts"])
                stats["expected_conflict_cases"] += bool(case.get("conflicts"))
                observations.append(_case_result(case, actual))
                continue
            result = (
                analysis.preamble if mode == "preamble" else analysis.scene_elements[0].elements
            )
        actual = _observations(result)
        observations.append(_case_result(case, actual))
        for key, metric in (("pairs", "element"), ("added", "added"), ("removed", "removed")):
            _measure(metrics[metric], actual[key], case.get(key, []))
        roots = before.preamble if mode == "preamble" else before.scenes[0].elements

        def is_segment(pair: list[list[int]], roots: list[SceneElementV2] = roots) -> bool:
            path = pair[0]
            return len(path) == (3 if roots[path[0]].type == "dual_dialogue" else 2)

        _measure(
            metrics["segment"],
            [p for p in actual["nested"] if is_segment(p)],
            [p for p in case.get("nested", []) if is_segment(p)],
        )
        stats["segment_type_errors"] += sum(
            match.base.element_type != match.target.element_type
            for scope in _nested(result)
            for match in scope.matches
        )
        expected_parent_paths = {(tuple([i]), tuple([j])) for i, j in case["pairs"]}
        expected_parent_paths.update(
            (tuple(left), tuple(right)) for left, right in case.get("nested", [])
        )
        stats["segment_attribution_errors"] += sum(
            (tuple(left[:-1]), tuple(right[:-1])) not in expected_parent_paths
            for left, right in actual["nested"]
            if is_segment([left, right])
        )
        stats["false_order_flags"] += len(set(actual["reordered"]) - set(case.get("reordered", [])))
        stats["order_negative_pairs"] += len(case["pairs"]) - len(case.get("reordered", []))
        base_total = len(before.preamble) if mode == "preamble" else len(before.scenes[0].elements)
        target_total = len(after.preamble) if mode == "preamble" else len(after.scenes[0].elements)
        stats["element_base_occurrences"] += base_total
        for side, total in (("base", base_total), ("target", target_total)):
            stats["element_occurrences"] += total
            stats["abstained"] += len(actual[f"ambiguous_{side}"]) + len(
                actual[f"unresolved_{side}"]
            )
            expected_ambiguous = set(case.get(f"ambiguous_{side}", []))
            stats["ambiguous_correct"] += len(expected_ambiguous & set(actual[f"ambiguous_{side}"]))
            stats["ambiguous_expected"] += len(expected_ambiguous)
    return {
        "cases": observations,
        "failed_cases": sum(bool(case["differences"]) for case in observations),
        "metrics": {key: _rates(value) for key, value in metrics.items()},
        "quality_counts": dict(stats),
    }


def _case_result(case: Mapping[str, Any], actual: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "name": case["name"],
        "observed": actual,
        "differences": {
            key: {"expected": case.get(key, type(value)()), "actual": value}
            for key, value in actual.items()
            if case.get(key, type(value)()) != value
        },
    }


def _synthetic(
    workload: str, scenes: int, size: int
) -> tuple[ScriptDocumentV2, ScriptDocumentV2, ElementMatchingConfig]:
    specs = []
    for i in range(scenes):
        if workload == "repeated":
            spec: list[Any] = [
                {
                    "type": "dialogue",
                    "character": "ANNA",
                    "segments": [{"kind": "line", "text": "We should leave now."}],
                }
            ] * size
        elif workload == "nested":
            spec = [
                {
                    "type": "dual_dialogue",
                    "turns": [
                        {
                            "type": "dialogue",
                            "character": cue,
                            "segments": [
                                {"kind": "parenthetical", "text": "quietly"},
                                {
                                    "kind": "line",
                                    "text": f"Take the lantern near window{i}slot{j}.",
                                },
                            ],
                        }
                        for cue in ("ANA", "BOB")
                    ],
                }
                for j in range(size)
            ]
        elif workload == "generic":
            spec = ["She walks slowly."] * size
        else:
            spec = [f"sample{i}item{j} lens{i}slot{j} weight{i}part{j} moves." for j in range(size)]
        specs.append({"heading": f"INT. LABORATORY {i} - NIGHT", "elements": spec})
    targets = specs.copy()
    config = ElementMatchingConfig()
    if workload == "reordered":
        targets = [{**spec, "elements": list(reversed(spec["elements"]))} for spec in specs]
    if workload in ("transformations", "generic"):
        targets = []
        for i in range(0, scenes, 3):
            split, *rest = specs[i : i + 3]
            targets.extend(
                {**split, "elements": split["elements"][a:b]}
                for a, b in ((0, size // 2), (size // 2, size))
            )
            if len(rest) == 2:
                targets.append({**rest[0], "elements": rest[0]["elements"] + rest[1]["elements"]})
            else:
                targets.extend(rest)
    if workload == "budget":
        config = ElementMatchingConfig(max_pair_evaluations=10)
    return _document(specs, "base", "document"), _document(targets, "target", "document"), config


def _profile_call(
    run: Callable[[], correspondence.DocumentCorrespondenceResult],
) -> tuple[dict[str, float], correspondence.DocumentCorrespondenceResult]:
    elapsed: dict[str, float] = dict.fromkeys(
        ("features", "alignment", "assignment", "nested", "transformation"), 0.0
    )

    def timed(label: str, fn: Callable[..., Any]) -> Callable[..., Any]:
        def call(*args: Any, **kwargs: Any) -> Any:
            start = time.perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                elapsed[label] += (time.perf_counter() - start) * 1000

        return call

    original = elements._align
    nested_run = timed("nested", original)
    inside = False

    def nested(*args: Any, **kwargs: Any) -> Any:
        nonlocal inside
        if inside or not kwargs.get("nested"):
            return original(*args, **kwargs)
        inside = True
        try:
            return nested_run(*args, **kwargs)
        finally:
            inside = False

    with (
        patch.object(correspondence, "_prepare", timed("features", correspondence._prepare)),
        patch.object(elements, "_lcs", timed("alignment", elements._lcs)),
        patch.object(elements, "_solve", timed("assignment", elements._solve)),
        patch.object(elements, "_align", nested),
        patch.object(
            correspondence, "_transform", timed("transformation", correspondence._transform)
        ),
    ):
        start = time.perf_counter()
        result = run()
        elapsed["total"] = (time.perf_counter() - start) * 1000
    return elapsed, result


def performance(repeats: int) -> list[dict[str, Any]]:
    rows = []
    workloads = [
        ("unchanged", 10, 10),
        ("unchanged", 100, 20),
        ("unchanged", 500, 20),
        ("long", 1, 240),
        ("repeated", 1, 48),
        ("reordered", 10, 20),
        ("nested", 10, 10),
        ("transformations", 12, 12),
        ("generic", 12, 16),
        ("budget", 25, 20),
    ]
    for name, n, size in workloads:
        base, target, config = _synthetic(name, n, size)

        run = partial(analyze_correspondence, base, target, element_config=config)
        run()
        observations = [_profile_call(run) for _ in range(repeats)]
        timings = [timing for timing, _ in observations]
        result = observations[-1][1]
        tracemalloc.start()
        run()
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        rows.append(
            {
                "workload": name,
                "scenes": n,
                "elements_per_scene": size,
                "median_ms": {
                    key: round(statistics.median(t[key] for t in timings), 2) for key in timings[0]
                },
                "p95_ms": round(
                    sorted(t["total"] for t in timings)[math.ceil(0.95 * repeats) - 1], 2
                ),
                "peak_mib": round(peak / 2**20, 2),
                "work": vars(result.work),
                "transformations": len(result.transformations),
                "confirmed_scenes": len(result.scene_elements),
                "unresolved_elements": sum(
                    len(m.elements.unresolved_base) + len(m.elements.unresolved_target)
                    for m in result.scene_elements
                ),
                "diagnostics": result.diagnostics,
            }
        )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--performance", action="store_true")
    parser.add_argument("--repeats", type=int, default=20)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    report = evaluate()
    if args.performance:
        report["performance"] = performance(args.repeats)
    print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    return int(bool(report["failed_cases"]))


if __name__ == "__main__":
    raise SystemExit(main())
