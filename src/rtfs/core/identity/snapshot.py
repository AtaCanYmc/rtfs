from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, fields
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from rtfs.core.identity.canonical import FINGERPRINT_VERSION, fingerprint_document_v2
from rtfs.core.identity.errors import IdentityError, SnapshotValidationError
from rtfs.core.identity.normalization import NORMALIZATION_VERSION
from rtfs.core.models_v2 import (
    DialogueV2,
    DualDialogueGroup,
    SceneElementV2,
    SceneV2,
    ScriptDocumentV2,
    validate_ast_v2,
)

IDENTITY_POLICY_VERSION = "1"
NodeKind = Literal["scene", "preamble_element", "scene_element", "dual_turn", "dialogue_segment"]
Label = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
LogicalId = Annotated[
    str,
    Field(
        pattern=r"^(scene|preamble_element|scene_element|dual_turn|dialogue_segment):[a-f0-9]{64}$"
    ),
]
Index = Annotated[int, Field(ge=0)]
Location = tuple[int | None, tuple[int, ...]]
_LABEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_ELEMENT_SCHEMA: TypeAdapter[SceneElementV2] = TypeAdapter(SceneElementV2)


class _Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, allow_inf_nan=False)


class IdentityOccurrence(_Record):
    kind: NodeKind
    scene_index: Index | None
    path: Annotated[tuple[Index, ...], Field(max_length=3)]
    parser_id: Annotated[str, Field(min_length=1, max_length=1024)] | None
    element_type: Annotated[str, Field(min_length=1, max_length=32)] | None

    @model_validator(mode="after")
    def _shape(self) -> IdentityOccurrence:
        n = len(self.path)
        if self.kind == "scene":
            valid = self.scene_index is not None and n == 0 and self.element_type is None
        elif self.kind in ("preamble_element", "scene_element"):
            valid = (
                n == 1
                and self.element_type
                in {
                    "action",
                    "dialogue",
                    "dual_dialogue",
                    "transition",
                    "note",
                    "section",
                    "synopsis",
                    "shot",
                    "lyric",
                    "page_break",
                }
                and (self.scene_index is None) == (self.kind == "preamble_element")
            )
        elif self.kind == "dual_turn":
            valid = n == 2 and self.element_type == "dialogue"
        else:
            valid = n in (2, 3) and self.element_type in ("parenthetical", "line")
        if not valid or (self.parser_id is None) != (self.kind == "dialogue_segment"):
            raise IdentityError("Invalid identity occurrence shape")
        return self

    @property
    def location(self) -> Location:
        return self.scene_index, self.path

    @property
    def parent_location(self) -> Location | None:
        if self.kind in ("scene", "preamble_element"):
            return None
        return self.scene_index, self.path[:-1]


class RevisionRecord(_Record):
    revision_id: Label
    parent_revision_id: Label | None
    revision_key: Digest
    binding_fingerprint: Digest
    semantic_fingerprint: Digest
    decision_digest: Digest


class NodeIdentityBinding(_Record):
    logical_id: LogicalId
    occurrence: IdentityOccurrence
    parent_logical_id: LogicalId | None


class IdentityAllocation(_Record):
    logical_id: LogicalId
    kind: NodeKind
    revision_id: Label
    occurrence_index: Index


class IdentityTombstone(_Record):
    logical_id: LogicalId
    occurrence: IdentityOccurrence
    last_active_revision_id: Label
    deletion_revision_id: Label
    reason: Literal["deleted", "explicit", "transformation"]


class LineageRelationship(_Record):
    kind: Literal["split", "merge"]
    revision_id: Label
    base_ids: tuple[LogicalId, ...]
    target_ids: tuple[LogicalId, ...]
    continuation_id: LogicalId | None
    candidate_index: Index


class IdentitySnapshot(_Record):
    schema_version: Literal["1"] = "1"
    lineage_id: Label
    identity_policy_version: Literal["1"] = "1"
    fingerprint_version: Literal["1"] = "1"
    normalization_version: Literal["1"] = "1"
    normalization_config_digest: Digest
    matching_config_digest: Digest
    history: Annotated[tuple[RevisionRecord, ...], Field(min_length=1)]
    bindings: tuple[NodeIdentityBinding, ...]
    allocations: tuple[IdentityAllocation, ...]
    tombstones: tuple[IdentityTombstone, ...] = ()
    relationships: tuple[LineageRelationship, ...] = ()
    checksum: Digest

    @property
    def revision(self) -> RevisionRecord:
        return self.history[-1]

    @property
    def revision_id(self) -> str:
        return self.revision.revision_id


