"""Measure 19B compiler and validator phases, without executing any patch."""

from __future__ import annotations

import argparse
import json
import math
import platform
import statistics
import sys
import tracemalloc
from functools import partial
from time import perf_counter
from unittest.mock import patch as mock

from evaluate_identity_lineage import _synthetic
from evaluate_semantic_patch import CORPUS, bindings

from rtfs.core.models_v2 import ActionV2, DialogueSegment, DialogueV2
from rtfs.core.revision import (
    PatchCompilationError,
    PatchLimits,
    SemanticDiffConfig,
    compile_semantic_patch,
    dump_semantic_patch,
    load_semantic_patch,
    semantic_diff,
    validate_semantic_patch,
)
from rtfs.core.revision.patch import compiler, validation
from rtfs.identity import IdentityEngine, LineageConfig


def _run(a, b, args, limits, expected_error=None):
    timing = dict.fromkeys(
        (
            "semantic_diff",
            "compile_with_diff",
            "source_preconditions",
            "recheck_diff",
            "operation_planning",
            "compile_static_validation",
            "static_validation",
            "serialization_with_validation",
            "serialization_validation",
            "serialization_only",
            "load_with_validation",
            "load_validation",
            "load_only",
            "total",
        ),
        0.0,
    )

    def timed(name, function):
        def call(*args, **kwargs):
            start = perf_counter()
            try:
                return function(*args, **kwargs)
            finally:
                timing[name] += (perf_counter() - start) * 1000

        return call

    planner = compiler.plan

    def timed_plan(*args):
        iterator = iter(planner(*args))
        while True:
            start = perf_counter()
            try:
                item = next(iterator)
            except StopIteration:
                timing["operation_planning"] += (perf_counter() - start) * 1000
                return
            timing["operation_planning"] += (perf_counter() - start) * 1000
            yield item

    start = perf_counter()
    diff_args = args if all(args.values()) else {}
    evidence = timed("semantic_diff", semantic_diff)(a, b, **diff_args)
    try:
        with (
            mock.object(compiler, "_bound", timed("source_preconditions", compiler._bound)),
            mock.object(compiler, "semantic_diff", timed("recheck_diff", compiler.semantic_diff)),
            mock.object(compiler, "plan", timed_plan),
            mock.object(
                compiler,
                "validate_semantic_patch",
                timed("compile_static_validation", compiler.validate_semantic_patch),
            ),
        ):
            result = timed("compile_with_diff", compile_semantic_patch)(
                a,
                b,
                **args,
                diff=evidence,
                limits=limits,
            )
    except PatchCompilationError as exc:
        if exc.code != expected_error:
            raise
        timing["total"] = (perf_counter() - start) * 1000
        return timing, {
            "operations": 0,
            "dependency_edges": 0,
            "patch_bytes": 0,
            "rejection": exc.code,
        }
    assert expected_error is None
    timed("static_validation", validate_semantic_patch)(result, limits=limits)
    with mock.object(
        validation,
        "validate_semantic_patch",
        timed("serialization_validation", validation.validate_semantic_patch),
    ):
        data = timed("serialization_with_validation", dump_semantic_patch)(result, limits=limits)
    with mock.object(
        validation,
        "validate_semantic_patch",
        timed("load_validation", validation.validate_semantic_patch),
    ):
        assert timed("load_with_validation", load_semantic_patch)(data, limits=limits) == result
    timing["serialization_only"] = (
        timing["serialization_with_validation"] - timing["serialization_validation"]
    )
    timing["load_only"] = timing["load_with_validation"] - timing["load_validation"]
    timing["total"] = (perf_counter() - start) * 1000
    return timing, {
        "operations": len(result.operations),
        "dependency_edges": sum(len(op.depends_on) for op in result.operations),
        "patch_bytes": len(data.encode("utf-8")),
        "rejection": None,
    }


def _bind(a, b):
    engine = IdentityEngine(LineageConfig(scene=SemanticDiffConfig().scene))
    root = engine.initialize(a, lineage_id="performance", revision_id="A")
    tip = engine.advance(a, b, base_snapshot=root, target_revision_id="B").snapshot
    if tip is None:
        raise ValueError("Performance workload has unresolved identity")
    return {"before_snapshot": root, "after_snapshot": tip}


def _workloads():
    limits = PatchLimits()
    for size, elements, edits in ((10, 10, 1), (100, 20, 1), (500, 20, 1), (100, 20, 20)):
        a = _synthetic(size, elements)
        b = a.model_copy(deep=True)
        for scene in b.scenes:
            for item in scene.elements[:edits]:
                assert isinstance(item, ActionV2)
                item.text = item.text.replace("moves.", "moves slowly.")
        yield (
            f"{size} scenes / {size * elements} elements / {edits} edit(s) per scene",
            partial(_run, a, b, _bind(a, b), limits),
        )
    a = _synthetic(100, 20)
    b = a.model_copy(update={"scenes": list(reversed(a.scenes))})
    yield "Large scene reversal", partial(_run, a, b, _bind(a, b), limits)
    removed, inserted = _synthetic(1, 100), _synthetic(1, 100)
    inserted.scenes[0].heading = "EXT. AIRFIELD - NIGHT"
    for index, item in enumerate(inserted.scenes[0].elements):
        item.text = f"Zeppelin{index} nacelle{index} glider{index} under dusk."
    yield (
        "Large subtree insertion and removal",
        partial(_run, removed, inserted, _bind(removed, inserted), limits),
    )
    a = _synthetic(1, 3)
    talk = DialogueV2(
        id="long-turn",
        character="İPEK",
        segments=[DialogueSegment(kind="line", text="The lights glimmer over the archway. " * 700)],
    )
    a.scenes[0].elements.append(talk)
    b = a.model_copy(deep=True)
    b.scenes[0].elements[-1].segments[0].text += "A red light shivers."
    yield "Large dialogue payload", partial(_run, a, b, _bind(a, b), limits)
    for case in CORPUS["scenarios"]():
        if case.name.startswith("accepted "):
            yield case.name, partial(_run, case.before, case.after, bindings(case), limits)
        elif case.name == "ambiguous repeated scenes":
            yield (
                "Repeated unresolved scenes",
                partial(
                    _run, case.before, case.after, bindings(case), limits, "snapshots_required"
                ),
            )
        elif case.name == "identity modified and reversed":
            yield (
                "Forced operation limit",
                partial(
                    _run,
                    case.before,
                    case.after,
                    bindings(case),
                    PatchLimits(max_operations=1),
                    "resource_limit",
                ),
            )


def _measure(name, run, repeats):
    run()
    samples = [run() for _ in range(repeats)]
    tracemalloc.start()
    run()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    columns = {key: sorted(timing[key] for timing, _ in samples) for key in samples[0][0]}
    rank = math.ceil(repeats * 0.95) - 1
    return {
        "workload": name,
        "warmups": 1,
        "repetitions": repeats,
        "median_ms": {key: round(statistics.median(values), 2) for key, values in columns.items()},
        "p95_ms": {key: round(values[rank], 2) for key, values in columns.items()},
        "peak_mib": round(peak / 2**20, 2),
        **samples[-1][1],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=20)
    parser.add_argument("--only")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("repeats must be positive")
    rows = []
    for name, run in _workloads():
        if args.only is None or args.only in name:
            row = _measure(name, run, args.repeats)
            rows.append(row)
            print(f"Measured {name}", file=sys.stderr, flush=True)
    print(
        json.dumps(
            {
                "platform": platform.platform(),
                "python": platform.python_version(),
                "workloads": rows,
            },
            indent=2,
        )
    )
