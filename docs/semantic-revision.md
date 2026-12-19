# Diff and patch

Compare two drafts by scene and speech, then turn the change into a patch that applies only to the exact draft it was made from.

```bash
rtfs revise diff draft-a.fountain draft-b.fountain
```

The sections below define the contract of the report, the [patch compiler](#semantic-patch-compilation-milestone-19b), [patch application](#semantic-patch-application-milestone-19c), and the [CLI, MCP, and HTTP surfaces](#revision-surfaces-milestone-19d). The Python API is `rtfs.core.revision`. It is versioned, but its stability guarantee comes with a later milestone (19F). A diff report describes changes. Only a compiled patch can be applied.

[![A revision pair uses correspondence or validated logical identities to produce a descriptive report.](diagrams/semantic-revision-flow.svg)](diagrams/semantic-revision-flow.html)

## Comparison modes

```python
from rtfs import parse_file_v2
from rtfs.core.revision import semantic_diff

before = parse_file_v2("benchmarks/revision/example-before.fountain", title="Gallery").document
after = parse_file_v2("benchmarks/revision/example-after.fountain", title="Gallery").document
result = semantic_diff(before, after)
print(result.model_dump_json(indent=2))
```

- **Correspondence** uses the Milestone 18 scene, element, nested dialogue, and transformation matchers. Occurrences have document-side addresses. Confirmed matches can carry similarity scores, which are uncalibrated. The diff-specific scene default weights stable action and heading more heavily so the first dialogue insertion or last dialogue removal can retain scene correspondence. It retains the existing matcher, ambiguity checks, minimum score, and support rules. The Milestone 18 defaults and snapshot policy are unchanged.
- **Identity** takes both `before_snapshot` and `after_snapshot`. Each snapshot must bind to its exact AST and satisfy the Milestone 18 version, structure, and checksum checks. The before history and ledgers must agree with the same revision or an ancestor prefix of the after snapshot. Comparison pairs retained logical IDs. Snapshot errors raise `SnapshotValidationError`. Incompatible history or identity transitions raise `LineageCompatibilityError`. The function performs no fallback matching, identity allocation, retirement, or snapshot advancement.

Both modes accept v2 documents directly. The type itself carries no parser-origin certificate. Callers who require native provenance can check `ParseResult.native_v2` when obtaining inputs. Source IDs alone cannot establish continuity.

## Report contract

`SemanticDiffResult.version` is `"1"`. Each change contains a deterministic report-local ID, operation kind, entity kind, endpoint references, evidence, and applicable values or field changes. The stable units of this version are `mode`, `status`, change and entity kinds, addresses, semantic values, evidence provenance, and summary counting rules. IDs identify records within a report generated from the same inputs and config. They are not persistent entity identities.

Occurrence addresses are zero-based and local to `before` or `after`. `scene_index` selects the scene and `path` selects the element, then a dual turn or dialogue segment where applicable. A null scene index with a nonempty path addresses preamble content. Removing the last path component locates the parent for nested nodes and scene elements. In identity mode references also carry the endpoint revision, logical IDs, and logical parent IDs when available. Identity-only matches never carry a synthesized similarity score.

Changes are emitted in deterministic passes for document metadata, lineage events, removals, additions, and matched nodes from deepest children toward parents. Within a pass, the underlying traversal or correspondence order is preserved. JSON serialization repeats byte-for-byte for equivalent repeated inputs under the same version and config. Reports contain no timestamps or timings.

## Semantic fields

| Entity | Compared fields |
| --- | --- |
| Document | Title, year, media type, ordered writers, title-page fields and sorted extras, ordered revisions. Revision page numbers are compared as sorted sets. |
| Scene | Heading, external scene number, interior/exterior, location, time of day, and confirmed descendant changes. A heading and its derived field changes appear on one modified scene record. |
| Action, transition, shot, section, synopsis, note, lyric, page break | Represented text, equivalent inline style runs, section level, or explicit page-break number where those fields exist. |
| Dialogue and dual dialogue | Literal cue, recognized modifiers, standalone dual flag, legacy formatting, ordered segment text and formatting, and nested turn or segment changes. |
| Preamble | Elements and their descendants use the same comparison rules and carry preamble addresses. |

Document source URL, provenance source and format, AST parser IDs, scene ordinals, source spans, and PDF coordinates are ignored. A title-page `source` is editorial metadata and stays in the semantic comparison. Canonical metadata and inline formatting reuse the production Milestone 18 helpers. The native round-trip benchmark keeps its existing scoring rules.

Text is normalized to NFC and LF. Headings also trim their outer whitespace. Case, internal whitespace, punctuation, and accent edits remain visible. A field's `tolerant_equivalent` indicates whether the existing case-fold and whitespace normalization equates both string values. It never suppresses the strict field change. Aliases can help match a dialogue and set `speaker_key_agrees`, but the report preserves the literal cue and any separate modifier change. The speaker flag reports key agreement, not proof of persistent speaker identity. In identity mode with a different or unavailable alias configuration it is null.

Adjacent runs with the same inline style are compared as a single run. Fountain markup and equivalent rendered inline spans compare alike when the canonical parser representation agrees. A style-only edit is a formatting field change.

### Legacy dialogue and order

Explicit `DialogueSegment` records own their text, type, order, and formatting. Legacy dialogue with only `parentheticals` and `lines` uses the existing Milestone 18 flattened address convention for lookup. Diff compares order inside each kind when either side uses the legacy form. It never asserts an interleaving change from the virtual address order. Mixed representations with paired segments emit `legacy_order_unavailable` to identify the missing detail.

Order changes are inversions among confirmed siblings, using the same relative-order rule as 18B and 18C. Both members of an inversion can count. Insertions and deletions alone do not cause shifts to count as moves. Identical text in another parent does not establish reparenting. Reparenting requires a retained logical ID and validated split or merge lineage across the parent change.

## Structural evidence and completeness

Correspondence reports list proposed split and merge candidates with endpoint addresses, coverage, ordering, and similarity evidence. `conflicts` groups competing candidate indices. The engine withholds authoritative changes in affected candidate scenes. Other confirmed scopes still report their changes.

Identity-backed structural records preserve the ledger's accepted relationship, its decision candidate index, participating logical IDs, continuation ID, and scene IDs allocated or retired by that event. A comparison across multiple revisions may include a relationship whose intermediate scene is absent from either endpoint. Its ledger IDs remain available while its endpoint occurrence list may be empty. For a split or merge, scene creation or retirement represented by the relationship is counted there. Retained child reparenting may appear separately and does not by itself emit a modified parent record.

- `complete` means the report has no blocking correspondence uncertainty or omitted semantic change records under its configured policy.
- `partial` returns confirmed work alongside unresolved scopes or omitted changes.
- `unresolved` means uncertainty blocked comparisons and there were no confirmed comparable entities below the document or change records to report.

Budget exhaustion and ambiguous occurrences are explicit. The engine cannot resolve an uncertain parent by treating its children as authoritative additions or removals. Lower-level matching governs what is confirmed. A pair that falls below correspondence thresholds may appear as separate unmatched entities, even when a human reader would see continuity. Supply validated snapshots when that continuity has been established. Missing text detail or unchanged pair detail leaves the underlying classification intact.

Summary counts are keyed by `entity.kind`, for example `scene.modified`. The `dialogue`, `formatting`, and `metadata` counters overlap these counts. A dialogue with three modified segments counts as one modified dialogue and three modified segments. Added and removed subtrees are reported at the first added or removed ancestor. A scene can be both modified and reordered. `change_records` includes omitted records. `unchanged` counts confirmed unchanged entities by kind. Set `include_unchanged=True` for bounded occurrence-pair detail.

## Text details and limits

String field changes can contain insertion, deletion, and replacement details. Offsets are half-open Unicode **code-point** ranges in the normalized field strings given by `FieldChange.before` and `FieldChange.after`. They are independent before and after coordinate spaces and do not index the source file. Insertions and deletions have one empty range. Equal context is implicit in the full field values.

`SemanticDiffConfig` accepts the Milestone 18 matching, transformation, and snapshot budgets. In addition, the defaults cap both text alignment inputs at 4,096 code points and cumulative length-product work at 1,000,000. Disable alignment with `text_details=False`. Oversized or over-budget fields retain the semantic change and get `text_detail="omitted"` with a report diagnostic. The default report caps retained changes at 25,000 records and 32 MiB of compact UTF-8 change records, uncertainty and optional unchanged pairs at 10,000 each, and diagnostics at 100. Record budgets preserve summary counts and flag omitted detail. The change byte budget does not include summaries, candidates, uncertainty, or optional unchanged records.

## Fountain example

The [before draft](../benchmarks/revision/example-before.fountain) contains a hall, kitchen, and theater. In the [after draft](../benchmarks/revision/example-after.fountain) the kitchen precedes the hall, the kettle action and Alice's dialogue change, and Bob gets a new turn. The theater and garden form an unaccepted split candidate. Running the example at the top yields the following excerpt of the serialized report.

```json
{
  "version": "1",
  "mode": "correspondence",
  "status": "partial",
  "summary": {
    "counts": {
      "dialogue": 1,
      "dialogue_segment.modified": 1,
      "scene.modified": 1,
      "scene.reordered": 2,
      "scene_element.added": 1,
      "scene_element.modified": 2
    },
    "change_records": 7
  }
}
```

Alice's changed segment is addressed at scene 1 before and scene 0 after. Its first text detail is an insertion immediately before the period.

```json
{
  "id": "change-000002",
  "kind": "modified",
  "entity": "dialogue_segment",
  "evidence": "correspondence",
  "score": 0.9230769230769231,
  "before": [
    {
      "scene_index": 1,
      "path": [
        2,
        0
      ]
    }
  ],
  "after": [
    {
      "scene_index": 0,
      "path": [
        2,
        0
      ]
    }
  ],
  "fields": [
    {
      "field": "text",
      "before": "Carry the silver lantern quietly upstairs.",
      "after": "Carry the silver lantern quietly upstairs now.",
      "category": "content",
      "tolerant_equivalent": false,
      "text_changes": [
        {
          "kind": "insert",
          "before_range": [
            41,
            41
          ],
          "after_range": [
            41,
            45
          ],
          "before": "",
          "after": " now"
        }
      ],
      "text_detail": "available"
    }
  ]
}
```

The split candidate refers to before scene index `2` and after indices `2` and `3`. When those same kinds of transitions are accepted by the lineage engine, the development split case records one `scene.split` and two `scene_element.reparented` events. The reverse case records one `scene.merge` and two reparentings.

## Development evaluation

Run `.venv/bin/python scripts/evaluate_semantic_revision.py`. [Scenario labels](../benchmarks/revision/scenarios.py) specify the expected change kind, occurrence addresses, field names and field values independently of the diff engine. Fixtures cover equivalent and provenance-only inputs, nested dialogue, ordering, budgets, verified history, candidate structures and accepted transformations. The existing parser and identity baselines are separate. A permanent revision quality gate belongs to 19F.

The initial run evaluated 63 synthetic scenarios. It found 88 of 88 expected change records with zero false positives. Precision, recall, and F1 were all 1.00. The independent denominators below count labeled units, not screenplay files. These results describe the development corpus.

| Unit | Expected | Predicted | TP / FP / FN |
| --- | ---: | ---: | ---: |
| Changes | 88 | 88 | 88 / 0 / 0 |
| Association | 88 | 88 | 88 / 0 / 0 |
| Fields | 28 | 28 | 28 / 0 / 0 |
| Values | 28 | 28 | 28 / 0 / 0 |
| Ordering | 12 | 12 | 12 / 0 / 0 |
| Nested | 8 | 8 | 8 / 0 / 0 |
| Structure | 2 | 2 | 2 / 0 / 0 |
| Status | 63 | 63 | 63 / 0 / 0 |
| Summary | 62 | 62 | 62 / 0 / 0 |

No category failed. All eight monitored integrity counters were zero: ambiguous authoritative changes, provenance-only records, false moves from insertion or deletion, document mutations, snapshot mutations, accepted invalid snapshots, nondeterministic serialization, and duplicate change IDs.

## Performance

Run `.venv/bin/python scripts/benchmark_semantic_revision.py --repeats 20`. The measurements below used a MacBook Pro with Apple M5 Pro and 24 GB RAM, macOS 26.6 arm64, and Python 3.14.10. Each workload had one warmup and 20 timed runs using `perf_counter`. The p95 uses the nearest rank. Input construction and snapshot advancement ran outside the timer. Peak traced Python memory came from a separate run. Text time includes field-detail creation. Total latency includes final JSON serialization. The table reports per-phase medians, so they need not sum to the total median.

| Workload | Evidence median (ms) | Materialization median (ms) | Text field median (ms) | Total median / p95 (ms) | Peak MiB | Records | JSON bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 scenes / 100 elements / 0 edits per scene | 4.66 | 0.27 | 0.00 | 4.94 / 5.08 | 0.33 | 0 | 492 |
| 100 scenes / 2000 elements / 0 edits per scene | 79.96 | 4.96 | 0.00 | 85.08 / 97.60 | 6.47 | 0 | 494 |
| 500 scenes / 10000 elements / 1 edits per scene | 669.32 | 30.70 | 7.25 | 708.66 / 728.04 | 33.22 | 1,000 | 873,480 |
| 100 scenes / 2000 elements / 20 edits per scene | 128.64 | 15.57 | 10.37 | 157.18 / 167.38 | 14.95 | 2,100 | 1,933,903 |
| Reversed scene order | 83.68 | 5.33 | 0.00 | 89.32 / 100.03 | 6.48 | 100 | 53,384 |
| Metadata-only | 81.87 | 5.01 | 0.03 | 86.98 / 104.96 | 6.57 | 1 | 1,652 |
| Forced scene candidate budget | 23.94 | 0.06 | 0.00 | 24.05 / 24.65 | 2.48 | 0 | 27,983 |
| ambiguous repeated scenes | 0.61 | 0.02 | 0.00 | 0.63 / 0.68 | 0.04 | 0 | 1,061 |
| accepted split | 0.25 | 0.05 | 0.00 | 0.30 / 0.42 | 0.05 | 3 | 3,526 |
| accepted merge | 0.26 | 0.05 | 0.00 | 0.31 / 0.42 | 0.05 | 3 | 3,527 |
| long Unicode text alignment fallback | 0.02 | 0.06 | 0.05 | 0.17 / 0.18 | 0.11 | 1 | 41,390 |
| Repeated dialogue | 32.31 | 0.05 | 0.00 | 32.74 / 33.34 | 1.91 | 0 | 206,764 |

The forced candidate budget left 200 unresolved occurrences and emitted no change records. Repeated scenes and repeated dialogue exposed four and 48 ambiguous occurrences respectively, with no authoritative changes. The 500-scene, heavily edited, and large-field workloads omitted text alignment for 124, 1,591, and one changed field respectively. They preserved every semantic change record. CI has no machine-specific latency threshold.

## Semantic patch compilation (Milestone 19B)

`rtfs.core.revision.compile_semantic_patch()` turns an exact pair of native AST v2 drafts and finalized identity snapshots into typed change intentions. The [patch schema](schema.semantic-patch.v1.json) covers the version-1 wire structure. Static validation proves the representation, operation graph, and optionally the supplied endpoint bindings. It does not prove successful application. [Milestone 19C](#semantic-patch-application-milestone-19c) enforces runtime preconditions in a transaction.

### Reproduction contract

A successful future application must reproduce the patch's strict semantic projection and target logical identity tree. This is stronger than tolerant equivalence. Parser provenance and full Pydantic object equality are outside the contract. Parser IDs, source offsets, PDF coordinates, source URL, source format, and positional scene ordinals are not operation payloads. Source mappings will need a separate application policy.

The projection preserves the fields in the [semantic fields table](#semantic-fields), including derived scene location, interior/exterior and time of day, explicit scene numbers, cue and modifier notation, styled runs, legacy dialogue formatting, and ordered children. Patch projection additionally distinguishes explicit ordered segments from legacy parenthetical and line lists; it preserves the legacy representation without claiming cross-kind source order. A turn's dual flag inside a group is redundant. Title-page metadata and revision lists use the existing strict canonical policy, including normalized, sorted extras and sorted unique revision page numbers. NFC and LF normalize textual equivalence and headings trim outer whitespace. Literal case, accents, punctuation, internal spacing, explicit nulls, empty strings and empty lists remain visible. Unrepresentable title-page key collisions after normalization cause compilation to fail.

Patch semantic digests are separately domain-versioned. They hash the metadata digest and canonical preorder of node kind, subtype, sibling index, and typed shallow value digest. This covers patch-critical fields omitted from the historical semantic fingerprint. Endpoint logical identity declarations track each ID, kind, parent and position independently. Existing fingerprint and snapshot contracts are unchanged.

### Envelope, ordering and preconditions

The envelope records the patch, operation, AST, normalization, fingerprint, identity and compilation-policy versions. It holds the source and target revision keys, exact AST binding digests, snapshot checksums, semantic digests, and logical identity trees. Endpoints retain digests and structure. Only touched entities contribute semantic payloads. Patch policy 1 supports the same revision or a direct descendant. It requires both snapshots and rejects correspondence-only reports, unrelated histories, revisions with pending decisions, and multi-hop requests.

| Operation | Intent and payload |
| --- | --- |
| `insert` | Insert a complete newly allocated subtree at the beginning of a collection or after a logical sibling. Descendant IDs and payloads are included once. |
| `remove` | Remove a complete retired subtree. Preserve its before payload and previous anchor for future inversion. |
| `replace` | Replace a changed entity's shallow typed semantic value, including document metadata, cues, formatting, and element-specific fields. Descendants remain independently addressed. |
| `order` | Set one sibling collection's order. Preserve the original sibling list and declare the target sibling list. This is also the final scene-order step after a structural event. |
| `transform` | Replace the participating scene subtrees as one atomic intent using an accepted split or merge relationship. Preserve the continuation, every allocated and retired member, and the before and after descendant ownership. |

Operation discriminants and semantic value types are closed unions. Replacements carry typed previous and next values and use no attribute paths. Unsupported values, types, unknown fields, and overlapping operation ownership are rejected. Within matched subtrees, the compiler updates only changed shallow values. Within a transform, the composite owns all participant writes; retained descendants can change parents only inside the accepted relationship.

Patch-wide preconditions refer to the exact original source. Each operation's `source-and-ordered-intermediate` contract checks its before value, kind, original parent and sibling context against that source. Runtime checks of destination parents, live sibling anchors, insertion nonexistence, and surviving membership apply to the intermediate state. Insertions use a predecessor in target order or a start anchor. New predecessors are inserted earlier, and removed predecessors are never selected as target anchors. Removals keep their original anchors as evidence. Transforms place their target roots in an intermediate scene collection; an explicit final order operation places them at their target positions. Child order moves with its parent unless the child collection itself changes.

Policy 1 emits transforms in ledger order, metadata and source operations in source preorder, inserts in target preorder, and order steps in canonical collection order. A single dependency edge to the previous operation makes every prerequisite transitive. Static validation rejects duplicate IDs, cycles, missing or extraneous dependencies, unsupported cross-parent moves, conflicting ownership, and incomplete coverage of the declared endpoint differences.

### Serialization and validation

The compiler reuses snapshot validation and revision ancestry checks. It obtains payloads from the bound documents and logical ownership from the snapshots. When a descriptive diff is supplied, both its mode and completeness must be suitable and its full result must equal a fresh comparison under the supplied `diff_config`. Omitted optional text alignment is compatible with compilation. The compiler obtains exact shallow values instead of relying on text alignment snippets.

`dump_semantic_patch` emits compact UTF-8 JSON with sorted object keys and canonical operation order. Each operation ID is SHA-256 over a domain separator and its canonical record without the ID and dependencies. IDs are patch-local references; dependency IDs do not enter that hash. The patch ID hashes a separate domain, the full header, and the ordered operation ID and dependency pairs. Checksums and hashes bind content and detect corruption. They provide no authentication. The patch carries no literal machine path or timestamp; exact snapshot hashes can still vary when provenance changes.

`load_semantic_patch` rejects duplicate JSON keys, unsupported versions and discriminants, non-finite values, malformed semantic payloads, invalid dependencies and digest mismatches. `validate_semantic_patch` checks the typed structure, canonical plan against declared endpoint trees and digests, and binding proofs if both documents and both snapshots are supplied. Structural validation alone cannot certify that a claimed split or merge was accepted. Binding validation checks that claim against the finalized target ledger.

Default `PatchLimits` allow 64 MiB of serialized JSON, 80,000 nodes per endpoint, 40,000 operations and dependency edges each, 16 MiB per operation, 2,000,000 code points per string, and 32 levels of JSON nesting. Total bytes, per-operation bytes, bounded identity indexes and single-pass graph construction cap work without truncating operations. Existing non-node snapshot limits still apply.

The model retains before values, previous anchors, ordering context, removed payloads and split or merge allocations and retirements. Historical reconstruction and a new compensating revision have different identity semantics. A later undo contract must respect the existing tombstone policy.

### Generated Fountain example

The [source draft](../benchmarks/patch/example-before.fountain) and [target draft](../benchmarks/patch/example-after.fountain) produce the [complete canonical JSON patch](../benchmarks/patch/example-patch.json). Its header binds revision `A` to direct descendant `B` in lineage `gallery`. It replaces the kettle action, inserts Bob's dialogue and segment at a logical sibling anchor, then sets the reversed scene order. The insert depends on the replace and the order depends on the insert. The full JSON contains the expected target semantic digest and logical identity tree.

```python
from pathlib import Path

from rtfs import parse_file_v2
from rtfs.core.revision import (
    SemanticDiffConfig,
    compile_semantic_patch,
    dump_semantic_patch,
    load_semantic_patch,
    validate_semantic_patch,
)
from rtfs.identity import IdentityEngine, LineageConfig

example = Path("benchmarks/patch")
a = parse_file_v2(example / "example-before.fountain", title="Gallery").document
b = parse_file_v2(example / "example-after.fountain", title="Gallery").document
for document in (a, b):
    document.metadata.url = ""  # Keep this example's exact binding portable across checkouts.

engine = IdentityEngine(LineageConfig(scene=SemanticDiffConfig().scene))
source = engine.initialize(a, lineage_id="gallery", revision_id="A")
target = engine.advance(a, b, base_snapshot=source, target_revision_id="B").snapshot
assert target is not None
patch = compile_semantic_patch(a, b, before_snapshot=source, after_snapshot=target)
validate_semantic_patch(
    patch,
    before_document=a,
    after_document=b,
    before_snapshot=source,
    after_snapshot=target,
)
assert load_semantic_patch(dump_semantic_patch(patch)) == patch
```

### Patch development evaluation

Run `.venv/bin/python scripts/evaluate_semantic_patch.py`. The [manually authored intent table](../benchmarks/patch/expected.json) extends the screenplay inputs from 19A with explicit operation or rejection expectations. It uses the independently labeled locations and values to check association and payloads. The negative controls corrupt serialized fields, splice dependency cycles or supply incomplete reports. The evaluator never applies the patch.

The local run observed 52 expected and 52 predicted operation intents across 74 cases. Precision, recall and F1 were 1.00. All 57 applicable scenario checks passed for target identity, payload, preconditions, dependencies and exact JSON round-trip. All 17 expected rejections passed. All monitored integrity violations were zero.

### Patch performance

Run `.venv/bin/python scripts/benchmark_semantic_patch.py --repeats 20`. Measurements used a MacBook Pro with Apple M5 Pro and 24 GB RAM, macOS 26.6 arm64, and Python 3.14.10. Each workload had one warmup, 20 timed runs using `perf_counter`, and a separate `tracemalloc` run. The p95 uses nearest rank. AST construction and identity advancement ran outside the timer. The compiler column includes rereading the supplied diff from the exact endpoints and checking the resulting patch. Total timing also includes the initial diff, standalone validation, serialization, and loading. Rejection rows describe fail-closed cost.

| Workload | Compile median / p95 (ms) | Total median / p95 (ms) | Peak MiB | Operations / edges | JSON bytes | Outcome |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 10 scenes / 100 elements / 1 edit(s) per scene | 9.61 / 9.87 | 18.74 / 18.97 | 1.59 | 10 / 9 | 74,752 | compiled |
| 100 scenes / 2000 elements / 1 edit(s) per scene | 178.60 / 199.85 | 360.01 / 366.34 | 25.92 | 100 / 99 | 1,357,602 | compiled |
| 500 scenes / 10000 elements / 1 edit(s) per scene | 1051.02 / 1062.45 | 2059.65 / 2086.43 | 117.07 | 500 / 499 | 6,786,802 | compiled |
| 100 scenes / 2000 elements / 20 edit(s) per scene | 316.92 / 325.18 | 730.27 / 747.10 | 57.46 | 2,000 / 1,999 | 2,759,962 | compiled |
| Large scene reversal | 201.75 / 213.30 | 365.89 / 379.27 | 26.25 | 1 / 0 | 1,299,050 | compiled |
| Large subtree insertion and removal | 12.31 / 12.88 | 30.15 / 30.86 | 2.59 | 2 / 1 | 147,197 | compiled |
| Large dialogue payload | 2.22 / 2.39 | 5.15 / 5.47 | 0.42 | 1 / 0 | 57,212 | compiled |
| Forced operation limit | 0.85 / 1.07 | 1.21 / 1.43 | 0.15 | 0 / 0 | 0 | resource_limit |
| Repeated unresolved scenes | 0.00 / 0.00 | 0.66 / 0.72 | 0.04 | 0 / 0 | 0 | snapshots_required |
| accepted split | 1.21 / 1.25 | 2.98 / 3.14 | 0.30 | 2 / 1 | 12,815 | compiled |
| accepted merge | 1.23 / 1.26 | 2.99 / 3.19 | 0.30 | 2 / 1 | 12,815 | compiled |

For the 500-scene workload, median and p95 phase times were measured separately. The binding and precondition phase includes validation of both snapshots and construction of both endpoint indexes. Planning includes canonical ordering and creation of anchor and ownership facts. The load and encoding rows exclude their validation time.

| Phase | Median (ms) | p95 (ms) |
| --- | ---: | ---: |
| Initial semantic diff | 367.18 | 372.44 |
| Endpoint binding and precondition construction | 443.67 | 447.26 |
| Supplied diff recheck | 383.15 | 394.07 |
| Operation planning and ordering | 27.62 | 29.19 |
| Standalone static validation | 144.87 | 147.16 |
| Canonical JSON encoding | 25.96 | 27.89 |
| Strict JSON decoding | 117.82 | 119.51 |

The benchmark JSON includes phase results for every workload. CI uses no machine-specific latency threshold.

## Semantic patch application (Milestone 19C)

`rtfs.core.revision.apply_semantic_patch(patch, document, snapshot=...)` applies a patch to its source revision. It returns a `PatchApplyResult` or raises an error; it never returns a partial result and never mutates the patch, document or snapshot.

```python
from rtfs.core.revision import PatchApplyError, apply_semantic_patch

try:
    result = apply_semantic_patch(patch, a, snapshot=source)
except PatchApplyError as error:
    for conflict in error.conflicts:
        print(conflict.code, conflict.logical_id, conflict.message)
else:
    assert result.status == "applied"
    revised = result.document  # ScriptDocumentV2 equivalent to `b`
```

### Steps

1. **Static validation.** The patch must pass `validate_semantic_patch` under the supplied `PatchLimits`. The snapshot must validate against the document. Failures raise `PatchValidationError`.
2. **Source binding.** The snapshot's lineage and the document's projected endpoint are compared with the patch header. An exact match with the target endpoint returns status `already_applied` and the input document unchanged, so re-applying a patch is idempotent. Anything other than an exact match with the source endpoint raises `PatchApplyError` with code `source_mismatch`.
3. **Ordered execution.** Operations run in their dependency order against a private intermediate state. Each operation checks its `source-and-ordered-intermediate` preconditions before it writes: live node kind, subtype, parent and value digest, insertion parents, live sibling anchors, absent inserted identities, and the exact membership of removed, transformed and reordered collections. A failed check raises code `conflict` with the operation ID.
4. **Postcondition.** The intermediate logical identity tree, metadata digest and patch semantic digest must equal the target endpoint. Otherwise the error code is `postcondition_failed`.
5. **Materialization.** The state is rebuilt as a `ScriptDocumentV2`. The result must pass `validate_ast_v2`, and every node and the metadata must project back to the target digests. Otherwise the error code is `unrepresentable`.

### Conflicts

`PatchApplyError.conflicts` is a tuple of `PatchConflict` records with a `code`, a `message`, and, where known, the `operation_id` and `logical_id`. A `source_mismatch` compares the supplied revision with the patch source node by node:

| Code | Meaning |
| --- | --- |
| `lineage_mismatch` | The snapshot belongs to another lineage. |
| `metadata_mismatch` | Document metadata differs. |
| `missing_node` | A source identity is absent. |
| `unexpected_node` | The revision has an identity the source does not. |
| `type_mismatch` | Node kind or subtype differs. |
| `moved_node` | Node parent or sibling position differs. |
| `value_mismatch` | Node value differs. |
| `revision_mismatch` | The revision is semantically equal to the source but is not the exact bound revision. |

Operation conflicts reuse these codes, plus `anchor_missing` and `membership_mismatch`. Policy 1 requires the exact source, so operation conflicts indicate a patch whose operations disagree with its own endpoints. They are a defense in depth rather than a merge mechanism. Applying a patch to a drifted revision is refused instead of rebased.

### Result document

The result reproduces the target's strict semantic projection and logical identity tree. It does not reproduce parser provenance:

- Retained nodes keep their AST `id`. Inserted nodes receive deterministic IDs of the form `rtfs-<logical identity digest prefix>`, extended on collision.
- Source spans, PDF coordinates and other positional provenance are dropped, because they describe the source text, not the revised document.
- Scene numbers are renumbered by position. Metadata `source`, `format` and `url` are copied from the input document.
- Ordered dialogue also fills the legacy `parentheticals` and `lines` summaries. Dual-dialogue turns are marked `dual`.
- Legacy dialogue cannot place a parenthetical after a line or hold styled segments; such a target raises `unrepresentable`.

`PatchApplyResult.nodes` is the target logical identity tree, and `element_ids` maps each logical identity to the AST `id` it received. The result does not include an identity snapshot. To continue the lineage, advance the identity engine from the source snapshot to the result document.

## Revision surfaces (Milestone 19D)

`rtfs.core.revision.pipeline` connects diff, identity, compile and apply for serialized artifacts. It accepts AST v2 JSON documents, identity snapshots and semantic patches as strings, bytes or decoded JSON objects, and returns JSON-ready dictionaries. The CLI, MCP server and HTTP API all call it, so they share validation, limits and error reporting. Inputs are capped at 16 MiB each before the existing snapshot and patch limits apply.

| Step | Pipeline | CLI | MCP tool | HTTP |
| --- | --- | --- | --- | --- |
| Diff | `diff` | `rtfs revise diff` | `diff_v2` | `POST /v2/diff` |
| Start lineage | `init_identity` | `rtfs identity init` | `identity_init_v2` | `POST /v2/identity/init` |
| Advance lineage | `advance_identity` | `rtfs identity advance` | `identity_advance_v2` | `POST /v2/identity/advance` |
| Compile patch | `compile_patch` | `rtfs revise compile` | `compile_patch_v2` | `POST /v2/patch` |
| Apply patch | `apply_patch` | `rtfs revise apply` | `apply_patch_v2` | `POST /v2/patch/apply` |

The pipeline's identity engine uses the same tolerant matching configuration as the CLI without `--aliases`, so snapshots move between surfaces. A snapshot still binds one exact document. Pass the AST v2 JSON it was created for rather than re-parsing the source text.

`error_payload` maps every failure to a `status`: `invalid_input`, `invalid_snapshot`, `invalid_patch`, `conflict` (with `conflicts`) or `export_loss` (with `losses`), plus the underlying `code` and message. The CLI turns statuses into exit codes 2, 4, 2, 6 and 7. MCP returns the payload as the tool result. HTTP returns it as `detail` with status `409` for conflicts and `422` otherwise.
