from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from rtfs.benchmark import (
    ExpectedDocument,
    ExpectedElement,
    ExpectedScene,
    compare_reports,
    compute_multiset_prf,
    evaluate_document,
    run_benchmark,
)
from rtfs.cli.main import app
from rtfs.core.models import Action, Dialogue, Scene, ScriptDocument, ScriptMetadata


def test_compute_multiset_prf_manual_examples() -> None:
    # Empty expected & predicted -> undefined (None), not misleading 1.0
    empty = compute_multiset_prf([], [])
    assert empty.f1 is None

    # Perfect match with duplicates
    perf = compute_multiset_prf(["a", "a", "b"], ["b", "a", "a"])
    assert perf.precision == 1.0
    assert perf.recall == 1.0
    assert perf.f1 == 1.0

    # 2 expected, 3 predicted, 1 match -> P=1/3, R=1/2, F1=0.4
    partial = compute_multiset_prf(["a", "b"], ["a", "c", "d"])
    assert partial.precision == 0.3333
    assert partial.recall == 0.5
    assert partial.f1 == 0.4


def test_evaluate_document_wrong_speaker_and_order() -> None:
    expected = ExpectedDocument(
        title="Demo",
        scenes=[
            ExpectedScene(
                heading="INT. LAB - DAY",
                elements=[
                    ExpectedElement(type="action", text="First."),
                    ExpectedElement(type="dialogue", character="ALICE", text="Hello."),
                ],
            )
        ],
    )
    predicted = ScriptDocument(
        metadata=ScriptMetadata(title="Demo", source="fountain", url="benchmark://d"),
        scenes=[
            Scene(
                scene_number=1,
                heading="INT. LAB - DAY",
                elements=[
                    Dialogue(character="BOB", lines="Hello."),
                    Action(text="First."),
                ],
            )
        ],
    )
    res = evaluate_document(expected, predicted)
    assert res["dialogue_attribution_accuracy"] == 0.0
    assert res["reading_order_score"] is not None
    assert float(res["reading_order_score"]) < 1.0  # type: ignore[arg-type]


def test_run_benchmark_corpus_and_compare_regression(tmp_path: Path) -> None:
    report = run_benchmark("benchmarks/corpus", repeats=2)
    assert report.total_cases == 23
    assert report.valid_parse_success_rate == 1.0

    # Same report -> passes comparison
    same = compare_reports(report, report, max_drop=0.02)
    assert same.passed is True

    # Simulated drop -> detected as regression
    degraded = report.model_copy(update={"mean_scene_f1": 0.5})
    diff = compare_reports(report, degraded, max_drop=0.02)
    assert diff.passed is False
    assert any(r.metric == "mean_scene_f1" for r in diff.regressions)

    # Incompatible corpus version -> raises ValueError
    wrong_ver = report.model_copy(update={"corpus_version": "9.9.9"})
    with pytest.raises(ValueError, match="Incompatible corpus versions"):
        compare_reports(report, wrong_ver)

    # Invalid max_drop -> raises ValueError
    with pytest.raises(ValueError, match="max_drop"):
        compare_reports(report, report, max_drop=-0.1)


def test_scene_scoped_swapped_speakers_penalized() -> None:
    expected = ExpectedDocument(
        title="Swap",
        scenes=[
            ExpectedScene(
                heading="INT. A - DAY",
                elements=[ExpectedElement(type="dialogue", character="ALICE", text="I agree.")],
            ),
            ExpectedScene(
                heading="INT. B - NIGHT",
                elements=[ExpectedElement(type="dialogue", character="BOB", text="I agree.")],
            ),
        ],
    )
    swapped = ScriptDocument(
        metadata=ScriptMetadata(title="Swap", source="fountain", url="benchmark://s"),
        scenes=[
            Scene(
                scene_number=1,
                heading="INT. A - DAY",
                elements=[Dialogue(character="BOB", lines="I agree.")],
            ),
            Scene(
                scene_number=2,
                heading="INT. B - NIGHT",
                elements=[Dialogue(character="ALICE", lines="I agree.")],
            ),
        ],
    )
    res = evaluate_document(expected, swapped)
    assert res["dialogue_attribution_accuracy"] == 0.0


def test_semantic_roundtrip_catches_lost_dialogue_with_same_scene_count() -> None:
    from rtfs.benchmark.metrics import evaluate_roundtrip

    orig = ScriptDocument(
        metadata=ScriptMetadata(title="RT", source="fountain", url="benchmark://rt"),
        scenes=[
            Scene(
                scene_number=1,
                heading="INT. LAB - DAY",
                elements=[Dialogue(character="ALICE", lines="Important line.")],
            )
        ],
    )
    corrupted = ScriptDocument(
        metadata=orig.metadata,
        scenes=[Scene(scene_number=1, heading="INT. LAB - DAY", elements=[])],
    )
    rt = evaluate_roundtrip(orig, corrupted)
    assert rt.f1 is not None and rt.f1 < 1.0


def test_cli_benchmark_run_and_compare(tmp_path: Path) -> None:
    runner = CliRunner()
    out_json = tmp_path / "rep.json"
    res = runner.invoke(app, ["benchmark", "run", "--output", str(out_json), "--repeats", "1"])
    assert res.exit_code == 0
    assert out_json.exists()

    cmp_res = runner.invoke(app, ["benchmark", "compare", str(out_json), str(out_json)])
    assert cmp_res.exit_code == 0
