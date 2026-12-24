# Changelog

## [0.1.17](https://github.com/AtaCanYmc/rtfs/compare/v0.1.16...v0.1.17) (2026-12-24)


### Features

* **mcp:** require an API key on the HTTP transports when RTFS_API_KEYS is set ([#59](https://github.com/AtaCanYmc/rtfs/issues/59)) ([3655095](https://github.com/AtaCanYmc/rtfs/commit/36550955b29addcd6552b26a4c4009ab63f2fc0c))


### Documentation

* **roadmap:** add AI features to roadmap ([#61](https://github.com/AtaCanYmc/rtfs/issues/61)) ([3bb9872](https://github.com/AtaCanYmc/rtfs/commit/3bb98726eb3041bb2dcace0bc9a7f131aaa215bb))

## [0.1.16](https://github.com/AtaCanYmc/rtfs/compare/v0.1.15...v0.1.16) (2026-12-24)


### Features

* **docs:** publish the guides on the Pages site and refresh the landing page ([#49](https://github.com/AtaCanYmc/rtfs/issues/49)) ([da9d411](https://github.com/AtaCanYmc/rtfs/commit/da9d411066e15535529307a78f3c2e4cb8a666e4))
* **revision:** expose the revision pipeline on CLI, MCP and HTTP (Milestone 19D) ([#43](https://github.com/AtaCanYmc/rtfs/issues/43)) ([01fd892](https://github.com/AtaCanYmc/rtfs/commit/01fd892022725e6cf97976efbc425f87b64d91b3))
* **revision:** transactional semantic patch apply (Milestone 19C) ([#42](https://github.com/AtaCanYmc/rtfs/issues/42)) ([a310d22](https://github.com/AtaCanYmc/rtfs/commit/a310d22479d293064f0fd81cc0f3e01237a90bfa))


### Bug Fixes

* **mcp:** make the registry launch command work and hide ctx from tool schemas ([#58](https://github.com/AtaCanYmc/rtfs/issues/58)) ([d65ac1b](https://github.com/AtaCanYmc/rtfs/commit/d65ac1b072e1d09cd1cce26fefd1af694083b28a))
* **parsers:** add parser fuzzing and fix the bugs it found ([#46](https://github.com/AtaCanYmc/rtfs/issues/46)) ([a867e62](https://github.com/AtaCanYmc/rtfs/commit/a867e62acb904d4610300f0ec5c198e56093bbc0))


### Documentation

* add CLAUDE.md that imports AGENTS.md ([#39](https://github.com/AtaCanYmc/rtfs/issues/39)) ([c589cc6](https://github.com/AtaCanYmc/rtfs/commit/c589cc6ab341069fa3fcabd1854b1821a3708c00))
* rewrite the README and guides and generate the CLI and MCP references ([#50](https://github.com/AtaCanYmc/rtfs/issues/50)) ([8cf96ea](https://github.com/AtaCanYmc/rtfs/commit/8cf96ea17e2d8e21b52505f70f892d3cb6aeed24))
* **roadmap:** restructure into Now/Next/Later with 1.0 GA criteria ([#41](https://github.com/AtaCanYmc/rtfs/issues/41)) ([37a0b28](https://github.com/AtaCanYmc/rtfs/commit/37a0b2808c792053b6779fe4476c44e0035a751c))

## [0.1.15](https://github.com/AtaCanYmc/rtfs/compare/v0.1.14...v0.1.15) (2026-12-13)


### Features

* **api:** add v2 endpoints for parsing and converting inline scripts ([5ecbf2e](https://github.com/AtaCanYmc/rtfs/commit/5ecbf2ec5bbaae3d45c121db263202cc40314d40))
* **api:** implement initial Milestone 19A API for semantic revision comparison ([1da2e21](https://github.com/AtaCanYmc/rtfs/commit/1da2e2138945700df4efbf277f1a6e2e64d6614d))
* **api:** refactor API key verification to return index and improve security ([9f5c9fc](https://github.com/AtaCanYmc/rtfs/commit/9f5c9fc2baf76f11a5b1ac3d83b18464f227f295))
* **api:** update API documentation and authentication details for metrics endpoint ([68bcbba](https://github.com/AtaCanYmc/rtfs/commit/68bcbbaf3aa205a25bda2ad0920a325bf7df6dff))
* **docs:** add diagrams to various documentation files for improved clarity ([049e795](https://github.com/AtaCanYmc/rtfs/commit/049e7950ab9e5b89dda628687f84ed5783d0936d))
* **docs:** add semantic revision section to index.html and update README.md ([db1faa3](https://github.com/AtaCanYmc/rtfs/commit/db1faa321a9bab680085fca452d7744f17ca2e42))
* **docs:** update AGENTS.md to include identity SDK and CLI modules in testing instructions ([062a2ba](https://github.com/AtaCanYmc/rtfs/commit/062a2bad82b71042568df709c10ba8a94a026091))
* **docs:** update metadata and descriptions in index.html, README.md, and llms.txt for clarity and accuracy ([85e469c](https://github.com/AtaCanYmc/rtfs/commit/85e469cbd343661312b1213854cceeef45c926dc))
* **patch:** add initial implementation of semantic patch compiler and related models ([205eae6](https://github.com/AtaCanYmc/rtfs/commit/205eae695ad68295d1542de6efb57501fda3b05e))

## [0.1.14](https://github.com/AtaCanYmc/rtfs/compare/v0.1.13...v0.1.14) (2026-12-10)


### Features

* **correspondence:** add analyze_correspondence and match_elements functions for element matching ([430353c](https://github.com/AtaCanYmc/rtfs/commit/430353ccdd5ae2d93adf4c23b679216ceea3bc76))
* **elements:** implement inversion detection for element matching ([430353c](https://github.com/AtaCanYmc/rtfs/commit/430353ccdd5ae2d93adf4c23b679216ceea3bc76))
* **identity:** add public SDK for semantic identity and CLI integration ([4dff6c1](https://github.com/AtaCanYmc/rtfs/commit/4dff6c1a41490bf0a2fb4d6971b638daebcba9d1))
* **identity:** add versioned semantic normalization, content fingerprints, and feature extraction for native AST v2 ([ad6b517](https://github.com/AtaCanYmc/rtfs/commit/ad6b5176eaf5db284ddc0b7770894a6fb8328933))
* **matching:** refactor relative order calculation using inversion detection ([430353c](https://github.com/AtaCanYmc/rtfs/commit/430353ccdd5ae2d93adf4c23b679216ceea3bc76))
* **roadmap:** update roadmap for milestone 18C and add element correspondence details ([430353c](https://github.com/AtaCanYmc/rtfs/commit/430353ccdd5ae2d93adf4c23b679216ceea3bc76))
* **roadmap:** update roadmap for milestone 18D and add lineage evaluation details ([1ed4a49](https://github.com/AtaCanYmc/rtfs/commit/1ed4a499aa0c8bd7d3bd73a31e63178f7e982173))
* **v2:** implement native AST v2 parsing and exporting with enhanced diagnostics and export loss reporting ([21c8731](https://github.com/AtaCanYmc/rtfs/commit/21c8731a08a94a846a23451c61614fe8267de9a2))
* **v2:** implement runPython function for concurrent execution in Pyodide, enhancing global variable management ([77de6d9](https://github.com/AtaCanYmc/rtfs/commit/77de6d99ef72c5ee4014521c041082dbade445a5))
* **v2:** implement scene matching functionality with enhanced diagnostics and candidate generation ([c31319b](https://github.com/AtaCanYmc/rtfs/commit/c31319bfcb902fae3dd1943e34539d8b3043973e))


### Documentation

* **AGENTS:** update documentation for v2 parsing and export functionality, clarify AST v2 models and compatibility ([7c4f7b7](https://github.com/AtaCanYmc/rtfs/commit/7c4f7b7145803708583ad41e8e6f41f553bb68a4))
* **roadmap:** record v2.1.0 native AST v2 parsers, exporters, and corpus v4.0.0 ([6162740](https://github.com/AtaCanYmc/rtfs/commit/616274008ee81ef9f741e850d29766f488c63946))
* **ROADMAP:** update roadmap with enhanced details on distribution sync, integration tests, and pre-launch checklist ([b532622](https://github.com/AtaCanYmc/rtfs/commit/b532622d34de2365a3ccbae52b7c17670cb47f80))

## [0.1.13](https://github.com/AtaCanYmc/rtfs/compare/v0.1.12...v0.1.13) (2026-12-09)


### Features

* **aggregator:** add fetch_and_parse_v2 method for isolated PDF processing ([25e4f8e](https://github.com/AtaCanYmc/rtfs/commit/25e4f8ed035a64350f073a11d047cbb7135ed08c))
* **benchmark:** add baseline corpus and enhance round-trip evaluation metrics ([39c2f37](https://github.com/AtaCanYmc/rtfs/commit/39c2f37ad2720284cbfe50734d82d9eec6f18bb3))
* **benchmark:** add benchmark framework for screenplay parsing and evaluation ([3659636](https://github.com/AtaCanYmc/rtfs/commit/3659636903143a1cf9dc9916a1c5f74b24b801ca))
* **benchmarks:** update benchmarks for corpus v4.0.0 with enhanced metrics and regression gates ([e8312aa](https://github.com/AtaCanYmc/rtfs/commit/e8312aa8df6af97e8d69966848bc639bc360947b))
* **docs:** add sections for Native AST v2 format conversion and offline benchmark evaluation ([bf21ecf](https://github.com/AtaCanYmc/rtfs/commit/bf21ecf5b4f4437e4cd5bbc3dc6c3d17be883bff))
* **fdx:** implement native v2 parser for Final Draft format with dialogue segment support ([3d2e96f](https://github.com/AtaCanYmc/rtfs/commit/3d2e96f672b5dd8d6113d11677f9ce48ac688de9))
* **fountain:** implement native v2 parser for Fountain format with span preservation ([037412d](https://github.com/AtaCanYmc/rtfs/commit/037412d35a1a25a25d704bfbc02a32eeb84c8d33))
* **pdf:** add new test cases and update benchmark for PDF parsing accuracy ([a99f965](https://github.com/AtaCanYmc/rtfs/commit/a99f965bad0b40bf1f9192f3c249d1df9381417b))
* **pdf:** enhance v2 PDF parsing with per-page fragment support and evaluation metrics ([2c088d8](https://github.com/AtaCanYmc/rtfs/commit/2c088d8f063b8fe25cea06a23b285b24819dc8cd))
* **pdf:** implement native v2 parser for PDF format with page and bbox span support ([a5ed00e](https://github.com/AtaCanYmc/rtfs/commit/a5ed00e4f4aecfc65d138f4a38142282ad8badee))
* **transcript:** add support for multiple transcript formats and improve parsing accuracy ([fcddf3c](https://github.com/AtaCanYmc/rtfs/commit/fcddf3c61cb3c916e659da2d33e78e6f8660b99a))
* **transcript:** implement v2 parsing and export functionality with enhanced scene handling ([1bdc88b](https://github.com/AtaCanYmc/rtfs/commit/1bdc88be0026956c1795a0a4ed0522c524f1422f))

## [0.1.12](https://github.com/AtaCanYmc/rtfs/compare/v0.1.11...v0.1.12) (2026-12-08)


### Features

* **aggregator:** implement transcript policy and enhance search diagnostics ([9b63b48](https://github.com/AtaCanYmc/rtfs/commit/9b63b48441076a0e48c130213af4e584455decde))
* **aggregator:** update completeness field to allow None value ([ca97b6b](https://github.com/AtaCanYmc/rtfs/commit/ca97b6b454e279ff69708c20edde221d9e866802))
* **ast:** introduce ScriptDocumentV2 with enhanced structure and diagnostics ([8e5946c](https://github.com/AtaCanYmc/rtfs/commit/8e5946c57ab9c80319c396ceed2f30a3d0df7e37))
* **cache:** implement LRU eviction and metrics for memory cache backend ([eca2fff](https://github.com/AtaCanYmc/rtfs/commit/eca2fff411376b777a73e3779d7e0549acb50e4f))
* **ci:** add extras integration workflow for API and MCP testing ([03c6334](https://github.com/AtaCanYmc/rtfs/commit/03c6334b5c4317bcd32df3f663206191adbdae60))
* **ci:** update CI configuration to support multiple OS and Python versions ([bc9ff3c](https://github.com/AtaCanYmc/rtfs/commit/bc9ff3c8064c4ed321d317f1617f9d68262ddb20))
* **docs:** add quick start guide and consistency tests for documentation ([fc10230](https://github.com/AtaCanYmc/rtfs/commit/fc10230ff89b4ca8439fad20a4d649af3965d5f0))
* **docs:** update README with new quick start guide, parser capability matrix, production MCP guide, and AST v2 ADR ([ab0912c](https://github.com/AtaCanYmc/rtfs/commit/ab0912c06d9eb6fc130b1123a3a375c34ab726ea))
* **http:** enhance _parse_retry_after to handle HTTP date format and improve readability ([ca97b6b](https://github.com/AtaCanYmc/rtfs/commit/ca97b6b454e279ff69708c20edde221d9e866802))
* **http:** enhance request handling with retry logic and response size limits ([86df667](https://github.com/AtaCanYmc/rtfs/commit/86df667b8dced7547422a3939f26126c8d99e972))
* **intelligence:** implement character graph and narrative analysis features ([71f2b0b](https://github.com/AtaCanYmc/rtfs/commit/71f2b0b1284b87c7ffda4952f090dfe2055d7df7))
* **linter:** add screenplay linting functionality with configurable rules and output formats ([f97b8db](https://github.com/AtaCanYmc/rtfs/commit/f97b8dbd39aa884edd0fccad435ca442d73925af))
* **mcp:** add paginated scene retrieval and parse diagnostics with byte budget enforcement ([aa4f3e6](https://github.com/AtaCanYmc/rtfs/commit/aa4f3e6cd022f76fd1c985ab94c7e0d357b49c1f))
* **parser:** enhance Fountain and FDX parsing with depth and size limits ([4832171](https://github.com/AtaCanYmc/rtfs/commit/483217182a4567c8fb642f20e8f4655718704e16))
* **parser:** enhance parsing interfaces with options for input size and abort signal ([0bfc4cf](https://github.com/AtaCanYmc/rtfs/commit/0bfc4cfc8ff9273953f9f87081ade0bf8125245f))
* **pdf:** enhance PdfWorkerManager to support closure and handle queued requests ([6bdf7d7](https://github.com/AtaCanYmc/rtfs/commit/6bdf7d73556156911f1aad3d47013441ba7404fe))
* **pdf:** implement PdfWorkerManager for isolated PDF parsing with timeout and cancellation ([6f613ad](https://github.com/AtaCanYmc/rtfs/commit/6f613ade7941af1cb58d9970299c1b9651151787))
* **server:** dynamically set API version based on package metadata ([bc9ff3c](https://github.com/AtaCanYmc/rtfs/commit/bc9ff3c8064c4ed321d317f1617f9d68262ddb20))
* **service:** enforce read-only mode restrictions on filesystem access ([ca97b6b](https://github.com/AtaCanYmc/rtfs/commit/ca97b6b454e279ff69708c20edde221d9e866802))
* **tests:** add tests for read-only mode and HTTP retry-after parsing ([ca97b6b](https://github.com/AtaCanYmc/rtfs/commit/ca97b6b454e279ff69708c20edde221d9e866802))
* **tests:** replace direct TestClient import with dynamic import in test files ([f51e1a9](https://github.com/AtaCanYmc/rtfs/commit/f51e1a9cfc142f76c09d0b2785f0c5fbcfce0590))


### Documentation

* add design system reference ([5f3d007](https://github.com/AtaCanYmc/rtfs/commit/5f3d007c2076eb6ed9b1f7d66672232a7f8dd7ac))
* DESIGN.md ([a4cbf7a](https://github.com/AtaCanYmc/rtfs/commit/a4cbf7af644f77012207d76aa00c4207f37300f5))
* **roadmap:** close 0.1.11 release gate ([4bb0511](https://github.com/AtaCanYmc/rtfs/commit/4bb0511c285397d5557b97990a97bdc82c31e46c))

## [0.1.11](https://github.com/AtaCanYmc/rtfs/compare/v0.1.10...v0.1.11) (2026-12-07)


### Features

* add read-only mode to FastMCP server, omitting filesystem tools for public demos ([2503c4d](https://github.com/AtaCanYmc/rtfs/commit/2503c4dc0759ee99841b3b78a3dcd65ad6768ba2))
* add read-only option to FastMCP server and related tools ([059fcac](https://github.com/AtaCanYmc/rtfs/commit/059fcac48143c8b48753f069a6c51d41ac1d7437))
* **docker-compose.yml:** add rtfs-mcp service with configuration for streaming transport ([dc42b79](https://github.com/AtaCanYmc/rtfs/commit/dc42b79f1234e0829435e6061ac29779a807d029))
* **docs:** update README and index.html with npm installation instructions and badges ([137e9a5](https://github.com/AtaCanYmc/rtfs/commit/137e9a55631952a0a89fbaa5d61f17f4aa2b27f1))
* enhance Pyodide integration with live parsing tests and update dependencies ([c1d489c](https://github.com/AtaCanYmc/rtfs/commit/c1d489ca0630e0e222e619f95250fd15e53d3b04))
* **index.html:** add Skills Suite section with specialized screenplay workflows ([c2491ec](https://github.com/AtaCanYmc/rtfs/commit/c2491ec002fc6f3c1ece6cd4649de92695999c24))
* **playground:** enhance WASM playground and update worker to use module type ([977908f](https://github.com/AtaCanYmc/rtfs/commit/977908f3e0f241adaad3d17ae789e329380268dc))


### Documentation

* **AGENTS.md:** update documentation for clarity and additional details on setup and structure ([90bbe5f](https://github.com/AtaCanYmc/rtfs/commit/90bbe5f36d540c59a48e797f3c4d86805176a1cd))
* **ROADMAP.md:** add pre-launch checklist for Product Hunt release ([f3eb047](https://github.com/AtaCanYmc/rtfs/commit/f3eb047d82ec571be010685ddd31c03376093b3d))

## [0.1.10](https://github.com/AtaCanYmc/rtfs/compare/v0.1.9...v0.1.10) (2026-12-07)


### Features

* **makefile:** add wasm build and smoke test targets for parser-wasm ([eec32a1](https://github.com/AtaCanYmc/rtfs/commit/eec32a13fc6ccecd780ee9ba2f3586febd063052))
* **parser-wasm:** add CI workflow for TypeScript build and Playwright smoke tests ([7db9c90](https://github.com/AtaCanYmc/rtfs/commit/7db9c902ba6491748b7309e365c592ddc017b7b8))
* **parser-wasm:** add WebAssembly screenplay parser and export functionalities ([5c56099](https://github.com/AtaCanYmc/rtfs/commit/5c560993261d29bec0bd17cd2c5a85ab31fb2688))
* **parser-wasm:** rename package to @atacanymc/parser-wasm in Makefile, README, and CI configuration ([78bb45f](https://github.com/AtaCanYmc/rtfs/commit/78bb45fcfb3dc4c242b4a05d78f2c906b5a691b9))
* **parser-wasm:** rename package to rtfs-parser-wasm in Makefile, README, and CI configuration ([ff91383](https://github.com/AtaCanYmc/rtfs/commit/ff913836222fa5dbacccd87a7d9fad90a0b25a26))


### Documentation

* update command and tool counts in index.html ([78963ff](https://github.com/AtaCanYmc/rtfs/commit/78963ff3344176c38dd0e449287f76b947dfbe65))
* update roadmap for v2.1.0 and v3.0.0 targets and features ([216ecca](https://github.com/AtaCanYmc/rtfs/commit/216ecca7e701b1f8232c51193e817cd6ee912f5e))

## [0.1.9](https://github.com/AtaCanYmc/rtfs/compare/v0.1.8...v0.1.9) (2026-12-07)


### Bug Fixes

* **mcp:** add mcp-name ownership marker to README for MCP Registry ([08b5339](https://github.com/AtaCanYmc/rtfs/commit/08b533946a04d65449711b9704c23c6e82dcfb6c))

## [0.1.8](https://github.com/AtaCanYmc/rtfs/compare/v0.1.7...v0.1.8) (2026-12-07)


### Bug Fixes

* **release:** match GitHub OIDC casing in server.json and guard homebrew tap bump ([518786d](https://github.com/AtaCanYmc/rtfs/commit/518786da4a6756af326dcc079cf68aa8db78a0c5))

## [0.1.7](https://github.com/AtaCanYmc/rtfs/compare/v0.1.6...v0.1.7) (2026-12-07)


### Features

* add logo SVG and update README with logo and description ([2f9e13f](https://github.com/AtaCanYmc/rtfs/commit/2f9e13f61cc0153efaeb27d4d65dd146ef072cc3))
* add Makefile, changelog, and release configuration files ([a9d5579](https://github.com/AtaCanYmc/rtfs/commit/a9d55793127620bb0882b32b949d940fe48e9dce))
* add Turkish screenplay profile (İÇ./DIŞ.) and rtfs breakdown command ([8a6b3b9](https://github.com/AtaCanYmc/rtfs/commit/8a6b3b9b0538bde4041acf672321094a99e0c18c))
* **api:** add API key auth, sliding-window rate limiter, and Prometheus /metrics ([dd635ad](https://github.com/AtaCanYmc/rtfs/commit/dd635ad758f3221f98327a5ec6fbd83be4a78700))
* **benchmark:** add JSON output option for benchmark results and track peak memory usage ([76dc59f](https://github.com/AtaCanYmc/rtfs/commit/76dc59f5609ae22209446a51b0d513bdd20963d0))
* **cli:** add --mermaid flag to stats and document --mermaid/--ocr examples ([18506ad](https://github.com/AtaCanYmc/rtfs/commit/18506ad06440dbc3053dbaff325dadfd81059534))
* **cli:** add --version/-V, schema, serve, and jsonl export format ([c5d6c4c](https://github.com/AtaCanYmc/rtfs/commit/c5d6c4cf754fda7cbac173262c8920ed4d37ac3e))
* **cli:** add rtfs doctor diagnostics command and docs ([d8581eb](https://github.com/AtaCanYmc/rtfs/commit/d8581eb2082db6ff0af89840b2a6d8b504777a69))
* **cli:** add uniform `--json` output option for commands and update documentation ([a1720bb](https://github.com/AtaCanYmc/rtfs/commit/a1720bb36d6eeaff389d3b9bf5a80d590ea49ad7))
* **diagrams:** add architecture and MCP sequence diagrams for improved documentation ([6cb33b7](https://github.com/AtaCanYmc/rtfs/commit/6cb33b7168a0e950a1ee7ebcd0c15c787bc51f47))
* **documentation:** enhance index.html with detailed command descriptions and offline multilingual support ([11b1e14](https://github.com/AtaCanYmc/rtfs/commit/11b1e140996ebce20d52d7da763a897e19a15947))
* **export:** implement streaming async iterator for batch export ([53985fc](https://github.com/AtaCanYmc/rtfs/commit/53985fc73f5a9ae668827e04ae2157e3ab85c880))
* implement caching mechanism with multiple backends and update related components ([a105a6a](https://github.com/AtaCanYmc/rtfs/commit/a105a6aa7c15e024641022a80cb80c7cb0211dbc))
* implement v0.2.0 and v0.3.0 features (dual-column PDF dialogue, FDX parser/exporter, DNS pinning, parse/cache/batch CLI, interactive & scene filtering) ([aac2b2c](https://github.com/AtaCanYmc/rtfs/commit/aac2b2cbbca66e685a7c1a752435029173e50ebc))
* implement v0.4.0 (FountainParser, scanned PDF OCR hook, character normalization, rtfs diff) ([19d06a7](https://github.com/AtaCanYmc/rtfs/commit/19d06a7636be3d7869304827342d974ae3a2c346))
* implement v0.5.0 (JSONL exporter, entry-point providers, MCP pagination, mypy CI, pyrtfs[api]) ([afa1cf1](https://github.com/AtaCanYmc/rtfs/commit/afa1cf14cb58ff3f16614b2e530db394433d87a4))
* **mcp:** add allowed_roots sandboxing and progress callback for local script parsing ([e43e43a](https://github.com/AtaCanYmc/rtfs/commit/e43e43a236116c7538d42f4b71dd62862c31936c))
* **mcp:** add diff_scripts tool and rtfs://script/.../stats resource ([f8b5b42](https://github.com/AtaCanYmc/rtfs/commit/f8b5b425aeab6995bed4891a0d94b4cee7b99288))
* **mcp:** add FastMCP server implementation with screenplay tools and CLI command ([633b7ef](https://github.com/AtaCanYmc/rtfs/commit/633b7ef4325bf77cb166e256d5e77153db205a31))
* **multilingual:** add support for Turkish scene headings and enhance examples ([ac91c42](https://github.com/AtaCanYmc/rtfs/commit/ac91c423af762fd4d8c3372ea521922748f946e9))
* **ocr:** add pyrtfs[ocr] Tesseract adapter and --ocr CLI flag ([46b28d7](https://github.com/AtaCanYmc/rtfs/commit/46b28d7ba31034f961cbcf661362fd67b3a5ef7e))
* **pages:** add dark/light mode and SEO/AEO metadata (robots.txt, sitemap.xml, llms.txt, JSON-LD) ([b3afa84](https://github.com/AtaCanYmc/rtfs/commit/b3afa8401080d73c2c24d006a8e77453f10f5fb8))
* **pages:** add interactive release hub site to GitHub Pages (docs/index.html) ([2af7b4d](https://github.com/AtaCanYmc/rtfs/commit/2af7b4d69f4bd81f64fcdfb2e0e1693b84397b56))
* **pages:** add npx skills install tab to hero bar ([c04e36e](https://github.com/AtaCanYmc/rtfs/commit/c04e36ee7fba36b38341be284114c0be19200661))
* **pages:** add ocr, semantic, and tui extras to downloads configurator ([805507a](https://github.com/AtaCanYmc/rtfs/commit/805507a6c52f1ebb40ebb3a442c331213da548d0))
* **pages:** add rtfs breakdown preset to terminal showcase ([8590eac](https://github.com/AtaCanYmc/rtfs/commit/8590eac47b31ac7e59e906704adde104ef68e9b1))
* **pages:** add SVG favicon, webmanifest, and theme-color meta ([503c8fc](https://github.com/AtaCanYmc/rtfs/commit/503c8fcd0954879e481cd4e77c37575530840486))
* **pages:** showcase v0.5.0 CLI diff, MCP scene pagination, and pyrtfs[api] ([2d300be](https://github.com/AtaCanYmc/rtfs/commit/2d300be3fae6cd18486c19578f20b88afbfb8be9))
* **playground:** add Pyodide WASM Live Web Playground and lazy rtfs.__init__ ([2e40f51](https://github.com/AtaCanYmc/rtfs/commit/2e40f51188e59ba437d011f066d84faba8f9172f))
* **prompts:** add Jinja2 templates for screenplay tools including table read, character study, draft comparison, shot list, and script coverage ([0f3eebf](https://github.com/AtaCanYmc/rtfs/commit/0f3eebfbb39c29145374bb52710a796da5bfb685))
* rename package from rtfs to pyrtfs and update installation instructions ([b8b3253](https://github.com/AtaCanYmc/rtfs/commit/b8b3253b8eb7017f0b8db5ca14a0170d4e924a9f))
* **roadmap:** expand roadmap with Product Track Matrix and detailed v1.0.0 targets ([8db4d75](https://github.com/AtaCanYmc/rtfs/commit/8db4d7571e98036ed77536e9889e059c42ba0f13))
* **roadmap:** update roadmap for v1.1.0 and v2.0.0 with new features and enhancements ([984ce93](https://github.com/AtaCanYmc/rtfs/commit/984ce934b6ae9661ed3c149eeebd73db3003aaa5))
* **schema:** pin ScriptDocument v1 JSON Schema at docs/schema.v1.json ([12cf950](https://github.com/AtaCanYmc/rtfs/commit/12cf950cd16349565c7510fdf6b7fe6ef5154e2e))
* **semantic:** add search_scenes_semantic (pyrtfs[semantic]) and MCP tool ([3d8c7d8](https://github.com/AtaCanYmc/rtfs/commit/3d8c7d8d91b05ce5112757c8e00d2f3f14362f15))
* **stats:** add character interaction matrix, scene pacing, and Mermaid export ([f4489a5](https://github.com/AtaCanYmc/rtfs/commit/f4489a570ab4ea1987bec186996d5534098911c5))
* **tests:** add wheel content verification for py.typed and MCP templates ([a8bb631](https://github.com/AtaCanYmc/rtfs/commit/a8bb631ca67a0edfb58282482030d096a92abb63))
* **tui:** add rtfs view Textual reader (pyrtfs[tui]) with diff & character highlight ([944a8c6](https://github.com/AtaCanYmc/rtfs/commit/944a8c61c3b7031d1a4758b3184f93d67f361021))
* update project metadata in pyproject.toml and release-please.yml ([6c1a14b](https://github.com/AtaCanYmc/rtfs/commit/6c1a14b583b602fd8166f1608b07503b33049311))


### Bug Fixes

* **ci:** keep benchmark-baseline.json out of dist/ for PyPI publish ([83bfda7](https://github.com/AtaCanYmc/rtfs/commit/83bfda76c90448e827e26acd00e6cf9fa5093321))
* **ci:** pin dependabot/fetch-metadata to v2 to prevent startup_failure ([9764d60](https://github.com/AtaCanYmc/rtfs/commit/9764d6011acd3d3710b7631cb18eac6c5904d9e2))
* **pages:** remediate hallmark, antislop-ui, and modern-web-guidance audit findings ([ec9121d](https://github.com/AtaCanYmc/rtfs/commit/ec9121d7f8eddbbd291b4968d490f9a9c264ddcf))
* **pages:** use upload-pages-artifact@v3 and deploy-pages@v4 ([afa403e](https://github.com/AtaCanYmc/rtfs/commit/afa403ead78a140e9f6f354773b770bf4a12a0d3))
* **search:** strip leading articles in fuzzy ranking, query scriptslug sitemap, and use import pymupdf ([8fce05c](https://github.com/AtaCanYmc/rtfs/commit/8fce05c9ac6a6c6eb0aae3c25dc0df49afc24929))
* **security:** add explicit read-only permissions to homebrew-tap.yml (CodeQL [#6](https://github.com/AtaCanYmc/rtfs/issues/6)) ([6624a95](https://github.com/AtaCanYmc/rtfs/commit/6624a955f328acc4ee5f27f4c6a8f09aa0c017a2))
* **security:** enforce SSRF/redirect guards, provider host allowlists, PDF page cap, and 0700 cache dir ([62bfe0e](https://github.com/AtaCanYmc/rtfs/commit/62bfe0e7abd4c62089302ae226b9a28f5ed465ea))
* **security:** replace URL substring checks with strict hostname suffix matching (CodeQL [#1](https://github.com/AtaCanYmc/rtfs/issues/1)-[#5](https://github.com/AtaCanYmc/rtfs/issues/5)) ([6888fc1](https://github.com/AtaCanYmc/rtfs/commit/6888fc1c2d0f0925a9a117fe0b185f60985b20e6))


### Code Refactoring

* decompose pdf_screenplay into parsers/pdf/, extract RTFSClient & cli/formatting, and split core/network from core/http ([e09bc82](https://github.com/AtaCanYmc/rtfs/commit/e09bc820b97b4f7afed65dbdfa340dd519a46c60))


### Documentation

* add AGENTS.md for project overview and setup instructions ([e9d562a](https://github.com/AtaCanYmc/rtfs/commit/e9d562a52d74d01641f629aabccff2595c17b3d3))
* add api.md, recipes.md, and update docs index ([7fc9513](https://github.com/AtaCanYmc/rtfs/commit/7fc95131bf16ac4f69f9a2eab17705c5ccc83a15))
* add cache, batch, mcp, and serve CLI examples ([0f10aff](https://github.com/AtaCanYmc/rtfs/commit/0f10aff816b2b4775514c5e9fc89c8825edc0fcc))
* add CLI pipeline and filtering examples to examples.md ([5c86af1](https://github.com/AtaCanYmc/rtfs/commit/5c86af1ebd090352c42e4d2d2b1eb17dd0e0005b))
* add copilot instructions for project setup and usage ([aa3ecfe](https://github.com/AtaCanYmc/rtfs/commit/aa3ecfea7b1e3f26a9b3320e040f4075ad5f03ec))
* add detailed module examples and guides under docs/ ([f33b655](https://github.com/AtaCanYmc/rtfs/commit/f33b655b65ba93a88dfcd68ea9ee6e4bc0095c79))
* add docker and HTTP API setup and align CLI reference ([ed2f853](https://github.com/AtaCanYmc/rtfs/commit/ed2f85346c2c46d346168f18ec9e700a1bd03b34))
* add docs/ocr.md for pyrtfs[ocr] and ScannedPdfError ([53b3c24](https://github.com/AtaCanYmc/rtfs/commit/53b3c248bb0b5dba62de522dc7ad20a87c1e4cb4))
* add env/status reference to api.md and extras matrix to skills.md ([550888a](https://github.com/AtaCanYmc/rtfs/commit/550888a65595851d0b903d2932ba93920337a70d))
* add live filtered Fountain and JSONL get examples ([f49057d](https://github.com/AtaCanYmc/rtfs/commit/f49057d370cb39e9450616a703c9a5f7ad31c7de))
* add live search and stats examples with real data ([b68f8b0](https://github.com/AtaCanYmc/rtfs/commit/b68f8b0b26ff3189abbf44ec71f39da383f59e22))
* add Live Web Playground to docs/README.md and sitemap.xml ([66c210a](https://github.com/AtaCanYmc/rtfs/commit/66c210a26cf5d44deddb7ae6b0ee535eaf57a89e))
* add measured parser/cache benchmarks and plugin developer kit ([e84eb52](https://github.com/AtaCanYmc/rtfs/commit/e84eb52173f389863c1ed8c50baf243f7a1943d9))
* add use-cases.md with usage patterns and best practices ([8a8ce74](https://github.com/AtaCanYmc/rtfs/commit/8a8ce74c6cda215b344cbf590c72f01ee8ecfb09))
* add verified CLI examples in docs/examples.md ([690c1f2](https://github.com/AtaCanYmc/rtfs/commit/690c1f261966e59007acce85a4a58fb1063a8854))
* **api:** add Bruno collection for rtfs HTTP API endpoints ([2fe4cad](https://github.com/AtaCanYmc/rtfs/commit/2fe4cad8351d1190da55e69cd60fc7d30fcefe19))
* **api:** document Bruno collection in docs/api.md ([0720c53](https://github.com/AtaCanYmc/rtfs/commit/0720c536e2c5cb266c82959f1b1369997711d15a))
* document multi-arch GHCR (ocr+api+redis) and MCP server.json ([15f562c](https://github.com/AtaCanYmc/rtfs/commit/15f562cd7fd16158c94e383a0e48188382064e5e))
* document pyrtfs[ocr] and interaction/pacing analytics ([d5a46b6](https://github.com/AtaCanYmc/rtfs/commit/d5a46b65a877f57df6228a3f4246f25f128c85ce))
* document rtfs breakdown, doctor, view, and Turkish profile ([443b996](https://github.com/AtaCanYmc/rtfs/commit/443b996a5bfad28983dd90d3776d0e0485abc670))
* document rtfs view (pyrtfs[tui]) in cli-and-mcp.md and examples.md ([a50859f](https://github.com/AtaCanYmc/rtfs/commit/a50859fca1090e1f408327fe4a8138fe50936d0f))
* document search_scenes_semantic (pyrtfs[semantic]) and Ollama recipe ([4da5e3d](https://github.com/AtaCanYmc/rtfs/commit/4da5e3de7f1cf350e0a29ce4ce1a540ab6ae54e3))
* expand examples.md with rtfs schema and character-normalized stats ([9494f4d](https://github.com/AtaCanYmc/rtfs/commit/9494f4d77693b77e8d9fd3cc8f9746ff738cfa2f))
* **mcp:** add FastMCP tool and resource examples to cli-and-mcp.md ([6fa658f](https://github.com/AtaCanYmc/rtfs/commit/6fa658f31c51eb392b19a96ca308670a9bb834af))
* **readme:** add codecov badge, v0.4.0/v0.5.0 overview, and new docs links ([7a44438](https://github.com/AtaCanYmc/rtfs/commit/7a444385f06573274127b2e0b4a5e5f95a29ff24))
* **readme:** add Homebrew tap badge ([43c4816](https://github.com/AtaCanYmc/rtfs/commit/43c48167171477b4cbdf3bfcdec016d7a1c080e9))
* **readme:** add Product Hunt launch badge ([a609c4f](https://github.com/AtaCanYmc/rtfs/commit/a609c4f149f743628d067ec92e1dd6577337d709))
* **readme:** add PyPI badge and Homebrew tap installation instructions ([e725d39](https://github.com/AtaCanYmc/rtfs/commit/e725d393c81667c2c925f4ae2dc5f192049b4e04))
* **roadmap:** update v0.1.0 completed cache and security items and upcoming milestones ([4ab6471](https://github.com/AtaCanYmc/rtfs/commit/4ab6471d3854f1ac83afcdc23feba9fa4ea56efd))
* **showcase:** add social preview OG tags and sync server.json ([3453194](https://github.com/AtaCanYmc/rtfs/commit/34531947507cf7b7c505ff84ff6a2181e8a614a8))
* **showcase:** add terminal demo, pre-commit config, and scope docker workflow ([5da8886](https://github.com/AtaCanYmc/rtfs/commit/5da8886c5168404d2f7ac713afcf6d8d142b60bf))
* **skills:** add AI agent skill folder (skills/rtfs/SKILL.md) and setup guide ([7ca4f0e](https://github.com/AtaCanYmc/rtfs/commit/7ca4f0ee163da3cff5c484ba62f60127988907fc))
* **skills:** enhance README and SKILL.md with detailed agent skills overview and usage examples ([852608b](https://github.com/AtaCanYmc/rtfs/commit/852608bda4f5a45a904352353c84db2a9939c61d))
* **skills:** prompt user before installing rtfs if missing ([1c51527](https://github.com/AtaCanYmc/rtfs/commit/1c51527b3def0af066965c92aff466c064f09b31))
* upgrade architecture diagrams to branded SVG ([a121582](https://github.com/AtaCanYmc/rtfs/commit/a1215822386fe83edd213c94df4f4c758506affb))

## [0.1.6](https://github.com/AtaCanYmc/rtfs/compare/v0.1.5...v0.1.6) (2026-12-07)


### Features

* **benchmark:** add JSON output option for benchmark results and track peak memory usage ([76dc59f](https://github.com/AtaCanYmc/rtfs/commit/76dc59f5609ae22209446a51b0d513bdd20963d0))
* **cli:** add uniform `--json` output option for commands and update documentation ([a1720bb](https://github.com/AtaCanYmc/rtfs/commit/a1720bb36d6eeaff389d3b9bf5a80d590ea49ad7))
* **diagrams:** add architecture and MCP sequence diagrams for improved documentation ([6cb33b7](https://github.com/AtaCanYmc/rtfs/commit/6cb33b7168a0e950a1ee7ebcd0c15c787bc51f47))
* **documentation:** enhance index.html with detailed command descriptions and offline multilingual support ([11b1e14](https://github.com/AtaCanYmc/rtfs/commit/11b1e140996ebce20d52d7da763a897e19a15947))
* **export:** implement streaming async iterator for batch export ([53985fc](https://github.com/AtaCanYmc/rtfs/commit/53985fc73f5a9ae668827e04ae2157e3ab85c880))
* **mcp:** add allowed_roots sandboxing and progress callback for local script parsing ([e43e43a](https://github.com/AtaCanYmc/rtfs/commit/e43e43a236116c7538d42f4b71dd62862c31936c))
* **multilingual:** add support for Turkish scene headings and enhance examples ([ac91c42](https://github.com/AtaCanYmc/rtfs/commit/ac91c423af762fd4d8c3372ea521922748f946e9))
* **prompts:** add Jinja2 templates for screenplay tools including table read, character study, draft comparison, shot list, and script coverage ([0f3eebf](https://github.com/AtaCanYmc/rtfs/commit/0f3eebfbb39c29145374bb52710a796da5bfb685))
* **roadmap:** expand roadmap with Product Track Matrix and detailed v1.0.0 targets ([8db4d75](https://github.com/AtaCanYmc/rtfs/commit/8db4d7571e98036ed77536e9889e059c42ba0f13))
* **roadmap:** update roadmap for v1.1.0 and v2.0.0 with new features and enhancements ([984ce93](https://github.com/AtaCanYmc/rtfs/commit/984ce934b6ae9661ed3c149eeebd73db3003aaa5))
* **schema:** pin ScriptDocument v1 JSON Schema at docs/schema.v1.json ([12cf950](https://github.com/AtaCanYmc/rtfs/commit/12cf950cd16349565c7510fdf6b7fe6ef5154e2e))
* **tests:** add wheel content verification for py.typed and MCP templates ([a8bb631](https://github.com/AtaCanYmc/rtfs/commit/a8bb631ca67a0edfb58282482030d096a92abb63))


### Bug Fixes

* **ci:** pin dependabot/fetch-metadata to v2 to prevent startup_failure ([9764d60](https://github.com/AtaCanYmc/rtfs/commit/9764d6011acd3d3710b7631cb18eac6c5904d9e2))


### Documentation

* add AGENTS.md for project overview and setup instructions ([e9d562a](https://github.com/AtaCanYmc/rtfs/commit/e9d562a52d74d01641f629aabccff2595c17b3d3))
* add copilot instructions for project setup and usage ([aa3ecfe](https://github.com/AtaCanYmc/rtfs/commit/aa3ecfea7b1e3f26a9b3320e040f4075ad5f03ec))
* add docker and HTTP API setup and align CLI reference ([ed2f853](https://github.com/AtaCanYmc/rtfs/commit/ed2f85346c2c46d346168f18ec9e700a1bd03b34))
* **readme:** add Product Hunt launch badge ([a609c4f](https://github.com/AtaCanYmc/rtfs/commit/a609c4f149f743628d067ec92e1dd6577337d709))
* **showcase:** add social preview OG tags and sync server.json ([3453194](https://github.com/AtaCanYmc/rtfs/commit/34531947507cf7b7c505ff84ff6a2181e8a614a8))
* **showcase:** add terminal demo, pre-commit config, and scope docker workflow ([5da8886](https://github.com/AtaCanYmc/rtfs/commit/5da8886c5168404d2f7ac713afcf6d8d142b60bf))
* **skills:** enhance README and SKILL.md with detailed agent skills overview and usage examples ([852608b](https://github.com/AtaCanYmc/rtfs/commit/852608bda4f5a45a904352353c84db2a9939c61d))

## [0.1.5](https://github.com/AtaCanYmc/rtfs/compare/v0.1.4...v0.1.5) (2026-11-28)


### Features

* add Turkish screenplay profile (İÇ./DIŞ.) and rtfs breakdown command ([8a6b3b9](https://github.com/AtaCanYmc/rtfs/commit/8a6b3b9b0538bde4041acf672321094a99e0c18c))
* **pages:** add rtfs breakdown preset to terminal showcase ([8590eac](https://github.com/AtaCanYmc/rtfs/commit/8590eac47b31ac7e59e906704adde104ef68e9b1))
* **playground:** add Pyodide WASM Live Web Playground and lazy rtfs.__init__ ([2e40f51](https://github.com/AtaCanYmc/rtfs/commit/2e40f51188e59ba437d011f066d84faba8f9172f))


### Bug Fixes

* **pages:** use upload-pages-artifact@v3 and deploy-pages@v4 ([afa403e](https://github.com/AtaCanYmc/rtfs/commit/afa403ead78a140e9f6f354773b770bf4a12a0d3))
* **security:** add explicit read-only permissions to homebrew-tap.yml (CodeQL [#6](https://github.com/AtaCanYmc/rtfs/issues/6)) ([6624a95](https://github.com/AtaCanYmc/rtfs/commit/6624a955f328acc4ee5f27f4c6a8f09aa0c017a2))


### Documentation

* add Live Web Playground to docs/README.md and sitemap.xml ([66c210a](https://github.com/AtaCanYmc/rtfs/commit/66c210a26cf5d44deddb7ae6b0ee535eaf57a89e))
* add measured parser/cache benchmarks and plugin developer kit ([e84eb52](https://github.com/AtaCanYmc/rtfs/commit/e84eb52173f389863c1ed8c50baf243f7a1943d9))
* document multi-arch GHCR (ocr+api+redis) and MCP server.json ([15f562c](https://github.com/AtaCanYmc/rtfs/commit/15f562cd7fd16158c94e383a0e48188382064e5e))
* document rtfs breakdown, doctor, view, and Turkish profile ([443b996](https://github.com/AtaCanYmc/rtfs/commit/443b996a5bfad28983dd90d3776d0e0485abc670))

## [0.1.4](https://github.com/AtaCanYmc/rtfs/compare/v0.1.3...v0.1.4) (2026-11-28)


### Features

* **api:** add API key auth, sliding-window rate limiter, and Prometheus /metrics ([dd635ad](https://github.com/AtaCanYmc/rtfs/commit/dd635ad758f3221f98327a5ec6fbd83be4a78700))
* **cli:** add --mermaid flag to stats and document --mermaid/--ocr examples ([18506ad](https://github.com/AtaCanYmc/rtfs/commit/18506ad06440dbc3053dbaff325dadfd81059534))
* **cli:** add rtfs doctor diagnostics command and docs ([d8581eb](https://github.com/AtaCanYmc/rtfs/commit/d8581eb2082db6ff0af89840b2a6d8b504777a69))
* **mcp:** add diff_scripts tool and rtfs://script/.../stats resource ([f8b5b42](https://github.com/AtaCanYmc/rtfs/commit/f8b5b425aeab6995bed4891a0d94b4cee7b99288))
* **ocr:** add pyrtfs[ocr] Tesseract adapter and --ocr CLI flag ([46b28d7](https://github.com/AtaCanYmc/rtfs/commit/46b28d7ba31034f961cbcf661362fd67b3a5ef7e))
* **pages:** add ocr, semantic, and tui extras to downloads configurator ([805507a](https://github.com/AtaCanYmc/rtfs/commit/805507a6c52f1ebb40ebb3a442c331213da548d0))
* **semantic:** add search_scenes_semantic (pyrtfs[semantic]) and MCP tool ([3d8c7d8](https://github.com/AtaCanYmc/rtfs/commit/3d8c7d8d91b05ce5112757c8e00d2f3f14362f15))
* **stats:** add character interaction matrix, scene pacing, and Mermaid export ([f4489a5](https://github.com/AtaCanYmc/rtfs/commit/f4489a570ab4ea1987bec186996d5534098911c5))
* **tui:** add rtfs view Textual reader (pyrtfs[tui]) with diff & character highlight ([944a8c6](https://github.com/AtaCanYmc/rtfs/commit/944a8c61c3b7031d1a4758b3184f93d67f361021))


### Documentation

* add CLI pipeline and filtering examples to examples.md ([5c86af1](https://github.com/AtaCanYmc/rtfs/commit/5c86af1ebd090352c42e4d2d2b1eb17dd0e0005b))
* add docs/ocr.md for pyrtfs[ocr] and ScannedPdfError ([53b3c24](https://github.com/AtaCanYmc/rtfs/commit/53b3c248bb0b5dba62de522dc7ad20a87c1e4cb4))
* add env/status reference to api.md and extras matrix to skills.md ([550888a](https://github.com/AtaCanYmc/rtfs/commit/550888a65595851d0b903d2932ba93920337a70d))
* **api:** add Bruno collection for rtfs HTTP API endpoints ([2fe4cad](https://github.com/AtaCanYmc/rtfs/commit/2fe4cad8351d1190da55e69cd60fc7d30fcefe19))
* **api:** document Bruno collection in docs/api.md ([0720c53](https://github.com/AtaCanYmc/rtfs/commit/0720c536e2c5cb266c82959f1b1369997711d15a))
* document pyrtfs[ocr] and interaction/pacing analytics ([d5a46b6](https://github.com/AtaCanYmc/rtfs/commit/d5a46b65a877f57df6228a3f4246f25f128c85ce))
* document rtfs view (pyrtfs[tui]) in cli-and-mcp.md and examples.md ([a50859f](https://github.com/AtaCanYmc/rtfs/commit/a50859fca1090e1f408327fe4a8138fe50936d0f))
* document search_scenes_semantic (pyrtfs[semantic]) and Ollama recipe ([4da5e3d](https://github.com/AtaCanYmc/rtfs/commit/4da5e3de7f1cf350e0a29ce4ce1a540ab6ae54e3))
* **mcp:** add FastMCP tool and resource examples to cli-and-mcp.md ([6fa658f](https://github.com/AtaCanYmc/rtfs/commit/6fa658f31c51eb392b19a96ca308670a9bb834af))

## [0.1.3](https://github.com/AtaCanYmc/rtfs/compare/v0.1.2...v0.1.3) (2026-11-28)


### Features

* **cli:** add --version/-V, schema, serve, and jsonl export format ([c5d6c4c](https://github.com/AtaCanYmc/rtfs/commit/c5d6c4cf754fda7cbac173262c8920ed4d37ac3e))
* implement v0.4.0 (FountainParser, scanned PDF OCR hook, character normalization, rtfs diff) ([19d06a7](https://github.com/AtaCanYmc/rtfs/commit/19d06a7636be3d7869304827342d974ae3a2c346))
* implement v0.5.0 (JSONL exporter, entry-point providers, MCP pagination, mypy CI, pyrtfs[api]) ([afa1cf1](https://github.com/AtaCanYmc/rtfs/commit/afa1cf14cb58ff3f16614b2e530db394433d87a4))
* **pages:** add dark/light mode and SEO/AEO metadata (robots.txt, sitemap.xml, llms.txt, JSON-LD) ([b3afa84](https://github.com/AtaCanYmc/rtfs/commit/b3afa8401080d73c2c24d006a8e77453f10f5fb8))
* **pages:** add npx skills install tab to hero bar ([c04e36e](https://github.com/AtaCanYmc/rtfs/commit/c04e36ee7fba36b38341be284114c0be19200661))
* **pages:** add SVG favicon, webmanifest, and theme-color meta ([503c8fc](https://github.com/AtaCanYmc/rtfs/commit/503c8fcd0954879e481cd4e77c37575530840486))
* **pages:** showcase v0.5.0 CLI diff, MCP scene pagination, and pyrtfs[api] ([2d300be](https://github.com/AtaCanYmc/rtfs/commit/2d300be3fae6cd18486c19578f20b88afbfb8be9))


### Documentation

* add api.md, recipes.md, and update docs index ([7fc9513](https://github.com/AtaCanYmc/rtfs/commit/7fc95131bf16ac4f69f9a2eab17705c5ccc83a15))
* add cache, batch, mcp, and serve CLI examples ([0f10aff](https://github.com/AtaCanYmc/rtfs/commit/0f10aff816b2b4775514c5e9fc89c8825edc0fcc))
* add live filtered Fountain and JSONL get examples ([f49057d](https://github.com/AtaCanYmc/rtfs/commit/f49057d370cb39e9450616a703c9a5f7ad31c7de))
* add live search and stats examples with real data ([b68f8b0](https://github.com/AtaCanYmc/rtfs/commit/b68f8b0b26ff3189abbf44ec71f39da383f59e22))
* add use-cases.md with usage patterns and best practices ([8a8ce74](https://github.com/AtaCanYmc/rtfs/commit/8a8ce74c6cda215b344cbf590c72f01ee8ecfb09))
* add verified CLI examples in docs/examples.md ([690c1f2](https://github.com/AtaCanYmc/rtfs/commit/690c1f261966e59007acce85a4a58fb1063a8854))
* expand examples.md with rtfs schema and character-normalized stats ([9494f4d](https://github.com/AtaCanYmc/rtfs/commit/9494f4d77693b77e8d9fd3cc8f9746ff738cfa2f))
* **readme:** add codecov badge, v0.4.0/v0.5.0 overview, and new docs links ([7a44438](https://github.com/AtaCanYmc/rtfs/commit/7a444385f06573274127b2e0b4a5e5f95a29ff24))
* **skills:** add AI agent skill folder (skills/rtfs/SKILL.md) and setup guide ([7ca4f0e](https://github.com/AtaCanYmc/rtfs/commit/7ca4f0ee163da3cff5c484ba62f60127988907fc))
* **skills:** prompt user before installing rtfs if missing ([1c51527](https://github.com/AtaCanYmc/rtfs/commit/1c51527b3def0af066965c92aff466c064f09b31))
* upgrade architecture diagrams to branded SVG ([a121582](https://github.com/AtaCanYmc/rtfs/commit/a1215822386fe83edd213c94df4f4c758506affb))

## [0.1.2](https://github.com/AtaCanYmc/rtfs/compare/v0.1.1...v0.1.2) (2026-11-21)


### Features

* implement v0.2.0 and v0.3.0 features (dual-column PDF dialogue, FDX parser/exporter, DNS pinning, parse/cache/batch CLI, interactive & scene filtering) ([aac2b2c](https://github.com/AtaCanYmc/rtfs/commit/aac2b2cbbca66e685a7c1a752435029173e50ebc))
* **pages:** add interactive release hub site to GitHub Pages (docs/index.html) ([2af7b4d](https://github.com/AtaCanYmc/rtfs/commit/2af7b4d69f4bd81f64fcdfb2e0e1693b84397b56))


### Bug Fixes

* **pages:** remediate hallmark, antislop-ui, and modern-web-guidance audit findings ([ec9121d](https://github.com/AtaCanYmc/rtfs/commit/ec9121d7f8eddbbd291b4968d490f9a9c264ddcf))
* **search:** strip leading articles in fuzzy ranking, query scriptslug sitemap, and use import pymupdf ([8fce05c](https://github.com/AtaCanYmc/rtfs/commit/8fce05c9ac6a6c6eb0aae3c25dc0df49afc24929))
* **security:** replace URL substring checks with strict hostname suffix matching (CodeQL [#1](https://github.com/AtaCanYmc/rtfs/issues/1)-[#5](https://github.com/AtaCanYmc/rtfs/issues/5)) ([6888fc1](https://github.com/AtaCanYmc/rtfs/commit/6888fc1c2d0f0925a9a117fe0b185f60985b20e6))


### Code Refactoring

* decompose pdf_screenplay into parsers/pdf/, extract RTFSClient & cli/formatting, and split core/network from core/http ([e09bc82](https://github.com/AtaCanYmc/rtfs/commit/e09bc820b97b4f7afed65dbdfa340dd519a46c60))


### Documentation

* add detailed module examples and guides under docs/ ([f33b655](https://github.com/AtaCanYmc/rtfs/commit/f33b655b65ba93a88dfcd68ea9ee6e4bc0095c79))
* **readme:** add Homebrew tap badge ([43c4816](https://github.com/AtaCanYmc/rtfs/commit/43c48167171477b4cbdf3bfcdec016d7a1c080e9))
* **readme:** add PyPI badge and Homebrew tap installation instructions ([e725d39](https://github.com/AtaCanYmc/rtfs/commit/e725d393c81667c2c925f4ae2dc5f192049b4e04))

## [0.1.1](https://github.com/AtaCanYmc/rtfs/compare/v0.1.0...v0.1.1) (2026-11-21)


### Features

* add logo SVG and update README with logo and description ([2f9e13f](https://github.com/AtaCanYmc/rtfs/commit/2f9e13f61cc0153efaeb27d4d65dd146ef072cc3))
* add Makefile, changelog, and release configuration files ([a9d5579](https://github.com/AtaCanYmc/rtfs/commit/a9d55793127620bb0882b32b949d940fe48e9dce))
* implement caching mechanism with multiple backends and update related components ([a105a6a](https://github.com/AtaCanYmc/rtfs/commit/a105a6aa7c15e024641022a80cb80c7cb0211dbc))
* **mcp:** add FastMCP server implementation with screenplay tools and CLI command ([633b7ef](https://github.com/AtaCanYmc/rtfs/commit/633b7ef4325bf77cb166e256d5e77153db205a31))
* rename package from rtfs to pyrtfs and update installation instructions ([b8b3253](https://github.com/AtaCanYmc/rtfs/commit/b8b3253b8eb7017f0b8db5ca14a0170d4e924a9f))
* update project metadata in pyproject.toml and release-please.yml ([6c1a14b](https://github.com/AtaCanYmc/rtfs/commit/6c1a14b583b602fd8166f1608b07503b33049311))


### Bug Fixes

* **security:** enforce SSRF/redirect guards, provider host allowlists, PDF page cap, and 0700 cache dir ([62bfe0e](https://github.com/AtaCanYmc/rtfs/commit/62bfe0e7abd4c62089302ae226b9a28f5ed465ea))


### Documentation

* **roadmap:** update v0.1.0 completed cache and security items and upcoming milestones ([4ab6471](https://github.com/AtaCanYmc/rtfs/commit/4ab6471d3854f1ac83afcdc23feba9fa4ea56efd))

## 0.1.0 (2026-11-21)

### Features

* Canonical Pydantic v2 strict AST (`ScriptDocument`, `Scene`, `Action`, `Dialogue`, `Transition`).
* Coordinate-clustering PDF screenplay parser via PyMuPDF (`PdfScreenplayParser`).
* Indentation and `<b>`-tag HTML screenplay parser via Selectolax Lexbor (`HtmlScreenplayParser`).
* Plain-text and HTML fallback transcript parser (`TranscriptParser`).
* Parallel multi-provider search (`imsdb`, `scriptslug`, `tvwriting`, `subslikescript`) with `rapidfuzz` ranking.
* Pluggable async `CacheBackend` layer (`disk://`, `redis://`, `rediss://`, `memory://`, `none://`).
* Progressive-disclosure FastMCP server (`rtfs mcp`) with bounded scene range and dialogue filtering tools.
* JSON, Fountain, plain-text, and character/scene analytics exporters.
* Typer + Rich CLI (`rtfs search`, `rtfs get`, `rtfs stats`, `rtfs mcp`).

### Security

* SSRF and redirect target validation in `HttpClient` blocking loopback, private, and link-local hosts.
* Provider domain allowlists (`BaseProvider.resolve_allowed_url`) and bounded PDF page iteration (`max_pages=500`).
* Restrictive `0700` permissions on local disk cache directory creation.