@dataclass(frozen=True)
class SnapshotLimits:
    max_nodes: int = 80_000
    max_revisions: int = 1_000
    max_allocations: int = 200_000
    max_snapshot_bytes: int = 64 * 1024 * 1024
    max_document_bytes: int = 64 * 1024 * 1024
    max_json_depth: int = 32

    def __post_init__(self) -> None:
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or value < 1:
                raise IdentityError(f"{field.name} must be a positive integer")


DEFAULT_LIMITS = SnapshotLimits()
_EMPTY_DECISIONS = hashlib.sha256(b"[]").hexdigest()
_CHECKSUM_FIELD_LENGTH = len(b',"checksum":"' + b"0" * 64 + b'"')


def _json(value: object) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def _hash(value: object) -> str:
    return hashlib.sha256(_json(value)).hexdigest()


def _label(value: str) -> str:
    if not isinstance(value, str) or not _LABEL_RE.fullmatch(value):
        raise IdentityError("Invalid lineage or revision identifier")
    return value


def _revision_key(
    lineage: str,
    policy: str,
    parent_key: str | None,
    revision: RevisionRecord,
) -> str:
    return _hash(
        [
            "revision",
            IDENTITY_POLICY_VERSION,
            lineage,
            policy,
            parent_key,
            revision.revision_id,
            revision.binding_fingerprint,
            revision.semantic_fingerprint,
            revision.decision_digest,
        ]
    )


def _logical_id(kind: NodeKind, revision_key: str, occurrence_index: int) -> str:
    digest = _hash(["allocation", IDENTITY_POLICY_VERSION, revision_key, kind, occurrence_index])
    return f"{kind}:{digest}"


@dataclass
class _Document:
    occurrences: tuple[IdentityOccurrence, ...]
    binding: str
    semantic: str

    def by_location(self) -> dict[Location, IdentityOccurrence]:
        return {ref.location: ref for ref in self.occurrences}


def _index_document(doc: ScriptDocumentV2, limits: SnapshotLimits) -> _Document:
    if not isinstance(doc, ScriptDocumentV2) or doc.schema_version != "2.0":
        raise IdentityError("Identity requires ScriptDocumentV2")
    occurrences: list[IdentityOccurrence] = []
    hasher = hashlib.sha256(b"rtfs-identity-document-1\n")
    size = 0

    def add(ref: IdentityOccurrence) -> None:
        if len(occurrences) >= limits.max_nodes:
            raise IdentityError("Identity document node limit exceeded")
        occurrences.append(ref)

    def feed(domain: bytes, payload: object) -> None:
        nonlocal size
        raw = _json(payload)
        size += len(raw) + len(domain) + 1
        if size > limits.max_document_bytes:
            raise IdentityError("Identity document byte limit exceeded")
        hasher.update(domain)
        hasher.update(raw)
        hasher.update(b"\n")

    def element(
        el: SceneElementV2, scene: int | None, path: tuple[int, ...], kind: NodeKind
    ) -> None:
        add(
            IdentityOccurrence(
                kind=kind, scene_index=scene, path=path, parser_id=el.id, element_type=el.type
            )
        )
        if isinstance(el, DualDialogueGroup):
            for index, turn in enumerate(el.turns):
                element(turn, scene, (*path, index), "dual_turn")
        elif isinstance(el, DialogueV2):
            if el.segments:
                kinds = (segment.kind for segment in el.segments)
            else:
                kinds = (
                    "parenthetical" if i < len(el.parentheticals) else "line"
                    for i in range(len(el.parentheticals) + len(el.lines))
                )
            for index, segment_kind in enumerate(kinds):
                add(
                    IdentityOccurrence(
                        kind="dialogue_segment",
                        scene_index=scene,
                        path=(*path, index),
                        parser_id=None,
                        element_type=segment_kind,
                    )
                )

    def feed_element(domain: bytes, item: SceneElementV2) -> None:
        payload = item.model_dump(mode="python", warnings="error")
        _ELEMENT_SCHEMA.validate_python(payload)
        feed(domain, payload)

    if not isinstance(doc.scenes, list) or not isinstance(doc.preamble, list):
        raise IdentityError("Invalid AST v2 scene or preamble collection")
    header = doc.model_dump(mode="python", exclude={"scenes", "preamble"}, warnings="error")
    ScriptDocumentV2.model_validate(header)
    feed(b"D", header)
    for i, item in enumerate(doc.preamble):
        element(item, None, (i,), "preamble_element")
        feed_element(b"P", item)
    for i, scene in enumerate(doc.scenes):
        add(
            IdentityOccurrence(
                kind="scene", scene_index=i, path=(), parser_id=scene.id, element_type=None
            )
        )
        if not isinstance(scene.elements, list):
            raise IdentityError("Invalid AST v2 element collection")
        scene_header = scene.model_dump(mode="python", exclude={"elements"}, warnings="error")
        SceneV2.model_validate(scene_header)
        feed(b"S", scene_header)
        for j, item in enumerate(scene.elements):
            element(item, i, (j,), "scene_element")
            feed_element(b"E", item)
    errors = validate_ast_v2(doc)
    if errors:
        raise IdentityError(f"Invalid AST v2: {errors[0]}")
    return _Document(tuple(occurrences), hasher.hexdigest(), fingerprint_document_v2(doc))


