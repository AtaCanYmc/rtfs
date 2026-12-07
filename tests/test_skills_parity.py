from __future__ import annotations

import json
from pathlib import Path

from rtfs.core.models import RawScript, ScriptMetadata
from rtfs.exporters.breakdown_exp import compute_breakdown
from rtfs.parsers.fountain import FountainParser

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_ROOT / "skills"
TEMPLATES_DIR = REPO_ROOT / "src" / "rtfs" / "mcp" / "templates"
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"


def test_all_skills_have_valid_frontmatter() -> None:
    skill_files = sorted(SKILLS_DIR.glob("*/SKILL.md"))
    assert len(skill_files) >= 6

    for skill_file in skill_files:
        text = skill_file.read_text(encoding="utf-8")
        assert text.startswith("---\n"), f"{skill_file} missing YAML frontmatter"
        frontmatter = text.split("---\n", 2)[1]
        assert f"name: {skill_file.parent.name}" in frontmatter
        assert "description:" in frontmatter


def test_skills_eval_fixtures_and_mcp_prompt_parity() -> None:
    eval_cases = json.loads((FIXTURES_DIR / "skills_eval.json").read_text(encoding="utf-8"))
    assert len(eval_cases) == 5

    for case in eval_cases:
        skill_md = (SKILLS_DIR / case["skill"] / "SKILL.md").read_text(encoding="utf-8")
        for cmd in case["expected_commands"]:
            assert cmd in skill_md, f"{cmd} missing from skills/{case['skill']}/SKILL.md"

        prompt_file = case["expected_mcp_prompt"]
        if prompt_file is not None:
            assert (TEMPLATES_DIR / prompt_file).is_file(), f"Missing MCP template {prompt_file}"


def test_multilingual_fountain_fixture_parses_int_ext_and_turkish_headings() -> None:
    raw = (FIXTURES_DIR / "sample_multilingual.fountain").read_text(encoding="utf-8")
    meta = ScriptMetadata(
        title="Bilingual Sample",
        year=2026,
        media_type="movie",
        source="local",
        format="screenplay",
        url="file://sample_multilingual.fountain",
    )
    doc = FountainParser().parse(
        RawScript(content=raw, content_type="fountain", metadata=meta)
    )
    breakdown = compute_breakdown(doc)

    assert breakdown.total_scenes == 4
    int_ext_counts = [s.int_ext for s in breakdown.scenes]
    assert int_ext_counts.count("INT") == 2
    assert int_ext_counts.count("EXT") == 2
