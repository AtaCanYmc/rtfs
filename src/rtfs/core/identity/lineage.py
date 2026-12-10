from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Sequence
from dataclasses import dataclass, fields, replace
from typing import Annotated, Literal

from pydantic import Field, model_validator

from rtfs.core.identity.correspondence import (
    DocumentCorrespondenceResult,
    SceneTransformationCandidate,
    TransformationConfig,
    _Workspace,
    analyze_correspondence,
)
from rtfs.core.identity.elements import (
    ElementMatch,
    ElementMatchingConfig,
    ElementMatchingResult,
    ElementOccurrence,
    Side,
    _align,
    _Node,
    _prepare,
    _refs,
)
from rtfs.core.identity.errors import IdentityDecisionError, IdentityError, SnapshotValidationError
from rtfs.core.identity.matching import DEFAULT_MATCHING_CONFIG, SceneOccurrence
from rtfs.core.identity.similarity import SceneMatchingConfig
from rtfs.core.identity.snapshot import (
    _EMPTY_DECISIONS,
    DEFAULT_LIMITS,
    IDENTITY_POLICY_VERSION,
    Digest,
    IdentityAllocation,
    IdentityOccurrence,
    IdentitySnapshot,
    IdentityTombstone,
    Index,
    LineageRelationship,
    Location,
    LogicalId,
    NodeIdentityBinding,
    RevisionRecord,
    SnapshotLimits,
    _Document,
    _hash,
    _index_document,
    _json,
    _label,
    _logical_id,
    _Record,
    _revision_key,
    _seal,
    _validate,
)
from rtfs.core.models_v2 import ScriptDocumentV2

DecisionKind = Literal[
    "accept", "reject", "add", "delete", "accept_transformation", "reject_transformation"
]
DeletionReason = Literal["deleted", "explicit", "transformation"]
NodePair = tuple[IdentityOccurrence, IdentityOccurrence]


@dataclass(frozen=True)
class LineageConfig:
    scene: SceneMatchingConfig = DEFAULT_MATCHING_CONFIG
    element: ElementMatchingConfig | None = None
    transformation: TransformationConfig = TransformationConfig()
    limits: SnapshotLimits = DEFAULT_LIMITS
    max_decisions: int = 20_000

    def __post_init__(self) -> None:
        if self.element is not None and self.element.normalization != self.scene.normalization:
            raise IdentityError("Scene and element normalization policies must agree")
        if type(self.max_decisions) is not int or self.max_decisions < 1:
            raise IdentityError("max_decisions must be a positive integer")

    @property
    def element_policy(self) -> ElementMatchingConfig:
        return self.element or ElementMatchingConfig(normalization=self.scene.normalization)

    @property
    def matching_digest(self) -> str:
        element = self.element_policy
        return _hash(
            {
                "policy": IDENTITY_POLICY_VERSION,
                "normalization": self.scene.normalization.alias_digest,
                "scene": {
                    field.name: getattr(self.scene, field.name)
                    for field in fields(self.scene)
                    if field.name not in ("normalization", "weights")
                },
                "weights": dict(self.scene.weights._items()),
                "element": {
                    field.name: getattr(element, field.name)
                    for field in fields(element)
                    if field.name != "normalization"
                },
                "transformation": {
                    field.name: getattr(self.transformation, field.name)
                    for field in fields(self.transformation)
                },
            }
        )


class IdentityDecision(_Record):
    context_key: Digest
    kind: DecisionKind
    base: IdentityOccurrence | None = None
    target: IdentityOccurrence | None = None
    candidate_index: Index | None = None
    continuation: IdentityOccurrence | None = None
    replace_anchor: bool = False

    @model_validator(mode="after")
    def _shape(self) -> IdentityDecision:
        transform = self.kind in ("accept_transformation", "reject_transformation")
        pair = self.kind in ("accept", "reject")
        if (
            (self.base is not None) != (pair or self.kind == "delete")
            or (self.target is not None) != (pair or self.kind == "add")
            or (self.candidate_index is not None) != transform
            or (
                self.kind != "accept_transformation"
                and (self.continuation is not None or self.replace_anchor)
            )
            or (self.continuation is not None and self.continuation.kind != "scene")
        ):
            raise IdentityDecisionError("Invalid identity decision fields")
        return self


