from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field, replace
from typing import Literal

from rtfs.core.identity.assignment import _inversions
from rtfs.core.identity.correspondence import analyze_correspondence
from rtfs.core.identity.elements import ElementMatchingResult, ElementOccurrence
from rtfs.core.identity.matching import SceneOccurrence
from rtfs.core.identity.snapshot import (
    IdentitySnapshot,
    Location,
    NodeIdentityBinding,
    validate_identity_snapshot,
)
from rtfs.core.models_v2 import DialogueV2, ScriptDocumentV2

from .fields import node
from .models import (
    Candidate,
    EntityKind,
    LineageCompatibilityError,
    Occurrence,
    SemanticDiffConfig,
    StructuralEvidence,
    Uncertainty,
)

Side = Literal["before", "after"]
Pair = tuple[Occurrence, Occurrence]


@dataclass(frozen=True)
class Match:
    before: Occurrence
    after: Occurrence
    score: float | None = None
    reordered: bool = False
    reparented: bool = False


@dataclass
class Evidence:
    config: SemanticDiffConfig
    matches: list[Match] = field(default_factory=list)
    removed: list[Occurrence] = field(default_factory=list)
    added: list[Occurrence] = field(default_factory=list)
    structures: list[tuple[StructuralEvidence, tuple[Occurrence, ...], tuple[Occurrence, ...]]] = (
        field(default_factory=list)
    )
    candidates: list[Candidate] = field(default_factory=list)
    conflicts: tuple[tuple[int, ...], ...] = ()
    limits: set[str] = field(default_factory=set)
    legacy_order: bool = False
    uncertainty: list[Uncertainty] = field(default_factory=list)
    ambiguous: set[Occurrence] = field(default_factory=set)
    unresolved: set[Occurrence] = field(default_factory=set)
    omitted_uncertainties: int = 0
    unlisted_occurrences: int = 0

    def uncertain(
        self,
        reason: Literal["ambiguous", "budget", "transformation"],
        before: tuple[Occurrence, ...],
        after: tuple[Occurrence, ...],
        score: float | None = None,
    ) -> None:
        (self.ambiguous if reason == "ambiguous" else self.unresolved).update((*before, *after))
        if not (before or after):
            return
        if len(self.uncertainty) >= self.config.max_uncertainties:
            self.omitted_uncertainties += 1
        else:
            self.uncertainty.append(
                Uncertainty(reason=reason, before=before, after=after, score=score)
            )


def scene_ref(ref: SceneOccurrence, side: Side) -> Occurrence:
    return Occurrence(side=side, kind="scene", scene_index=ref.index)


def element_ref(ref: ElementOccurrence) -> Occurrence:
    scene = ref.scene.index if ref.scene else None
    kind: EntityKind
    if ref.element_type in ("line", "parenthetical"):
        kind = "dialogue_segment"
    elif len(ref.path) > 1:
        kind = "dual_turn"
    else:
        kind = "scene_element" if ref.scene else "preamble_element"
    return Occurrence(
        side="before" if ref.side == "base" else "after",
        kind=kind,
        scene_index=scene,
        path=ref.path,
        subtype=ref.element_type,
    )


def _order(
    before: ScriptDocumentV2,
    after: ScriptDocumentV2,
    pairs: list[Pair],
    evidence: Evidence,
) -> set[Occurrence]:
    # Comparing guaranteed pairs only avoids treating insertions or deletions as moves.
    groups: dict[tuple[object, ...], list[Pair]] = defaultdict(list)
    for left, right in pairs:
        legacy_group = None
        if left.kind == "dialogue_segment":
            a = node(before, _dialogue_parent(left))
            b = node(after, _dialogue_parent(right))
            assert isinstance(a, DialogueV2) and isinstance(b, DialogueV2)
            if not a.segments or not b.segments:
                legacy_group = left.subtype
                if bool(a.segments) != bool(b.segments):
                    evidence.legacy_order = True
        group = (left.kind, left.parent_path, right.parent_path, legacy_group)
        groups[group].append((left, right))
    moved: set[Occurrence] = set()
    for siblings in groups.values():
        ordered = sorted(siblings, key=lambda pair: _index(pair[0]))
        inversions = _inversions([_index(right) for _, right in ordered])
        moved.update(right for _, right in ordered if _index(right) in inversions)
    return moved


def _index(ref: Occurrence) -> int:
    return ref.path[-1] if ref.path else ref.scene_index or 0


