[← Back to root repository](../README.md)

# rtfs Agent Skills

A suite of AI agent skills built on `rtfs` for screenplay analysis, coverage, table reads, pre-production, draft comparison, and NLP corpus building.

## Included Skills

| Skill | Purpose | Example Trigger |
| :--- | :--- | :--- |
| [`rtfs`](rtfs/SKILL.md) | Core CLI, Python SDK, and FastMCP reference | "Fetch the Interstellar script as JSON" |
| [`script-doctor`](script-doctor/SKILL.md) | Studio coverage, pacing audit, dialogue polish | "Give me script coverage on this draft" |
| [`table-read`](table-read/SKILL.md) | Interactive table reads, audition sides, alt-takes | "Let's do a table read of Scene 1–5" |
| [`shot-list`](shot-list/SKILL.md) | Location stripboards, shot lists, cast DOOD | "Build a shot list and breakdown for this script" |
| [`draft-diff`](draft-diff/SKILL.md) | Forensic comparison of two screenplay drafts | "Compare draft_v1.fountain and draft_v2.fdx" |
| [`script-corpus`](script-corpus/SKILL.md) | JSONL dataset building and writer Style DNA | "Build a JSONL corpus from these 5 scripts" |
| [`tv-bible`](tv-bible/SKILL.md) | TV series bible, world rules, and pilot beat sheet | "Build a TV series bible from ./pilot.fountain" |
| [`pitch-deck`](pitch-deck/SKILL.md) | 10-slide studio/investor pitch deck outline | "Create a pitch deck outline for ./script.fountain" |
| [`continuity-check`](continuity-check/SKILL.md) | Cross-scene character, location, and prop continuity | "Audit continuity in ./script.fountain" |

## Installation

```bash
npx skills add AtaCanYmc/rtfs
```

Or see [Skills Guide](../docs/guides/skills.md) for manual symlink and MCP setup.

## Verification & Parity

Skill frontmatter, CLI command coverage, MCP Jinja2 prompt parity, and multilingual (`INT.`/`EXT.` and Turkish `İÇ.`/`DIŞ.`) screenplay parsing are verified in CI via [`tests/unit/test_skills_parity.py`](../tests/unit/test_skills_parity.py) and [`tests/fixtures/skills_eval.json`](../tests/fixtures/skills_eval.json).