def _checksum(snapshot: IdentitySnapshot, limits: SnapshotLimits) -> str:
    body = _json(snapshot.model_dump(mode="json", exclude={"checksum"}))
    if len(body) + _CHECKSUM_FIELD_LENGTH > limits.max_snapshot_bytes:
        raise SnapshotValidationError("Identity snapshot byte limit exceeded")
    return hashlib.sha256(body).hexdigest()


def _parent_compatible(child: IdentityOccurrence, parent: IdentityOccurrence) -> bool:
    if child.kind == "scene_element":
        return parent.kind == "scene"
    if child.kind == "dual_turn":
        return parent.element_type == "dual_dialogue"
    if child.kind == "dialogue_segment":
        return parent.element_type == "dialogue"
    return False


def _validate_history(
    snapshot: IdentitySnapshot,
) -> tuple[dict[str, RevisionRecord], dict[str, int]]:
    revisions = {}
    parent = None
    for record in snapshot.history:
        parent_id = parent.revision_id if parent else None
        parent_key = parent.revision_key if parent else None
        if (
            record.revision_id in revisions
            or record.parent_revision_id != parent_id
            or record.revision_key
            != _revision_key(
                snapshot.lineage_id, snapshot.matching_config_digest, parent_key, record
            )
        ):
            raise SnapshotValidationError("Invalid, duplicate, or cyclic revision history")
        revisions[record.revision_id] = record
        parent = record
    return revisions, {name: index for index, name in enumerate(revisions)}


