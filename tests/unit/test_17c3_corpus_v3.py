from __future__ import annotations

from pathlib import Path

import pytest

from rtfs.benchmark import BenchmarkReport, compare_reports, run_benchmark


def test_corpus_v3_baselines_and_source_page_accuracy() -> None:
    b_v1 = BenchmarkReport.model_validate_json(
        Path("benchmarks/baselines/corpus-v3/ast-v1.json").read_text(encoding="utf-8")
    )
    b_v2 = BenchmarkReport.model_validate_json(
        Path("benchmarks/baselines/corpus-v3/ast-v2.json").read_text(encoding="utf-8")
    )
    b_v2_native = BenchmarkReport.model_validate_json(
        Path("benchmarks/baselines/corpus-v3/ast-v2-native-only.json").read_text(encoding="utf-8")
    )

    assert b_v1.corpus_version == "3.0.0"
    assert b_v1.malformed_rejection_rate == 1.0
    assert b_v2.mean_source_page_accuracy == 1.0
    assert b_v2_native.mean_source_page_accuracy == 1.0

    # Cross-AST comparison must be rejected
    with pytest.raises(ValueError, match="Incompatible AST versions"):
        compare_reports(b_v1, b_v2)

    # Dropping a failing case from selected_fixture_ids must be rejected
    dropped = b_v2.model_copy(update={"selected_fixture_ids": b_v2.selected_fixture_ids[:-1]})
    with pytest.raises(ValueError, match="Incompatible selected_fixture_ids"):
        compare_reports(b_v2, dropped)

    # Live corpus is now v4.0.0; comparing v3 baseline against v4 must raise ValueError
    fresh_native = run_benchmark("benchmarks/corpus", ast_version=2, require_native=True, repeats=1)
    with pytest.raises(ValueError, match="Incompatible corpus versions"):
        compare_reports(b_v2_native, fresh_native, max_drop=0.02)
