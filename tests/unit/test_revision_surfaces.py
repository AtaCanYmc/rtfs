from __future__ import annotations

import json
import shutil
import sys
import types
from pathlib import Path
from runpy import run_path

import pytest
from typer.testing import CliRunner

from rtfs.cli.main import app
from rtfs.core.aggregator import parse_file_v2
from rtfs.core.models_v2 import ActionV2
from rtfs.core.revision import PatchApplyError, pipeline
from rtfs.exporters.v2 import export_json_v2, load_json_v2

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "benchmarks" / "patch"
FIXTURES = run_path(str(ROOT / "benchmarks" / "revision" / "scenarios.py"))
RUNNER = CliRunner()


def _drafts() -> tuple[str, str]:
    out = []
    for name in ("example-before.fountain", "example-after.fountain"):
        document = parse_file_v2(EXAMPLE / name, title="Gallery").document
        document.metadata.url = ""
        out.append(export_json_v2(document).content)
    return out[0], out[1]


@pytest.fixture(scope="module")
def lineage() -> dict[str, object]:
    before, after = _drafts()
    a = pipeline.init_identity(before, lineage_id="gallery", revision_id="A")
    b = pipeline.advance_identity(a["snapshot"], before, after, revision_id="B")
    assert b["status"] == "finalized"
    patch = pipeline.compile_patch(
        before, after, before_snapshot=a["snapshot"], after_snapshot=b["snapshot"]
    )
    return {
        "before": before,
        "after": after,
        "a": a["snapshot"],
        "b": b["snapshot"],
        "patch": patch["patch"],
    }


# Pipeline


def test_pipeline_round_trip(lineage: dict) -> None:
    report = pipeline.diff(
        lineage["before"],
        lineage["after"],
        before_snapshot=lineage["a"],
        after_snapshot=lineage["b"],
    )
    assert (report["mode"], report["status"]) == ("identity", "complete")
    assert pipeline.diff(lineage["before"], lineage["after"])["mode"] == "correspondence"
    result = pipeline.apply_patch(lineage["patch"], lineage["before"], snapshot=lineage["a"])
    assert result["status"] == "applied" and result["format"] == "json"
    revised = load_json_v2(result["content"])
    check = pipeline.diff(revised, lineage["after"])
    assert check["summary"]["counts"] == {}
    again = pipeline.apply_patch(lineage["patch"], lineage["after"], snapshot=lineage["b"])
    assert again["status"] == "already_applied"


def test_pipeline_pending_advance_reports_decisions() -> None:
    item = next(s for s in FIXTURES["scenarios"]() if s.name == "unaccepted split")
    start = pipeline.init_identity(item.before, lineage_id="split", revision_id="A")
    pending = pipeline.advance_identity(start["snapshot"], item.before, item.after, revision_id="B")
    assert pending["status"] == "pending" and pending["snapshot"] is None
    assert pending["pending"] and pending["context_key"]


def test_pipeline_conflict_payload(lineage: dict) -> None:
    drifted = load_json_v2(lineage["before"])
    action = next(e for scene in drifted.scenes for e in scene.elements if isinstance(e, ActionV2))
    action.text += " Drifted."
    branch = pipeline.advance_identity(lineage["a"], lineage["before"], drifted, revision_id="C")
    with pytest.raises(PatchApplyError) as error:
        pipeline.apply_patch(lineage["patch"], drifted, snapshot=branch["snapshot"])
    payload = pipeline.error_payload(error.value)
    assert payload["status"] == "conflict" and payload["code"] == "source_mismatch"
    assert [c["code"] for c in payload["conflicts"]] == ["value_mismatch"]