def _validate_ledgers(snapshot: IdentitySnapshot, current: _Document | None) -> None:
    revisions, order = _validate_history(snapshot)
    allocations: dict[str, IdentityAllocation] = {}
    slots = set()
    for allocation in snapshot.allocations:
        record = revisions.get(allocation.revision_id)
        slot = (allocation.revision_id, allocation.occurrence_index)
        if (
            record is None
            or allocation.logical_id in allocations
            or slot in slots
            or allocation.logical_id
            != _logical_id(allocation.kind, record.revision_key, allocation.occurrence_index)
        ):
            raise SnapshotValidationError("Invalid historical identity allocation")
        allocations[allocation.logical_id] = allocation
        slots.add(slot)

    active: dict[Location, NodeIdentityBinding] = {}
    accounted: set[str] = set()
    parser_ids: set[str] = set()
    sibling_extent: dict[tuple[Location | None, bool], tuple[int, int]] = {}
    for binding in snapshot.bindings:
        ref = binding.occurrence
        allocated = allocations.get(binding.logical_id)
        if (
            allocated is None
            or allocated.kind != ref.kind
            or binding.logical_id in accounted
            or ref.location in active
        ):
            raise SnapshotValidationError("Invalid or duplicate active identity binding")
        if ref.parser_id is not None:
            if ref.parser_id in parser_ids:
                raise SnapshotValidationError("Duplicate parser identity in active bindings")
            parser_ids.add(ref.parser_id)
        group = (ref.parent_location, ref.kind == "scene")
        index = ref.path[-1] if ref.path else ref.scene_index
        assert index is not None
        count, maximum = sibling_extent.get(group, (0, -1))
        sibling_extent[group] = (count + 1, max(maximum, index))
        active[ref.location] = binding
        accounted.add(binding.logical_id)
    if any(count != maximum + 1 for count, maximum in sibling_extent.values()):
        raise SnapshotValidationError("Active occurrence indices are not contiguous")
    for binding in snapshot.bindings:
        parent_at = binding.occurrence.parent_location
        if (
            binding.occurrence.element_type == "dual_dialogue"
            and sibling_extent.get((binding.occurrence.location, False), (0, 0))[0] < 2
        ):
            raise SnapshotValidationError("Active dual dialogue group is missing turns")
        if parent_at is None:
            if binding.parent_logical_id is not None:
                raise SnapshotValidationError("Root binding must have no parent")
        else:
            ancestor = active.get(parent_at)
            if (
                ancestor is None
                or ancestor.logical_id != binding.parent_logical_id
                or not _parent_compatible(binding.occurrence, ancestor.occurrence)
            ):
                raise SnapshotValidationError("Invalid active identity parent")

    retired: dict[str, int] = {}
    for tombstone in snapshot.tombstones:
        identity = tombstone.logical_id
        allocated = allocations.get(identity)
        deletion = revisions.get(tombstone.deletion_revision_id)
        if (
            allocated is None
            or allocated.kind != tombstone.occurrence.kind
            or identity in accounted
            or deletion is None
            or deletion.parent_revision_id != tombstone.last_active_revision_id
            or order[allocated.revision_id] >= order[deletion.revision_id]
        ):
            raise SnapshotValidationError("Invalid identity tombstone")
        retired[identity] = order[deletion.revision_id]
        accounted.add(identity)
    if accounted != allocations.keys():
        raise SnapshotValidationError("Allocation ledger has unaccounted identities")

    if current is not None:
        if (
            snapshot.revision.binding_fingerprint != current.binding
            or snapshot.revision.semantic_fingerprint != current.semantic
        ):
            raise SnapshotValidationError("Snapshot does not bind to the supplied document")
        if len(active) != len(current.occurrences):
            raise SnapshotValidationError("Snapshot does not cover all document occurrences")
        for index, ref in enumerate(current.occurrences):
            current_binding = active.get(ref.location)
            if current_binding is None or current_binding.occurrence != ref:
                raise SnapshotValidationError("Snapshot has an invalid document occurrence")
            record_allocation = allocations[current_binding.logical_id]
            if (
                record_allocation.revision_id == snapshot.revision_id
                and record_allocation.occurrence_index != index
            ):
                raise SnapshotValidationError("Snapshot has an invalid allocation occurrence index")

    relation_slots: set[tuple[str, str, str]] = set()
    for relation in snapshot.relationships:
        at = order.get(relation.revision_id, 0)
        base, target = set(relation.base_ids), set(relation.target_ids)
        expected = (1, 2) if relation.kind == "split" else (2, 1)
        if (
            at == 0
            or (len(relation.base_ids), len(relation.target_ids)) != expected
            or (len(base), len(target)) != expected
            or base & target != ({relation.continuation_id} if relation.continuation_id else set())
        ):
            raise SnapshotValidationError("Invalid lineage relationship")
        for side, identities, instant in (("base", base, at - 1), ("target", target, at)):
            for identity in identities:
                allocated = allocations.get(identity)
                relation_slot = (relation.revision_id, side, identity)
                if (
                    allocated is None
                    or allocated.kind != "scene"
                    or relation_slot in relation_slots
                    or not order[allocated.revision_id]
                    <= instant
                    < retired.get(identity, len(order))
                ):
                    raise SnapshotValidationError("Invalid lineage relationship identity")
                relation_slots.add(relation_slot)
        if any(retired.get(identity) != at for identity in base - target) or any(
            order[allocations[identity].revision_id] != at for identity in target - base
        ):
            raise SnapshotValidationError("Invalid lineage relationship creation or retirement")