class IdentityProposal(_Record):
    base: IdentityOccurrence
    target: IdentityOccurrence
    score: Annotated[float, Field(ge=0, le=1)]


class PendingIdentityDecision(_Record):
    reason: Literal["ambiguous", "unresolved", "transformation", "competing_transformation"]
    base: tuple[IdentityOccurrence, ...]
    target: tuple[IdentityOccurrence, ...]
    proposals: tuple[IdentityProposal, ...] = ()
    candidate_index: Index | None = None


class IdentityInheritance(_Record):
    logical_id: LogicalId
    base: IdentityOccurrence
    target: IdentityOccurrence


@dataclass(frozen=True)
class LineageUpdateResult:
    context_key: str
    snapshot: IdentitySnapshot | None
    pending: tuple[PendingIdentityDecision, ...]
    decisions: tuple[IdentityDecision, ...]
    correspondence: DocumentCorrespondenceResult
    inherited: tuple[IdentityInheritance, ...] = ()
    allocated: tuple[NodeIdentityBinding, ...] = ()
    deleted: tuple[IdentityTombstone, ...] = ()
    relationships: tuple[LineageRelationship, ...] = ()
    diagnostics: tuple[str, ...] = ()


@dataclass
class _Registry:
    locations: dict[Location, IdentityOccurrence]
    children: dict[Location | None, list[IdentityOccurrence]]

    @classmethod
    def from_document(cls, document: _Document) -> _Registry:
        children: dict[Location | None, list[IdentityOccurrence]] = defaultdict(list)
        for occurrence in document.occurrences:
            children[occurrence.parent_location].append(occurrence)
        return cls(document.by_location(), children)

    def below(self, ref: IdentityOccurrence) -> list[IdentityOccurrence]:
        return self.children.get(ref.location, [])

    def root(self, kind: str) -> list[IdentityOccurrence]:
        return [ref for ref in self.children.get(None, []) if ref.kind == kind]

    def scene(self, ref: SceneOccurrence) -> IdentityOccurrence:
        occurrence = self.locations.get((ref.index, ()))
        if occurrence is None or occurrence.parser_id != ref.parser_scene_id:
            raise IdentityError("Correspondence refers to an invalid scene")
        return occurrence

    def element(self, ref: ElementOccurrence, side: Side) -> IdentityOccurrence:
        if ref.side != side:
            raise IdentityError("Correspondence has an invalid document side")
        if ref.scene is not None:
            self.scene(ref.scene)
        occurrence = self.locations.get((ref.scene.index if ref.scene else None, ref.path))
        if (
            occurrence is None
            or occurrence.parser_id != ref.parser_element_id
            or occurrence.element_type != ref.element_type
        ):
            raise IdentityError("Correspondence refers to an invalid element")
        return occurrence


@dataclass
class _Scope:
    base: Sequence[IdentityOccurrence]
    target: Sequence[IdentityOccurrence]
    accepted: dict[NodePair, ElementMatch | None]
    proposals: dict[NodePair, float]
    deletions: set[IdentityOccurrence]
    additions: set[IdentityOccurrence]


@dataclass(frozen=True)
class _Transformation:
    index: int
    evidence: SceneTransformationCandidate
    base: tuple[IdentityOccurrence, ...]
    target: tuple[IdentityOccurrence, ...]
    continuation: NodePair | None