@pytest.mark.parametrize(
    ("call", "status"),
    [
        (lambda d: pipeline.diff("{", d["after"]), "invalid_input"),
        (lambda d: pipeline.diff(d["before"], d["after"], before_snapshot=d["a"]), "invalid_input"),
        (lambda d: pipeline.apply_patch({"x": 1}, d["before"], snapshot=d["a"]), "invalid_patch"),
        (
            lambda d: pipeline.apply_patch(d["patch"], d["after"], snapshot=d["a"]),
            "invalid_snapshot",
        ),
        (
            lambda d: pipeline.apply_patch(
                d["patch"], d["before"], snapshot=d["a"], target_format="pdf"
            ),
            "invalid_input",
        ),
        (lambda d: pipeline.load_document("x" * 64, limit=8), "invalid_input"),
    ],
)
def test_pipeline_error_statuses(lineage: dict, call, status: str) -> None:
    with pytest.raises(ValueError) as error:
        call(lineage)
    assert pipeline.error_payload(error.value)["status"] == status


# CLI


def _cli(*args: str | Path, code: int = 0) -> dict:
    result = RUNNER.invoke(app, list(map(str, args)))
    assert result.exit_code == code, (result.stdout, result.stderr, result.exception)
    return json.loads(result.stdout)


def test_cli_revise_end_to_end(tmp_path: Path) -> None:
    for name in ("example-before.fountain", "example-after.fountain"):
        shutil.copy(EXAMPLE / name, tmp_path / name)
    before, after = tmp_path / "example-before.fountain", tmp_path / "example-after.fountain"
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    _cli("identity", "init", before, "--lineage", "gallery", "--revision", "A", "-o", a)
    _cli("identity", "advance", a, before, after, "--revision", "B", "-o", b)
    report = _cli("revise", "diff", before, after, "--before-snapshot", a, "--after-snapshot", b)
    assert report["mode"] == "identity"
    patch = tmp_path / "patch.json"
    compiled = _cli(
        "revise", "compile", before, after,
        "--before-snapshot", a, "--after-snapshot", b, "-o", patch,
    )  # fmt: skip
    assert compiled["status"] == "compiled" and "patch" not in compiled
    out = tmp_path / "revised.fountain"
    applied = _cli("revise", "apply", patch, before, "--snapshot", a, "-o", out, "-f", "fountain")
    assert applied["status"] == "applied" and "BOB" in out.read_text()
    # Outputs are never silently replaced, and inputs are protected.
    _cli("revise", "apply", patch, before, "--snapshot", a, "-o", out, code=2)
    _cli("revise", "apply", patch, before, "--snapshot", a, "-o", before, "--force", code=2)
    # A snapshot of another revision exits 4; a drifted revision exits 6 with conflicts.
    _cli("revise", "apply", patch, after, "--snapshot", a, "-o", tmp_path / "x.json", code=4)
    drifted = tmp_path / "drifted.fountain"
    drifted.write_text(before.read_text().replace("kettle", "teapot"), encoding="utf-8")
    c = tmp_path / "c.json"
    _cli("identity", "advance", a, before, drifted, "--revision", "C", "-o", c)
    conflict = _cli(
        "revise", "apply", patch, drifted, "--snapshot", c, "-o", tmp_path / "y", code=6
    )
    assert conflict["status"] == "conflict" and conflict["conflicts"]


# MCP


def _fake_fastmcp(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeFastMCP:
        def __init__(self, name: str, host: str = "127.0.0.1", port: int = 8000) -> None:
            self.tools: dict[str, object] = {}

        def tool(self):
            def register(fn):
                self.tools[fn.__name__] = fn
                return fn

            return register

        def resource(self, _uri: str):
            return lambda fn: fn

        def prompt(self):
            return lambda fn: fn

    package = types.ModuleType("mcp")
    package.__path__ = []  # type: ignore[attr-defined]
    server = types.ModuleType("mcp.server")
    server.__path__ = []  # type: ignore[attr-defined]
    fastmcp = types.ModuleType("mcp.server.fastmcp")
    fastmcp.FastMCP = FakeFastMCP  # type: ignore[attr-defined]
    fastmcp.Context = object  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "mcp", package)
    monkeypatch.setitem(sys.modules, "mcp.server", server)
    monkeypatch.setitem(sys.modules, "mcp.server.fastmcp", fastmcp)


