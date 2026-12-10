"""Measure the public lineage pipeline without timing assertions."""

from __future__ import annotations

import argparse
import json
import math
import platform
import statistics
import tracemalloc
from collections.abc import Callable
from functools import partial

from evaluate_identity_lineage import _run, _synthetic, _workload

from rtfs.core.models_v2 import ActionV2, SceneV2, ScriptDocumentV2
from rtfs.identity import IdentityEngine, LineageConfig, SceneMatchingConfig


def _chain(size: int) -> tuple[ScriptDocumentV2, list[ScriptDocumentV2]]:
    base = _synthetic(4, 10)
    current = base
    revisions = []
    for i in range(1, size):
        changed = current.model_copy(deep=False)
        retained = sorted(
            (s for s in current.scenes if not s.id.startswith("insertion-")), key=lambda s: s.id
        )
        scene = retained[0].model_copy(deep=False)
        first = scene.elements[0]
        assert isinstance(first, ActionV2)
        beat = first.text.rsplit(" ", 1)[0]
        scene.elements = [
            first.model_copy(update={"text": f"{beat} {'shifts.' if i % 2 else 'moves.'}"}),
            *scene.elements[1:],
        ]
        retained[0] = scene
        offset = (i // 3) % len(retained)
        changed.scenes = retained[offset:] + retained[:offset]
        if i % 2:
            changed.scenes.append(
                SceneV2(
                    id=f"insertion-{i}",
                    scene_number=5,
                    heading=f"EXT. HARBOR {i} - NIGHT",
                    elements=[
                        ActionV2(
                            id=f"inserted-{i}-{j}",
                            text=f"skiff{i} beacon{i} dinghy{i} gantry{i} berth{j}.",
                        )
                        for j in range(10)
                    ],
                )
            )
        current = changed
        revisions.append(changed)
    return base, revisions


def _measure(
    name: str,
    run: Callable[[], tuple[dict[str, float], dict[str, int]]],
    repeats: int,
) -> dict[str, object]:
    run()
    measured = [run() for _ in range(repeats)]
    values = [times for times, _ in measured]
    tracemalloc.start()
    run()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {
        "workload": name,
        "warmups": 1,
        "repetitions": repeats,
        "median_ms": {
            key: round(statistics.median(r[key] for r in values), 2) for key in values[0]
        },
        "p95_ms": round(sorted(r["total"] for r in values)[math.ceil(repeats * 0.95) - 1], 2),
        "peak_mib": round(peak / 2**20, 2),
        **measured[-1][1],
    }


def evaluate(repeats: int, chain_repeats: int) -> list[dict[str, object]]:
    rows = []
    for name, scenes, size in (
        ("10 scenes / 100 elements", 10, 10),
        ("100 scenes / 2,000 elements", 100, 20),
        ("500 scenes / 10,000 elements", 500, 20),
        ("Repeated content", 1, 24),
    ):
        source = "duplicates" if name == "Repeated content" else "unchanged"
        rows.append(_measure(name, partial(_run, *_workload(source, scenes, size)), repeats))
    for name, config in (
        ("Forced candidate limit", SceneMatchingConfig(max_pair_evaluations=1)),
        ("Forced solver limit", SceneMatchingConfig(max_assignment_work=1)),
    ):
        document = _synthetic(10, 10)
        engine = IdentityEngine(LineageConfig(scene=config))
        rows.append(_measure(name, partial(_run, document, [document], False, engine), repeats))
    for length in (10, 50, 100, 250):
        root, revisions = _chain(length)
        rows.append(
            _measure(f"{length} revisions", partial(_run, root, revisions, False), chain_repeats)
        )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=20)
    parser.add_argument("--chain-repeats", type=int, default=3)
    args = parser.parse_args()
    if min(args.repeats, args.chain_repeats) < 1:
        parser.error("Repetitions must be positive")
    rows = evaluate(args.repeats, args.chain_repeats)
    print(
        json.dumps(
            {
                "platform": platform.platform(),
                "python": platform.python_version(),
                "method": (
                    "One warmup, then perf_counter. Separate tracemalloc sample. Nearest-rank p95."
                ),
                "workloads": rows,
            },
            indent=2,
        )
    )
    return int(
        any(
            row["pending_occurrences"] or row["revisions"] != length
            for row, length in zip(rows[-4:], (10, 50, 100, 250), strict=True)
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