def _dialogue_parent(ref: Occurrence) -> Occurrence:
    return Occurrence(
        side=ref.side,
        kind="dual_turn"
        if len(ref.path) == 3
        else ("preamble_element" if ref.scene_index is None else "scene_element"),
        scene_index=ref.scene_index,
        path=ref.path[:-1],
        subtype="dialogue",
    )


def _elements(result: ElementMatchingResult, evidence: Evidence, suppressed: bool = False) -> None:
    removed = tuple(map(element_ref, result.unmatched_base))
    added = tuple(map(element_ref, result.unmatched_target))
    if suppressed:
        evidence.uncertain("budget", removed, added)
    else:
        evidence.removed.extend(removed)
        evidence.added.extend(added)
    for match in result.matches:
        evidence.matches.append(
            Match(
                element_ref(match.base),
                element_ref(match.target),
                match.similarity.score,
            )
        )
        if match.nested is not None:
            _elements(match.nested, evidence, suppressed)
    for item in result.ambiguous:
        evidence.uncertain(
            "ambiguous",
            (element_ref(item.base),),
            (element_ref(item.target),),
            item.similarity.score,
        )
    evidence.uncertain(
        "budget",
        tuple(map(element_ref, result.unresolved_base)),
        tuple(map(element_ref, result.unresolved_target)),
    )
    evidence.unlisted_occurrences += (
        result.unresolved_base_omitted + result.unresolved_target_omitted
    )
    if result.limit:
        evidence.limits.add(result.limit)


def correspondence_evidence(
    before: ScriptDocumentV2, after: ScriptDocumentV2, config: SemanticDiffConfig
) -> Evidence:
    result = analyze_correspondence(
        before,
        after,
        scene_config=config.scene,
        element_config=config.elements,
        transformation_config=config.transformations,
    )
    evidence = Evidence(config)
    evidence.limits.update((*result.diagnostics, *result.scenes.diagnostics))
    evidence.conflicts = result.transformation_conflicts
    blocked_a: set[int] = set()
    blocked_b: set[int] = set()
    for index, candidate in enumerate(result.transformations):
        a = tuple(scene_ref(ref, "before") for ref in candidate.base)
        b = tuple(scene_ref(ref, "after") for ref in candidate.target)
        evidence.candidates.append(
            Candidate(
                kind=candidate.kind,
                index=index,
                before=a,
                after=b,
                score=candidate.score,
                base_coverage=candidate.base_coverage,
                target_coverage=candidate.target_coverage,
                ordered_fraction=candidate.ordered_fraction,
            )
        )
        evidence.uncertain("transformation", a, b, candidate.score)
        blocked_a.update(ref.index for ref in candidate.base)
        blocked_b.update(ref.index for ref in candidate.target)
    for group in result.scenes.ambiguous:
        evidence.uncertain(
            "ambiguous",
            tuple(scene_ref(ref, "before") for ref in group.base),
            tuple(scene_ref(ref, "after") for ref in group.target),
        )
    evidence.uncertain(
        "budget",
        tuple(scene_ref(ref, "before") for ref in result.scenes.unresolved_base),
        tuple(scene_ref(ref, "after") for ref in result.scenes.unresolved_target),
    )
    unmatched_a = tuple(
        scene_ref(ref, "before")
        for ref in result.scenes.unmatched_base
        if ref.index not in blocked_a
    )
    unmatched_b = tuple(
        scene_ref(ref, "after")
        for ref in result.scenes.unmatched_target
        if ref.index not in blocked_b
    )
    if result.transformation_complete:
        evidence.removed.extend(unmatched_a)
        evidence.added.extend(unmatched_b)
    else:
        evidence.limits.add("transformation_incomplete")
        evidence.uncertain("budget", unmatched_a, unmatched_b)
    _elements(result.preamble, evidence)
    for match, nested in zip(result.scenes.matches, result.scene_elements, strict=True):
        left, right = scene_ref(match.base, "before"), scene_ref(match.target, "after")
        if match.base.index in blocked_a or match.target.index in blocked_b:
            evidence.uncertain("transformation", (left,), (right,))
            continue
        evidence.matches.append(Match(left, right, match.candidate.score))
        _elements(nested.elements, evidence, not result.transformation_complete)
    _mark_order(evidence, before, after)
    return evidence


def _mark_order(evidence: Evidence, before: ScriptDocumentV2, after: ScriptDocumentV2) -> None:
    moved = _order(
        before,
        after,
        [(match.before, match.after) for match in evidence.matches if not match.reparented],
        evidence,
    )
    evidence.matches = [
        replace(match, reordered=True) if match.after in moved else match
        for match in evidence.matches
    ]


