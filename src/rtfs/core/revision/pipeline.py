"""Surface-neutral revision pipeline shared by the CLI, MCP server and HTTP API (Milestone 19D).

Every function accepts serialized artifacts (AST v2 JSON documents, identity snapshots, semantic
patches) as ``str``, ``bytes`` or an already-decoded JSON object, and returns JSON-ready
dictionaries. Nothing here touches the filesystem or the network.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, Literal

from pydantic import TypeAdapter

from rtfs.core.identity.errors import SnapshotValidationError
from rtfs.core.identity.normalization import NormalizationConfig
from rtfs.core.identity.similarity import SceneMatchingConfig
from rtfs.core.models_v2 import ScriptDocumentV2

from .compare import semantic_diff
from .patch import (
    PatchApplyError,
    PatchCompilationError,
    PatchValidationError,
    SemanticPatch,
    apply_semantic_patch,
    compile_semantic_patch,
    dump_semantic_patch,
    load_semantic_patch,
)
from .patch.models import PatchError

Payload = str | bytes | Mapping[str, Any]
DocumentInput = Payload | ScriptDocumentV2
ExportFormat = Literal["json", "fountain", "fdx", "txt"]
EXPORT_FORMATS: tuple[ExportFormat, ...] = ("json", "fountain", "fdx", "txt")
MAX_INPUT_BYTES = 16 * 1024 * 1024


class RevisionInputError(ValueError):
    """A serialized artifact could not be decoded."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


def _bytes(payload: Payload, what: str, limit: int) -> bytes:
    if isinstance(payload, Mapping):
        try:
            data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise RevisionInputError("invalid_input", f"{what} is not valid JSON: {exc}") from exc
    elif isinstance(payload, str):
        data = payload.encode("utf-8")
    elif isinstance(payload, bytes):
        data = payload
    else:
        raise RevisionInputError("invalid_input", f"{what} must be a JSON string or object")
    if len(data) > limit:
        raise RevisionInputError("resource_limit", f"{what} exceeds {limit} bytes")
    return data


def load_document(payload: DocumentInput, *, limit: int = MAX_INPUT_BYTES) -> ScriptDocumentV2:
    """Decode and validate an AST v2 JSON document; parsed documents pass through."""
    from rtfs.exporters.v2 import load_json_v2

    if isinstance(payload, ScriptDocumentV2):
        return payload
    try:
        return load_json_v2(_bytes(payload, "Document", limit))
    except RevisionInputError:
        raise
    except (ValueError, UnicodeError) as exc:
        raise RevisionInputError("invalid_document", f"Invalid AST v2 document: {exc}") from exc


def load_snapshot(
    payload: Payload, document: ScriptDocumentV2, *, limit: int = MAX_INPUT_BYTES
) -> Any:
    """Decode an identity snapshot and prove it binds ``document``."""
    from rtfs.identity import load_identity_snapshot

    data = _bytes(payload, "Snapshot", limit)
    try:
        return load_identity_snapshot(data, document)
    except SnapshotValidationError:
        raise
    except (ValueError, UnicodeError) as exc:
        raise SnapshotValidationError(str(exc)) from exc


def load_patch(payload: Payload, *, limit: int = MAX_INPUT_BYTES) -> SemanticPatch:
    """Decode and statically validate a semantic patch."""
    return load_semantic_patch(_bytes(payload, "Patch", limit))


def identity_engine() -> Any:
    """The identity engine used by the CLI without aliases, so snapshots interoperate."""
    from rtfs.identity import IdentityEngine, LineageConfig

    return IdentityEngine(
        LineageConfig(scene=SceneMatchingConfig(normalization=NormalizationConfig("tolerant")))
    )


def _snapshot_json(snapshot: Any) -> dict[str, Any]:
    from rtfs.identity import dump_identity_snapshot

    value: dict[str, Any] = json.loads(dump_identity_snapshot(snapshot))
    return value


def diff(
    before: DocumentInput,
    after: DocumentInput,
    *,
    before_snapshot: Payload | None = None,
    after_snapshot: Payload | None = None,
) -> dict[str, Any]:
    """Describe the semantic difference between two AST v2 documents.

    Without snapshots the report uses bounded correspondence. With both snapshots it uses the
    validated identity chain.
    """
    a, b = load_document(before), load_document(after)
    if (before_snapshot is None) != (after_snapshot is None):
        raise RevisionInputError("invalid_input", "Supply both snapshots or neither")
    snapshots: dict[str, Any] = {}
    if before_snapshot is not None and after_snapshot is not None:
        snapshots = {
            "before_snapshot": load_snapshot(before_snapshot, a),
            "after_snapshot": load_snapshot(after_snapshot, b),
        }
    report: dict[str, Any] = semantic_diff(a, b, **snapshots).model_dump(mode="json")
    return report


def init_identity(document: DocumentInput, *, lineage_id: str, revision_id: str) -> dict[str, Any]:
    """Start a lineage: allocate logical identities for a first revision."""
    snapshot = identity_engine().initialize(
        load_document(document), lineage_id=lineage_id, revision_id=revision_id
    )
    return {
        "status": "finalized",
        "lineage": snapshot.lineage_id,
        "revision": snapshot.revision_id,
        "snapshot": _snapshot_json(snapshot),
    }