REVISION_TOOLS = {
    "diff_v2",
    "identity_init_v2",
    "identity_advance_v2",
    "compile_patch_v2",
    "apply_patch_v2",
}


async def test_mcp_revision_tools(monkeypatch: pytest.MonkeyPatch, lineage: dict) -> None:
    from rtfs.mcp.server import create_mcp_server

    _fake_fastmcp(monkeypatch)
    server = create_mcp_server(cache="memory://", read_only=True)
    assert REVISION_TOOLS <= set(server.tools)  # no filesystem access, so kept in read-only
    tools = server.tools
    start = await tools["identity_init_v2"](lineage["before"], "gallery", "A")
    advanced = await tools["identity_advance_v2"](
        start["snapshot"], lineage["before"], lineage["after"], "B"
    )
    compiled = await tools["compile_patch_v2"](
        lineage["before"], lineage["after"], start["snapshot"], advanced["snapshot"]
    )
    report = await tools["diff_v2"](lineage["before"], lineage["after"])
    assert report["mode"] == "correspondence"
    applied = await tools["apply_patch_v2"](
        json.dumps(compiled["patch"]), lineage["before"], start["snapshot"], "fountain"
    )
    assert applied["status"] == "applied" and "BOB" in applied["content"]
    failed = await tools["apply_patch_v2"](compiled["patch"], lineage["after"], start["snapshot"])
    assert failed["status"] == "invalid_snapshot"


# HTTP API


def test_api_revision_endpoints(lineage: dict) -> None:
    pytest.importorskip("fastapi", reason="REST integration requires the api extra")
    from fastapi.testclient import TestClient

    from rtfs.api.server import create_app

    before, after = json.loads(lineage["before"]), json.loads(lineage["after"])
    with TestClient(create_app(cache_url="none://", api_keys={"k"})) as client:
        assert client.post("/v2/diff", json={"before": before, "after": after}).status_code == 401
        client.headers["x-api-key"] = "k"
        start = client.post(
            "/v2/identity/init",
            json={"document": before, "lineage_id": "gallery", "revision_id": "A"},
        ).json()["snapshot"]
        advanced = client.post(
            "/v2/identity/advance",
            json={"snapshot": start, "before": before, "after": after, "revision_id": "B"},
        )
        assert advanced.status_code == 200 and advanced.json()["status"] == "finalized"
        target = advanced.json()["snapshot"]
        pair = {
            "before": before,
            "after": after,
            "before_snapshot": start,
            "after_snapshot": target,
        }
        assert client.post("/v2/diff", json=pair).json()["mode"] == "identity"
        compiled = client.post("/v2/patch", json=pair)
        assert compiled.status_code == 200, compiled.text
        patch = compiled.json()["patch"]
        applied = client.post(
            "/v2/patch/apply",
            json={"patch": patch, "document": before, "snapshot": start, "target_format": "fdx"},
        )
        assert applied.status_code == 200 and applied.json()["format"] == "fdx"
        invalid = client.post(
            "/v2/patch/apply", json={"patch": patch, "document": after, "snapshot": start}
        )
        assert invalid.status_code == 422
        assert invalid.json()["detail"]["status"] == "invalid_snapshot"
        drifted = load_json_v2(lineage["before"])
        next(e for s in drifted.scenes for e in s.elements if isinstance(e, ActionV2)).text += "!"
        drifted_json = json.loads(export_json_v2(drifted).content)
        branch = client.post(
            "/v2/identity/advance",
            json={"snapshot": start, "before": before, "after": drifted_json, "revision_id": "C"},
        ).json()["snapshot"]
        conflict = client.post(
            "/v2/patch/apply", json={"patch": patch, "document": drifted_json, "snapshot": branch}
        )
        assert conflict.status_code == 409
        assert conflict.json()["detail"]["conflicts"][0]["code"] == "value_mismatch"
        schema = client.get("/openapi.json").json()["paths"]
        for route in (
            "/v2/diff",
            "/v2/identity/init",
            "/v2/identity/advance",
            "/v2/patch",
            "/v2/patch/apply",
        ):
            assert route in schema
