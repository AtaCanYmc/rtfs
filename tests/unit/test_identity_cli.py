from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from rtfs.cli import identity as identity_cli
from rtfs.cli.main import app
from rtfs.core.aggregator import parse_file_v2
from rtfs.identity import (
    IdentityEngine,
    IdentityError,
    SnapshotValidationError,
    load_identity_snapshot,
)

RUNNER = CliRunner()
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "identity"


def _invoke(*args: str | Path, code: int = 0) -> dict:
    result = RUNNER.invoke(app, ["identity", *map(str, args)])
    assert result.exit_code == code, (result.stdout, result.stderr, result.exception)
    return json.loads(result.stdout)


def _init(source: Path, output: Path, *options: str | Path, code: int = 0) -> dict:
    return _invoke(
        "init",
        source,
        "--lineage",
        "screenplay",
        "--revision",
        "r1",
        "--output",
        output,
        *options,
        code=code,
    )


def test_public_sdk_and_cross_format_cli_through_three_revisions(tmp_path: Path) -> None:
    fountain = FIXTURES / "kettle.fountain"
    fdx = FIXTURES / "kettle.fdx"
    revised = tmp_path / "revised.fountain"
    revised.write_text(
        fountain.read_text(encoding="utf-8").replace(
            "Ça va, İstanbul?", "Ça va, İstanbul, ce soir?"
        ),
        encoding="utf-8",
    )
    # Rendered fixture paths remain the same for each snapshot verification.
    roots = [tmp_path / f"r{i}.json" for i in range(1, 4)]
    assert IdentityEngine.__module__ == "rtfs.core.identity.lineage"
    assert issubclass(SnapshotValidationError, IdentityError)
    report = _invoke("fingerprint", fountain, "--profile", "tolerant")
    assert report["profile"] == "tolerant" and len(report["fingerprint"]) == 64
    assert len(_invoke("match", fountain, fdx)["scene_evidence"]["result"]["matches"]) == 1
    assert _init(fountain, roots[0])["status"] == "finalized"

    for i, (before, after) in enumerate(((fountain, fdx), (fdx, revised)), 1):
        detail = _invoke(
            "advance", roots[i - 1], before, after, "--revision", f"r{i + 1}", "--output", roots[i]
        )
        assert detail["status"] == "finalized"
        assert _invoke("validate", roots[i], after, "--revision", f"r{i + 1}")["status"] == "valid"

    start = load_identity_snapshot(roots[0].read_bytes(), parse_file_v2(fountain).document)
    last = load_identity_snapshot(roots[2].read_bytes(), parse_file_v2(revised).document)
    original = {b.occurrence.location: b.logical_id for b in start.bindings}
    current = {b.occurrence.location: b.logical_id for b in last.bindings}
    assert set(original) == {(0, ()), (0, (0,)), (0, (1,)), (0, (1, 0)), (0, (1, 1)), (0, (2,))}
    assert original == current
    assert [record.revision_id for record in last.history] == ["r1", "r2", "r3"]


def test_cli_alias_profile_and_snapshot_policy_must_agree(tmp_path: Path) -> None:
    source = FIXTURES / "kettle.fountain"
    aliases = tmp_path / "aliases.json"
    aliases.write_text('{"McClane":"McClane Junior"}', encoding="utf-8")
    plain = _invoke("fingerprint", source, "--profile", "tolerant")
    aliased = _invoke("fingerprint", source, "--profile", "tolerant", "--aliases", aliases)
    assert aliased["fingerprint"] != plain["fingerprint"]
    _invoke("fingerprint", source, "--aliases", aliases, code=2)
    root, target = tmp_path / "root.json", tmp_path / "target.json"
    _init(source, root, "--aliases", aliases)
    _invoke("advance", root, source, source, "--revision", "r2", "-o", target, code=4)
    assert not target.exists()
    assert (
        _invoke(
            "advance", root, source, source, "--revision", "r2", "-o", target, "--aliases", aliases
        )["status"]
        == "finalized"
    )


