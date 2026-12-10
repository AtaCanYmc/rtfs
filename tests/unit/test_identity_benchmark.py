from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from rtfs.benchmark.identity import (
    IdentityBenchmarkReport,
    compare_identity_reports,
    load_identity_corpus,
    occurrence_categories,
    run_identity_benchmark,
    score_identity_update,
)
from rtfs.benchmark.identity_metrics import measure_correspondences
from rtfs.identity import IdentityEngine

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "benchmarks" / "identity" / "corpus" / "manifest.json"
BASELINE = MANIFEST.parents[1] / "baselines" / "evaluation-v1.json"


@pytest.fixture(scope="module")
def reports() -> tuple[IdentityBenchmarkReport, IdentityBenchmarkReport]:
    return IdentityBenchmarkReport.model_validate_json(
        BASELINE.read_bytes()
    ), run_identity_benchmark(MANIFEST)


def _copy_corpus(target: Path) -> Path:
    for source in MANIFEST.parent.glob("*.json"):
        (target / source.name).write_bytes(source.read_bytes())
    return target / "manifest.json"


def _replace_truth(manifest: Path, rows: list[object]) -> None:
    content = json.dumps(rows, ensure_ascii=False).encode()
    (manifest.parent / "expected.json").write_bytes(content)
    header = json.loads(manifest.read_bytes())
    header["ground_truth"]["sha256"] = hashlib.sha256(content).hexdigest()
    manifest.write_text(json.dumps(header), encoding="utf-8")


def test_independent_corpus_integrity_and_separate_splits() -> None:
    manifest, _, documents, cases = load_identity_corpus(MANIFEST)
    assert manifest.corpus_version == "1.0.0" and manifest.provenance
    assert len(cases) >= 50
    assert sum(len(case.steps) >= 5 for case in cases) >= 10
    assert {"development", "evaluation"} == {case.split for case in cases}
    assert len(documents) > len(cases)


def test_fixture_checksum_mismatch_fails_before_scoring(tmp_path: Path) -> None:
    manifest = _copy_corpus(tmp_path)
    with (tmp_path / "documents.json").open("ab") as file:
        file.write(b"\n")
    with pytest.raises(ValueError, match="checksum mismatch"):
        load_identity_corpus(manifest)


@pytest.mark.parametrize("damage", ["path", "parent", "overlap", "missing", "duplicate"])
def test_invalid_checksummed_ground_truth_fails_instead_of_skipping(
    tmp_path: Path,
    damage: str,
) -> None:
    manifest = _copy_corpus(tmp_path)
    rows = json.loads((tmp_path / "expected.json").read_bytes())
    first = rows[0]["steps"][0]
    wanted = first["expected"]
    if damage == "path":
        wanted["matches"][0][0] = [999, 1]
    elif damage == "parent":
        first["parent"] = "unlisted"
    elif damage == "overlap":
        wanted["new"] = [wanted["inherit"][0][1]]
    elif damage == "missing":
        del wanted["matches"]
    else:
        rows.append(rows[0])
    _replace_truth(manifest, rows)
    with pytest.raises(ValueError):
        load_identity_corpus(manifest)


def test_quality_gate_thresholds_ambiguity_and_unresolved_denominators(
    reports: tuple[IdentityBenchmarkReport, IdentityBenchmarkReport],
) -> None:
    expected, actual = reports
    assert compare_identity_reports(expected, actual).passed
    assert actual.finalized == actual.expected_finalized < actual.revision_count
    assert actual.skipped == 0 and not any(actual.integrity.values())
    names = {case.id: case.steps[0] for case in actual.cases}
    uncertain = names["repeated-scene"].metrics["scene"]
    assert uncertain.recall is None and not uncertain.fn and uncertain.ambiguous == 4
    forced = names["candidate-limit"].metrics["scene"]
    assert forced.recall is None and not forced.fn and forced.unresolved == 4
    assert not names["candidate-limit"].finalized
    assert names["competing-merge"].metrics["merge"].tp == 2


