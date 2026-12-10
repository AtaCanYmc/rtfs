"""Evaluate authored revision histories and measure the Milestone 18D lineage API."""

from __future__ import annotations

import argparse
import json
import math
import statistics
import time
import tracemalloc
from collections import Counter
from collections.abc import Callable
from functools import partial
from typing import Any
from unittest.mock import patch

from evaluate_element_correspondence import FIXTURES, _document

from rtfs.core.identity import (
    IdentityDecision,
    IdentityEngine,
    IdentityOccurrence,
    IdentitySnapshot,
    LineageConfig,
    SceneMatchingConfig,
    dump_identity_snapshot,
    lineage,
    load_identity_snapshot,
    validate_identity_snapshot,
)
from rtfs.core.models_v2 import NoteElement, ScriptDocumentV2


def _path(ref: IdentityOccurrence) -> tuple[int | None, ...]:
    return (ref.scene_index, *ref.path)


def _identities(snapshot: IdentitySnapshot) -> dict[tuple[int | None, ...], str]:
    return {_path(binding.occurrence): binding.logical_id for binding in snapshot.bindings}


def _fixture_document(descriptor: dict[str, Any], scenes: dict[str, Any]) -> ScriptDocumentV2:
    document = _document(
        [scenes[key] for key in descriptor["scenes"]], descriptor["id"], "document"
    )
    document.metadata.title = descriptor.get("title", "Identity fixture")
    if "preamble" in descriptor:
        document.preamble = [
            NoteElement(id=f"{descriptor['id']}-preamble", text=descriptor["preamble"])
        ]
    return document


def _ratio(n: int, d: int) -> float | None:
    return n / d if d else None


