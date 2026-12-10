"""Evaluate the 19A development corpus against independently declared change labels."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from runpy import run_path
from typing import Any

from rtfs.core.revision import SemanticDiffResult, SnapshotValidationError, semantic_diff

_CORPUS = Path(__file__).resolve().parents[1] / "benchmarks" / "revision" / "scenarios.py"


def metric(actual: Counter, expected: Counter) -> dict[str, int | float | None]:
    tp = sum((actual & expected).values())
    predicted, gold = actual.total(), expected.total()
    return {
        "tp": tp,
        "fp": predicted - tp,
        "fn": gold - tp,
        "predicted": predicted,
        "expected": gold,
        "precision": tp / predicted if predicted else None,
        "recall": tp / gold if gold else None,
        "f1": 2 * tp / (predicted + gold) if predicted + gold else None,
    }


def labels(result: SemanticDiffResult) -> list[tuple]:
    return [
        (
            change.kind,
            change.entity,
            tuple((ref.scene_index, ref.path) for ref in change.before),
            tuple((ref.scene_index, ref.path) for ref in change.after),
            tuple((field.field, field.before, field.after) for field in change.fields),
        )
        for change in result.changes
    ]


def group(labels: list[tuple], case: str) -> dict[str, Counter]:
    scores: dict[str, Counter] = defaultdict(Counter)
    for kind, entity, left, right, fields in labels:
        change = (case, kind, entity, left, right)
        unit = json.dumps(change, sort_keys=True)
        scores["changes"][unit] += 1
        scores[f"change_kind:{kind}"][(case, entity)] += 1
        scores["association"][json.dumps((case, entity, left, right), sort_keys=True)] += 1
        if kind == "reordered":
            scores["ordering"][unit] += 1
        if entity in ("dual_turn", "dialogue_segment"):
            scores["nested"][unit] += 1
        if kind in ("split", "merge"):
            scores["structure"][unit] += 1
        for name, old, new in fields:
            scores["fields"][json.dumps((*change, name), sort_keys=True)] += 1
            scores["values"][json.dumps((*change, name, old, new), sort_keys=True)] += 1
    return scores


def evidence_integrity(result: SemanticDiffResult) -> bool:
    blocked = set()
    for item in result.uncertainty:
        for ref in (*item.before, *item.after):
            blocked.add((ref.side, ref.scene_index, ref.path))
    return any(
        (ref.side, ref.scene_index, ref.path[:i]) in blocked
        for change in result.changes
        if change.entity != "document"
        for ref in (*change.before, *change.after)
        for i in range(len(ref.path) + 1)
    )


def evaluate() -> dict[str, Any]:
    module = run_path(str(_CORPUS))
    expected: dict[str, Counter] = defaultdict(Counter)
    actual: dict[str, Counter] = defaultdict(Counter)
    hard = Counter(
        dict.fromkeys(
            (
                "ambiguous_authoritative",
                "provenance_changes",
                "insertion_deletion_false_moves",
                "mutated_document",
                "mutated_snapshot",
                "accepted_invalid_snapshot",
                "nondeterministic",
                "duplicate_change_ids",
            ),
            0,
        )
    )
    failures = []
    count = 0
    for scenario in module["scenarios"]():
        count += 1
        documents = (scenario.before, scenario.after)
        kwargs = module["snapshots"](scenario) if scenario.identity else {}
        docs_before = [doc.model_dump_json() for doc in documents]
        snapshots_before = {key: value.model_dump_json() for key, value in kwargs.items()}
        expected["status"][
            f"{scenario.name}:{scenario.status if scenario.identity != 'invalid' else 'rejected'}"
        ] += 1
        try:
            result = semantic_diff(*documents, config=scenario.config, **kwargs)
        except SnapshotValidationError:
            if scenario.identity != "invalid":
                raise
            actual["status"][f"{scenario.name}:rejected"] += 1
            continue
        if scenario.identity == "invalid":
            hard["accepted_invalid_snapshot"] += 1
        expected_labels = [
            (label.kind, label.entity, label.before, label.after, label.fields)
            for label in scenario.expected
        ]
        actual_labels = labels(result)
        expected_groups, actual_groups = (
            group(expected_labels, scenario.name),
            group(actual_labels, scenario.name),
        )
        for key, counter in expected_groups.items():
            expected[key].update(counter)
        for key, counter in actual_groups.items():
            actual[key].update(counter)
        actual["status"][f"{scenario.name}:{result.status}"] += 1
        hard["ambiguous_authoritative"] += evidence_integrity(result)
        hard["provenance_changes"] += scenario.provenance_control and bool(result.changes)
        if "insertion" in scenario.name or "deletion" in scenario.name:
            hard["insertion_deletion_false_moves"] += sum(
                change.kind == "reordered" for change in result.changes
            )
        hard["mutated_document"] += docs_before != [doc.model_dump_json() for doc in documents]
        hard["mutated_snapshot"] += snapshots_before != {
            key: value.model_dump_json() for key, value in kwargs.items()
        }
        hard["nondeterministic"] += (
            result.model_dump_json()
            != semantic_diff(*documents, config=scenario.config, **kwargs).model_dump_json()
        )
        hard["duplicate_change_ids"] += len(result.changes) - len({c.id for c in result.changes})
        expected_counts = Counter(f"{item.kind}:{item.entity}" for item in scenario.expected)
        report_counts = {
            f"{kind}:{entity}": value
            for key, value in result.summary.counts.items()
            if "." in key
            for entity, kind in [key.split(".")]
        }
        expected["summary"][scenario.name] += 1
        summary_ok = report_counts == expected_counts and result.summary.change_records == len(
            scenario.expected
        )
        if summary_ok:
            actual["summary"][scenario.name] += 1
        missing = [label for label in expected_labels if label not in actual_labels]
        extra = [label for label in actual_labels if label not in expected_labels]
        statuses = (scenario.status, result.status)
        candidate_ok = scenario.candidate is None or any(
            candidate.kind == scenario.candidate for candidate in result.candidates
        )
        detail_ok = scenario.detail_omitted == bool(result.summary.omitted_text_details)
        if (
            missing
            or extra
            or statuses[0] != statuses[1]
            or not summary_ok
            or not candidate_ok
            or not detail_ok
        ):
            failures.append(
                {
                    "case": scenario.name,
                    "missing": missing,
                    "extra": extra,
                    "status": statuses,
                    "summary_ok": summary_ok,
                    "candidate_ok": candidate_ok,
                    "detail_ok": detail_ok,
                }
            )
    return {
        "scenarios": count,
        "metrics": {
            category: metric(actual[category], expected[category])
            for category in sorted(expected.keys() | actual.keys())
        },
        "hard_violations": dict(hard),
        "failures": failures,
    }


if __name__ == "__main__":
    report = evaluate()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    changes = report["metrics"]["changes"]
    raise SystemExit(
        int(
            any(report["hard_violations"].values())
            or changes["precision"] < 0.98
            or changes["recall"] < 0.95
        )
    )
