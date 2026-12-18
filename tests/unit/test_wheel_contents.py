from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

EXPECTED_TEMPLATES = (
    "rtfs/mcp/templates/script_coverage.j2",
    "rtfs/mcp/templates/table_read.j2",
    "rtfs/mcp/templates/shot_list.j2",
    "rtfs/mcp/templates/draft_comparison.j2",
    "rtfs/mcp/templates/character_study.j2",
)


def test_wheel_includes_py_typed_and_mcp_templates(tmp_path: Path) -> None:
    uv_bin = shutil.which("uv")
    if uv_bin is None:
        pytest.skip("uv binary is required to build wheel")

    repo_root = Path(__file__).resolve().parent.parent.parent
    subprocess.run(
        [uv_bin, "build", "--wheel", "--out-dir", str(tmp_path)],
        cwd=repo_root,
        check=True,
        capture_output=True,
        text=True,
    )

    wheels = list(tmp_path.glob("*.whl"))
    assert len(wheels) == 1

    with zipfile.ZipFile(wheels[0]) as zf:
        names = set(zf.namelist())

    assert "rtfs/py.typed" in names
    assert {"rtfs/identity.py", "rtfs/cli/identity.py", "rtfs/benchmark/identity.py"} <= names
    assert "rtfs/core/revision/__init__.py" in names
    assert "rtfs/core/revision/patch/__init__.py" in names
    assert {"rtfs/cli/revise.py", "rtfs/core/revision/pipeline.py"} <= names
    for template in EXPECTED_TEMPLATES:
        assert template in names