def _validate(
    snapshot: IdentitySnapshot,
    current: _Document | None,
    limits: SnapshotLimits,
    *,
    check_checksum: bool = True,
) -> None:
    if (
        snapshot.schema_version != "1"
        or snapshot.identity_policy_version != IDENTITY_POLICY_VERSION
        or snapshot.fingerprint_version != FINGERPRINT_VERSION
        or snapshot.normalization_version != NORMALIZATION_VERSION
    ):
        raise SnapshotValidationError("Incompatible snapshot version")
    if (
        len(snapshot.bindings) > limits.max_nodes
        or len(snapshot.history) > limits.max_revisions
        or len(snapshot.allocations) > limits.max_allocations
        or len(snapshot.tombstones) > limits.max_allocations
        or len(snapshot.relationships) > limits.max_allocations
    ):
        raise SnapshotValidationError("Identity snapshot record limit exceeded")
    depth = 5 if snapshot.bindings or snapshot.tombstones else 3
    if depth > limits.max_json_depth:
        raise SnapshotValidationError("Identity snapshot nesting limit exceeded")
    if check_checksum and snapshot.checksum != _checksum(snapshot, limits):
        raise SnapshotValidationError("Identity snapshot checksum mismatch")
    _validate_ledgers(snapshot, current)


def validate_identity_snapshot(
    snapshot: IdentitySnapshot,
    document: ScriptDocumentV2 | None = None,
    *,
    limits: SnapshotLimits = DEFAULT_LIMITS,
) -> None:
    try:
        current = _index_document(document, limits) if document is not None else None
        _validate(snapshot, current, limits)
    except SnapshotValidationError:
        raise
    except ValueError as exc:
        raise SnapshotValidationError(str(exc)) from exc


def _seal(snapshot: IdentitySnapshot, limits: SnapshotLimits) -> IdentitySnapshot:
    return snapshot.model_copy(update={"checksum": _checksum(snapshot, limits)})


def dump_identity_snapshot(
    snapshot: IdentitySnapshot,
    *,
    limits: SnapshotLimits = DEFAULT_LIMITS,
) -> str:
    validate_identity_snapshot(snapshot, limits=limits)
    raw = _json(snapshot.model_dump(mode="json"))
    if len(raw) > limits.max_snapshot_bytes:
        raise SnapshotValidationError("Identity snapshot byte limit exceeded")
    return raw.decode("utf-8")


def _check_json(raw: bytes, limits: SnapshotLimits) -> None:
    depth = 0
    quoted = escaped = False
    for char in raw:
        if quoted:
            if escaped:
                escaped = False
            elif char == 92:
                escaped = True
            elif char == 34:
                quoted = False
        elif char == 34:
            quoted = True
        elif char in (91, 123):
            depth += 1
            if depth > limits.max_json_depth:
                raise SnapshotValidationError("Identity snapshot nesting limit exceeded")
        elif char in (93, 125):
            depth -= 1

    def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
        data = dict(pairs)
        if len(data) != len(pairs):
            raise SnapshotValidationError("Duplicate identity snapshot JSON field")
        return data

    def invalid_constant(value: str) -> None:
        raise SnapshotValidationError(f"Non-finite identity snapshot value: {value}")

    json.loads(raw, object_pairs_hook=unique, parse_constant=invalid_constant)


def load_identity_snapshot(
    data: str | bytes,
    document: ScriptDocumentV2 | None = None,
    *,
    limits: SnapshotLimits = DEFAULT_LIMITS,
) -> IdentitySnapshot:
    if len(data) > limits.max_snapshot_bytes:
        raise SnapshotValidationError("Identity snapshot byte limit exceeded")
    raw = data.encode("utf-8") if isinstance(data, str) else data
    if len(raw) > limits.max_snapshot_bytes:
        raise SnapshotValidationError("Identity snapshot byte limit exceeded")
    try:
        _check_json(raw, limits)
        snapshot = IdentitySnapshot.model_validate_json(raw)
        validate_identity_snapshot(snapshot, document, limits=limits)
    except SnapshotValidationError:
        raise
    except ValueError as exc:
        raise SnapshotValidationError(str(exc)) from exc
    return snapshot