class _Planner:
    def __init__(
        self,
        base: ScriptDocumentV2,
        target: ScriptDocumentV2,
        current: _Document,
        following: _Document,
        correspondence: DocumentCorrespondenceResult,
        decisions: tuple[IdentityDecision, ...],
        config: LineageConfig,
    ) -> None:
        self.base = _Registry.from_document(current)
        self.target = _Registry.from_document(following)
        self.correspondence = correspondence
        self.workspace = _Workspace(base, target, config.element_policy)
        self.workspace.work = replace(correspondence.work)
        self.preamble_nodes: dict[Side, tuple[_Node, ...] | str] = {}
        self.inherit: dict[IdentityOccurrence, IdentityOccurrence] = {}
        self.inherited_base: set[IdentityOccurrence] = set()
        self.fresh: set[IdentityOccurrence] = set()
        self.retired: dict[IdentityOccurrence, DeletionReason] = {}
        self.pending: list[PendingIdentityDecision] = []
        self.diagnostics = set(correspondence.diagnostics) | set(correspondence.scenes.diagnostics)
        self.transformations: list[_Transformation] = []
        self.used: set[IdentityDecision] = set()
        self.pair_decisions: dict[NodePair, IdentityDecision] = {}
        self.node_decisions: dict[tuple[Side, IdentityOccurrence], IdentityDecision] = {}
        self.transform_decisions: dict[int, IdentityDecision] = {}
        for decision in decisions:
            if decision.base is not None and decision.target is not None:
                key = (decision.base, decision.target)
                if key in self.pair_decisions:
                    raise IdentityDecisionError("Conflicting correspondence decisions")
                self.pair_decisions[key] = decision
            elif decision.candidate_index is not None:
                if decision.candidate_index in self.transform_decisions:
                    raise IdentityDecisionError("Conflicting transformation decisions")
                self.transform_decisions[decision.candidate_index] = decision
            else:
                side: Side = "base" if decision.base is not None else "target"
                occurrence = decision.base or decision.target
                assert occurrence is not None
                self.node_decisions[side, occurrence] = decision

    def _inherit(self, old: IdentityOccurrence, new: IdentityOccurrence) -> None:
        if (
            old.kind != new.kind
            or old.element_type != new.element_type
            or new in self.inherit
            or new in self.fresh
            or old in self.inherited_base
            or old in self.retired
        ):
            raise IdentityError("Conflicting or incompatible identity inheritance")
        self.inherit[new] = old
        self.inherited_base.add(old)

    def _classify(
        self,
        ref: IdentityOccurrence,
        side: Side,
        reason: DeletionReason,
        *,
        cascade: bool = True,
    ) -> None:
        if side == "base":
            if ref in self.retired or ref in self.inherited_base:
                raise IdentityError("Conflicting deletion and inheritance")
            self.retired[ref] = reason
            children = self.base.below(ref)
        else:
            if ref in self.fresh or ref in self.inherit:
                raise IdentityError("Conflicting addition and inheritance")
            self.fresh.add(ref)
            children = self.target.below(ref)
        if cascade:
            for child in children:
                self._classify(child, side, reason)

    def _resolve(
        self,
        scope: _Scope,
        *,
        reason: DeletionReason = "deleted",
    ) -> dict[NodePair, ElementMatch | None]:
        accepted = dict(scope.accepted)
        taken_a = {a for a, _ in accepted}
        taken_b = {b for _, b in accepted}
        pending_a = set(scope.base) - taken_a - scope.deletions
        pending_b = set(scope.target) - taken_b - scope.additions
        rejected = set()
        for pair in scope.proposals:
            decision = self.pair_decisions.get(pair)
            if decision is None:
                continue
            a, b = pair
            if decision.kind == "accept":
                if (
                    a not in pending_a
                    or b not in pending_b
                    or ("base", a) in self.node_decisions
                    or ("target", b) in self.node_decisions
                ):
                    raise IdentityDecisionError(
                        "A decision conflicts with another occurrence decision"
                    )
                pending_a.remove(a)
                pending_b.remove(b)
                accepted[pair] = None
            else:
                rejected.add(pair)
            self.used.add(decision)
        partitions: tuple[
            tuple[
                Side, Sequence[IdentityOccurrence], set[IdentityOccurrence], set[IdentityOccurrence]
            ],
            ...,
        ] = (
            ("base", scope.base, scope.deletions, pending_a),
            ("target", scope.target, scope.additions, pending_b),
        )
        for side, refs, normal, pending in partitions:
            for ref in refs:
                if ref in normal:
                    self._classify(ref, side, reason)
                if ref in pending and (decision := self.node_decisions.get((side, ref))):
                    self._classify(ref, side, "explicit")
                    pending.remove(ref)
                    self.used.add(decision)
        for a, b in accepted:
            self._inherit(a, b)
        proposals = tuple(
            IdentityProposal(base=a, target=b, score=score)
            for (a, b), score in scope.proposals.items()
            if (a, b) not in rejected and a in pending_a and b in pending_b
        )
        ambiguous_a = pending_a & {a for a, _ in scope.proposals}
        ambiguous_b = pending_b & {b for _, b in scope.proposals}
        if ambiguous_a or ambiguous_b:
            self.pending.append(
                PendingIdentityDecision(
                    reason="ambiguous",
                    base=tuple(ref for ref in scope.base if ref in ambiguous_a),
                    target=tuple(ref for ref in scope.target if ref in ambiguous_b),
                    proposals=proposals,
                )
            )
        unresolved_a = pending_a - ambiguous_a
        unresolved_b = pending_b - ambiguous_b
        if unresolved_a or unresolved_b:
            self.pending.append(
                PendingIdentityDecision(
                    reason="unresolved",
                    base=tuple(ref for ref in scope.base if ref in unresolved_a),
                    target=tuple(ref for ref in scope.target if ref in unresolved_b),
                )
            )
        return accepted

    def _node(self, ref: IdentityOccurrence, side: Side) -> _Node | None:
        if ref.scene_index is None:
            if side not in self.preamble_nodes:
                elements = self.workspace.documents[side].preamble
                config = self.workspace.config
                self.preamble_nodes[side] = _prepare(
                    elements,
                    _refs(elements, side, None, config.max_elements_per_scope),
                    config,
                    self.workspace.work,
                )
            nodes = self.preamble_nodes[side]
        else:
            nodes = self.workspace.prepare(side, ref.scene_index)
        if isinstance(nodes, str):
            return None
        node = nodes[ref.path[0]]
        for index in ref.path[1:]:
            node = node.children[index]
        return node

    def _nested(
        self,
        old: IdentityOccurrence,
        new: IdentityOccurrence,
        match: ElementMatch | None,
    ) -> None:
        left, right = self.base.below(old), self.target.below(new)
        if not left and not right:
            return
        result = match.nested if match else None
        if result is None:
            a, b = self._node(old, "base"), self._node(new, "target")
            result = (
                _align(
                    a.children, b.children, self.workspace.config, self.workspace.work, nested=True
                )
                if a is not None and b is not None
                else ElementMatchingResult(limit="manual_nested_feature_limit")
            )
        self._elements(left, right, result)

    def _elements(
        self,
        left: Sequence[IdentityOccurrence],
        right: Sequence[IdentityOccurrence],
        result: ElementMatchingResult,
        *,
        reason: DeletionReason = "deleted",
    ) -> None:
        if result.limit:
            self.diagnostics.add(result.limit)

        def pair(a: ElementOccurrence, b: ElementOccurrence) -> NodePair:
            return self.base.element(a, "base"), self.target.element(b, "target")

        scope = _Scope(
            left,
            right,
            {pair(m.base, m.target): m for m in result.matches},
            {pair(m.base, m.target): m.similarity.score for m in result.ambiguous},
            {self.base.element(ref, "base") for ref in result.unmatched_base},
            {self.target.element(ref, "target") for ref in result.unmatched_target},
        )
        for (a, b), match in self._resolve(scope, reason=reason).items():
            self._nested(a, b, match)

    def _transformations(self) -> tuple[set[IdentityOccurrence], set[IdentityOccurrence]]:
        taken_a: set[IdentityOccurrence] = set()
        taken_b: set[IdentityOccurrence] = set()
        conflicts = {
            index for group in self.correspondence.transformation_conflicts for index in group
        }
        scene_pairs = {
            (self.base.scene(m.base), self.target.scene(m.target))
            for m in self.correspondence.scenes.matches
        }
        pairs_a = dict(scene_pairs)
        pairs_b = {b: a for a, b in scene_pairs}
        for i, candidate in enumerate(self.correspondence.transformations):
            base = tuple(map(self.base.scene, candidate.base))
            target = tuple(map(self.target.scene, candidate.target))
            decision = self.transform_decisions.get(i)
            if decision is None:
                self.pending.append(
                    PendingIdentityDecision(
                        reason="competing_transformation" if i in conflicts else "transformation",
                        base=base,
                        target=target,
                        candidate_index=i,
                    )
                )
                continue
            self.used.add(decision)
            if decision.kind == "reject_transformation":
                continue
            if taken_a.intersection(base) or taken_b.intersection(target):
                raise IdentityDecisionError("Conflicting accepted transformations")
            selected = decision.continuation
            continuation = None
            if selected is not None:
                if candidate.kind == "split" and selected in target:
                    continuation = (base[0], selected)
                elif candidate.kind == "merge" and selected in base:
                    continuation = (selected, target[0])
                else:
                    raise IdentityDecisionError(
                        "Transformation continuation is not a candidate member"
                    )
            related = {(a, pairs_a[a]) for a in base if a in pairs_a}
            related.update((pairs_b[b], b) for b in target if b in pairs_b)
            if any(a not in base or b not in target for a, b in related):
                raise IdentityDecisionError(
                    "Transformation conflicts with a scene outside its members"
                )
            if (
                related - ({continuation} if continuation is not None else set())
                and not decision.replace_anchor
            ):
                raise IdentityError(
                    "Replacing a confirmed scene anchor requires explicit authorization"
                )
            taken_a.update(base)
            taken_b.update(target)
            self.transformations.append(_Transformation(i, candidate, base, target, continuation))
            if continuation is not None:
                self._inherit(*continuation)
            for ref in base:
                if continuation is None or ref != continuation[0]:
                    self._classify(ref, "base", "transformation", cascade=False)
            for ref in target:
                if continuation is None or ref != continuation[1]:
                    self._classify(ref, "target", "transformation", cascade=False)
            self._elements(
                [child for ref in base for child in self.base.below(ref)],
                [child for ref in target for child in self.target.below(ref)],
                ElementMatchingResult(
                    matches=candidate.elements,
                    unmatched_base=candidate.unmatched_base,
                    unmatched_target=candidate.unmatched_target,
                ),
                reason="transformation",
            )
        return taken_a, taken_b

    def plan(self, decisions: tuple[IdentityDecision, ...]) -> None:
        blocked_a, blocked_b = self._transformations()
        scene = self.correspondence.scenes
        automatic: dict[NodePair, ElementMatch | None] = {}
        scopes = {}
        for match in self.correspondence.scene_elements:
            a, b = self.base.scene(match.base), self.target.scene(match.target)
            if a not in blocked_a and b not in blocked_b:
                automatic[a, b] = None
                scopes[a, b] = match.elements
        proposals = {}
        for group in scene.ambiguous:
            for candidate in group.candidates:
                a, b = self.base.scene(candidate.base), self.target.scene(candidate.target)
                if a not in blocked_a and b not in blocked_b:
                    proposals[a, b] = candidate.score
        scope = _Scope(
            [r for r in self.base.root("scene") if r not in blocked_a],
            [r for r in self.target.root("scene") if r not in blocked_b],
            automatic,
            proposals,
            {r for item in scene.unmatched_base if (r := self.base.scene(item)) not in blocked_a}
            if self.correspondence.transformation_complete
            else set(),
            {
                r
                for item in scene.unmatched_target
                if (r := self.target.scene(item)) not in blocked_b
            }
            if self.correspondence.transformation_complete
            else set(),
        )
        for a, b in self._resolve(scope):
            elements = scopes.get((a, b))
            if elements is None:
                assert a.parser_id is not None and a.scene_index is not None
                assert b.parser_id is not None and b.scene_index is not None
                elements = self.workspace.paired(
                    SceneOccurrence(a.parser_id, a.scene_index),
                    SceneOccurrence(b.parser_id, b.scene_index),
                )
            self._elements(self.base.below(a), self.target.below(b), elements)
        self._elements(
            self.base.root("preamble_element"),
            self.target.root("preamble_element"),
            self.correspondence.preamble,
        )
        if len(self.used) != len(decisions):
            raise IdentityDecisionError("A decision does not refer to currently eligible evidence")


