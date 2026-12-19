# Agent skills

[Back to docs index](../README.md)

Install the `rtfs` skill suite for AI coding agents or connect the FastMCP server to your editor.

[![Agent instructions guide the workflow, while a separately installed MCP server supplies tools and script resources.](../diagrams/agent-setup.svg)](../diagrams/agent-setup.html)

## Included Skills

| Skill | Focus | File |
| :--- | :--- | :--- |
| `rtfs` | Core CLI, Python SDK, and FastMCP reference | [`skills/rtfs/SKILL.md`](../../skills/rtfs/SKILL.md) |
| `script-doctor` | Studio coverage, pacing audit, dialogue polish | [`skills/script-doctor/SKILL.md`](../../skills/script-doctor/SKILL.md) |
| `table-read` | Interactive table reads, audition sides, alt-takes | [`skills/table-read/SKILL.md`](../../skills/table-read/SKILL.md) |
| `shot-list` | Location stripboards, shot lists, cast DOOD | [`skills/shot-list/SKILL.md`](../../skills/shot-list/SKILL.md) |
| `draft-diff` | Forensic comparison of two screenplay drafts | [`skills/draft-diff/SKILL.md`](../../skills/draft-diff/SKILL.md) |
| `script-corpus` | JSONL dataset building and writer Style DNA | [`skills/script-corpus/SKILL.md`](../../skills/script-corpus/SKILL.md) |
| `tv-bible` | TV series bible, world rules, and pilot beat sheet | [`skills/tv-bible/SKILL.md`](../../skills/tv-bible/SKILL.md) |
| `pitch-deck` | 10-slide studio/investor pitch deck outline | [`skills/pitch-deck/SKILL.md`](../../skills/pitch-deck/SKILL.md) |
| `continuity-check` | Cross-scene character, location, and prop continuity | [`skills/continuity-check/SKILL.md`](../../skills/continuity-check/SKILL.md) |

## Install the Agent Skill

### Via `skills` CLI (`npx`)

```bash
npx skills add AtaCanYmc/rtfs
```

### Manual / Symlink (Claude Code, Cursor, Antigravity)

```bash
git clone https://github.com/AtaCanYmc/rtfs.git ~/.local/share/rtfs
mkdir -p ~/.gemini/config/skills ~/.claude/skills
ln -s ~/.local/share/rtfs/skills/rtfs ~/.gemini/config/skills/rtfs
ln -s ~/.local/share/rtfs/skills/rtfs ~/.claude/skills/rtfs
```

## Install the `rtfs` CLI & MCP Server

```bash
# uv (recommended)
uv tool install --python 3.12 "pyrtfs[mcp]"

# pipx
pipx install "pyrtfs[mcp]"

# pip
pip install "pyrtfs[mcp]"

# Homebrew
brew install AtaCanYmc/tap/rtfs
```

## MCP Client Configuration (`claude_desktop_config.json`)

```json
{
  "mcpServers": {
    "rtfs": {
      "command": "uvx",
      "args": ["--python", "3.12", "--from", "pyrtfs[mcp]", "rtfs", "mcp"],
      "env": {
        "RTFS_CACHE_URL": "disk://~/.cache/rtfs"
      }
    }
  }
}
```

If `rtfs` is already on your `PATH` with the `mcp` extra, use `"command": "rtfs"` and `"args": ["mcp"]`.

## Optional Extras Matrix

| Extra | Install | Enables |
| :--- | :--- | :--- |
| `mcp` | `pip install "pyrtfs[mcp]"` | `rtfs mcp` FastMCP server (`stdio` / `sse` / `streamable-http`; 25 tools, 6 resources, 5 prompts) |
| `redis` | `pip install "pyrtfs[redis]"` | `redis://` and `rediss://` async cache backends |
| `api` | `pip install "pyrtfs[api]"` | `rtfs serve` FastAPI HTTP server |
| `ocr` | `pip install "pyrtfs[ocr]"` | `rtfs parse --ocr` local Tesseract OCR |
| `semantic` | `pip install "pyrtfs[semantic]"` | `search_scenes_semantic` (`fastembed`) |
| `tui` | `pip install "pyrtfs[tui]"` | `rtfs view` interactive Textual reader |
| `all` | `pip install "pyrtfs[all]"` | All optional extras above |

## Skill Evaluation & Parity

CI enforces YAML frontmatter validity, CLI command coverage, and MCP Jinja2 prompt parity against `tests/fixtures/skills_eval.json`:

```bash
make skills-test
```