def advance_identity(
    snapshot: Payload,
    before: DocumentInput,
    after: DocumentInput,
    *,
    revision_id: str,
    decisions: list[Any] | str | bytes | None = None,
) -> dict[str, Any]:
    """Advance a lineage to a new revision, or report the decisions it still needs."""
    from rtfs.identity import IdentityDecision

    a, b = load_document(before), load_document(after)
    base = load_snapshot(snapshot, a)
    adapter: TypeAdapter[list[IdentityDecision]] = TypeAdapter(list[IdentityDecision])
    try:
        if decisions is None:
            chosen: list[IdentityDecision] = []
        elif isinstance(decisions, str | bytes):
            chosen = adapter.validate_json(_bytes(decisions, "Decisions", MAX_INPUT_BYTES))
        else:
            chosen = adapter.validate_python(decisions)
    except ValueError as exc:
        raise RevisionInputError("invalid_input", f"Invalid decisions: {exc}") from exc
    result = identity_engine().advance(
        a, b, base_snapshot=base, target_revision_id=revision_id, decisions=chosen
    )
    return {
        "status": "pending" if result.snapshot is None else "finalized",
        "lineage": base.lineage_id,
        "revision": revision_id,
        "context_key": result.context_key,
        "pending": [group.model_dump(mode="json") for group in result.pending],
        "diagnostics": list(result.diagnostics),
        "snapshot": None if result.snapshot is None else _snapshot_json(result.snapshot),
    }


def compile_patch(
    before: DocumentInput,
    after: DocumentInput,
    *,
    before_snapshot: Payload,
    after_snapshot: Payload,
) -> dict[str, Any]:
    """Compile a semantic patch from two documents and their finalized snapshots."""
    a, b = load_document(before), load_document(after)
    patch = compile_semantic_patch(
        a,
        b,
        before_snapshot=load_snapshot(before_snapshot, a),
        after_snapshot=load_snapshot(after_snapshot, b),
    )
    counts: dict[str, int] = {}
    for operation in patch.operations:
        counts[operation.op] = counts.get(operation.op, 0) + 1
    return {
        "status": "compiled",
        "patch_id": patch.patch_id,
        "source_revision_id": patch.header.source.revision_id,
        "target_revision_id": patch.header.target.revision_id,
        "operations": counts,
        "patch": json.loads(dump_semantic_patch(patch)),
    }


def apply_patch(
    patch: Payload,
    document: DocumentInput,
    *,
    snapshot: Payload,
    target_format: ExportFormat = "json",
    strict: bool = False,
) -> dict[str, Any]:
    """Apply a patch to its exact source revision and render the result.

    Raises :class:`PatchApplyError` with structured conflicts when the revision does not match.
    With ``strict=True`` a lossy Fountain, FDX or TXT rendering raises ``StrictExportError``.
    """
    from rtfs.exporters.v2 import export_fdx_v2, export_fountain_v2, export_json_v2, export_txt_v2

    if target_format not in EXPORT_FORMATS:
        raise RevisionInputError("invalid_input", f"Unsupported target_format: {target_format}")
    parsed = load_patch(patch)
    source = load_document(document)
    result = apply_semantic_patch(parsed, source, snapshot=load_snapshot(snapshot, source))
    if target_format == "json":
        rendered = export_json_v2(result.document)
    elif target_format == "fountain":
        rendered = export_fountain_v2(result.document, strict=strict)
    elif target_format == "fdx":
        rendered = export_fdx_v2(result.document, strict=strict)
    else:
        rendered = export_txt_v2(result.document, strict=strict)
    return {
        "status": result.status,
        "patch_id": result.patch_id,
        "source_revision_id": result.source_revision_id,
        "target_revision_id": result.target_revision_id,
        "format": target_format,
        "content": rendered.content,
        "losses": [loss.model_dump(mode="json") for loss in rendered.losses],
        "element_ids": dict(result.element_ids),
    }


def error_payload(exc: Exception) -> dict[str, Any]:
    """A stable JSON description of a pipeline failure for every surface."""
    from rtfs.exporters.v2 import StrictExportError

    if isinstance(exc, PatchApplyError):
        status = "conflict"
    elif isinstance(exc, SnapshotValidationError):
        status = "invalid_snapshot"
    elif isinstance(exc, PatchValidationError | PatchCompilationError):
        status = "invalid_patch"
    elif isinstance(exc, StrictExportError):
        status = "export_loss"
    else:
        status = "invalid_input"
    payload: dict[str, Any] = {
        "status": status,
        "code": getattr(exc, "code", status),
        "error": str(exc),
    }
    if isinstance(exc, PatchError) and exc.operation_id is not None:
        payload["operation_id"] = exc.operation_id
    if isinstance(exc, PatchApplyError):
        payload["conflicts"] = [conflict.model_dump(mode="json") for conflict in exc.conflicts]
    if isinstance(exc, StrictExportError):
        payload["losses"] = [loss.model_dump(mode="json") for loss in exc.losses]
    return payload
