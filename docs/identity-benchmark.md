# Independent identity benchmark

The 18E corpus evaluates the public RTFS identity engine offline. It is separate from corpus v4 parser scoring and the 18B–18D development scripts. Corpus v1.0.0 contains **68 synthetic cases and 155 fixture documents**. The development split has 10 cases. The independent evaluation split has 58 cases and 99 transitions, including ten six-revision histories. The fixtures contain separately authored expected occurrence paths, parent revisions, ambiguity, budget outcomes, transformations and identity decisions. Corpus artifacts are SHA-256 checked before parsing or scoring. [Corpus provenance and format](../benchmarks/identity/corpus/README.md)

Use the development split for algorithm changes. Keep evaluation labels and failures in place, and establish a new version when changing the corpus or metric contract. The evaluation split includes native Fountain, FDX, structured HTML and transcript inputs plus authored AST v2 fixtures. The cross-format pairs cover shared scene, action, cue and spoken-line semantics. Structured HTML cues are used for those cases because unindented preformatted HTML can lose dialogue structure. PDF geometry, OCR, and arbitrary text-to-screenplay equivalence are outside this corpus.

[![The evaluation split compares correspondence and lineage against hand-labeled expectations and a versioned baseline.](diagrams/identity-quality-gate.svg)](diagrams/identity-quality-gate.html)

## Run and compare

From the repository root:

```bash
make identity-quality

rtfs identity benchmark run --split evaluation --output evaluation.json --markdown evaluation.md
rtfs identity benchmark compare benchmarks/identity/baselines/evaluation-v1.json evaluation.json
rtfs identity benchmark run --split development --output development.json
```

An installed CLI can use a checkout's corpus via `--manifest /path/to/benchmarks/identity/corpus/manifest.json`. The corpus lives in the repository. The wheel includes its runner and CLI. CI runs the evaluation gate offline after installing dependencies and uploads JSON, Markdown and comparison output. Timings are separate from the quality gate.

The comparator requires the same corpus digest and versions, split, case and revision identifiers, matcher configuration and budgets. It detects missing cases, changed denominators, new failures, increased FP, FN or unresolved counts, and reduced precision or recall. Any observed integrity violation fails the gate. Independently of the stored baseline, evaluation floors are scene and element precision ≥0.98 and recall ≥0.90, and continuity precision ≥0.99 and recall ≥0.90.

## Metric units

Scene, element, segment, turn and preamble metrics score pairs of fixture-local paths in a revision transition. Split and merge score the complete ordered scene relationship. Partial overlap receives no credit. Identity continuity scores pairs derived from actual active logical-ID bindings in the old and new snapshots. Parent integrity independently checks the active logical parent at each expected structural path.

For each applicable category the JSON includes TP, FP, FN, precision, recall and F1. Micro aggregates pair counts across transitions. Macro first aggregates each case's transitions and then averages defined case scores. Undefined values are null and macro denominators state how many cases contributed. Scene and element coverage divides matched occurrences by input occurrences across both sides. Ambiguity and unresolved counts use the same occurrence denominator. Known expected matches remain false negatives when the engine abstains. Explicitly ambiguous labels are checked against ambiguity, independently of match recall. Unlisted correspondence occurrences are expected unmatched. Corpus validation and execution failures are reported, and the evaluation does not skip cases.

Finalization is measured independently. An expected pending transition contributes no expected published identity pairs. When a transition was expected to finalize and the engine abstains, its expected identity pairs remain in recall. Duplicate IDs, false or incorrectly advertised inheritance, allocation and tombstone drift, branch collisions, parent and lineage-edge violations, accepted invalid inputs, partial publication, replay and serialization failures are counted outside F1.

## Initial measured evaluation

The initial baseline was run from an isolated installed wheel of `pyrtfs 0.1.13`. **87 of 99** transitions finalized, matching the 87 expected. The 12 other transitions remained staged. All ten multi-revision histories finalized their five transitions, and no evaluation case failed.

| Category | TP | FP | FN | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Scene | 152 | 0 | 0 | 1.00 | 1.00 | 1.00 |
| Element | 320 | 0 | 0 | 1.00 | 1.00 | 1.00 |
| Dialogue segment | 153 | 0 | 0 | 1.00 | 1.00 | 1.00 |
| Dual dialogue turn | 6 | 0 | 0 | 1.00 | 1.00 | 1.00 |
| Preamble | 7 | 0 | 0 | 1.00 | 1.00 | 1.00 |
| Split | 6 | 0 | 0 | 1.00 | 1.00 | 1.00 |
| Merge | 6 | 0 | 0 | 1.00 | 1.00 | 1.00 |
| Published identity continuity | 623 | 0 | 0 | 1.00 | 1.00 | 1.00 |
| Parent integrity | 736 | 0 | 0 | 1.00 | 1.00 | 1.00 |