def evaluate() -> dict[str, Any]:
    fixture = json.loads((FIXTURES / "lineage_cases.json").read_text(encoding="utf-8"))
    cases = []
    totals: Counter[str] = Counter()
    engine = IdentityEngine()
    scenes = fixture["scenes"]
    for history in fixture["histories"]:
        genesis = history["root"]
        previous = _fixture_document(genesis, scenes)
        root = engine.initialize(previous, lineage_id=history["lineage"], revision_id=genesis["id"])
        snapshot = root
        for step in history["steps"]:
            target = _fixture_document(step, scenes)
            result = engine.advance(
                previous, target, base_snapshot=snapshot, target_revision_id=step["id"]
            )
            case = {"name": f"{history['lineage']}/{step['id']}", "passed": False}
            actual = {(_path(pair.base), _path(pair.target)) for pair in result.inherited}
            expected = {(tuple(a), tuple(b)) for a, b in step["pairs"]}
            totals.update(
                correct_inheritance=len(actual & expected),
                false_inheritance=len(actual - expected),
                expected_inheritance=len(expected),
                predicted_inheritance=len(actual),
            )
            if result.snapshot is not None:
                snapshot = result.snapshot
                previous = target
                active = _identities(snapshot)
                totals["active_identity_duplicates"] += len(active) - len(set(active.values()))
                totals["deleted_id_reuse"] += len(
                    set(active.values()) & {t.logical_id for t in snapshot.tombstones}
                )
                by_occurrence = {b.occurrence.location: b for b in snapshot.bindings}
                for binding in snapshot.bindings:
                    parent = binding.occurrence.parent_location
                    if parent is not None:
                        totals["nested_parent_checks"] += 1
                        totals["nested_parent_correct"] += (
                            binding.parent_logical_id == by_occurrence[parent].logical_id
                        )
                case["passed"] = actual == expected
            cases.append(case)
            if result.snapshot is None:
                break
        old, new = _identities(root), _identities(snapshot)
        transitive = [old.get(tuple(a)) == new.get(tuple(b)) for a, b in history["transitive"]]
        totals.update(transitive_correct=sum(transitive), transitive_expected=len(transitive))
        reborn = [old.get(tuple(a)) != new.get(tuple(b)) for a, b in history.get("reappeared", [])]
        cases.append(
            {"name": f"{history['lineage']}/transitive", "passed": all(transitive + reborn)}
        )

    for case in fixture["pending"]:
        scene_config = SceneMatchingConfig(
            max_pair_evaluations=case.get("max_pair_evaluations", 20_000)
        )
        configured = IdentityEngine(LineageConfig(scene=scene_config))
        doc = _fixture_document({"id": "r1", "scenes": case["scenes"]}, scenes)
        root = configured.initialize(doc, lineage_id=case["name"], revision_id="r1")
        update = configured.advance(doc, doc, base_snapshot=root, target_revision_id="r2")
        successful = update.snapshot is None and not (
            update.inherited or update.deleted or update.allocated
        )
        for side in ("base", "target"):
            found = {
                _path(ref)
                for group in update.pending
                if group.reason == case["reason"]
                for ref in getattr(group, side)
            }
            expected = set(map(tuple, case[f"expected_{side}"]))
            totals.update(pending_correct=len(found & expected), pending_expected=len(expected))
            successful &= found == expected
        cases.append({"name": case["name"], "passed": successful})

    transformations = {
        item["name"]: item
        for item in json.loads((FIXTURES / "element_cases.json").read_text(encoding="utf-8"))
        if item["mode"] == "document"
    }
    for expected in fixture["transformations"]:
        kind = expected["kind"]
        item = transformations[expected["fixture"]]
        a, b = (_document(item[side], side, "document") for side in ("base", "target"))
        root = engine.initialize(a, lineage_id="transformation", revision_id="r1")
        stage = engine.advance(a, b, base_snapshot=root, target_revision_id="r2")
        assert stage.snapshot is None and not stage.relationships
        (candidate,) = [p for p in stage.pending if p.candidate_index is not None]
        side = candidate.target if kind == "split" else candidate.base
        continuation = (
            next(r for r in side if r.scene_index == expected["continuation"])
            if expected["continuation"] is not None
            else None
        )
        choice = IdentityDecision(
            kind="accept_transformation",
            context_key=stage.context_key,
            candidate_index=candidate.candidate_index,
            continuation=continuation,
            replace_anchor=continuation is None,
        )
        update = engine.advance(
            a, b, base_snapshot=root, target_revision_id="r2", decisions=(choice,)
        )
        correct = False
        if update.snapshot and len(update.relationships) == 1:
            edge = update.relationships[0]
            continued = bool(set(edge.base_ids) & set(edge.target_ids))
            correct = (
                edge.kind == kind
                and continued == (continuation is not None)
                and sum(item.base.kind == "scene_element" for item in update.inherited)
                == expected["element_pairs"]
            )
        totals.update({f"{kind}_decisions_expected": 1, f"{kind}_decisions_correct": int(correct)})
        cases.append(
            {"name": f"{kind}/{'continuation' if continuation else 'all-new'}", "passed": correct}
        )

    first = _fixture_document({"id": "r1", "scenes": ["A"]}, scenes)
    changed = _fixture_document({"id": "r2", "scenes": ["A-edit"]}, scenes)
    root = engine.initialize(first, lineage_id="stale", revision_id="r1")
    newer = engine.advance(first, changed, base_snapshot=root, target_revision_id="r2").snapshot
    assert newer is not None
    for doc, snapshot in ((changed, root), (first, newer)):
        totals["stale_snapshot_expected"] += 1
        try:
            engine.advance(doc, first, base_snapshot=snapshot, target_revision_id="r3")
        except ValueError as exc:
            correct = "does not bind" in str(exc)
        else:
            correct = False
        totals["stale_snapshot_correct"] += correct
        cases.append({"name": "stale-snapshot", "passed": correct})

    tp, predicted, gold = (
        totals[k] for k in ("correct_inheritance", "predicted_inheritance", "expected_inheritance")
    )
    return {
        "cases": cases,
        "failed_cases": sum(not c["passed"] for c in cases),
        "counts": dict(totals),
        "continuity": {
            "precision": _ratio(tp, predicted),
            "recall": _ratio(tp, gold),
            "f1": _ratio(2 * tp, predicted + gold),
        },
    }


def _synthetic(n: int, size: int) -> ScriptDocumentV2:
    return _document(
        [
            {
                "heading": f"INT. LABORATORY {i} - NIGHT",
                "elements": [
                    f"sample{i}item{j} lens{i}slot{j} weight{i}part{j} moves." for j in range(size)
                ],
            }
            for i in range(n)
        ],
        "bench",
        "document",
    )


