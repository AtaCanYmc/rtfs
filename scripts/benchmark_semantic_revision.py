"""Measure semantic diff phases, output size, and Python allocations."""

from __future__ import annotations

import argparse
import json
import platform
from functools import partial
from pathlib import Path
from runpy import run_path
from time import perf_counter
from unittest.mock import patch

from benchmark_identity_performance import _measure
from evaluate_identity_lineage import _synthetic

from rtfs.core.models_v2 import ActionV2
from rtfs.core.revision import SemanticDiffConfig
from rtfs.core.revision.compare import _materialize
from rtfs.core.revision.evidence import correspondence_evidence, identity_evidence
from rtfs.core.revision.fields import TextDetails
from rtfs.identity import SceneMatchingConfig

_CORPUS = Path(__file__).resolve().parents[1] / "benchmarks" / "revision" / "scenarios.py"


def _run(a, b, config, snapshots=None):
    text_ms = 0.0
    field = TextDetails.field

    def timed_field(self, *args, **kwargs):
        nonlocal text_ms
        tick = perf_counter()
        result = field(self, *args, **kwargs)
        text_ms += (perf_counter() - tick) * 1_000
        return result

    t0 = perf_counter()
    if snapshots:
        evidence = identity_evidence(a, b, *snapshots, config)
    else:
        evidence = correspondence_evidence(a, b, config)
    t1 = perf_counter()
    with patch.object(TextDetails, "field", timed_field):
        report = _materialize(a, b, evidence, snapshots)
    t2 = perf_counter()
    encoded = report.model_dump_json().encode("utf-8")
    t3 = perf_counter()
    return (
        {
            "correspondence_or_validation": (t1 - t0) * 1_000,
            "materialization_excluding_text_fields": (t2 - t1) * 1_000 - text_ms,
            "text_fields": text_ms,
            "serialization": (t3 - t2) * 1_000,
            "total": (t3 - t0) * 1_000,
        },
        {
            "changes": len(report.changes),
            "serialized_bytes": len(encoded),
            "omitted_changes": report.summary.omitted_changes,
            "ambiguous_occurrences": report.summary.ambiguous_occurrences,
            "unresolved_occurrences": report.summary.unresolved_occurrences,
            "omitted_text_details": report.summary.omitted_text_details,
            "status": report.status,
            "diagnostics": [item.code for item in report.diagnostics],
        },
    )


def _workloads():
    config = SemanticDiffConfig()
    for size, elements, edits in ((10, 10, 0), (100, 20, 0), (500, 20, 1), (100, 20, 20)):
        base = _synthetic(size, elements)
        target = base.model_copy(deep=True)
        for scene in target.scenes:
            for idx in range(edits):
                item = scene.elements[idx]
                assert isinstance(item, ActionV2)
                item.text = item.text.replace("moves.", "moves slowly.")
        yield (
            f"{size} scenes / {size * elements} elements / {edits} edits per scene",
            partial(_run, base, target, config),
        )
    base = _synthetic(100, 20)
    yield (
        "Reversed scene order",
        partial(
            _run, base, base.model_copy(update={"scenes": list(reversed(base.scenes))}), config
        ),
    )
    meta = base.metadata.model_copy(update={"title": "Kettle, revised"})
    yield "Metadata-only", partial(_run, base, base.model_copy(update={"metadata": meta}), config)
    yield (
        "Forced scene candidate budget",
        partial(
            _run, base, base, SemanticDiffConfig(scene=SceneMatchingConfig(max_pair_evaluations=1))
        ),
    )
    corpus = run_path(str(_CORPUS))
    for case in corpus["scenarios"]():
        if case.name not in (
            "ambiguous repeated scenes",
            "accepted split",
            "accepted merge",
            "long Unicode text alignment fallback",
        ):
            continue
        bindings = None
        if case.identity:
            snapshots = corpus["snapshots"](case)
            bindings = snapshots["before_snapshot"], snapshots["after_snapshot"]
        yield case.name, partial(_run, case.before, case.after, case.config, bindings)
    repeated_lines = "INT. STUDIO - DAY\n\n" + "\n\n".join(
        "ALICE\nRepeat the timing cue." for _ in range(24)
    )
    repeated = corpus["parse_inline"](repeated_lines, "fountain")
    yield "Repeated dialogue", partial(_run, repeated, repeated, config)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=20)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("repeats must be positive")
    print(
        json.dumps(
            {
                "platform": platform.platform(),
                "python": platform.python_version(),
                "workloads": [_measure(name, run, args.repeats) for name, run in _workloads()],
            },
            indent=2,
        )
    )
