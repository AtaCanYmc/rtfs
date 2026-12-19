# Parser benchmarks

Every change to a parser or exporter is scored against a labeled offline corpus. CI fails when a metric drops by more than 0.02.

[![The offline corpus runs in v1, v2 and native-only modes before results are compared with versioned baselines.](diagrams/parser-quality.svg)](diagrams/parser-quality.html)

## Corpus Structure (`benchmarks/corpus/`)

- `manifest.json`: Versioned manifest (`corpus_version = "4.0.0"`, 29 synthetic fixtures across Fountain, FDX, PDF, HTML, and Text/Transcript).
- `fixtures/`: Synthetic, AGPL-3.0-or-later screenplay fixtures with SHA-256 checksums, including distinct PDF outcomes (`en_pdf_blank`, `en_pdf_scanned_image`, `en_pdf_mixed_content`, `en_pdf_encrypted`, `en_malformed_pdf`), structured/malformed HTML, and Unicode/Turkish transcripts.
- `ground_truth/` & `expected/`: Independently authored `ExpectedDocument` JSON files (including `expected_page` source-mapping ground truth).
- `benchmarks/baselines/`: Versioned, committed baselines (`corpus-v3/`, `corpus-v4/`). Historical baselines are preserved untouched and never compared across incompatible corpus versions.

## Metrics & Regression Gates

- **Scene / Character / Element P/R/F1**: Hierarchical scene-scoped matching with multiset precision/recall/F1.
- **Dialogue Attribution**: Matched on `(normalized_character, normalized_text)`.
- **Text Preservation & Reading Order**: `difflib.SequenceMatcher` normalized similarity over element streams.
- **Outcome Taxonomy**: `valid_parse_success_rate` and `malformed_rejection_rate` are computed strictly from `expected_outcome` (`malformed` vs `success` / `valid_empty` / `partial_extraction` / `ocr_required` / `encrypted_or_unsupported`).
- **Source Mapping**: `mean_source_page_accuracy` is evaluated on annotated AST v2 fixtures and enforced in `compare_reports()`.
- **Native AST v2 Semantic Round-Trip**: `rtfs.benchmark.roundtrip_v2.evaluate_native_roundtrip_v2()` evaluates `doc -> native v2 exporter -> native v2 parser` directly without `v2_to_v1()` projection.

## Usage

```bash
# Run all 3 CI benchmark quality gates (ast-v1, ast-v2, ast-v2-native-only)
make bench-quality

# Run individual modes
rtfs benchmark run --ast-version 1 --output report-v1.json
rtfs benchmark run --ast-version 2 --output report-v2.json
rtfs benchmark run --ast-version 2 --require-native --output report-v2-native.json

# Compare against committed corpus-v4 baseline
rtfs benchmark compare benchmarks/baselines/corpus-v4/ast-v2-native-only.json report-v2-native.json --max-drop 0.02
```