def _known_revisions(
    snapshot: IdentitySnapshot,
    supplied: Sequence[RevisionRecord],
    limits: SnapshotLimits,
) -> dict[str, RevisionRecord]:
    if len(supplied) > limits.max_revisions:
        raise IdentityError("Known revision history limit exceeded")
    records = {record.revision_id: record for record in snapshot.history}
    for record in supplied:
        if records.get(record.revision_id, record) != record:
            raise IdentityError("Inconsistent records for the same revision identifier")
        records[record.revision_id] = record
    if len(records) > limits.max_revisions:
        raise IdentityError("Known revision history limit exceeded")
    root = snapshot.history[0]
    children: dict[str, list[RevisionRecord]] = defaultdict(list)
    for record in records.values():
        if record == root:
            continue
        if record.parent_revision_id not in records:
            raise IdentityError("Known revision history has an unrelated root or missing parent")
        children[record.parent_revision_id].append(record)
    queue = deque([root])
    count = 0
    while queue:
        parent = queue.popleft()
        count += 1
        for record in children[parent.revision_id]:
            if record.revision_key != _revision_key(
                snapshot.lineage_id, snapshot.matching_config_digest, parent.revision_key, record
            ):
                raise IdentityError("Known revision history has an invalid revision key")
            queue.append(record)
    if count != len(records):
        raise IdentityError("Known revision history contains cycles")
    return records


