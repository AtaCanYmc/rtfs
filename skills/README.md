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

## Installation

```bash
npx skills add AtaCanYmc/rtfs
```

Or see [Skills Guide](../docs/skills.md) for manual symlink and MCP setup.
