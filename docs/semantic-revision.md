# Native AST v2 semantic revision diff

Milestone 19A exposes the initial revision API at `rtfs.core.revision`. It compares two `ScriptDocumentV2` instances in memory and emits a versioned, descriptive report. Broader SDK stability is planned for 19F. Semantic diff reports have no guarantees of direct execution, reversal, or mergeability. Those operations need separate contracts.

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