def _workload(
    name: str, n: int, size: int
) -> tuple[
    ScriptDocumentV2,
    list[ScriptDocumentV2],
    bool,
]:
    base = _synthetic(n, size)
    if name == "duplicates":
        doc = _document(
            [
                {
                    "heading": "INT. CARGO BAY - NIGHT",
                    "elements": ["Two fishing boats drift past the dock."] * size,
                }
            ],
            "duplicate",
            "document",
        )
        return doc, [doc], False
    revisions = []
    count = {"history": 10, "churn": 24, "branches": 6}.get(name, 1)
    for index in range(count):
        target = base.model_copy(deep=False)
        target.metadata = base.metadata.model_copy(update={"title": f"Draft {index}"})
        if (name == "churn" and index % 2 == 0) or name == "branches":
            scene = _document(
                [
                    {
                        "heading": f"EXT. HARBOR {index} - DAY",
                        "elements": [
                            f"frigate{index} beacon{index} dock{index} mizzen{index} {j}."
                            for j in range(size)
                        ],
                    }
                ],
                f"addition-{index}",
                "document",
            ).scenes[0]
            scene.scene_number = n + 1
            target.scenes = [*base.scenes, scene]
        revisions.append(target)
    return base, revisions, name == "branches"


def _run(
    base: ScriptDocumentV2,
    revisions: list[ScriptDocumentV2],
    branches: bool,
    engine: IdentityEngine | None = None,
) -> tuple[dict[str, float], dict[str, int]]:
    times: dict[str, float] = dict.fromkeys(
        (
            "initialization",
            "advance",
            "correspondence",
            "decisions",
            "materialize",
            "advance_validation",
            "validate",
            "dump",
            "load",
            "total",
        ),
        0.0,
    )

    def timed(name: str, fn: Callable[..., Any]) -> Callable[..., Any]:
        def call(*args: Any, **kwargs: Any) -> Any:
            start = time.perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                times[name] += (time.perf_counter() - start) * 1000

        return call

    engine = engine or IdentityEngine()
    started = time.perf_counter()
    initial = timed("initialization", engine.initialize)(
        base, lineage_id="benchmark", revision_id="r0"
    )
    snapshot = initial
    document = base
    pending = 0
    with (
        patch.object(
            lineage,
            "analyze_correspondence",
            timed("correspondence", lineage.analyze_correspondence),
        ),
        patch.object(lineage._Planner, "plan", timed("decisions", lineage._Planner.plan)),
        patch.object(lineage, "_commit", timed("materialize", lineage._commit)),
        patch.object(lineage, "_validate", timed("advance_validation", lineage._validate)),
    ):
        for i, target in enumerate(revisions, 1):
            result = timed("advance", engine.advance)(
                base if branches else document,
                target,
                base_snapshot=initial if branches else snapshot,
                target_revision_id=f"r{i}",
            )
            if result.snapshot is None:
                pending += sum(len(group.base) + len(group.target) for group in result.pending)
            else:
                snapshot = result.snapshot
                document = target
    timed("validate", validate_identity_snapshot)(snapshot, document)
    data = timed("dump", dump_identity_snapshot)(snapshot)
    timed("load", load_identity_snapshot)(data)
    times["total"] = (time.perf_counter() - started) * 1000
    return times, {
        "active": len(snapshot.bindings),
        "allocations": len(snapshot.allocations),
        "tombstones": len(snapshot.tombstones),
        "bytes": len(data.encode("utf-8")),
        "revisions": len(snapshot.history),
        "lineage_edges": len(snapshot.relationships),
        "pending_occurrences": pending,
    }


def performance(repeats: int) -> list[dict[str, Any]]:
    rows = []
    for name, scenes, elements in (
        ("short", 10, 10),
        ("medium", 100, 20),
        ("large", 500, 20),
        ("history", 10, 10),
        ("churn", 10, 10),
        ("branches", 10, 10),
        ("duplicates", 1, 24),
    ):
        run = partial(_run, *_workload(name, scenes, elements))
        run()
        samples = [run() for _ in range(repeats)]
        values = [time_ for time_, _ in samples]
        tracemalloc.start()
        run()
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        rows.append(
            {
                "workload": name,
                "scenes": scenes,
                "elements_per_scene": elements,
                "median_ms": {
                    key: round(statistics.median(r[key] for r in values), 2) for key in values[0]
                },
                "p95_ms": round(
                    sorted(r["total"] for r in values)[math.ceil(repeats * 0.95) - 1], 2
                ),
                "peak_mib": round(peak / 2**20, 2),
                **samples[-1][1],
            }
        )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--performance", action="store_true")
    parser.add_argument("--repeats", type=int, default=7)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    result = evaluate()
    if args.performance:
        result["performance"] = performance(args.repeats)
    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    return int(bool(result["failed_cases"]))


if __name__ == "__main__":
    raise SystemExit(main())
