"""Native AST v2 semantic revision comparison (initial Milestone 19A API)."""

from rtfs.core.identity.errors import SnapshotValidationError

from .compare import semantic_diff
from .models import (
    Candidate,
    Change,
    ChangeKind,
    Diagnostic,
    EntityKind,
    FieldChange,
    LineageCompatibilityError,
    Occurrence,
    SemanticDiffConfig,
    SemanticDiffError,
    SemanticDiffResult,
    SemanticDiffSummary,
    StructuralEvidence,
    TextChange,
    Uncertainty,
    Unchanged,
)
from .patch import (
    PatchCompilationError,
    PatchLimits,
    PatchOperation,
    PatchValidationError,
    SemanticPatch,
    compile_semantic_patch,
    dump_semantic_patch,
    load_semantic_patch,
    validate_semantic_patch,
)

__all__ = [
    "PatchCompilationError",
    "PatchLimits",
    "PatchOperation",
    "PatchValidationError",
    "SemanticPatch",
    "compile_semantic_patch",
    "dump_semantic_patch",
    "load_semantic_patch",
    "validate_semantic_patch",
    "Candidate",
    "Change",
    "ChangeKind",
    "Diagnostic",
    "EntityKind",
    "FieldChange",
    "LineageCompatibilityError",
    "Occurrence",
    "SemanticDiffConfig",
    "SemanticDiffError",
    "SemanticDiffResult",
    "SemanticDiffSummary",
    "SnapshotValidationError",
    "StructuralEvidence",
    "TextChange",
    "Uncertainty",
    "Unchanged",
    "semantic_diff",
]