def _revision(
    lineage_id: str,
    revision_id: str,
    doc: _Document,
    policy: str,
    parent: RevisionRecord | None,
    decision_digest: str,
) -> RevisionRecord:
    record = RevisionRecord(
        revision_id=revision_id,
        parent_revision_id=parent.revision_id if parent else None,
        revision_key="0" * 64,
        binding_fingerprint=doc.binding,
        semantic_fingerprint=doc.semantic,
        decision_digest=decision_digest,
    )
    return record.model_copy(
        update={
            "revision_key": _revision_key(
                lineage_id,
                policy,
                parent.revision_key if parent else None,
                record,
            )
        }
    )


def _commit(
    doc: _Document,
    revision: RevisionRecord,
    lineage_id: str,
    config: LineageConfig,
    parent: IdentitySnapshot | None,
    plan: _Planner | None,
) -> tuple[
    IdentitySnapshot,
    tuple[IdentityInheritance, ...],
    tuple[NodeIdentityBinding, ...],
    tuple[IdentityTombstone, ...],
    tuple[LineageRelationship, ...],
]:
    bindings: dict[Location, NodeIdentityBinding] = {}
    history = parent.history if parent else ()
    alloc = parent.allocations if parent else ()
    old = {binding.occurrence: binding.logical_id for binding in parent.bindings} if parent else {}
    allocations: list[IdentityAllocation] = []
    allocated: list[NodeIdentityBinding] = []
    inherited: list[IdentityInheritance] = []
    deleted: list[IdentityTombstone] = []
    relationships: list[LineageRelationship] = []
    for i, ref in enumerate(doc.occurrences):
        before = plan.inherit.get(ref) if plan else None
        parent_at = ref.parent_location
        parent_id = bindings[parent_at].logical_id if parent_at is not None else None
        if before is None:
            if plan is not None and ref not in plan.fresh:
                raise IdentityError("Target identity plan is incomplete")
            if len(alloc) + len(allocations) >= config.limits.max_allocations:
                raise IdentityError("Identity allocation history limit exceeded")
            identity = _logical_id(ref.kind, revision.revision_key, i)
            allocations.append(
                IdentityAllocation(
                    logical_id=identity,
                    kind=ref.kind,
                    revision_id=revision.revision_id,
                    occurrence_index=i,
                )
            )
        else:
            identity = old[before]
            inherited.append(IdentityInheritance(logical_id=identity, base=before, target=ref))
        binding = NodeIdentityBinding(
            logical_id=identity, occurrence=ref, parent_logical_id=parent_id
        )
        bindings[ref.location] = binding
        if before is None:
            allocated.append(binding)
    if parent and plan:
        for ref, identity in old.items():
            if ref not in plan.inherited_base:
                if ref not in plan.retired:
                    raise IdentityError("Base identity plan is incomplete")
                deleted.append(
                    IdentityTombstone(
                        logical_id=identity,
                        occurrence=ref,
                        last_active_revision_id=parent.revision_id,
                        deletion_revision_id=revision.revision_id,
                        reason=plan.retired[ref],
                    )
                )
        for accepted in plan.transformations:
            relationships.append(
                LineageRelationship(
                    kind=accepted.evidence.kind,
                    revision_id=revision.revision_id,
                    base_ids=tuple(old[ref] for ref in accepted.base),
                    target_ids=tuple(bindings[ref.location].logical_id for ref in accepted.target),
                    continuation_id=old[accepted.continuation[0]]
                    if accepted.continuation
                    else None,
                    candidate_index=accepted.index,
                )
            )
    snapshot = IdentitySnapshot(
        lineage_id=lineage_id,
        normalization_config_digest=config.scene.normalization.alias_digest,
        matching_config_digest=config.matching_digest,
        history=(*history, revision),
        bindings=tuple(bindings.values()),
        allocations=alloc + tuple(allocations),
        tombstones=(parent.tombstones if parent else ()) + tuple(deleted),
        relationships=(parent.relationships if parent else ()) + tuple(relationships),
        checksum="0" * 64,
    )
    _validate(snapshot, doc, config.limits, check_checksum=False)
    return (
        _seal(snapshot, config.limits),
        tuple(inherited),
        tuple(allocated),
        tuple(deleted),
        tuple(relationships),
    )


