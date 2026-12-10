# RTFS independent identity corpus v1.0.0

The corpus contains 68 original synthetic cases and 155 fixture documents. Ten cases belong to the development split and 58 to the evaluation split. The evaluation split contains ten independently written six-revision histories and 99 evaluated transitions. Split membership is fixed in the checksummed ground truth. Fixture scene material is separate between splits. These excerpts and annotations were authored for RTFS and are licensed AGPL-3.0-or-later. No published screenplay material or matching-engine output was used as ground truth.

- `manifest.json` records the schema, corpus and ground-truth versions, licensing, provenance and SHA-256 of both artifact files.
- `documents.json` contains authored AST v2 scene and preamble fixtures plus independent Fountain, FDX, structured HTML and plain transcript input. Occurrence IDs are transport details.
- `expected.json` contains author-labeled revision parents, fixture-local pairs, exact ambiguity and unresolved sets, transformations, and expected logical continuity, allocations and retirements. Path `[2, 5, 1]` denotes scene 2, element 5, and its first-level child at index 1. A leading `null` denotes preamble. An unlisted correspondence occurrence is expected to be unmatched.

Run from the repository root with `rtfs identity benchmark run --split evaluation`. Use `--split development` to work on methods and reproduce documented failures. Keep evaluation labels independent of matching output and retain failures. A changed corpus or metric contract requires an explicitly versioned comparison and measured baseline. See the [benchmark methodology](../../../docs/identity-benchmark.md).