def test_metric_negative_controls_keep_expected_matches_in_recall() -> None:
    predicted = measure_correspondences(
        [(0, 0), (1, 1)], [(0, 0), (0, 1)], occurrences=4, covered=3, unresolved=1
    )
    assert (predicted.tp, predicted.fp, predicted.fn) == (1, 1, 1)
    assert predicted.precision == predicted.recall == predicted.f1 == 0.5
    assert predicted.unresolved_rate == 0.25 and predicted.coverage == 0.75
    none = measure_correspondences((), ())
    assert none.precision is none.recall is none.f1 is none.coverage is None
    abstained = measure_correspondences([(0, 0)], [], occurrences=2, ambiguous=2)
    assert abstained.fn == 1 and abstained.recall == 0
    assert abstained.precision is None and abstained.ambiguity_rate == 1


def test_injected_false_inheritance_and_pending_publication_are_detected() -> None:
    _, _, docs, cases = load_identity_corpus(MANIFEST)
    case = next(case for case in cases if case.id == "same-scenes")
    base, step = docs[case.root], case.steps[0]
    target = docs[step.document]
    engine = IdentityEngine()
    root = engine.initialize(base, lineage_id=case.id, revision_id="root")
    result = engine.advance(base, target, base_snapshot=root, target_revision_id=step.revision)
    assert result.snapshot
    bindings = list(result.snapshot.bindings)
    bindings[0], bindings[4] = (
        bindings[0].model_copy(update={"logical_id": bindings[4].logical_id}),
        bindings[4].model_copy(update={"logical_id": bindings[0].logical_id}),
    )
    swapped = replace(
        result, snapshot=result.snapshot.model_copy(update={"bindings": tuple(bindings)})
    )
    _, violations, _, _ = score_identity_update(
        root, swapped, step.expected, occurrence_categories(target)
    )
    assert violations["false_inheritance"] == 2
    assert violations["invalid_parent"] > 0

    case = next(case for case in cases if case.id == "repeated-scene")
    base, step = docs[case.root], case.steps[0]
    target = docs[step.document]
    root = engine.initialize(base, lineage_id=case.id, revision_id="root")
    result = engine.advance(base, target, base_snapshot=root, target_revision_id=step.revision)
    assert result.snapshot is None and result.pending
    injected = replace(result, allocated=(root.bindings[0],))
    _, violations, _, _ = score_identity_update(
        root, injected, step.expected, occurrence_categories(target)
    )
    assert violations["partial_publication"] == 1


def test_regression_missing_case_incompatible_budget_and_hard_integrity(
    reports: tuple[IdentityBenchmarkReport, IdentityBenchmarkReport],
) -> None:
    baseline, actual = reports
    missing = actual.model_copy(update={"cases": actual.cases[1:]})
    assert any(
        "Case sets differ" in r for r in compare_identity_reports(baseline, missing).regressions
    )
    incompatible = actual.model_copy(update={"split": "development"})
    with pytest.raises(ValueError, match="split"):
        compare_identity_reports(baseline, incompatible)
    case = actual.cases[0]
    changed = case.model_copy(update={"config": {"max_pair_evaluations": 1}})
    with pytest.raises(ValueError, match="matcher configuration"):
        compare_identity_reports(
            baseline, actual.model_copy(update={"cases": (changed, *actual.cases[1:])})
        )
    first = case.steps[0].model_copy(update={"integrity": {"false_inheritance": 1}})
    injected = case.model_copy(update={"steps": (first, *case.steps[1:])})
    bad = actual.model_copy(update={"cases": (injected, *actual.cases[1:])})
    assert not compare_identity_reports(baseline, bad).passed
    assert any(
        "integrity violation" in r for r in compare_identity_reports(baseline, bad).regressions
    )


def test_benchmark_determinism_under_two_hash_seeds() -> None:
    command = [
        sys.executable,
        "-m",
        "rtfs.cli.main",
        "identity",
        "benchmark",
        "run",
        "--manifest",
        str(MANIFEST),
    ]
    outputs = [
        subprocess.check_output(
            command,
            cwd=ROOT,
            env={**os.environ, "PYTHONHASHSEED": seed, "PYTHONIOENCODING": "utf-8"},
        )
        for seed in ("8", "147")
    ]
    assert outputs[0] == outputs[1]
    assert json.loads(outputs[0])["revision_count"] > 50
