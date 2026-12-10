from __future__ import annotations

from dataclasses import replace
from itertools import zip_longest
from typing import Any

from pydantic import ValidationError

from rtfs.core.identity.normalization import normalize_scene_heading, normalize_text
from rtfs.core.identity.snapshot import (
    DEFAULT_LIMITS as SNAPSHOT_LIMITS,
)
from rtfs.core.identity.snapshot import (
    IdentitySnapshot,
    SnapshotValidationError,
    _check_json,
    _hash,
    _json,
)
from rtfs.core.models_v2 import ScriptDocumentV2

from .models import (
    DEFAULT_LIMITS,
    Endpoint,
    Header,
    Insert,
    NodePayload,
    Order,
    PatchLimits,
    PatchOperation,
    PatchValidationError,
    Remove,
    Replace,
    SemanticPatch,
    Transform,
    UpdateValue,
)
from .plan import plan
from .projection import digest


def op_id(operation: PatchOperation) -> str:
    return _hash(
        ["rtfs-patch-operation-1", operation.model_dump(mode="json", exclude={"id", "depends_on"})]
    )


def patch_id(header: Header, operations: tuple[PatchOperation, ...]) -> str:
    return _hash(
        [
            "rtfs-semantic-patch-1",
            header.model_dump(mode="json"),
            [(operation.id, operation.depends_on) for operation in operations],
        ]
    )


def _canonical(value: UpdateValue, operation_id: str) -> None:
    def strings(item: object) -> bool:
        if isinstance(item, str):
            return item == normalize_text(item)
        if isinstance(item, list):
            return all(strings(entry) for entry in item)
        if isinstance(item, dict):
            return all(strings(entry) for entry in item.values())
        return True

    valid = strings(value.model_dump(mode="json"))
    if value.type == "scene":
        valid = valid and value.heading == normalize_scene_heading(value.heading)
    if value.type == "metadata":
        if value.title_page is not None:
            extra = value.title_page.extra
            valid = valid and extra == tuple(sorted(extra)) and len(extra) == len(dict(extra))
        valid = valid and all(
            entry.page_numbers == tuple(sorted(set(entry.page_numbers)))
            for entry in value.revisions
        )
    if value.type in ("action", "dialogue", "line", "parenthetical"):
        valid = valid and all(run.text for run in value.inline)
        if value.type == "dialogue" and value.representation == "ordered":
            valid = valid and not value.inline
    if not valid:
        raise PatchValidationError("invalid_payload", "Payload is not canonical", operation_id)


def _payload(entries: tuple[NodePayload, ...], operation: PatchOperation) -> tuple:
    for entry in entries:
        _canonical(entry.value, operation.id)
        correct = (
            entry.value.type == entry.state.subtype and digest(entry.value) == entry.state.digest
        )
        if entry.value.type == "dialogue":
            correct = correct and ((entry.value.dual is None) == (entry.state.kind == "dual_turn"))
        if not correct:
            raise PatchValidationError(
                "invalid_payload", "Payload digest or type mismatch", operation.id
            )
    return tuple(entry.state for entry in entries)


def _shape(operation: PatchOperation, header: Header, target: dict) -> dict[str, Any]:
    if isinstance(operation, Insert):
        return {
            "op": "insert",
            "nodes": _payload(operation.nodes, operation),
            "anchor": operation.anchor,
        }
    if isinstance(operation, Remove):
        return {
            "op": "remove",
            "nodes": _payload(operation.nodes, operation),
            "previous_anchor": operation.previous_anchor,
        }
    if isinstance(operation, Transform):
        return {
            "op": "transform",
            "relationship": operation.relationship,
            "before": _payload(operation.before, operation),
            "after": _payload(operation.after, operation),
            "allocated": operation.allocated,
            "retired": operation.retired,
        }
    if isinstance(operation, Order):
        return {
            "op": "order",
            "collection": operation.collection,
            "before": operation.before,
            "after": operation.after,
        }
    _canonical(operation.before, operation.id)
    _canonical(operation.after, operation.id)
    ref = operation.target
    expected = target.get(ref.logical_id) if ref is not None else None
    kind = ref.subtype if ref is not None else "metadata"
    if (
        operation.before.type != kind
        or operation.after.type != kind
        or (ref is not None and expected is None)
        or digest(operation.before) != (ref.digest if ref else header.source.metadata_digest)
        or digest(operation.after)
        != (expected.digest if expected else header.target.metadata_digest)
    ):
        raise PatchValidationError(
            "invalid_payload", "Update type or precondition mismatch", operation.id
        )
    if isinstance(operation, Replace) and operation.before.type == "dialogue":
        assert operation.after.type == "dialogue"
        if ref is None or any(
            (value.dual is None) != (ref.kind == "dual_turn")
            for value in (operation.before, operation.after)
        ):
            raise PatchValidationError(
                "invalid_payload", "Invalid dialogue dual marker", operation.id
            )
    return {"op": "replace", "target": ref}


def _check_payload_limits(value: object, limits: PatchLimits, level: int = 0) -> None:
    if level > limits.max_depth:
        raise PatchValidationError("resource_limit", "Patch nesting limit exceeded")
    if isinstance(value, str) and len(value) > limits.max_text_chars:
        raise PatchValidationError("resource_limit", "Patch string limit exceeded")
    if isinstance(value, dict):
        for key, element in value.items():
            _check_payload_limits(key, limits, level + 1)
            _check_payload_limits(element, limits, level + 1)
    elif isinstance(value, (list, tuple)):
        for element in value:
            _check_payload_limits(element, limits, level + 1)


