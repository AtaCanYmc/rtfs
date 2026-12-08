from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from rtfs.cli.main import app
from rtfs.core.linter import (
    LintConfig,
    format_lint_github,
    format_lint_json,
    format_lint_sarif,
    lint_document,
)
from rtfs.core.models import Dialogue, Scene, ScriptDocument, ScriptMetadata


def test_lint_rules_and_suppressions() -> None:
    doc = ScriptDocument(
        metadata=ScriptMetadata(title="Lint", source="fountain", url="https://example.com/l"),
        scenes=[
            Scene(
                scene_number=1,
                heading="NOT A SLUGLINE",
                elements=[
                    Dialogue(character="ALICE", lines=""),
                    Dialogue(character="Alice", lines="one two three four"),
                ],
            ),
            Scene(scene_number=1, heading="INT. ROOM - DAY", elements=[]),
        ],
    )
    diags = lint_document(doc, LintConfig(max_dialogue_words=3), file_path="test.fountain")
    rules = {d.rule_id for d in diags}
    assert "RTFS002" in rules  # duplicate scene_number
    assert "RTFS003" in rules  # non-standard slugline
    assert "RTFS004" in rules  # empty dialogue
    assert "RTFS005" in rules  # dialogue length > 3
    assert "RTFS006" in rules  # ALICE vs Alice

    suppressed = lint_document(
        doc,
        LintConfig(disabled_rules={"RTFS002", "RTFS003"}, max_dialogue_words=3),
    )
    assert "RTFS002" not in {d.rule_id for d in suppressed}
    assert "RTFS003" not in {d.rule_id for d in suppressed}


def test_lint_formatters_json_sarif_github() -> None:
    doc = ScriptDocument(
        metadata=ScriptMetadata(title="Empty", source="fountain", url="https://example.com/e"),
        scenes=[],
    )
    diags = lint_document(doc, file_path="empty.fountain")
    assert len(diags) == 1
    assert diags[0].rule_id == "RTFS001"

    parsed_json = json.loads(format_lint_json(diags))
    assert parsed_json[0]["rule_id"] == "RTFS001"

    sarif = json.loads(format_lint_sarif(diags))
    assert sarif["version"] == "2.1.0"
    assert sarif["runs"][0]["results"][0]["ruleId"] == "RTFS001"

    gh = format_lint_github(diags)
    assert "::warning file=empty.fountain,line=1,title=RTFS001::" in gh


def test_cli_lint_command(tmp_path: Path) -> None:
    script = tmp_path / "clean.fountain"
    script.write_text("INT. LAB - DAY\n\nALICE\nHello.\n", encoding="utf-8")

    runner = CliRunner()
    res = runner.invoke(app, ["lint", str(script), "--format", "json"])
    assert res.exit_code == 0
    assert json.loads(res.stdout) == []