def test_cli_pending_is_nonpublishing_and_accepts_explicit_resolution(tmp_path: Path) -> None:
    source = tmp_path / "duplicate.fountain"
    scene = (
        "INT. LOFT - DAY\n\nAda examines the cracked pulley rig.\n"
        "\nADA\nKeep the upper trap door open.\n"
    )
    source.write_text(scene + "\n" + scene, encoding="utf-8")
    root, output, report = (tmp_path / name for name in ("root.json", "next.json", "report.json"))
    _init(source, root)
    sentinel = b"previous output preserved"
    output.write_bytes(sentinel)
    base_bytes = root.read_bytes()
    pending = _invoke(
        "advance",
        root,
        source,
        source,
        "--revision",
        "r2",
        "-o",
        output,
        "--report",
        report,
        "--force",
        code=3,
    )
    assert pending["status"] == "pending" and pending["pending"]
    assert root.read_bytes() == base_bytes and output.read_bytes() == sentinel
    assert json.loads(report.read_bytes())["correspondence"]["scene_evidence"]["result"][
        "ambiguous"
    ]
    decisions = []
    for group in pending["pending"]:
        for proposal in group["proposals"]:
            a, b = proposal["base"], proposal["target"]
            if a["scene_index"] == b["scene_index"]:
                decisions.append(
                    {
                        "kind": "accept",
                        "base": a,
                        "target": b,
                        "context_key": pending["context_key"],
                    }
                )
    assert len(decisions) == 2
    decision_file = tmp_path / "decisions.json"
    decision_file.write_text(json.dumps(decisions), encoding="utf-8")
    final = _invoke(
        "advance",
        root,
        source,
        source,
        "--revision",
        "r2",
        "-o",
        output,
        "--decisions",
        decision_file,
        "--force",
    )
    assert final["status"] == "finalized" and final["allocated"] == final["deleted"] == 0
    assert _invoke("validate", output, source)["status"] == "valid"
    assert root.read_bytes() == base_bytes


def test_cli_refuses_overwrite_and_preserves_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = FIXTURES / "kettle.fountain"
    out = tmp_path / "existing.json"
    out.write_text("original", encoding="utf-8")
    _init(source, out, code=2)
    assert out.read_text() == "original"

    def interrupt(*args: object) -> None:
        raise OSError("simulated interruption before replacement")

    monkeypatch.setattr(identity_cli.os, "replace", interrupt)
    _init(source, out, "--force", code=2)
    assert out.read_text() == "original" and not list(tmp_path.glob(".rtfs-*"))


def test_cli_invalid_json_and_stale_context_protect_outputs(tmp_path: Path) -> None:
    source = FIXTURES / "kettle.fountain"
    root = tmp_path / "root.json"
    out = tmp_path / "target.json"
    root.write_text("{", encoding="utf-8")
    assert _invoke("validate", root, source, code=4)["status"] == "invalid_snapshot"
    _invoke("advance", root, source, source, "--revision", "r2", "-o", out, "--force", code=4)
    assert not out.exists()
    _init(source, root, "--force")
    _invoke("validate", root, source, "--revision", "stale", code=4)
    decision = tmp_path / "stale-decision.json"
    decision.write_text(
        json.dumps(
            [{"kind": "reject_transformation", "context_key": "0" * 64, "candidate_index": 0}]
        ),
        encoding="utf-8",
    )
    _invoke(
        "advance",
        root,
        source,
        source,
        "--revision",
        "r2",
        "-o",
        out,
        "--decisions",
        decision,
        "--force",
        code=2,
    )
    assert not out.exists()


def test_benchmark_cli_regression_exit_code(tmp_path: Path) -> None:
    repo = FIXTURES.parents[2]
    baseline = repo / "benchmarks" / "identity" / "baselines" / "evaluation-v1.json"
    report = tmp_path / "eval.json"
    markdown = tmp_path / "eval.md"
    evaluation = _invoke("benchmark", "run", "--output", report, "--markdown", markdown)
    assert evaluation["split"] == "evaluation" and "# Identity benchmark" in markdown.read_text()
    assert _invoke("benchmark", "compare", baseline, report)["passed"]
    evaluation["integrity"]["stale_snapshot_accepted"] = 1
    report.write_text(json.dumps(evaluation), encoding="utf-8")
    assert not _invoke("benchmark", "compare", baseline, report, code=5)["passed"]
