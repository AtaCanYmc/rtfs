from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from rtfs.cli.main import app
from rtfs.core.models import Dialogue, Scene, ScriptDocument, ScriptMetadata, SearchResult
from rtfs.exporters.stats_exp import ScriptStats, compute_stats

runner = CliRunner()


def test_cli_doctor_json_and_rich_table_snapshot() -> None:
    res_json = runner.invoke(app, ["doctor", "--json"])
    assert res_json.exit_code == 0
    payload = json.loads(res_json.output)
    assert "python" in payload
    assert "cache_url" in payload
    assert isinstance(payload["extras"], dict)
    assert "tesseract" in payload

    res_table = runner.invoke(app, ["doctor"])
    assert res_table.exit_code == 0
    assert "rtfs Doctor" in res_table.output
    assert "Python" in res_table.output
    assert "RTFS_CACHE_URL" in res_table.output
    assert "tesseract binary" in res_table.output


def test_cli_breakdown_json_and_missing_file_exit_code(tmp_path: Path) -> None:
    script = tmp_path / "sample.fountain"
    script.write_text(
        "Title: Sample\n\nINT. OFFICE - DAY\n\nALICE\nHello.\n",
        encoding="utf-8",
    )

    res = runner.invoke(app, ["breakdown", str(script), "--json"])
    assert res.exit_code == 0
    payload = json.loads(res.output)
    assert payload["title"] == "Sample"
    assert payload["total_scenes"] == 1
    assert "INT. OFFICE - DAY" in payload["locations"]

    missing = runner.invoke(app, ["breakdown", str(tmp_path / "missing.fountain")])
    assert missing.exit_code == 1


def test_cli_search_json_and_rich_table_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    sample_hits = [
        SearchResult(
            title="The Matrix",
            year=1999,
            media_type="movie",
            source="scriptslug",
            format="screenplay",
            url="https://www.scriptslug.com/script/the-matrix-1999",
            score=99.0,
        )
    ]

    class _FakeClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> _FakeClient:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def search(self, *args: object, **kwargs: object) -> list[SearchResult]:
            return sample_hits

    monkeypatch.setattr("rtfs.cli.main.RTFSClient", _FakeClient)

    res_json = runner.invoke(app, ["search", "Matrix", "--json"])
    assert res_json.exit_code == 0
    payload = json.loads(res_json.output)
    assert len(payload) == 1
    assert payload[0]["title"] == "The Matrix"
    assert payload[0]["source"] == "scriptslug"

    res_table = runner.invoke(app, ["search", "Matrix"])
    assert res_table.exit_code == 0
    assert "The Matrix" in res_table.output
    assert "scriptslug" in res_table.output


def test_cli_stats_json(monkeypatch: pytest.MonkeyPatch) -> None:
    doc = ScriptDocument(
        metadata=ScriptMetadata(
            title="The Matrix",
            year=1999,
            media_type="movie",
            source="scriptslug",
            format="screenplay",
            url="https://www.scriptslug.com/script/the-matrix-1999",
        ),
        scenes=[
            Scene(
                scene_number=1,
                heading="INT. ROOM - NIGHT",
                elements=[Dialogue(character="NEO", lines="Whoa.")],
            )
        ],
    )
    sample_stats = compute_stats(doc)

    class _FakeClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> _FakeClient:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def stats(self, *args: object, **kwargs: object) -> ScriptStats:
            return sample_stats

    monkeypatch.setattr("rtfs.cli.main.RTFSClient", _FakeClient)

    res_json = runner.invoke(app, ["stats", "Matrix", "--json"])
    assert res_json.exit_code == 0
    payload = json.loads(res_json.output)
    assert payload["title"] == "The Matrix"
    assert payload["total_scenes"] == 1
    assert payload["top_characters"][0]["character"] == "NEO"


@pytest.mark.parametrize("shell", ["zsh", "bash", "fish"])
def test_cli_shell_completion_smoke(shell: str) -> None:
    from typer._completion_shared import get_completion_script

    script = get_completion_script(
        prog_name="rtfs",
        complete_var="_RTFS_COMPLETE",
        shell=shell,
    )
    assert "rtfs" in script.lower()
    assert "_RTFS_COMPLETE" in script


def test_cli_invalid_mcp_transport_exit_code() -> None:
    res = runner.invoke(app, ["mcp", "--transport", "invalid-transport"])
    assert res.exit_code == 2
