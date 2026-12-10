# Python identity SDK

Use `rtfs.identity` for offline semantic identity on `ScriptDocumentV2`. The namespace exposes typed fingerprints, matching evidence, lineage decisions, portable snapshots, and related configuration and result classes. It uses the existing identity algorithms and does not require a service or filesystem. `rtfs.parse_file_v2()` is a separate convenience for loading local screenplays.

[![A root snapshot is advanced with a new draft, and only a resolved advance produces a new snapshot.](../diagrams/identity-sdk-flow.svg)](../diagrams/identity-sdk-flow.html)

```python
from rtfs import parse_file_v2
from rtfs.identity import (
    IdentityEngine,
    analyze_correspondence,
    dump_identity_snapshot,
    fingerprint_document_v2,
    load_identity_snapshot,
    validate_identity_snapshot,
)

# These independently authored examples are available in the repository.
a = parse_file_v2("tests/fixtures/identity/kettle.fountain", title="Kettle").document
b = parse_file_v2("tests/fixtures/identity/kettle.fdx", title="Kettle").document
print(fingerprint_document_v2(a))
changes = analyze_correspondence(a, b)
print(len(changes.scenes.matches))

engine = IdentityEngine()
root = engine.initialize(a, lineage_id="kettle", revision_id="a")
update = engine.advance(a, b, base_snapshot=root, target_revision_id="b")
if update.snapshot is None:
    for group in update.pending:
        print(group.reason, group.base, group.target)
else:
    encoded = dump_identity_snapshot(update.snapshot)
    loaded = load_identity_snapshot(encoded, b)
    validate_identity_snapshot(loaded, b)
    print(loaded.revision_id, len(update.inherited))
```

| API | Contract |
| --- | --- |
| `fingerprint_document_v2`, `fingerprint_scene_v2`, `fingerprint_element_v2` | Return full versioned, domain-separated SHA-256 hex digests. Pass `NormalizationConfig` to choose the strict or tolerant profile. |
| `match_scenes`, `match_elements`, `analyze_correspondence` | Return typed evidence with confirmed, ambiguous, unresolved, and unmatched occurrences. The aggregate result also includes adjacent split and merge candidates. |
| `IdentityEngine.initialize` | Allocates one identity per supported occurrence and returns a finalized `IdentitySnapshot`. |
| `IdentityEngine.advance` | Returns `LineageUpdateResult`. A staged result has `snapshot=None` and pending groups. A finalized result carries the snapshot and recorded changes. |
| `dump_identity_snapshot`, `load_identity_snapshot`, `validate_identity_snapshot` | Serialize, load, and verify a portable snapshot. Pass the original AST for exact binding validation. |

`IdentityError` is the base input error and subclasses `ValueError`. `IdentityDecisionError` identifies invalid, stale or conflicting decisions. `SnapshotValidationError` identifies invalid JSON, history, ledger, exact binding, or policy validation. Configuration constructors and Pydantic records also report invalid values through their existing validation contracts.

For explicit decisions, build `IdentityDecision` records using the stage's `context_key` and submit the complete decision set to `advance()` again. For a split or merge, use `kind="accept_transformation"` with the reported `candidate_index`. An optional `continuation` selects a target scene for a split or a base scene for a merge. A change to a confirmed scene anchor requires `replace_anchor=True`. [Decision examples and identity invariants](../semantic-identity.md#staged-decisions)

Parser IDs address individual AST occurrences. Content fingerprints compare semantic content. Logical IDs represent allocated identities across accepted revision relationships. Lineage IDs name a history and revision IDs name its revisions. Snapshot validation uses exact binding, including parser occurrence references and provenance. Equivalent Fountain and FDX files can be successive revisions, but only the exact base AST can validate the earlier snapshot. [CLI workflows](cli-and-mcp.md#semantic-identity-cli)