Matching recorded 8 ambiguous and 6 unresolved scene occurrences out of 375, 14 ambiguous and 12 unresolved top-level scene elements out of 816, and 8 ambiguous and 10 unresolved segments out of 364. All observed hard-integrity counts were zero, including 113 allocations compared across sibling namespaces, 66 expected tombstones, 12 pending-publication checks, and 87 exact snapshot JSON round trips. This is observed behavior on synthetic fixtures.

Development deliberately retains two failures. In `duplicates-with-anchors`, indirect context did not distinguish the two outer repeated scenes and the stage did not finalize. In `dev-control-4`, the rewritten kelp action fell below the element matching threshold and the engine allocated a replacement and retired the previous action. These cases remain visible in development reports. Neither label nor matching thresholds were adjusted to eliminate their failures.

## Performance and history growth

Run `.venv/bin/python scripts/benchmark_identity_performance.py --repeats 20 --chain-repeats 3`. Timing samples used one warmup, then `perf_counter` on macOS arm64 with Python 3.14.10. Input construction is outside the timed intervals. Peak Python memory was traced separately from timings. Routine sizes and forced budget cases use 20 repetitions. Long chains use three sweeps because each sweep validates and serializes growing ledgers over many advancements. The nearest-rank p95 of three is the observed maximum and is a limited tail observation. No time threshold runs in CI.

| Workload | Repeats | Init ms | Advance ms | Match ms | Validate ms | Dump ms | Load ms | Total median / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 scenes / 100 elements | 20 | 1.49 | 7.37 | 4.42 | 1.10 | 0.69 | 1.49 | 12.15 / 12.39 |
| 100 scenes / 2,000 elements | 20 | 28.32 | 141.59 | 74.60 | 21.94 | 13.97 | 27.49 | 236.33 / 269.07 |
| 500 scenes / 10,000 elements | 20 | 163.81 | 729.46 | 410.35 | 111.68 | 71.34 | 193.84 | 1252.49 / 1291.10 |
| Repeated content | 20 | 0.47 | 33.21 | 31.06 | 0.40 | 0.20 | 0.42 | 34.71 / 37.40 |
| Forced candidate limit | 20 | 1.63 | 3.35 | 1.45 | 1.30 | 0.76 | 1.50 | 8.64 / 8.87 |
| Forced solver limit | 20 | 1.64 | 4.67 | 2.72 | 1.23 | 0.75 | 1.54 | 9.89 / 10.24 |
| 10 revisions | 3 | 0.70 | 33.97 | 18.75 | 0.81 | 0.66 | 1.41 | 37.67 / 37.71 |
| 50 revisions | 3 | 0.72 | 253.29 | 107.51 | 1.83 | 2.24 | 4.77 | 264.08 / 269.88 |
| 100 revisions | 3 | 0.79 | 621.82 | 209.27 | 3.33 | 4.21 | 8.92 | 645.82 / 666.47 |
| 250 revisions | 3 | 0.73 | 2611.82 | 524.66 | 7.20 | 10.38 | 21.08 | 2659.45 / 2667.60 |

The advancement and matching columns overlap. The validate column is an independent validation with the source AST, while loading also performs structural validation. The long chains edit an action, move retained scenes, and alternate insertion and removal of an additional scene.

| Workload | Snapshot bytes | Active IDs | Allocations | Tombstones | Lineage edges | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 scenes / 100 elements | 51,010 | 110 | 110 | 0 | 0 | 1.12 |
| 100 scenes / 2,000 elements | 969,630 | 2,100 | 2,100 | 0 | 0 | 24.26 |
| 500 scenes / 10,000 elements | 4,866,530 | 10,500 | 10,500 | 0 | 0 | 110.24 |
| Repeated content | 12,428 | 25 | 25 | 0 | 0 | 0.67 |
| Forced candidate limit | 50,617 | 110 | 110 | 0 | 0 | 0.86 |
| Forced solver limit | 50,617 | 110 | 110 | 0 | 0 | 0.86 |
| 10 revisions | 48,950 | 55 | 99 | 44 | 0 | 1.05 |
| 50 revisions | 163,858 | 55 | 319 | 264 | 0 | 2.72 |
| 100 revisions | 307,508 | 55 | 594 | 539 | 0 | 5.10 |
| 250 revisions | 742,046 | 55 | 1,419 | 1,364 | 0 | 12.09 |

The repeated-content workload staged 48 occurrences. The candidate and solver limits each staged 20 scene occurrences. Those rows report the original snapshot size. The long-chain rows measure sequential edits with zero split or merge edges. The 250-revision chain retained 1,364 tombstones and grew to 742,046 bytes, while the active mapping stayed at 55 identities. Correspondence stayed substantially cheaper than the combined ledger validation and materialization across that chain. Future optimization should profile ledger verification and portable serialization before considering an alternate storage model. Historical allocation and deletion records remain intact.
