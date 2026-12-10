from __future__ import annotations

from collections import Counter
from typing import Literal

from pydantic import JsonValue

from rtfs.core.identity.normalization import character_cue_features
from rtfs.core.identity.snapshot import IdentitySnapshot
from rtfs.core.models_v2 import DialogueV2, ScriptDocumentV2

from .evidence import Evidence, Match, correspondence_evidence, identity_evidence, location
from .fields import TextDetails, node, values
from .models import (
    Change,
    ChangeKind,
    Diagnostic,
    FieldChange,
    Occurrence,
    SemanticDiffConfig,
    SemanticDiffError,
    SemanticDiffResult,
    SemanticDiffSummary,
    StructuralEvidence,
    Unchanged,
)

_DEFAULT_CONFIG = SemanticDiffConfig()

_Origin = Literal["document", "correspondence", "identity", "lineage"]


class _Report:
    def __init__(
        self,
        before: ScriptDocumentV2,
        after: ScriptDocumentV2,
        evidence: Evidence,
        snapshots: tuple[IdentitySnapshot, IdentitySnapshot] | None,
    ) -> None:
        self.before = before
        self.after = after
        self.evidence = evidence
        self.snapshots = snapshots
        self.config = evidence.config
        self.origin: _Origin = "identity" if snapshots else "correspondence"
        self.text = TextDetails(self.config)
        self.records: list[Change] = []
        self.counts: Counter[str] = Counter()
        self.unchanged: Counter[str] = Counter()
        self.unchanged_pairs: list[Unchanged] = []
        self.omitted_unchanged = 0
        self.dirty: set[tuple[int | None, tuple[int, ...]]] = set()
        self.unclear = {
            location(ref)
            for ref in evidence.ambiguous | evidence.unresolved
            if ref.side == "before"
        }
        self.unclear_after = {
            location(ref) for ref in evidence.ambiguous | evidence.unresolved if ref.side == "after"
        }
        self.omitted = 0
        self.ordinal = 0
        self.remaining_bytes = self.config.max_change_bytes

    def change(
        self,
        kind: ChangeKind,
        before: tuple[Occurrence, ...],
        after: tuple[Occurrence, ...],
        *,
        match: Match | None = None,
        lhs: dict[str, JsonValue] | None = None,
        rhs: dict[str, JsonValue] | None = None,
        changed: tuple[str, ...] = (),
        descendants: bool = False,
        structure: StructuralEvidence | None = None,
        speaker: bool | None = None,
    ) -> None:
        entity = (before or after)[0].kind if not structure else "scene"
        self.counts[f"{entity}.{kind}"] += 1
        self.ordinal += 1
        for name, applies in (
            ("formatting", "inline" in changed),
            ("metadata", entity == "document" and bool(changed)),
            (
                "dialogue",
                kind == "modified"
                and bool((before or after) and (before or after)[0].subtype == "dialogue"),
            ),
        ):
            if applies:
                self.counts[name] += 1
        if len(self.records) >= self.config.max_changes or self.remaining_bytes <= 0:
            self.omitted += 1
            return
        fields: tuple[FieldChange, ...] = ()
        if changed and lhs is not None and rhs is not None:
            fields = tuple(
                self.text.field(key, lhs.get(key), rhs.get(key), metadata=entity == "document")
                for key in changed
            )
        record = Change(
            id=f"change-{self.ordinal:06d}",
            kind=kind,
            entity=entity,
            before=before,
            after=after,
            fields=fields,
            before_value=lhs,
            after_value=rhs,
            evidence="lineage"
            if structure
            else "document"
            if entity == "document"
            else self.origin,
            score=match.score if match else None,
            descendant_changes=descendants,
            structure=structure,
            speaker_key_agrees=speaker,
        )
        size = len(record.model_dump_json().encode("utf-8")) + 1
        if size > self.remaining_bytes:
            self.omitted += 1
        else:
            self.remaining_bytes -= size
            self.records.append(record)

    def unchanged_pair(self, match: Match) -> None:
        self.unchanged[match.before.kind] += 1
        if self.config.include_unchanged:
            if len(self.unchanged_pairs) >= self.config.max_unchanged:
                self.omitted_unchanged += 1
            else:
                self.unchanged_pairs.append(Unchanged(before=match.before, after=match.after))

    def one_sided(self, kind: Literal["added", "removed"], ref: Occurrence) -> None:
        if kind == "added":
            self.change(kind, (), (ref,), rhs=values(node(self.after, ref), ref))
        else:
            self.change(kind, (ref,), (), lhs=values(node(self.before, ref), ref))
        if kind == "removed" and ref.parent_path is not None:
            self.dirty.add(ref.parent_path)

    def compare(self, match: Match, *, descendants: bool = False) -> bool:
        left, right = match.before, match.after
        old, new = node(self.before, left), node(self.after, right)
        a, b = values(old, left), values(new, right)
        changed = tuple(key for key in dict.fromkeys((*a, *b)) if a.get(key) != b.get(key))
        speaker = None
        if "cue" in changed and isinstance(old, DialogueV2) and isinstance(new, DialogueV2):
            normalization = (
                self.config.elements.normalization
                if self.config.elements
                else self.config.scene.normalization
            )
            if (
                self.snapshots is None
                or normalization.alias_digest == self.snapshots[0].normalization_config_digest
            ):
                speaker = (
                    character_cue_features(old.character, config=normalization).alias_key
                    == character_cue_features(new.character, config=normalization).alias_key
                )
        if changed or descendants:
            self.change(
                "modified",
                (left,),
                (right,),
                match=match,
                lhs=a,
                rhs=b,
                changed=changed,
                descendants=descendants,
                speaker=speaker,
            )
        if match.reordered:
            self.change("reordered", (left,), (right,), match=match)
        if match.reparented:
            self.change("reparented", (left,), (right,), match=match)
        return bool(changed or descendants or match.reordered or match.reparented)


