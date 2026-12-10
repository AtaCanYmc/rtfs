# Native AST v2 semantic identity foundation

Milestone 18A adds offline content normalization, fingerprints, and matching features under `rtfs.core.identity`. It consumes `ScriptDocumentV2` directly. The caller supplies the AST and retains ownership of it.

A **parser-local ID** addresses a node within its parsed AST. A **content fingerprint** summarizes normalized content under a version and configuration. **Matching features** are evidence for a later correspondence algorithm. A **logical semantic identity** identifies a scene or element across accepted revision correspondences. Two separate occurrences can have the same fingerprint. The ordered feature records keep both occurrences, including empty scenes, with their parser IDs and zero-based indices. Logical identity assignment belongs to a later milestone.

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