def _engine_document(document: ScriptDocumentV2, limits: SnapshotLimits) -> _Document:
    try:
        return _index_document(document, limits)
    except IdentityError:
        raise
    except ValueError as exc:
        raise IdentityError(str(exc)) from exc


class IdentityEngine:
    """Stage and finalize one revision at a time in a caller-owned lineage."""

    def __init__(self, config: LineageConfig = LineageConfig()) -> None:
        self.config = config

    def initialize(
        self,
        document: ScriptDocumentV2,
        *,
        lineage_id: str,
        revision_id: str,
    ) -> IdentitySnapshot:
        lineage_id, revision_id = _label(lineage_id), _label(revision_id)
        doc = _engine_document(document, self.config.limits)
        revision = _revision(
            lineage_id, revision_id, doc, self.config.matching_digest, None, _EMPTY_DECISIONS
        )
        return _commit(doc, revision, lineage_id, self.config, None, None)[0]

    def advance(
        self,
        base_document: ScriptDocumentV2,
        target_document: ScriptDocumentV2,
        *,
        base_snapshot: IdentitySnapshot,
        target_revision_id: str,
        decisions: Sequence[IdentityDecision] = (),
        known_revisions: Sequence[RevisionRecord] = (),
    ) -> LineageUpdateResult:
        target_revision_id = _label(target_revision_id)
        config = self.config
        if len(decisions) > config.max_decisions:
            raise IdentityDecisionError("Identity decision limit exceeded")
        if (
            base_snapshot.matching_config_digest != config.matching_digest
            or base_snapshot.normalization_config_digest != config.scene.normalization.alias_digest
        ):
            raise SnapshotValidationError("Incompatible identity matching or normalization policy")
        current = _engine_document(base_document, config.limits)
        _validate(base_snapshot, current, config.limits)
        if len(base_snapshot.history) >= config.limits.max_revisions:
            raise IdentityError("Identity revision history limit exceeded")
        if target_revision_id in {record.revision_id for record in base_snapshot.history}:
            raise IdentityError("Target revision identifier already exists in the parent chain")
        known = (
            _known_revisions(base_snapshot, known_revisions, config.limits)
            if known_revisions
            else {}
        )
        following = _engine_document(target_document, config.limits)
        previously_known = known.get(target_revision_id)
        if previously_known is not None and (
            previously_known.parent_revision_id != base_snapshot.revision_id
            or previously_known.binding_fingerprint != following.binding
        ):
            raise IdentityError("Target revision identifier refers to a different revision")
        context = _hash(
            ["decision-context", base_snapshot.checksum, target_revision_id, following.binding]
        )
        ordered = tuple(sorted(set(decisions), key=lambda d: _json(d.model_dump(mode="json"))))
        if any(d.context_key != context for d in ordered):
            raise IdentityDecisionError("Stale identity decision for a different revision pair")
        correspondence = analyze_correspondence(
            base_document,
            target_document,
            scene_config=config.scene,
            element_config=config.element_policy,
            transformation_config=config.transformation,
        )
        plan = _Planner(
            base_document, target_document, current, following, correspondence, ordered, config
        )
        plan.plan(ordered)
        diagnostics = tuple(sorted(plan.diagnostics))
        if plan.pending:
            return LineageUpdateResult(
                context, None, tuple(plan.pending), ordered, correspondence, diagnostics=diagnostics
            )
        revision = _revision(
            base_snapshot.lineage_id,
            target_revision_id,
            following,
            config.matching_digest,
            base_snapshot.revision,
            _hash([d.model_dump(mode="json") for d in ordered]),
        )
        if previously_known is not None and previously_known != revision:
            raise IdentityError(
                "Target revision identifier refers to inconsistent identity decisions"
            )
        snapshot, inherited, allocated, deleted, relationships = _commit(
            following,
            revision,
            base_snapshot.lineage_id,
            config,
            base_snapshot,
            plan,
        )
        return LineageUpdateResult(
            context,
            snapshot,
            (),
            ordered,
            correspondence,
            inherited,
            allocated,
            deleted,
            relationships,
            diagnostics,
        )