def _propagate(paths: set[tuple[int | None, tuple[int, ...]]]) -> None:
    for scene, path in tuple(paths):
        for n in range(len(path)):
            if n or scene is not None:
                paths.add((scene, path[:n]))


def _materialize(
    before: ScriptDocumentV2,
    after: ScriptDocumentV2,
    evidence: Evidence,
    snapshots: tuple[IdentitySnapshot, IdentitySnapshot] | None,
) -> SemanticDiffResult:
    report = _Report(before, after, evidence, snapshots)
    a, b = (snapshots[0].revision_id, snapshots[1].revision_id) if snapshots else (None, None)
    doc = Match(
        Occurrence(side="before", kind="document", revision_id=a),
        Occurrence(side="after", kind="document", revision_id=b),
    )
    if not report.compare(doc):
        report.unchanged_pair(doc)
    for structure, structural_base, structural_target in evidence.structures:
        report.change(
            structure.relationship.kind, structural_base, structural_target, structure=structure
        )

    structural_members = {ref for _, left, right in evidence.structures for ref in (*left, *right)}
    added_parents = {ref.parent_path for ref in evidence.added}
    for ref in evidence.removed:
        report.one_sided("removed", ref)
    for ref in evidence.added:
        report.one_sided("added", ref)

    _propagate(report.unclear)
    _propagate(report.unclear_after)
    for match in sorted(evidence.matches, key=lambda item: -len(item.before.path)):
        left, right = match.before, match.after
        descendants = location(left) in report.dirty or location(right) in added_parents
        if report.compare(match, descendants=descendants):
            if left.parent_path is not None and not match.reparented:
                report.dirty.add(left.parent_path)
        elif (
            left not in structural_members
            and right not in structural_members
            and location(left) not in report.unclear
            and location(right) not in report.unclear_after
            and not (evidence.unlisted_occurrences and left.kind == "scene")
        ):
            report.unchanged_pair(match)

    diagnostic_messages: dict[str, str] = {
        **{
            limit: "Correspondence stopped at a configured limit."
            for limit in sorted(evidence.limits)
        },
        **(
            {"text_detail_limit": "Some changed text fields omit alignment."}
            if report.text.omitted
            else {}
        ),
        **(
            {"change_limit": "Some confirmed change records exceed the report limits."}
            if report.omitted
            else {}
        ),
        **(
            {"uncertainty_limit": "Some uncertainty records exceed the report limits."}
            if evidence.omitted_uncertainties or evidence.unlisted_occurrences
            else {}
        ),
    }
    if report.omitted_unchanged:
        diagnostic_messages["unchanged_detail_limit"] = (
            "Some unchanged occurrence pairs are represented only in the summary."
        )
    if evidence.legacy_order:
        diagnostic_messages["legacy_order_unavailable"] = (
            "Legacy dialogue represents order within each list only."
        )
    ambiguous = len(evidence.ambiguous)
    unresolved = len(evidence.unresolved - evidence.ambiguous) + evidence.unlisted_occurrences
    incomplete = bool(ambiguous or unresolved or evidence.limits or report.omitted)
    status: Literal["complete", "partial", "unresolved"] = (
        "complete"
        if not incomplete
        else "partial"
        if evidence.matches or report.records or report.omitted
        else "unresolved"
    )
    return SemanticDiffResult(
        mode="identity" if snapshots else "correspondence",
        status=status,
        lineage_id=snapshots[0].lineage_id if snapshots else None,
        before_revision_id=a,
        after_revision_id=b,
        changes=tuple(report.records),
        uncertainty=tuple(evidence.uncertainty),
        unchanged=tuple(report.unchanged_pairs),
        candidates=tuple(evidence.candidates),
        conflicts=evidence.conflicts,
        diagnostics=tuple(
            Diagnostic(code=code, message=diagnostic_messages[code])
            for code in list(diagnostic_messages)[: report.config.max_diagnostics]
        ),
        summary=SemanticDiffSummary(
            counts=dict(sorted(report.counts.items())),
            unchanged=dict(sorted(report.unchanged.items())),
            change_records=len(report.records) + report.omitted,
            omitted_changes=report.omitted,
            ambiguous_occurrences=ambiguous,
            unresolved_occurrences=unresolved,
            omitted_uncertainties=evidence.omitted_uncertainties,
            omitted_diagnostics=max(0, len(diagnostic_messages) - report.config.max_diagnostics),
            omitted_text_details=report.text.omitted,
            omitted_unchanged=report.omitted_unchanged,
        ),
    )


def semantic_diff(
    before: ScriptDocumentV2,
    after: ScriptDocumentV2,
    *,
    before_snapshot: IdentitySnapshot | None = None,
    after_snapshot: IdentitySnapshot | None = None,
    config: SemanticDiffConfig = _DEFAULT_CONFIG,
) -> SemanticDiffResult:
    """Describe revisions using bounded correspondence or an explicitly validated identity chain."""
    if not all(
        isinstance(doc, ScriptDocumentV2) and doc.schema_version == "2.0" for doc in (before, after)
    ):
        raise SemanticDiffError("Semantic diff requires two ScriptDocumentV2 documents")
    if (before_snapshot is None) != (after_snapshot is None):
        raise SemanticDiffError("Identity mode requires both snapshots")
    if before_snapshot is not None and after_snapshot is not None:
        evidence = identity_evidence(before, after, before_snapshot, after_snapshot, config)
        return _materialize(before, after, evidence, (before_snapshot, after_snapshot))
    try:
        evidence = correspondence_evidence(before, after, config)
    except ValueError as exc:
        raise SemanticDiffError(str(exc)) from exc
    return _materialize(before, after, evidence, None)
