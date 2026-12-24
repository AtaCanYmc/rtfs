# Roadmap

This roadmap tracks where `rtfs` is today and what it needs to become a dependable, production-grade
screenplay toolkit. It is the plan, not a promise: items move between horizons as evidence changes.

- **Package version:** `pyrtfs` and `rtfs-parser-wasm` are at `0.1.16`, released together by
  release-please.
- **Stable contract:** `ScriptDocument` (AST v1) and `RTFSClient` are frozen. AST v2
  (`ScriptDocumentV2`, `ParseResult`) is the native model for new work.
- **Status legend:** ✅ shipped · 🚧 in progress · 🔜 next · 💡 exploring

> Milestone names below (for example "v2.0") describe capability tiers, not PyPI versions. The
> package stays on `0.x` until the [1.0 GA criteria](#10-ga-criteria) are met.

## At a glance

| Surface | Today | Next |
| :--- | :--- | :--- |
| **SDK** | Frozen v1 `RTFSClient`; native v2 parsers for Fountain, FDX, PDF, HTML, and transcripts; v2 exporters with typed `ExportLoss`; GraphML and Cytoscape character graphs; SRT alignment; Parquet corpus export | FDX `ScriptNote` round-trip; v2-native `RTFSClient` |
| **CLI** | 20 commands, including `convert --ast-version 2`, `lint` (`rich`, `json`, `sarif`, `github`), `patch`, `diff --watch`, `export --pdf`, plus `identity`, `revise`, `benchmark`, and `cache` sub-apps | Lint autofix, configurable lint rule files |
| **MCP** | 25 tools, including identity and semantic revision; 6 resources, 5 prompts; `--read-only`, `--allowed-root`, API keys over HTTP, OpenTelemetry spans; listed in the MCP Registry | Resource subscriptions, OAuth 2.1 for `streamable-http`, fingerprint and match tools |
| **HTTP API** | `/search`, `/parse`, `/stats`, `/v2/parse`, `/v2/convert`, `/v2/diff`, `/v2/identity/*`, `/v2/patch`; API keys, per-key sliding-window rate limit, `/metrics` | OpenAPI-driven client SDKs, request tracing |
| **Browser / WASM** | `rtfs-parser-wasm` on npm with provenance; live playground on GitHub Pages; real Pyodide CI test | Web Worker API, identity/diff in the browser, editor plug-in examples |
| **Agent skills** | 9 skills with eval fixtures and MCP-prompt parity checks | Multi-turn agent eval harness, storyboard skill |
| **AI / LLM** | `fastembed` single-script semantic search (`pyrtfs[semantic]`); MCP sampling coverage (`sample_coverage`); byte-budgeted scene pagination for LLM context windows | Provider-agnostic `pyrtfs[ai]` adapter; AST v2 hybrid corpus search; citation-grounded structured analysis; patch-based agentic editing |
| **Quality** | Test suite on Linux, macOS, and Windows (Python 3.11–3.13); mypy; 85% coverage floor; docs link and Markdown lint checks; nightly parser fuzzing, random and coverage-guided; corpus v4 benchmark gates; identity evaluation gate | External link checks |
| **Supply chain** | PyPI Trusted Publishing with PEP 740 attestations, npm provenance, Dependabot, signed provider index, CodeQL, OpenSSF Scorecard, SHA-pinned actions, hash-locked Docker image, CycloneDX SBOM per release, signed Docker images | Signed SBOM attestations |

## Now (🚧)

Work that is active or blocks the next release.

### Semantic revision: finish Milestone 19

- ✅ **19A:** [Native AST v2 semantic diff](docs/semantic-revision.md) with correspondence and
  validated lineage modes.
- ✅ **19B:** Versioned [semantic patch contract and compiler](docs/semantic-revision.md#semantic-patch-compilation-milestone-19b)
  (`docs/schema.semantic-patch.v1.json`).
- ✅ **19C:** [Transactional semantic patch apply](docs/semantic-revision.md#semantic-patch-application-milestone-19c)
  (`apply_semantic_patch`): exact source binding, runtime preconditions, a structured conflict
  report, and idempotent re-apply.
- ✅ **19D:** [Revision pipeline on every surface](docs/semantic-revision.md#revision-surfaces-milestone-19d):
  `rtfs revise diff|compile|apply`, five MCP revision tools, the `/v2/diff`, `/v2/identity/*`
  and `/v2/patch` HTTP endpoints, and a chained Bruno flow.

### Repository hygiene

- ✅ CI `docs` job: offline relative link and anchor check (`scripts/check_docs.py`) and
  markdownlint on every pull request. Run both locally with `make docs-check`.
- ✅ CLI and MCP reference pages generated from the code, and tests that check the documented
  commands and imports and run the offline Python examples.
- ✅ Coverage floor: `fail_under = 85` in `pyproject.toml` fails the CI coverage run below 85%.
- ✅ Documented counts (MCP tools, resources and prompts, CLI commands, skills) are checked
  against the code by `tests/unit/test_documented_counts.py`; test counts are never hard-coded.

## Next (🔜)

Committed direction once "Now" lands. Each item ships with tests, docs, and a changelog entry.

### Trust and supply chain

- ✅ CodeQL analysis for Python, TypeScript, and workflow files on pull requests and weekly, through
  GitHub's default setup (repository settings, so there is no workflow file).
- ✅ OpenSSF Scorecard workflow and badge. Every workflow action is pinned by commit SHA and every
  workflow token is read-only by default, enforced by `tests/unit/test_workflow_security.py`.
- ✅ [CycloneDX SBOMs](SECURITY.md#software-bill-of-materials) attached to every GitHub release for the
  Python package, the npm package, and the Docker image, which is now also published per version.
- ✅ Signed Docker images: every image gets a Sigstore-signed provenance attestation, with a
  [documented verification command](SECURITY.md#verifying-docker-images).
- ✅ Parser fuzzing with Hypothesis for FDX, Fountain, HTML, transcript, and PDF inputs, through both
  ASTs and the exporters: a short profile on every test run and a deep one nightly (`make fuzz`).

### MCP for hosted, multi-user deployments

- Resource subscriptions (`notifications/resources/updated`) for scene-level resources.
- ✅ [Bearer-token authentication](docs/mcp-production.md#host-it) for `streamable-http` and `sse`,
  with the same `RTFS_API_KEYS` as the HTTP API.
- OAuth 2.1 for `streamable-http`, backed by an external identity provider.
- Identity `fingerprint` and `match` tools, alongside the shipped revision tools, under the
  existing read-only and allowed-root rules.
- A deploy guide that extends [`docs/mcp-production.md`](docs/mcp-production.md) with a
  reference container and health checks.

### AI workflows and semantic retrieval

- **Provider-agnostic LLM adapter (`pyrtfs[ai]`):** an optional async model interface for
  OpenAI-compatible APIs, Anthropic, Gemini, local Ollama/vLLM, and MCP sampling, with pluggable
  callables for offline evaluation, caller-set token and cost budgets, and no new core
  dependencies.
- **AST v2 hybrid search and corpus index:** upgrade `search_scenes_semantic` from single-script
  v1 in-memory scans to AST v2 scene and element chunks with stable IDs, BM25 + dense embedding
  hybrid retrieval, and an incremental disk-backed index across multi-script corpora.
- **Citation-grounded structured analysis:** typed Pydantic outputs for studio coverage,
  act/beat-sheet extraction, character voice consistency, and prop/timeline continuity checks,
  with every finding citing AST v2 `scene_id`/`element_id` references and source spans so claims
  stay verifiable against the script.
- **Safe agentic screenplay editing:** let agents propose dialogue or scene rewrites that compile
  into validated [`rtfs.semantic-patch.v1`](docs/schema.semantic-patch.v1.json) patches against a
  pinned identity snapshot, pass `rtfs lint` and conflict checks before transactional apply, and
  emit structured diffs for human review.
- **Vision-LLM OCR fallback for scanned PDFs:** plug a multimodal vision model into the existing
  `ocr_hook` interface to recover layout, dual-column dialogue, and diacritics from low-quality or
  annotated scans where Tesseract struggles.
- **Token-budgeted context packing:** deterministic AST v2 packers that assemble scene summaries,
  character dossiers, and surrounding context within a caller-specified token budget across the
  SDK, CLI, and MCP surfaces.

### Format fidelity

- FDX `ScriptNote`, `SceneProperties`, and `Summary` preserved in v2 instead of ignored.
- Revision colors and page locks carried through FDX v2 import and export.
- Element-level PDF bounding boxes as benchmark ground truth, so PDF regressions are measured per
  element, not per document.
- Expand corpus v4 with non-English and TV multi-camera formats; keep the `--max-drop 0.02` gate.

### Developer experience

- An API reference generated from docstrings and the JSON Schemas, and versioned pages, on the
  [docs site](https://atacanymc.github.io/rtfs/docs.html).
- Typed client SDKs (Python and TypeScript) generated from the HTTP API's OpenAPI spec.
- `rtfs lint --fix` for mechanical issues and a project rule file (`rtfs-lint.toml`).
- A documented deprecation policy: one minor release of warnings before any public removal.

## Later (💡)

Ideas we believe in but have not scheduled. Feedback and design proposals are welcome.

- **Audio and video alignment:** Whisper or other ASR transcripts aligned to v2 scenes, producing
  timecoded script-supervisor logs.
- **Storyboard and pre-vis:** a `rtfs.storyboard.v1` scene-to-shot-list schema for image, video,
  and animatic pipelines, with a matching agent skill.
- **Real-time writers' room:** a Yjs/CRDT bridge between browser editors using `rtfs-parser-wasm`
  and `rtfs serve`, built on semantic identity so edits keep stable scene IDs.
- **Editor integrations:** VS Code, Obsidian, and web editor plug-ins built on the WASM package
  (live lint, outline, character graph).
- **Multi-turn agent evals:** scripted conversations that score skills end-to-end, not just
  per-prompt fixtures.
- **AI-assisted script breakdown and scheduling:** extract cast, props, wardrobe, VFX, stunts, and
  location tags into structured breakdown sheets with human review and production-board/FDX
  export.
- **Voice-cast table reads (TTS):** assign distinct voices per normalized character and render
  multi-speaker audio reads from AST v2 dialogue blocks, parentheticals, and dual-dialogue
  timings.
- **Evaluation and fine-tuning datasets:** reproducible, license-aware AST v2 dataset builders
  (dialogue voice, beat structure, and revision pairs derived from semantic diffs) for evaluating
  and fine-tuning screenplay models.
- **Local in-browser AI (`rtfs-parser-wasm`):** optional WebGPU / Transformers.js embeddings and
  lightweight client-side suggestions inside the zero-backend browser playground.

## 1.0 GA criteria

`pyrtfs` moves to `1.0.0` when all of these hold:

- [ ] AST v2 and the v2 SDK are declared stable, with a published JSON Schema and compatibility
  policy matching v1's.
- [x] Semantic revision (19C and 19D) is shipped on the SDK, CLI, MCP, and HTTP API.
- [ ] Corpus and identity quality gates have held for two consecutive minor releases with no
  baseline loosening.
- [ ] CodeQL, Scorecard, SBOM, and parser fuzzing run in CI with no open high-severity findings.
- [ ] The deprecation policy is published and every removal since `0.1.0` is documented.
- [ ] Docs cover every public symbol, and the README and docs site agree with the code.

## Shipped

<details>
<summary>Completed milestones, newest first</summary>

### Launch readiness (December 2026)

- ✅ PyPI, npm, and the Homebrew tap (`AtaCanYmc/tap/rtfs`) published in sync per release.
- ✅ Real Pyodide WASM test (`make wasm-live`) covering Fountain parse, FDX round-trip, transcript
  parse, and Fountain export.
- ✅ Zero-install surfaces: the live browser playground and `rtfs mcp --read-only`.
- ✅ npm trusted publishing fixed by upgrading npm to `^11.5.1` in the workflow.
- ✅ `AGENTS.md` as the single source of agent guidance, imported by `CLAUDE.md`.

### Milestone 18: Semantic identity

- ✅ **18A:** [Versioned normalization, content fingerprints, and feature extraction](docs/semantic-identity.md).
- ✅ **18B:** [Scene similarity, bounded candidates, and duplicate-aware correspondence](docs/semantic-identity.md#scene-matching-in-milestone-18b).
- ✅ **18C:** [Element correspondence and conservative split/merge evidence](docs/semantic-identity.md#element-correspondence-in-milestone-18c).
- ✅ **18D:** [Persistent identity and revision lineage](docs/semantic-identity.md#persistent-identity-and-revision-lineage-in-milestone-18d).
- ✅ **18E:** [Independent evaluation](docs/identity-benchmark.md), [public SDK](docs/guides/identity-sdk.md),
  [identity CLI](docs/guides/cli-and-mcp.md#semantic-identity-cli), and the `make identity-quality`
  CI gate.

### v2.1: Native AST v2 and semantic round-trip

- ✅ Native v2 parsers for all five formats with document-wide unique IDs and `validate_ast_v2()`.
- ✅ Native v2 exporters (JSON, Fountain, FDX, TXT) with `ExportResult`, `ExportLoss`, and
  `StrictExportError`.
- ✅ `rtfs convert --ast-version 2 [--strict] [--losses-json]`, HTTP `/v2/parse` and `/v2/convert`,
  and MCP `parse_content_v2` / `convert_content_v2`.
- ✅ Corpus v4.0.0 (29 fixtures) with three-mode CI regression gates (`make bench-quality`).
- ✅ `rtfs lint` with `rich`, `json`, `sarif`, and `github` output.
- ✅ Character graph export to GraphML and Cytoscape JSON.
- ✅ Automated npm publishing for `rtfs-parser-wasm` with Playwright and live Pyodide CI.
- ✅ HTTP API auth hardening: shared per-key quotas across `X-API-Key` and Bearer, `RTFS_METRICS_PUBLIC`.

### v2.0: Distributed screenplay platform

- ✅ `rtfs-parser-wasm` npm package for zero-backend browser editors.
- ✅ Patch-based revision history (`rtfs patch`) with Final Draft revision colors.
- ✅ Signed community provider index with health probes and schema contract validation.

### v1.1: Studio and agent intelligence

- ✅ Cross-script MCP tools (`compare_filmography`, `find_recurring_motifs`), MCP sampling for
  coverage, and OpenTelemetry spans.
- ✅ Watch mode (`diff --watch`, `breakdown --watch`) and `rtfs export --pdf`.
- ✅ `tv-bible`, `pitch-deck`, and `continuity-check` skills with eval fixtures.
- ✅ Parquet/Arrow corpus export and SRT dialogue timeline alignment.

### v1.0: Production stability

- ✅ MCP Registry publishing, `allowed_roots` sandboxing, and progress notifications for long parses.
- ✅ Uniform `--json` output, shell completion tests, and Rich snapshot tests.
- ✅ Skill eval fixtures, skill-to-prompt parity in CI, and Turkish `İÇ.`/`DIŞ.` examples.
- ✅ PyPI Trusted Publishing with PEP 740 attestations, wheel content tests, and Homebrew bumps.
- ✅ Frozen v1 SDK contract, `docs/schema.v1.json`, streaming `batch_export`, and golden-file
  regression tests.
- ✅ Benchmark latency and memory baselines tracked across releases.

### v0.5: Corpus, SDK, skills, and MCP maturity

- ✅ JSONL corpus export, the `rtfs.providers` entry-point registry, and the modular FastMCP server.
- ✅ mypy in CI with `py.typed`, the optional HTTP API, `breakdown`, `view`, `doctor`, and the
  Pyodide playground.
- ✅ The first agent skill suite.

### v0.1–v0.4: Foundations

- ✅ Strict Pydantic v2 AST, async `HttpClient` with SSRF guards and DNS pinning, and the pluggable
  `CacheBackend` (`disk`, `redis`, `memory`, `none`).
- ✅ Parsers for PDF (coordinate clustering, dual dialogue, scanned-PDF detection with optional OCR),
  HTML, transcripts, FDX (entity-disabled `expat`), and Fountain.
- ✅ Parallel multi-provider search with `rapidfuzz` ranking, interactive selection, scene filters,
  local parsing, batch export, and `rtfs diff`.

</details>

## Contributing to the roadmap

Open an issue or discussion with the use case before starting work on a "Next" or "Later" item, so
the design can be agreed first. See [CONTRIBUTING.md](CONTRIBUTING.md) for conventions and
[docs/guides/plugin-kit.md](docs/guides/plugin-kit.md) for provider extensions.