def validate_semantic_patch(
    patch: SemanticPatch,
    *,
    before_document: ScriptDocumentV2 | None = None,
    after_document: ScriptDocumentV2 | None = None,
    before_snapshot: IdentitySnapshot | None = None,
    after_snapshot: IdentitySnapshot | None = None,
    limits: PatchLimits = DEFAULT_LIMITS,
) -> None:
    """Validate the contract, optionally also proving its exact endpoint bindings."""
    if not isinstance(patch, SemanticPatch):
        raise PatchValidationError("invalid_model", "Expected SemanticPatch")
    header = patch.header
    if (
        not isinstance(header, Header)
        or not isinstance(header.source, Endpoint)
        or not isinstance(header.target, Endpoint)
        or not isinstance(patch.operations, tuple)
        or not all(
            isinstance(op, (Insert, Remove, Replace, Order, Transform)) for op in patch.operations
        )
    ):
        raise PatchValidationError("invalid_model", "Malformed patch envelope")
    if (
        len(patch.operations) > limits.max_operations
        or max(len(header.source.nodes), len(header.target.nodes)) > limits.max_nodes
        or sum(len(operation.depends_on) for operation in patch.operations)
        > limits.max_dependency_edges
    ):
        raise PatchValidationError(
            "resource_limit", "Patch node, operation or dependency limit exceeded"
        )
    try:
        payload = patch.model_dump(mode="json", warnings="error")
        encoded = _json(payload)
        if len(encoded) > limits.max_json_bytes:
            raise PatchValidationError("resource_limit", "Patch byte limit exceeded")
        SemanticPatch.model_validate_json(encoded)
    except PatchValidationError:
        raise
    except (ValueError, TypeError) as exc:
        raise PatchValidationError("invalid_model", str(exc)) from exc
    _check_payload_limits(payload, limits)
    same_revision = header.source.revision_id == header.target.revision_id
    if same_revision and header.source != header.target:
        raise PatchValidationError("invalid_binding", "Same revision must have identical endpoints")
    relationships = tuple(op.relationship for op in patch.operations if isinstance(op, Transform))
    # Policy 1 imposes one deterministic execution chain. This also precludes dependency cycles.
    seen: set[str] = set()
    previous: tuple[str, ...] = ()
    target = {node.logical_id: node for node in header.target.nodes}
    for operation, expected in zip_longest(patch.operations, plan(header, relationships)):
        if operation is None or expected is None:
            raise PatchValidationError("invalid_coverage", "Patch operation coverage is incomplete")
        if (
            operation.id in seen
            or operation.depends_on != previous
            or operation.id != op_id(operation)
        ):
            raise PatchValidationError(
                "invalid_dependency", "Non-canonical operation ID or dependency", operation.id
            )
        seen.add(operation.id)
        previous = (operation.id,)
        if len(_json(operation.model_dump(mode="json"))) > limits.max_operation_bytes:
            raise PatchValidationError(
                "resource_limit", "Operation payload limit exceeded", operation.id
            )
        if _shape(operation, header, target) != expected:
            raise PatchValidationError(
                "invalid_coverage", "Conflicting, incomplete or misplaced operation", operation.id
            )
    if patch.patch_id != patch_id(header, patch.operations):
        raise PatchValidationError("invalid_digest", "Patch digest mismatch")
    context = (before_document, after_document, before_snapshot, after_snapshot)
    if any(item is not None for item in context):
        if (
            before_document is None
            or after_document is None
            or before_snapshot is None
            or after_snapshot is None
        ):
            raise PatchValidationError(
                "invalid_binding", "Supply both documents and both snapshots"
            )
        from .compiler import _bound

        try:
            source, dest, certified = _bound(
                before_document, after_document, before_snapshot, after_snapshot, limits
            )
        except (SnapshotValidationError, ValueError) as exc:
            raise PatchValidationError("invalid_binding", str(exc)) from exc
        if (
            header.lineage_id != before_snapshot.lineage_id
            or header.source != source[0]
            or header.target != dest[0]
            or relationships != certified
        ):
            raise PatchValidationError(
                "invalid_binding", "Patch does not bind to the supplied revisions"
            )


def dump_semantic_patch(patch: SemanticPatch, *, limits: PatchLimits = DEFAULT_LIMITS) -> str:
    validate_semantic_patch(patch, limits=limits)
    return _json(patch.model_dump(mode="json")).decode("utf-8")


def load_semantic_patch(
    data: str | bytes, *, limits: PatchLimits = DEFAULT_LIMITS
) -> SemanticPatch:
    if len(data) > limits.max_json_bytes:
        raise PatchValidationError("resource_limit", "Patch byte limit exceeded")
    try:
        raw = data.encode("utf-8") if isinstance(data, str) else data
        if len(raw) > limits.max_json_bytes:
            raise PatchValidationError("resource_limit", "Patch byte limit exceeded")
        raw.decode("utf-8")
        try:
            _check_json(raw, replace(SNAPSHOT_LIMITS, max_json_depth=limits.max_depth))
        except SnapshotValidationError as exc:
            message = (
                str(exc).replace("Identity snapshot", "Patch").replace("identity snapshot", "patch")
            )
            code = "resource_limit" if "nesting limit" in message else "invalid_json"
            raise PatchValidationError(code, message) from exc
        patch = SemanticPatch.model_validate_json(raw)
    except (ValueError, UnicodeError, ValidationError) as exc:
        if isinstance(exc, PatchValidationError):
            raise
        raise PatchValidationError("invalid_json", str(exc)) from exc
    validate_semantic_patch(patch, limits=limits)
    return patch
