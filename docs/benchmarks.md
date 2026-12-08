# RTFS Screenplay Benchmark & Evaluation Framework

## Corpus Structure (`benchmarks/corpus/`)
- `manifest.json`: Versioned manifest (`corpus_version`, `fixture_id`, `format`, `language`, `sha256`, `expect_error`).
- `fixtures/`: Synthetic, AGPL-3.0-or-later screenplay fixtures across Fountain, FDX, TXT, and PDF.
- `ground_truth/`: Independently authored `ExpectedDocument` JSON files.

## Metrics
- **Scene / Character / Element P/R/F1**: Computed via multiset counter matching (`compute_multiset_prf`) so repeated headings or dialogue lines are handled accurately without index-only bias.
- **Dialogue Attribution**: Matched on `(normalized_character, normalized_text)`.
- **Text Preservation & Reading Order**: `difflib.SequenceMatcher` normalized similarity over element streams.
- **Parse Success Rate**: Valid-document success rate and malformed-document rejection rate are reported separately.

## Usage

```bash
rtfs benchmark run
rtfs benchmark run --format fountain --output report.json --markdown report.md
rtfs benchmark compare baseline.json current.json --max-drop 0.02
```