def _binding_ref(binding: NodeIdentityBinding, side: Side, revision: str) -> Occurrence:
    ref = binding.occurrence
    return Occurrence(
        side=side,
        revision_id=revision,
        kind=ref.kind,
        scene_index=ref.scene_index,
        path=ref.path,
        subtype=ref.element_type,
        logical_id=binding.logical_id,
        parent_logical_id=binding.parent_logical_id,
    )


def _validate_ancestry(a: IdentitySnapshot, b: IdentitySnapshot) -> set[str]:
    n = len(a.history)
    if (
        a.lineage_id != b.lineage_id
        or a.normalization_config_digest != b.normalization_config_digest
        or a.matching_config_digest != b.matching_config_digest
        or a.history != b.history[:n]
    ):
        raise LineageCompatibilityError("Snapshots must belong to a compatible ancestor chain")
    prior = {record.revision_id for record in a.history}
    if (
        a.allocations != tuple(item for item in b.allocations if item.revision_id in prior)
        or a.tombstones
        != tuple(item for item in b.tombstones if item.deletion_revision_id in prior)
        or a.relationships != tuple(item for item in b.relationships if item.revision_id in prior)
        or (n == len(b.history) and a.bindings != b.bindings)
    ):
        raise LineageCompatibilityError("Snapshot history rewrites established identity ledgers")
    return prior


def identity_evidence(
    before: ScriptDocumentV2,
    after: ScriptDocumentV2,
    a: IdentitySnapshot,
    b: IdentitySnapshot,
    config: SemanticDiffConfig,
) -> Evidence:
    validate_identity_snapshot(a, before, limits=config.snapshots)
    validate_identity_snapshot(b, after, limits=config.snapshots)
    prior = _validate_ancestry(a, b)
    left = {item.logical_id: _binding_ref(item, "before", a.revision_id) for item in a.bindings}
    right = {item.logical_id: _binding_ref(item, "after", b.revision_id) for item in b.bindings}
    evidence = Evidence(config)
    structural_ids: set[str] = set()
    reparenting: list[tuple[tuple[str, ...], tuple[str, ...]]] = []
    reparented_to: dict[str, set[str]] = {}
    revision_order = {item.revision_id: i for i, item in enumerate(b.history)}
    for relation in sorted(b.relationships, key=lambda item: revision_order[item.revision_id]):
        if relation.revision_id in prior:
            continue
        structural_ids.update((*relation.base_ids, *relation.target_ids))
        reparenting.append((relation.base_ids, relation.target_ids))
        difference = StructuralEvidence(
            relationship=relation,
            allocated_ids=tuple(key for key in relation.target_ids if key not in relation.base_ids),
            retired_ids=tuple(key for key in relation.base_ids if key not in relation.target_ids),
        )
        evidence.structures.append(
            (
                difference,
                tuple(left[key] for key in relation.base_ids if key in left),
                tuple(right[key] for key in relation.target_ids if key in right),
            )
        )
    for key, ref in left.items():
        current = right.get(key)
        if current is None:
            if key not in structural_ids and (
                ref.parent_logical_id is None or ref.parent_logical_id in right
            ):
                evidence.removed.append(ref)
            continue
        if ref.subtype != current.subtype:
            raise LineageCompatibilityError("A retained identity changed its node subtype")
        reparented = ref.parent_logical_id != current.parent_logical_id
        if reparented:
            origin = ref.parent_logical_id
            destination = current.parent_logical_id
            if origin is None or destination is None:
                raise LineageCompatibilityError("A retained identity gained or lost a parent")
            if origin not in reparented_to:
                reachable = {origin}
                for sources, targets in reparenting:
                    if reachable.intersection(sources):
                        reachable.update(targets)
                reparented_to[origin] = reachable
            if destination not in reparented_to[origin]:
                raise LineageCompatibilityError(
                    "A retained identity changed parents without lineage evidence"
                )
        evidence.matches.append(Match(ref, current, reparented=reparented))
    for key, ref in right.items():
        if (
            key not in left
            and key not in structural_ids
            and (ref.parent_logical_id is None or ref.parent_logical_id in left)
        ):
            evidence.added.append(ref)
    _mark_order(evidence, before, after)
    return evidence


def location(ref: Occurrence) -> Location:
    return ref.scene_index, ref.path
