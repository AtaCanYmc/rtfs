from __future__ import annotations

from dataclasses import replace

from pydantic import TypeAdapter

from rtfs.core.identity.snapshot import (
    DEFAULT_LIMITS as SNAPSHOT_LIMITS,
)
from rtfs.core.identity.snapshot import (
    IdentitySnapshot,
    LineageRelationship,
    _json,
    validate_identity_snapshot,
)
from rtfs.core.models_v2 import ScriptDocumentV2
from rtfs.core.revision.compare import semantic_diff
from rtfs.core.revision.evidence import _validate_ancestry
from rtfs.core.revision.models import SemanticDiffConfig, SemanticDiffResult

from .models import (
    DEFAULT_LIMITS,
    Endpoint,
    Header,
    Metadata,
    NodePayload,
    PatchCompilationError,
    PatchLimits,
    PatchOperation,
    PatchValidationError,
    SemanticPatch,
)
from .plan import plan
from .projection import project
from .validation import op_id, patch_id, validate_semantic_patch

_Projected = tuple[Endpoint, Metadata, dict[str, NodePayload]]
_OPERATION: TypeAdapter[PatchOperation] = TypeAdapter(PatchOperation)
_DIFF_CONFIG = SemanticDiffConfig()


def _bound(
    before: ScriptDocumentV2,
    after: ScriptDocumentV2,
    a: IdentitySnapshot,
    b: IdentitySnapshot,
    limits: PatchLimits,
) -> tuple[_Projected, _Projected, tuple[LineageRelationship, ...]]:
    if not isinstance(a, IdentitySnapshot) or not isinstance(b, IdentitySnapshot):
        raise PatchCompilationError(
            "snapshots_required", "Both finalized identity snapshots are required"
        )
    if not isinstance(before, ScriptDocumentV2) or not isinstance(after, ScriptDocumentV2):
        raise PatchCompilationError("invalid_document", "Both documents must be native AST v2")
    if max(len(a.bindings), len(b.bindings)) > limits.max_nodes:
        raise PatchCompilationError("resource_limit", "Patch node limit exceeded")
    snapshot_limits = replace(SNAPSHOT_LIMITS, max_nodes=limits.max_nodes)
    validate_identity_snapshot(a, before, limits=snapshot_limits)
    validate_identity_snapshot(b, after, limits=snapshot_limits)
    prior = _validate_ancestry(a, b)
    if len(b.history) > len(a.history) + 1:
        raise PatchCompilationError(
            "unsupported_history",
            "Patch policy 1 requires the same revision or a direct descendant",
        )
    relationships = tuple(item for item in b.relationships if item.revision_id not in prior)
    return project(before, a), project(after, b), relationships


def _complete_diff(
    report: SemanticDiffResult,
    before: ScriptDocumentV2,
    after: ScriptDocumentV2,
    a: IdentitySnapshot,
    b: IdentitySnapshot,
    config: SemanticDiffConfig,
) -> None:
    if report.mode != "identity" or report.status != "complete":
        raise PatchCompilationError(
            "incomplete_diff", "A complete identity-backed diff is required when supplying a report"
        )
    current = semantic_diff(before, after, before_snapshot=a, after_snapshot=b, config=config)
    if current != report:
        raise PatchCompilationError(
            "stale_diff", "Supplied diff differs from recomputed endpoint evidence"
        )


def compile_semantic_patch(
    before_document: ScriptDocumentV2,
    after_document: ScriptDocumentV2,
    *,
    before_snapshot: IdentitySnapshot | None = None,
    after_snapshot: IdentitySnapshot | None = None,
    diff: SemanticDiffResult | None = None,
    diff_config: SemanticDiffConfig = _DIFF_CONFIG,
    limits: PatchLimits = DEFAULT_LIMITS,
) -> SemanticPatch:
    """Compile exact semantic intentions from validated snapshots without applying them."""
    if before_snapshot is None or after_snapshot is None:
        raise PatchCompilationError(
            "snapshots_required", "Both finalized identity snapshots are required"
        )
    try:
        source, target, relationships = _bound(
            before_document, after_document, before_snapshot, after_snapshot, limits
        )
        if diff is not None:
            _complete_diff(
                diff, before_document, after_document, before_snapshot, after_snapshot, diff_config
            )
        a, old_meta, old = source
        b, new_meta, new = target
        header = Header(
            format="native-ast-v2-patch-1",
            operations_version="1",
            ast_version="2.0",
            normalization_version="1",
            fingerprint_version="1",
            identity_version="1",
            compilation_policy="snapshot-subtrees-1",
            lineage_id=before_snapshot.lineage_id,
            source=a,
            target=b,
        )
        payload_bytes = len(_json(header.model_dump(mode="json")))
        if payload_bytes > limits.max_json_bytes:
            raise PatchCompilationError("resource_limit", "Patch endpoint byte limit exceeded")
        operations: list[PatchOperation] = []
        for spec in plan(header, relationships):
            if (
                len(operations) >= limits.max_operations
                or len(operations) > limits.max_dependency_edges
            ):
                raise PatchCompilationError(
                    "resource_limit", "Operation or dependency limit exceeded"
                )
            kind = spec["op"]
            if kind == "insert" or kind == "remove":
                values = new if kind == "insert" else old
                spec["nodes"] = tuple(values[row.logical_id] for row in spec["nodes"])
            elif kind == "transform":
                spec["before"] = tuple(old[row.logical_id] for row in spec["before"])
                spec["after"] = tuple(new[row.logical_id] for row in spec["after"])
            elif kind == "replace":
                row = spec["target"]
                spec["before"] = old_meta if row is None else old[row.logical_id].value
                spec["after"] = new_meta if row is None else new[row.logical_id].value
            current = _OPERATION.validate_python(
                {
                    **spec,
                    "id": "0" * 64,
                    "preconditions": "source-and-ordered-intermediate",
                    "depends_on": (operations[-1].id,) if operations else (),
                }
            )
            size = len(_json(current.model_dump(mode="json")))
            payload_bytes += size
            if size > limits.max_operation_bytes or payload_bytes > limits.max_json_bytes:
                raise PatchCompilationError(
                    "resource_limit", "Operation or patch byte limit exceeded"
                )
            operations.append(current.model_copy(update={"id": op_id(current)}))
        ordered = tuple(operations)
        patch = SemanticPatch(header=header, operations=ordered, patch_id=patch_id(header, ordered))
        validate_semantic_patch(patch, limits=limits)
        return patch
    except PatchCompilationError:
        raise
    except PatchValidationError as exc:
        raise PatchCompilationError(exc.code, str(exc), exc.operation_id) from exc
    except (ValueError, TypeError) as exc:
        raise PatchCompilationError("invalid_binding", str(exc)) from exc
