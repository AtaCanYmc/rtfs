# rtfs documentation

[Back to root README](../README.md)

`rtfs` turns screenplays into typed scenes, action, and dialogue. New here? Follow the [quick start](quickstart.md), then pick a path.

![rtfs System Architecture](diagrams/architecture.svg)

## Pick a path

| You are | Start with | Then |
| :--- | :--- | :--- |
| A writer or script coordinator | [Quick start](quickstart.md) | [Diff and patch](semantic-revision.md), [CLI guide](guides/cli-and-mcp.md) |
| Building an AI agent | [MCP in production](mcp-production.md) | [MCP reference](reference/mcp.md), [Agent skills](guides/skills.md) |
| Building a dataset | [Recipes](guides/recipes.md) | [Exporters](guides/exporters.md), [Scanned PDFs](guides/ocr.md) |
| Running a service | [HTTP API](guides/api.md) | [Core and caching](guides/core.md) |
| Extending `rtfs` | [Plugin kit](guides/plugin-kit.md) | [Providers](guides/providers.md), [Parsers](guides/parsers.md) |

## Guides

| Guide | Covers |
| :--- | :--- |
| [Examples](guides/examples.md) | Commands with their real output. |
| [Recipes](guides/recipes.md) | Corpora, OCR hooks, custom embeddings. |
| [Use cases](guides/use-cases.md) | Which entry point fits which job. |
| [CLI and MCP](guides/cli-and-mcp.md) | Commands by task, the identity and revision workflows, exit codes. |
| [HTTP API](guides/api.md) | Endpoints, API keys, rate limits, Docker. |
| [Agent skills](guides/skills.md) | Installing the skills and optional extras. |
| [Core and caching](guides/core.md) | Document models, HTTP client, cache backends, aggregator. |
| [Parsers](guides/parsers.md) | PDF, Final Draft, HTML, and transcript parsing. |
| [Scanned PDFs](guides/ocr.md) | Tesseract and custom OCR. |
| [Providers](guides/providers.md) | Built-in script archives and their host allowlists. |
| [Exporters](guides/exporters.md) | Output formats and statistics. |
| [Plugin kit](guides/plugin-kit.md) | Publishing a provider as a package. |
| [Diff and patch](semantic-revision.md) | Comparing drafts and applying a compiled change. |
| [Identity model](semantic-identity.md) | How scenes keep an ID across drafts. |
| [Identity SDK](guides/identity-sdk.md) | The same, from Python. |

## Reference

| Page | Covers |
| :--- | :--- |
| [CLI reference](reference/cli.md) | Every command and option. Generated from the code. |
| [MCP reference](reference/mcp.md) | Every tool, resource, and prompt. Generated from the code. |
| [Capability matrix](parser-capability-matrix.md) | What each parser and exporter keeps. |
| [`schema.v1.json`](schema.v1.json), [`schema.v2.json`](schema.v2.json) | JSON Schemas of the two document models. |
| [AST v2 decision](adr-ast-v2.md) | Why there are two models. |
| [Parser benchmarks](benchmarks.md), [Identity benchmark](identity-benchmark.md) | How quality is measured and gated. |
| [`llms.txt`](llms.txt) | This index for language models. |

## Environment variables

| Variable | Default | Used by | Purpose |
| :--- | :--- | :--- | :--- |
| `RTFS_CACHE_URL` | `disk://~/.cache/rtfs` | All | Cache backend: `disk://`, `redis://`, `rediss://`, `memory://`, or `none://`. |
| `RTFS_API_KEYS` | Unset, so no authentication | HTTP API, MCP over HTTP | Comma-separated API keys. `API_KEYS` is a fallback. |
| `RTFS_RATE_LIMIT` | `60` | HTTP API | Requests per client per minute. `0` turns the limit off. |
| `RTFS_METRICS_PUBLIC` | `true` | HTTP API | `false` puts `/metrics` behind the API keys. |
| `RTFS_MCP_ALLOWED_ROOTS` | Unset, so unrestricted | MCP | Folders that the local file tools may read. |

`rtfs` reads the process environment. It does not load `.env` files.

## Where to get it

| Channel | Name |
| :--- | :--- |
| PyPI | [`pyrtfs`](https://pypi.org/project/pyrtfs/) |
| npm | [`rtfs-parser-wasm`](../packages/parser-wasm/README.md) |
| Docker | `ghcr.io/atacanymc/rtfs` |
| Homebrew | `AtaCanYmc/tap/rtfs` |
