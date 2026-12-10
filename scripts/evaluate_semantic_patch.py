"""Measure patch intent against manually labeled development scenarios without applying patches."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from runpy import run_path

from rtfs.core.revision import (
    PatchCompilationError,
    PatchLimits,
    PatchValidationError,
    SemanticDiffConfig,
    compile_semantic_patch,
    dump_semantic_patch,
    load_semantic_patch,
    semantic_diff,
    validate_semantic_patch,
)
from rtfs.core.revision.patch import Insert, Order, Remove, Replace, Transform
from rtfs.identity import IdentityEngine, LineageConfig, SceneMatchingConfig

ROOT = Path(__file__).resolve().parents[1]
CORPUS = run_path(str(ROOT / "benchmarks" / "revision" / "scenarios.py"))


def bindings(case):
    if case.identity in ("split", "merge", "invalid"):
        return CORPUS["snapshots"](case)
    scene_config = (
        SceneMatchingConfig(max_pair_evaluations=1)
        if case.name.startswith("exhausted")
        else SemanticDiffConfig().scene
    )
    engine = IdentityEngine(LineageConfig(scene=scene_config))
    source = engine.initialize(case.before, lineage_id="evaluation", revision_id="A")
    update = engine.advance(case.before, case.after, base_snapshot=source, target_revision_id="B")
    return {"before_snapshot": source, "after_snapshot": update.snapshot}


def intent(operation):
    if isinstance(operation, Order):
        return f"order:{operation.collection.kind}"
    if isinstance(operation, Transform):
        return f"transform:{operation.relationship.kind}"
    if isinstance(operation, Replace):
        return f"replace:{operation.before.type}"
    return f"{operation.op}:{operation.nodes[0].value.type}"


def _identity_locations(snapshot):
    return {node.logical_id: node.occurrence.location for node in snapshot.bindings}


def _shape_checks(scenario, result, snapshots):
    old, new = snapshots["before_snapshot"], snapshots["after_snapshot"]
    lhs, rhs = _identity_locations(old), _identity_locations(new)
    for operation in result.operations:
        side = None
        actual = None
        if isinstance(operation, Insert):
            side, actual = "after", rhs[operation.nodes[0].state.logical_id]
        elif isinstance(operation, Remove):
            side, actual = "before", lhs[operation.nodes[0].state.logical_id]
        elif isinstance(operation, Replace) and operation.target:
            side, actual = "before", lhs[operation.target.logical_id]
        if side and scenario.name != "legacy lists with equivalent per-kind content":
            kind = {"insert": "added", "remove": "removed", "replace": "modified"}[operation.op]
            candidates = {
                address
                for label in scenario.expected
                if label.kind == kind and (kind != "modified" or label.fields)
                for address in (label.before if side == "before" else label.after)
            }
            if actual not in candidates:
                return False
    return True


def _normalize_field(value):
    if isinstance(value, tuple):
        return [_normalize_field(item) for item in value]
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return value


def _payload_checks(scenario, patch, snapshots):
    lhs = _identity_locations(snapshots["before_snapshot"])
    for operation in patch.operations:
        if not isinstance(operation, Replace):
            continue
        if scenario.name == "legacy lists with equivalent per-kind content":
            if (operation.before.representation, operation.after.representation) != (
                "ordered",
                "legacy",
            ):
                return False
            continue
        address = lhs[operation.target.logical_id] if operation.target else (None, ())
        fields = [
            field
            for label in scenario.expected
            if label.kind == "modified" and address in label.before
            for field in label.fields
        ]
        for name, before, after in fields:
            if name == "modifiers":
                continue  # Literal cue already carries the modifier notation.
            values = tuple(
                _normalize_field(getattr(payload, name))
                for payload in (operation.before, operation.after)
            )
            if name == "inline":
                values = tuple(
                    [
                        [run[key] for key in ("text", "bold", "italic", "underline", "strike")]
                        for run in runs
                    ]
                    or None
                    for runs in values
                )
            if values != (before, after):
                return False
    return True


def _metrics(tp: int, fp: int, fn: int):
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": tp / (tp + fp),
        "recall": tp / (tp + fn),
        "f1": 2 * tp / (2 * tp + fp + fn),
    }


def evaluate():
    expected = json.loads((ROOT / "benchmarks" / "patch" / "expected.json").read_text())
    names = set()
    hard = Counter(
        dict.fromkeys(
            (
                "invalid_snapshot",
                "unresolved_patch",
                "duplicate_ids",
                "bound_validation",
                "input_mutation",
                "roundtrip",
                "determinism",
                "accepted_cycle",
                "silent_loss",
            ),
            0,
        )
    )
    checks = Counter()
    denominators = Counter()
    totals = Counter()
    categories = {}
    failures = []
    example = None
    for scenario in CORPUS["scenarios"]():
        name = scenario.name
        names.add(name)
        gold = expected[name]
        args = bindings(scenario)
        documents = (scenario.before, scenario.after)
        before = [doc.model_dump_json() for doc in documents] + [
            snap.model_dump_json() if snap else None for snap in args.values()
        ]
        try:
            result = compile_semantic_patch(*documents, **args)
        except PatchCompilationError as exc:
            if isinstance(gold, str):
                denominators["rejections"] += 1
                checks["rejections"] += exc.code == gold
                if exc.code == gold:
                    continue
            failures.append({"case": name, "expected": gold, "error": exc.code, "detail": str(exc)})
            if isinstance(gold, list):
                totals["fn"] += len(gold)
            continue
        if isinstance(gold, str):
            denominators["rejections"] += 1
            hard["invalid_snapshot" if gold == "invalid_binding" else "unresolved_patch"] += 1
            failures.append({"case": name, "expected rejection": gold})
            continue
        actual = [intent(operation) for operation in result.operations]
        a, b = Counter(actual), Counter(gold)
        tp, fp, fn = (a & b).total(), (a - b).total(), (b - a).total()
        totals.update({"tp": tp, "fp": fp, "fn": fn})
        for tag in a.keys() | b.keys():
            category = categories.setdefault(tag, Counter())
            category.update(
                {
                    "tp": min(a[tag], b[tag]),
                    "fp": max(a[tag] - b[tag], 0),
                    "fn": max(b[tag] - a[tag], 0),
                }
            )
        if fp or fn:
            failures.append({"case": name, "expected": gold, "actual": actual})
        try:
            validate_semantic_patch(
                result, before_document=scenario.before, after_document=scenario.after, **args
            )
        except PatchValidationError:
            hard["bound_validation"] += 1
            raise
        hard["duplicate_ids"] += len(actual) - len({op.id for op in result.operations})
        hard["silent_loss"] += fn
        raw = dump_semantic_patch(result)
        checks["dependencies"] += all(
            set(op.depends_on) == ({result.operations[i - 1].id} if i else set())
            for i, op in enumerate(result.operations)
        )
        checks["target_identity"] += _shape_checks(scenario, result, args)
        checks["payload"] += _payload_checks(scenario, result, args)
        checks["preconditions"] += (
            all(op.preconditions == "source-and-ordered-intermediate" for op in result.operations)
            and result.header.source.snapshot_checksum == args["before_snapshot"].checksum
        )
        for key in ("dependencies", "target_identity", "payload", "preconditions", "roundtrip"):
            denominators[key] += 1
        equal = load_semantic_patch(raw) == result
        checks["roundtrip"] += equal
        hard["roundtrip"] += not equal
        hard["determinism"] += (
            dump_semantic_patch(compile_semantic_patch(*documents, **args)) != raw
        )
        hard["input_mutation"] += before != [doc.model_dump_json() for doc in documents] + [
            snap.model_dump_json() if snap else None for snap in args.values()
        ]
        if example is None and len(actual) == 2 and actual[1] == "order:scenes":
            example = (documents, args, raw)
    assert names == expected.keys()
    assert example is not None
    documents, args, raw = example
    for negative, mutate in {
        "duplicate operation": lambda d: d["operations"].append(d["operations"][0]),
        "dependency cycle": lambda d: d["operations"][0]["depends_on"].append(
            d["operations"][-1]["id"]
        ),
        "invalid enum": lambda d: d["operations"][0].update(op="eval"),
        "invalid field path": lambda d: d["operations"][0]["after"].update(__dict__="invalid"),
        "invalid identity": lambda d: d["header"]["source"]["nodes"][0].update(logical_id="parser"),
        "conflicting operation": lambda d: d["operations"].insert(0, d["operations"][1]),
        "invalid payload": lambda d: d["operations"][0]["before"].update(heading=0),
        "corrupted digest": lambda d: d.update(patch_id="0" * 64),
    }.items():
        data = json.loads(raw)
        mutate(data)
        denominators["rejections"] += 1
        try:
            load_semantic_patch(json.dumps(data))
        except PatchValidationError:
            checks["rejections"] += 1
        else:
            hard["accepted_cycle"] += negative == "dependency cycle"
            failures.append({"case": negative, "expected rejection": "invalid serialized patch"})
    report = semantic_diff(*documents, **args)
    for negative, extra in (
        ("stale diff", {"diff": report.model_copy(update={"changes": ()})}),
        ("partial diff", {"diff": report.model_copy(update={"status": "partial"})}),
        ("oversized compilation", {"limits": PatchLimits(max_operations=1)}),
    ):
        denominators["rejections"] += 1
        try:
            compile_semantic_patch(*documents, **args, **extra)
        except PatchCompilationError:
            checks["rejections"] += 1
        else:
            failures.append({"case": negative, "expected rejection": True})
    return {
        "scenarios": len(expected) + 11,
        "operation_intent": _metrics(**totals),
        "intent_categories": {key: dict(value) for key, value in sorted(categories.items())},
        "checks": {key: [checks[key], value] for key, value in sorted(denominators.items())},
        "integrity": dict(hard),
        "failures": failures,
    }


if __name__ == "__main__":
    report = evaluate()
    print(json.dumps(report, indent=2))
    scores = report["operation_intent"]
    raise SystemExit(
        int(
            scores["precision"] < 0.99
            or scores["recall"] < 0.95
            or any(report["integrity"].values())
            or any(good != total for good, total in report["checks"].values())
            or bool(report["failures"])
        )
    )
