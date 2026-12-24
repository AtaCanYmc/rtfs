# Identity model

A scene can move, change its heading, and lose a line, and still be the same scene. This page defines how `rtfs` decides that, and how it keeps one ID for a scene across drafts. To use it, start with the [identity SDK](guides/identity-sdk.md) or the [identity CLI](guides/cli-and-mcp.md#semantic-identity-cli).

The foundation (milestone 18A) is offline content normalization, fingerprints, and matching features under `rtfs.core.identity`. It consumes `ScriptDocumentV2` directly. The caller supplies the AST and retains ownership of it.

A **parser-local ID** addresses a node within its parsed AST. A **content fingerprint** summarizes normalized content under a version and configuration. **Matching features** are evidence for a later correspondence algorithm. A **logical semantic identity** identifies a scene or element across accepted revision correspondences. Two separate occurrences can have the same fingerprint. The ordered feature records keep both occurrences, including empty scenes, with their parser IDs and zero-based indices. Logical identity assignment belongs to a later milestone.

[![Normalization and fingerprints feed correspondence, and validated lineage records identity after decisions are resolved.](diagrams/semantic-identity-flow.svg)](diagrams/semantic-identity-flow.html)

## Normalization profiles

Both profiles convert CRLF and bare CR to LF, then apply Unicode NFC. **Strict** preserves case, punctuation, accents, and internal whitespace. Heading and cue boundaries are trimmed. Other text fields retain leading and trailing whitespace. Cue syntax and inline formatting are represented structurally when recognized.

**Tolerant** additionally collapses runs of Python Unicode whitespace to single ASCII spaces, trims boundaries, applies Unicode default `casefold()`, and reapplies NFC. It applies these transforms to spoken text as well as headings, actions, other element text, and cue names. It keeps punctuation, accents, node types, segment kinds, and meaningful sequence order. This profile uses Unicode default casing. For example, `I` and `i` fold to `i`, `İ` folds to `i` plus a combining dot, and `ı` stays dotless. It uses the running Python's Unicode tables, so comparisons involving newly assigned Unicode characters should use the same Python Unicode database.

| Field | Strict | Tolerant |
| --- | --- | --- |
| Scene heading | Normalized text | Whitespace and case folded |
| Scene position, parser IDs, spans, pages and boxes used as provenance | Excluded | Excluded |
| Derived location, interior/exterior, time of day | Feature evidence only | Feature evidence only |
| External scene number | Included, with null distinct from empty | Feature evidence only |
| Element type, document and element order, preamble, group and turn order, ordered segment kinds | Included | Included |
| Action, dialogue, parenthetical, transition, note, synopsis, shot and lyric text | Included | Whitespace and case folded |
| Section level and authored page-break number | Included | Included |
| Cue name and available modifiers | Name and ordered suffix spellings | Folded name or explicit alias and ordered canonical modifiers |
| Inline emphasis, underline and strike | Included as normalized runs | Style flags excluded |
| Document title, year, media type, ordered writers | Included | Excluded |
| Title page, including author-written source credit and extra fields | Included | Excluded |
| Ordered revision records and each revision's page-number set | Included | Excluded |
| Import metadata including provider/source, URL, input format and parser diagnostics | Excluded | Excluded |

The strict document title can come from a parser or its caller. For strict cross-format comparison, supply a common title or compare scene fingerprints. Strict title page presence is significant. Extra title-page entries are sorted by normalized key and value, preserving entries that normalize to the same key. Revision page numbers are sorted and deduplicated. The remaining content lists retain input order.

### Character cues and aliases

The cue reader extracts a final sequence of recognized parenthesized modifiers. Supported keys include `V.O.`, `O.S.`, `O.C.`, `CONT'D`, `CONTINUED`, `CONT.`, `OFF`, `FILTERED`, `PRELAP` and `ON RADIO`. Key recognition folds modifier case, periods, apostrophes, and whitespace. Unknown parentheticals such as `(YOUNG)` remain part of the name. `CharacterCueFeatures` retains the original cue, its folded base name, the ordered modifier keys, and the resolved alias key. A modifier discarded by an upstream parser is unavailable.

Tolerant aliases map explicit base names to base names using the tolerant name rules. Chains resolve to their terminal target. Empty names, conflicting normalized keys, and cycles raise `ValueError`. Passing a sequence of pairs allows conflict detection even when original keys repeat. An alias never changes a cue's modifier list.

### Dialogue and formatting

The ordered segments own dialogue content and segment formatting. When populated, they take precedence over the legacy line, parenthetical, and turn-level formatting summaries, including inconsistent summaries. With no segments, parentheticals precede spoken lines in their respective list order. Legacy aggregate spans are retained separately in strict mode when they carry style or conflicting content, since these spans have no segment boundaries.

A dual group preserves its boundary and turn order. Within a group the individual `dual` flags are redundant and differ across readers. Standalone dialogue retains its `dual` flag.

For action and segments, matching plain text or matching Fountain emphasis renderings are identified from the inline runs. Adjacent runs with equal styles merge before NFC normalization, so equivalent span splits produce the same content. Empty runs are discarded. If the available runs don't explain the stored text, strict retains both representations and tolerant retains the stored text. Formatting outside the AST and ambiguous formatting the parser never captured remain unavailable.

## Canonical JSON and fingerprints

`canonical_document_v2()` returns the exact JSON hashed by `fingerprint_document_v2()`. The envelope contains `normalization_version` and `fingerprint_version`, both currently `"1"`, plus the entity, profile, alias digest, and content. The alias digest is SHA-256 over the normalized, fully resolved alias map as compact sorted JSON. The envelope is compact UTF-8 JSON with sorted keys, literal Unicode, and non-finite numbers rejected. Hash domains are `document`, `scene`, `element`, `heading`, and `preamble`. Fingerprints are full SHA-256 hex digests. Store the version and configuration alongside a digest when comparing persisted results. Scene relocation leaves scene fingerprints intact. Reordering distinct scene payloads changes the document fingerprint. Swapping identical payloads is unobservable to a content hash.

From the repository root after installing RTFS:

```bash
.venv/bin/python - <<'PY'
from rtfs import parse_file_v2
from rtfs.core.identity import NormalizationConfig, extract_document_features, fingerprint_document_v2

document = parse_file_v2("tests/fixtures/identity/kettle.fountain", title="Kettle").document
print(fingerprint_document_v2(document))
config = NormalizationConfig("tolerant", aliases={"Robert": "Bob"})
features = extract_document_features(document, config=config)
for scene in features.scenes:
    print(scene.scene_index, scene.content_fingerprint, scene.character_frequencies)
PY
```

Authoring formats that preserve the same AST content can compare equal. The independent `kettle.fountain` and `kettle.fdx` fixtures match under both profiles, including strict bold action text, a numbered scene, a cue modifier, parenthetical, and dialogue. The guarantee applies to represented semantics. PDF layout inference and parser-specific omissions can produce legitimately different content. Canonical JSON can contain screenplay text and title-page contact details. Treat it as source content when storing or sharing it.

## Resource characteristics

Text normalization and tokenization scan text a constant number of times, apart from the standard Unicode algorithm's cost for pathological combining sequences. Inline runs are joined once per style group without repeated string concatenation. Canonical sorting has fixed-size object keys except for title-page extras and alias construction. Revision page sets and character frequency keys are sorted. A scene fingerprints its canonical payload and its top-level elements separately. Document extraction canonicalizes each AST node once, then serializes the resulting payloads at document, scene, and element scope. Each body subtree is hashed at most three times. Allocation is proportional to the canonical content and retained features. There are no cross-scene comparisons.

Local measurements on macOS arm64 with Python 3.14.10 used deterministic documents with four actions and four one-segment dialogue turns per scene, the tolerant profile, and construction outside the timed region. Values are median milliseconds per call from five batches of three calls.

| Scenes | Elements | Document fingerprint | Document feature extraction |
| ---: | ---: | ---: | ---: |
| 10 | 80 | 0.16 ms | 0.66 ms |
| 100 | 800 | 1.52 ms | 6.51 ms |
| 500 | 4,000 | 7.52 ms | 31.71 ms |

The foundation has no new dependencies and uses no AI services. Candidate generation, ambiguity handling, and lineage are outside 18A.

## Scene matching in Milestone 18B

`match_scenes()` accepts two native AST v2 documents. An occurrence on either side is confirmed, ambiguous, unmatched, or unresolved. Each confirmed match exposes the scene IDs and zero-based indices through its candidate, along with feature evidence, strict content change, absolute index shift, and relative-order change.

```python
from rtfs import parse_file_v2
from rtfs.core.identity import SceneMatchingConfig, match_scenes

base = parse_file_v2("tests/fixtures/identity/kettle.fountain").document
target = parse_file_v2("tests/fixtures/identity/kettle.fdx").document
result = match_scenes(base, target, config=SceneMatchingConfig())
for match in result.matches:
    print(match.base.index, match.target.index, match.candidate.method)
    print(match.candidate.score, match.strict_content_changed, match.relative_order_changed)
```

The example confirms `0 → 0` with method `exact_content`, score `1.0`, and both change flags false. To compare one document with multiple revisions, use `prepare_scene_matching()` and reuse its output. The matcher checks the cached fingerprint and normalization versions, tolerant configuration including aliases, and occurrence indices. Strict hashes always use the 18A strict policy.

### Evidence and scoring

Each signal uses multiset Dice, `2 × shared multiplicity / total multiplicity`. It measures normalized dialogue words, action words, heading words, or alias-resolved character cue frequencies. The context signal compares directional neighbor keys. These keys come from immediately adjacent scenes with informative tolerant fingerprints that occur exactly once in each document. Context is supporting evidence. The matcher never locks those anchors as correspondences merely because they are unique.

| Signal | Default weight |
| --- | ---: |
| Dialogue tokens | 0.30 |
| Action tokens | 0.25 |
| Heading tokens | 0.20 |
| Character frequencies | 0.15 |
| Neighbor context | 0.10 |

The result identifies both missing, both empty, one missing, one empty, and available evidence. If neither side has tokens for a signal, its score is undefined and its effective weight is zero. If one side has tokens, an empty or missing counterpart scores zero and retains its weight. Active weights are normalized to sum to one. A default eligible edge scores at least `0.70`, has at least two positively weighted signals scoring at least `0.30`, and shares at least three action or dialogue token occurrences from enabled body signals. Empty or heading-only scenes cannot qualify under those defaults. Scores rank evidence. They are uncalibrated.

External scene numbers contribute retrieval keys only. Swapping or reusing numbers gives no scoring advantage. A tolerant fingerprint opens an exact-content candidate and a strict fingerprint measures content changes on accepted scene pairs. A strict change can coexist with either exact tolerant content or relative-order change.

### Candidates and limits

Discovery first enumerates shared tolerant fingerprint postings. Each posting keeps all occurrences. Fuzzy retrieval then joins normalized headings, external numbers, character keys, and lexical tokens. A scene can be found far from its former position. Common fuzzy keys are omitted when either posting is too large. The report counts those keys. For omitted body-token postings between nonconfirmed occurrences, the engine checks whether other keys already covered the pairs, within the remaining posting-visit budget. When coverage is incomplete or unknown, those occurrences and their nonconfirmed competitors are unresolved. Confirmed matches use the admitted candidate evidence. Broad suppressed postings can hide competitors outside that graph.

| Limit | Default | Behavior at the limit |
| --- | ---: | --- |
| Scenes per document | 1,000 | Abstain for the document pair before feature extraction |
| Evidence characters per scene | 32,768 | Abstain before indexing or scoring, after 18A feature extraction |
| Combined fuzzy index memberships | 160,000 | Stop discovery and mark both documents unresolved |
| Fuzzy posting length per side | 24 | Omit the key and check for unresolved residual token competition |
| Posting pair visits | 100,000 | Stop discovery, including repeat visits to previously generated pairs |
| Distinct candidate pairs | 20,000 | Stop discovery and return unresolved occurrences |
| Retained candidate degree on either side | 12 | Prune by score and deterministic occurrence order. Pruned edges propagate uncertainty through their competing component. |
| Assignment work units | 5,000,000 | Leave components unresolved if optimization and edge exclusion cannot fit the budget |

Posting visits and distinct pairs are bounded before expansion. The report separates exact pairs, generated and scored pairs, retained candidates, assignment-eligible pairs, below-threshold scores, and actual degree pruning. Exact-content candidates below threshold may still describe an ambiguity. Global discovery stops without scoring the partial graph. The engine never turns a hard discovery or solver stop into a definite insertion or deletion.

### Assignment and abstention

The engine maximizes the sum of eligible edge weights across independent connected components. Missing and below-threshold edges are forbidden. Zero-weight dummy choices let scenes go unmatched, so adding a weak correspondence cannot win by cardinality alone. The implementation uses rectangular Hungarian assignment with the smaller side as rows, sparse edge lookup, and linear work vectors. No dense score matrix is allocated. Ties resolve deterministically during optimization.

For every selected edge, the engine recomputes the component optimum with that edge excluded. If the objective drops by at most the default `0.04` margin, all occurrences changed in that alternate solution are blocked from confirmation. Exact duplicate occurrences also need positively weighted neighbor agreement to be confirmed. Credible competing and insufficient-evidence edges between free occurrences are returned as ambiguous groups. If the budget cannot cover optimization and these exclusion checks, the component is unresolved. The solver does not use a heuristic fallback. The reported objective sums the provisional optimum over eligible, retained edges in solved components, before abstention.

Relative-order flags use inversions in the target sequence of accepted base-ordered matches. Both participants in an inversion are flagged. Beginning and middle insertions or deletions can shift absolute indices without introducing inversions. These flags describe observed relative order. Several author edit sequences could produce the same pair of snapshots.

### Development evaluation

Run `.venv/bin/python scripts/evaluate_scene_matching.py` from the repository root. The 24 independently labeled development cases include cross-format equivalence, edits, renumbering, duplicated content and numbers, empty scenes, weak evidence, and forced budget exhaustion. All cases matched their expected outcomes. The engine evaluated 62 candidates and confirmed all 39 gold correspondences with zero false confirmations. Precision, recall and F1 were each 1.00 on uniquely labeled pairs. Base match coverage was 39/41 after excluding ambiguous and budget-unresolved labels. Four cases exercised ambiguity, containing 13/13 correctly marked occurrences and zero extra ambiguous occurrences. Four more occurrences were unresolved in the budget fixture. Abstention was 17/100 across both sides. There were zero false relative-order flags among seven insertion or deletion shifts, and all ten labeled inversion participants were detected. These are development fixture results. They do not estimate accuracy on arbitrary screenplays.

### Matching performance

Run `.venv/bin/python scripts/evaluate_scene_matching.py --performance --repeats 5`. The benchmark uses deterministic synthetic documents on macOS arm64 with Python 3.14.10. Input construction is outside the timing. The nearest-rank p95 is the slowest of five calls. Traced Python peak allocation is sampled separately and excludes prebuilt input ASTs.

| Scenes per side | Mostly unchanged median / p95 ms | Edited median / p95 ms | Reordered median / p95 ms | Repeated median / p95 ms | Forced budget median / p95 ms |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 1.33 / 1.43 | 1.04 / 1.11 | 1.32 / 1.39 | 1.94 / 2.03 | 0.31 / 0.36 |
| 50 | 4.15 / 4.24 | 3.75 / 3.79 | 4.12 / 4.27 | 13.19 / 13.68 | 1.47 / 1.55 |
| 100 | 8.09 / 8.39 | 6.98 / 7.11 | 8.11 / 8.48 | 53.07 / 61.80 | 3.03 / 3.08 |
| 250 | 20.19 / 20.76 | 17.56 / 18.10 | 20.37 / 21.09 | 8.97 / 9.29 | 7.48 / 7.53 |
| 500 | 41.00 / 53.68 | 36.31 / 37.04 | 41.98 / 54.42 | 16.36 / 26.03 | 14.97 / 15.46 |
| 1,000 | 84.34 / 103.53 | 71.50 / 91.98 | 84.79 / 105.56 | 31.69 / 32.44 | 29.92 / 31.10 |

| Representative workload | Features ms | Discover ms | Score ms | Assign ms | Scored / retained / eligible | Max solver rows × columns | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Unchanged 1,000 | 53.22 | 5.99 | 17.18 | 3.27 | 1,000 / 1,000 / 1,000 | 1 × 2 | 10.06 |
| Edited 1,000 | 48.36 | 4.30 | 13.56 | 2.00 | 600 / 600 / 600 | 1 × 2 | 9.08 |
| Reordered 1,000 | 53.63 | 6.02 | 17.10 | 3.28 | 1,000 / 1,000 / 1,000 | 1 × 2 | 10.08 |
| Repeated 10 | 0.32 | 0.06 | 0.43 | 1.02 | 100 / 100 / 100 | 10 × 20 | 0.15 |
| Repeated 100 | 2.97 | 0.72 | 41.92 | 0.01 | 10,000 / 1,168 / 0 | None | 13.25 |
| Repeated 1,000 | 29.30 | 1.43 | 0.00 | 0.00 | 0 / 0 / 0 | None | 4.22 |
| Forced budget 1,000 | 29.08 | 0.00 | 0.00 | 0.00 | 0 / 0 / 0 | None | 3.03 |

Ten repeated scenes per side remained ambiguous. At 100 per side the retained degree limit prevented confirmation and left 200 unresolved. At 1,000 per side discovery stopped after 20,000 exact pairs, or after eight pairs under the forced budget, and left 2,000 unresolved before scoring.

Preparation is proportional to AST content and includes tolerant features and strict scene hashing. Let `K` be indexed keys, `P` stored posting memberships, `V` expanded pair visits, `E` scored candidates, and `C` the maximum token cardinality of one scene. Discovery uses `O(P + K log K + V)` work after feature extraction. Scoring costs `O(E × C)` in the worst case and edge retention costs `O(E log E)`. For an assignment component with smaller side `L` and larger side `R`, one rectangular solve costs `O(L² × (R + L))` work and `O(R + L)` auxiliary space beyond retained edges. Up to `L` exclusion solves increase worst-case component work to `O(L³ × (R + L))`, subject to the configured budget. Relative-order analysis scans accepted pairs after sorting by base index.

Matching may miss scenes whose distinctive evidence has been heavily rewritten, short scenes with only a heading, or competitors that share no admitted retrieval key. It does not recover an edit history, resolve element correspondence, or assign revision-stable identities.

## Element correspondence in Milestone 18C

`analyze_correspondence()` combines native AST v2 scene matching, top-level elements within confirmed scene pairs, nested dialogue, preamble, and adjacent transformation candidates. `match_elements()` also works on a caller-supplied scene pair. A result can be converted with `dataclasses.asdict()` for JSON serialization. The optional `scene_evidence` from a previous analysis carries the original 18B result. Reuse checks both ordered scene payload digests and the effective 18B configuration, then validates occurrence coverage and parser IDs. The digests include scene and element identifiers and provenance. Preamble and document-level metadata are outside this binding because 18B matches scene occurrences.

```python
from dataclasses import asdict
import json

from rtfs import parse_file_v2
from rtfs.core.identity import analyze_correspondence

base = parse_file_v2("tests/fixtures/identity/kettle.fountain").document
target = parse_file_v2("tests/fixtures/identity/kettle.fdx").document
result = analyze_correspondence(base, target)
scene = result.scene_elements[0]
for match in scene.elements.matches:
    print(match.base.path, match.target.path, match.similarity.method)
payload = json.dumps(asdict(result), ensure_ascii=False, allow_nan=False)
assert result == analyze_correspondence(base, target, scene_evidence=result.scene_evidence)
```

An occurrence carries document side, scene occurrence, parser-local ID where available, type, and a zero-based path. A preamble reference has `scene=None`. For example, `(3, 1, 0)` can identify the first segment of the second turn in the fourth scene element. Segments have structural paths and no fabricated IDs. A legacy dialogue without segments exposes the 18A virtual sequence with parentheticals first, followed by spoken lines. Ordered segments take precedence when present.

### Similarity, alignment, and order

18C derives strict and tolerant features from the 18A canonical objects. The element policy keeps AST variants separate, including line versus parenthetical, action versus shot, and ordinary versus dual dialogue.

| Family | Evidence |
| --- | --- |
| Action, transition, note, section, synopsis, shot, lyric | Normalized token multiset Dice. Level changes stay visible in strict section content. |
| Page break | An exact numbered break is informative. A changed number can match in an otherwise unique anchored slot. |
| Dialogue turn | Alias-resolved speaker equality is required. Score combines a 0.36 speaker term, 0.49 token Dice, 0.08 cue agreement, and 0.07 equal-position segment agreement. |
| Dual group | Speaker-frequency Dice at 0.55 and token Dice at 0.45. A retained exact turn can support correspondence when it accounts for at least half of the larger group. |
| Dialogue line or parenthetical | Token Dice within a confirmed turn. A single same-kind edit in a slot bounded on at least one side by an exact anchor can score 0.78. Spoken lines require token overlap in the slot. |

Informative exact content scores 1. Two tokenless equal elements create ambiguity evidence. A shared exact-anchor gap can add a small context contribution to a positive nonexact score. The default confirmation threshold is 0.70. Scores express heuristic evidence.

When the tolerant sequences are identical and all elements are uniquely fingerprinted and informative, the matcher pairs the equal positions directly. Otherwise a bounded longest common subsequence identifies a maximum set of ordered, unique exact anchors. The anchors supply context to the residual scorer. Type-compatible eligible edges compete in the existing global assignment solver with unmatched choices. Edge exclusion detects alternate assignments within 0.04 of the optimum by default. Indistinguishable duplicates remain ambiguous unless an anchor isolates a unique slot and the assignment is stable. Nested matching opens only after the parent is confirmed.

Content changes compare strict canonical fields without inline runs. Formatting changes compare retained style flags, their positions, and lengths independently. Missing parser formatting remains unavailable. Content, formatting, index shifts and relative-order inversions are separate flags. Inversions use accepted pairs only. Insertions and deletions that preserve relative order produce index shifts without inversion flags.

### Split and merge candidates

A split compares one base scene with two adjacent target scenes in document order. A merge reverses the roles. Search first considers a confirmed 18B match with one adjacent available fragment, then unanchored adjacent groups from unmatched or ambiguous scenes. Scene-budget-unresolved occurrences stay outside the search. The original 18B result is included in full, including its ambiguous and unresolved states.

The same element matcher aligns the singleton and concatenated fragment elements. Each matched occurrence contributes once. Base and target coverage divide the number of accepted element pairs by the number of original top-level elements on that side. Both must reach 0.65 by default. The longest increasing subsequence of target positions, divided by confirmed pairs, must reach 0.85. Each fragment needs two informative paired elements by default, including one exact fingerprint unique on both sides of that candidate. Informative elements for this test need at least four tokens and three distinct tokens. The reported score gives 0.40 to each side's coverage, 0.15 to ordered fraction, and 0.025 each to heading and character agreement. Unavailable character evidence contributes zero. The candidate retains its anchor, accepted pairs, unmatched content, and ambiguous occurrences from its element alignment.

Candidate conflict groups list result indices that share scene occurrences, including transitive conflicts. All transformations remain candidate evidence. Historical lineage and inheritance belong to 18D.

### Work limits and complexity

| Default limit | Scope |
| --- | --- |
| 256 top-level elements, turns, or segments | Per alignment scope. Transformation alignment may concatenate two admitted fragments. |
| 80,000 source nodes and inline runs, 8 million text characters | Shared preflight admission across both documents and all scopes. Prepared scene elements are cached. |
| 300,000 candidate pair evaluations | Shared across top-level, nested, preamble, and transformation matching. |
| 1 million alignment cells | Shared. The matrix is admitted before allocation. |
| 5 million assignment work units | Shared, including alternative checks through the 18B solver. |
| 50,000 nested scopes | Shared across parent matches. |
| 5,000 transformation probes, 150,000 transformation alignment cells, 64 output candidates | Shared across split and merge analysis. |

Incomplete scopes report unresolved occurrences. Oversized scopes return a capped prefix of unresolved references and the count of the remaining suffix. Diagnostics are deduplicated reason codes. Transformation completeness is reported separately from scene and element outcomes. Reuse validation hashes the scene input in a linear pass independently of alignment budgets.

Feature extraction is linear in retained payload size at fixed nesting depth, apart from normalization and serialization costs inherited from 18A. For scope sizes `n` and `m`, LCS over the exact-anchor subsequences uses at most `O(nm)` time and space. Residual scoring performs at most `nm` pair evaluations. Each cost depends on the compared token and segment feature sizes. Assignment uses the 18B sparse lookup and component bounds. The equal-sequence path skips LCS and assignment. Transformation enumeration walks scoped adjacent pairs lazily up to the probe cap, and coverage verification uses `O(k log k)` for the ordered fraction over `k` accepted element pairs. No all-document element Cartesian product is materialized.

Conservative thresholds can miss short fragments, rewritten speakers, nonadjacent fragments and transformations spanning more than two scenes. Source information the parsers discard cannot be recovered by correspondence.

### Element development evaluation

Run `.venv/bin/python scripts/evaluate_element_correspondence.py` from the repository root. Each element or segment unit is a pair of occurrence paths. Each transformation unit is a complete relationship between ordered scene occurrences. Partial group overlap receives no credit. The report includes precision, recall and F1 with explicit predicted and expected counts. Ambiguous and budget-unresolved occurrences are reported separately. The corpus is synthetic and estimates behavior on these fixtures.

All 43 scenarios passed. Element precision, recall, and F1 were 1.00 on 43 labeled pairs. Segment precision, recall, and F1 were 1.00 on 30 labeled pairs, with zero attribution and type errors. Base-side match coverage was 43/57. All six expected additions and four expected removals were recovered with zero extras. All 12 ambiguous element occurrences stayed open. Nine more occurrences were unresolved in budget fixtures. Abstention was 21/117 across both sides. There were zero false order flags across 36 labeled non-inversion pairs. All five split and four merge relationships were found with zero extras. The competing-split scenario retained both candidates in one conflict group.

### Element matching performance

Run `.venv/bin/python scripts/evaluate_element_correspondence.py --performance --repeats 20`. These local measurements used macOS arm64 and Python 3.14.10, one warmup and 20 measured calls per workload. Input construction was outside the timed interval. Nested and transformation intervals include their internal stages, so phase times can overlap. Peak traced Python allocation was sampled separately and excludes prebuilt inputs.

| Workload | Scenes × elements | Features ms | LCS ms | Assign ms | Nested ms | Transform ms | Total median / p95 ms | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Unchanged | 10 × 10 | 1.73 | 0.00 | 0.00 | 0.00 | 0.00 | 4.46 / 4.67 | 0.34 |
| Unchanged | 100 × 20 | 35.91 | 0.00 | 0.00 | 0.00 | 0.00 | 78.93 / 108.28 | 6.49 |
| Unchanged | 500 × 20 | 197.02 | 0.00 | 0.00 | 0.00 | 0.00 | 541.54 / 610.94 | 33.12 |
| Long scene | 1 × 240 | 4.02 | 0.00 | 0.00 | 0.00 | 0.00 | 8.21 / 8.40 | 0.79 |
| Repeated dialogue | 1 × 48 | 1.78 | 0.00 | 0.16 | 0.00 | 0.00 | 8.25 / 8.44 | 1.17 |
| Reordered | 10 × 20 | 3.44 | 0.31 | 0.70 | 0.00 | 0.00 | 12.72 / 13.04 | 0.65 |
| Nested dual dialogue | 10 × 10 | 14.83 | 0.00 | 0.00 | 2.30 | 0.00 | 25.12 / 26.07 | 2.52 |
| Splits and merges | 12 × 12 | 2.59 | 0.05 | 0.18 | 0.00 | 2.30 | 8.40 / 8.76 | 0.49 |
| Generic repeated content | 12 × 16 | 3.23 | 0.00 | 41.63 | 0.00 | 1.92 | 52.32 / 53.07 | 1.11 |
| Forced pair budget | 25 × 20 | 8.79 | 0.00 | 0.00 | 0.00 | 0.00 | 18.17 / 19.27 | 1.45 |

| Workload | Pair evaluations | Alignment cells | Assignment work units |
| --- | ---: | ---: | ---: |
| Unchanged 10 × 10 | 100 | 0 | 0 |
| Unchanged 100 × 20 | 2,000 | 0 | 0 |
| Unchanged 500 × 20 | 10,000 | 0 | 0 |
| Long scene 1 × 240 | 240 | 0 | 0 |
| Repeated dialogue 1 × 48 | 2,304 | 1 | 0 |
| Reordered 10 × 20 | 4,000 | 4,410 | 800 |
| Nested dual dialogue 10 × 10 | 700 | 0 | 0 |
| Splits and merges 12 × 12 | 1,296 | 676 | 192 |
| Generic repeated content 12 × 16 | 2,048 | 4 | 835,584 |
| Forced pair budget 25 × 20 | 0 | 0 | 0 |

The transformation workload returned eight candidates and the generic control returned zero. The 48-element duplicate group exceeded the assignment budget and reported 96 unresolved occurrences. The forced pair budget left 1,000 unresolved occurrences across confirmed scenes before pair scoring. These are structural budget outcomes rather than timing thresholds.

## Persistent identity and revision lineage in Milestone 18D

A caller creates a **lineage** by naming it and initializing a root native AST v2 document. A **revision** is a named node with one parent in that lineage. The portable snapshot holds a revision record and its ancestor chain. A **parser ID** addresses an occurrence in a particular AST. The **semantic fingerprint** summarizes represented content across formats. The **binding fingerprint** hashes the deterministic field serialization of the supplied AST, including parser IDs, source metadata and spans. It is sensitive to occurrence changes even when the semantic fingerprint agrees.

A **logical ID** belongs to an allocated node within the lineage. Supported node kinds are scene, preamble element, scene element, dual dialogue turn, and dialogue segment. An active binding connects the logical ID to a parser occurrence and its logical parent. Segment paths support both native segments and the documented 18A virtual legacy sequence. Preamble roots have no scene or logical parent. Every finalized snapshot covers every active occurrence exactly once. The ledger accounts for each allocated ID as active or tombstoned.

### Initialization and advancement

```python
from rtfs import parse_file_v2
from rtfs.core.identity import IdentityEngine, dump_identity_snapshot, load_identity_snapshot

draft_a = parse_file_v2("tests/fixtures/identity/kettle.fountain", title="Kettle").document
draft_b = parse_file_v2("tests/fixtures/identity/kettle.fdx", title="Kettle").document
engine = IdentityEngine()
root = engine.initialize(draft_a, lineage_id="kettle", revision_id="A")
update = engine.advance(draft_a, draft_b, base_snapshot=root, target_revision_id="B")
assert update.snapshot is not None
assert len(update.inherited) == len(root.bindings)
snapshot = load_identity_snapshot(dump_identity_snapshot(update.snapshot), draft_b)
assert snapshot.revision.parent_revision_id == "A"
```

Initialization validates the AST and allocates independently for each occurrence, including duplicates and empty scenes. Lineage and revision labels are 1–128 ASCII letters, digits, periods, underscores or hyphens and start with a letter or digit. Use distinct lineage labels for independent projects. Repeating initialization with the same label, exact AST, and policy replays the same root allocation.

Advancement validates the exact base binding and policy against the supplied document, computes 18C correspondence, then builds an inheritance plan. Accepted scene or element pairs retain their original IDs across edits and reorderings. Nested inheritance is scoped to accepted parents. Confirmed additions allocate, and confirmed deletions add tombstones. A tombstone retains the ID, last occurrence, last active revision, deletion revision and reason. Reappearing content receives a fresh allocation. Historical restoration would require a separate explicit policy.

The revision key is SHA-256 over a structured, versioned envelope containing lineage label, matching policy digest, parent revision key, revision label, exact binding and semantic fingerprints, and canonical explicit-decision digest. Each new ID uses a node-kind prefix and SHA-256 of an allocation envelope containing the revision key, kind and zero-based traversal ordinal. Traversal starts with preamble, followed by scenes and children in AST order. New allocation is separate from inheritance. Existing logical IDs are carried forward unchanged. Collision resistance plus validation of allocation slots prevents accidental ID reuse. Different children of the same parent have separate allocation namespaces, even when the caller uses the same revision label for different target ASTs in isolation.

A snapshot validates its own linear ancestry and rejects reuse of an ancestor label. Supply branch records via `known_revisions` to reject inconsistent labels across records the caller knows about. The supplied graph must share the snapshot root, have available parents and valid revision keys, and contain no cycles. Isolated snapshots cannot establish global label uniqueness. A tombstone is branch-local. Deletion in one child revision has no effect on a sibling. Comparing or reconciling divergent branches belongs to later work.

### Staged decisions

If ambiguity, incomplete search or a possible split/merge affects identity, advancement returns `snapshot=None` and explicit pending groups. It publishes no bindings, allocations, inheritance or tombstones for that revision. Pending groups carry actual base and target occurrence references, candidate pairs when available, or transformation indices. Proposals include heuristic evidence scores. The original 18C result and budget diagnostics are available alongside the pending groups.

Pass typed `IdentityDecision` objects back to `advance()` with the same input documents, parent snapshot and target label. Each decision includes the stage's `context_key`. It is bound to the parent snapshot checksum, target binding and revision label. For an ambiguous group with a known proposal:

```python
from rtfs.core.identity import IdentityDecision

# stage is the pending result from advance().
group = next(group for group in stage.pending if group.proposals)
proposal = group.proposals[0]
accept = IdentityDecision(
    kind="accept",
    context_key=stage.context_key,
    base=proposal.base,
    target=proposal.target,
)
```

Use `reject` to remove a proposed pair, `add` to confirm a pending target occurrence as new, and `delete` to confirm a pending base occurrence as deleted. Rejection alone leaves the occurrence pending. Acceptance validates that the pair is proposed at the correct scope and does not conflict with another decision. Missing or budget-unresolved proposals can be explicitly classified as additions or deletions. They are ineligible for arbitrary inheritance. Resolving a parent can expose child decisions on the next pass. Pass the complete accepted decision set again when adding more choices. Identical decision objects are deduplicated and decisions are canonically ordered. Replays against the same parent and target produce the same snapshot and records. Each replay recomputes correspondence from the supplied ASTs to keep caller-supplied scores out of identity decisions.

### Split and merge policy

An 18C candidate always requires an explicit `accept_transformation` or `reject_transformation` decision. Carry its candidate index and the revision context. For a split, optionally specify one valid target scene as `continuation`. For a merge, optionally specify one valid contributing base scene. With no continuation, all resulting scenes receive new IDs. Any displaced confirmed 18B anchor requires `replace_anchor=True`. Other rejected or pending scene evidence remains visible in the original correspondence result.

A lineage relationship records all source and target scene IDs and the selected continuation, if any. One continuation ID can be active at only one target occurrence. Retired source scene IDs become tombstones. Supported nonoverlapping element correspondences may reparent an inherited element under an explicitly accepted transformation. Child matching then proceeds under that confirmed element. Competing candidates sharing an occurrence cannot both be accepted. Other candidates stay pending until explicitly rejected. Split and merge evidence supports a caller decision about identity. It does not establish how an author made the edit.

### Snapshot schema and validation

Schema `"1"` records the lineage label, revision history and keys, strict semantic and exact binding fingerprints, normalization and fingerprint versions, alias digest, identity policy version, matching policy digest, active bindings, historical allocations, tombstones, accepted relationships, and checksum. A finalized snapshot contains a complete active mapping. Pending data belongs to staged results rather than the snapshot format. The snapshot stores occurrence references and hashes without a second screenplay copy. Revision records retain a digest of explicit decisions. Callers can archive the returned decision list if they need to inspect it later.

`dump_identity_snapshot()` produces sorted compact UTF-8-compatible JSON. `load_identity_snapshot()` checks byte and nesting limits, rejects duplicate keys and non-finite values, then parses strict typed records and checks the checksum and ledger. It validates allocation derivation, unique IDs, contiguous occurrence paths, nesting relationships, revision ancestry, tombstone lifetimes and transformation cardinality. Supply the AST to validate exact referenced occurrences and complete coverage. Equivalent reparses with changed parser IDs must be advanced as a new revision or supplied with their original exact base. There is no implicit rebinding. The checksum detects accidental corruption and has no signing or authenticity role.

Default limits allow **80,000 active occurrences**, **1,000 revisions**, **200,000 history allocations**, **64 MiB** each for serialized snapshots and hashed AST records, and **32 JSON nesting levels**. The default decision limit is **20,000** inputs per advancement. The existing scene, element and transformation budgets also apply. Inputs are indexed once per side per advancement. Binding input is hashed one AST element at a time. Work after matching is proportional to the occurrence count, pending evidence, lineage records and serialized bytes, with sorting for canonical JSON and explicit decisions. Finalization retains the allocation and deletion ledgers. Snapshots grow with historical edits, and portable serialization and validation revisit those retained records.

### Lineage development evaluation

Run `.venv/bin/python scripts/evaluate_identity_lineage.py`. A continuity unit is a base occurrence paired with a target occurrence that inherits its logical ID. Precision divides correctly inherited pairs by attempted inheritance. Recall uses independently labeled unique pairs. Pending coverage counts correctly staged occurrences across both sides. Separate checks inspect nested parent references, transitive continuity over a chain, accepted transformation outcomes, and stale snapshot rejection.

The 17 authored scenarios passed. All 40 expected inherited pairs were carried forward, with zero false inheritance, duplicate active IDs or deleted-ID reuse. Precision, recall and F1 were 1.00 on these fixtures. All four transitive identities and 33 checked parent links were consistent. All 12 expected pending occurrences remained staged. Both split decisions and both merge decisions produced their expected lineage relationships. Both stale snapshot attempts were rejected. These synthetic fixtures measure the implemented policy on the labeled input, including cases where abstention is expected.

The package uses no database or external service. Complete snapshot-history synchronization, explicit historical restoration, revision merge and executable patches are outside this milestone.

### Lineage performance

Run `.venv/bin/python scripts/evaluate_identity_lineage.py --performance --repeats 7`. Measurements used macOS arm64 and Python 3.14.10, with one warmup and seven measured runs per workload. Inputs are constructed outside the timed interval. History and branch times sum all advancements in the run. At seven samples the nearest-rank p95 is the maximum, so it is a limited tail observation. Peak traced Python allocation is measured separately with prebuilt inputs excluded.

| Workload | Init ms | Advance ms | Correspondence ms | Decisions ms | Materialize ms | Validate ms | Dump ms | Load ms | Total median / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 scenes / 100 elements | 1.50 | 7.47 | 4.50 | 0.30 | 0.90 | 1.13 | 0.71 | 1.49 | 12.46 / 12.60 |
| 100 scenes / 2,000 elements | 28.79 | 130.01 | 74.82 | 5.19 | 17.48 | 21.47 | 13.74 | 28.06 | 231.78 / 237.06 |
| 500 scenes / 10,000 elements | 162.91 | 734.20 | 410.08 | 27.37 | 97.41 | 112.67 | 73.66 | 147.72 | 1268.10 / 1290.15 |
| 10 advances | 1.54 | 75.89 | 45.55 | 2.95 | 9.42 | 1.17 | 0.77 | 1.58 | 81.28 / 92.66 |
| 24 insert/delete advances | 1.55 | 206.39 | 114.84 | 7.22 | 31.42 | 1.74 | 1.71 | 3.44 | 215.85 / 225.69 |
| Six sibling branches | 1.52 | 47.24 | 28.33 | 1.81 | 6.10 | 1.24 | 0.79 | 1.59 | 52.66 / 61.48 |
| Duplicate-heavy staged update | 0.43 | 30.91 | 29.19 | 1.28 | 0.00 | 0.34 | 0.18 | 0.38 | 32.26 / 32.72 |

The advance column includes correspondence, decisions and materialization. Validation is an independent round with the AST. Dump and load each include structural validation. The memory sample includes correspondence, snapshots and serialization allocations.

| Workload | Active nodes | Historical allocations | Tombstones | Snapshot bytes | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| 10 scenes / 100 elements | 110 | 110 | 0 | 51,010 | 1.12 |
| 100 scenes / 2,000 elements | 2,100 | 2,100 | 0 | 969,630 | 24.17 |
| 500 scenes / 10,000 elements | 10,500 | 10,500 | 0 | 4,866,530 | 110.24 |
| 10 advances | 110 | 110 | 0 | 54,548 | 1.27 |
| 24 insert/delete advances | 110 | 242 | 132 | 119,856 | 2.21 |
| Six sibling branches | 121 | 121 | 0 | 56,062 | 1.31 |
| Duplicate-heavy staged update | 25 | 25 | 0 | 12,428 | 0.67 |

The six-branch row describes the last sibling's snapshot. The duplicate-heavy row describes the unchanged parent snapshot and the advancement left 48 occurrences pending. The churn fixture retained 132 tombstones after 24 advances, while a ten-advance unchanged history retained the same 110 allocations it started with.

## Public integration in Milestone 18E

The 18A–18D algorithms are available through the [public Python SDK](guides/identity-sdk.md) and [identity CLI](guides/cli-and-mcp.md#semantic-identity-cli). The CLI retains staged resolution semantics and atomically publishes finalized snapshots. The [independent identity benchmark](identity-benchmark.md) documents the checksummed evaluation split, quality gate, observed failures, and measured long-chain growth.

## Semantic revision comparison

Milestone 19A builds descriptive native AST v2 revision reports on these correspondence and lineage contracts. Use validated endpoint snapshots to report retained logical identity and accepted structural changes. See the [semantic revision engine](semantic-revision.md).

The Milestone 19B compiler uses the same finalized snapshots and accepted split or merge ledger. Its patch digests and operation IDs do not change identity allocation. See the [versioned patch contract](semantic-revision.md#semantic-patch-compilation-milestone-19b).
