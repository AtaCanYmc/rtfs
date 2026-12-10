from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, JsonValue

from rtfs.core.identity import (
    ElementMatchingConfig,
    SceneMatchingConfig,
    SimilarityWeights,
    SnapshotLimits,
)
from rtfs.core.identity.correspondence import TransformationConfig
from rtfs.core.identity.snapshot import LineageRelationship

Mode = Literal["correspondence", "identity"]
EntityKind = Literal[
    "document", "scene", "preamble_element", "scene_element", "dual_turn", "dialogue_segment"
]
ChangeKind = Literal["modified", "added", "removed", "reordered", "reparented", "split", "merge"]


class SemanticDiffError(ValueError):
    """Invalid input or incompatible lineage for semantic comparison."""


class LineageCompatibilityError(SemanticDiffError):
    """Snapshots cannot establish the requested ancestry."""


class Record(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid", allow_inf_nan=False)


class Occurrence(Record):
    side: Literal["before", "after"]
    revision_id: str | None = None
    kind: EntityKind
    scene_index: int | None = None
    path: tuple[int, ...] = ()
    subtype: str | None = None
    logical_id: str | None = None
    parent_logical_id: str | None = None

    @property
    def parent_path(self) -> tuple[int | None, tuple[int, ...]] | None:
        if self.path and (self.scene_index is not None or len(self.path) > 1):
            return self.scene_index, self.path[:-1]
        return None


class TextChange(Record):
    kind: Literal["insert", "delete", "replace"]
    before_range: tuple[int, int]
    after_range: tuple[int, int]
    before: str
    after: str


class FieldChange(Record):
    field: str
    before: JsonValue
    after: JsonValue
    category: Literal["content", "formatting", "metadata"]
    tolerant_equivalent: bool | None = None
    text_changes: tuple[TextChange, ...] = ()
    text_detail: Literal["available", "omitted", "disabled", "inapplicable"] = "inapplicable"


class Candidate(Record):
    kind: Literal["split", "merge"]
    index: int
    before: tuple[Occurrence, ...]
    after: tuple[Occurrence, ...]
    score: float
    base_coverage: float
    target_coverage: float
    ordered_fraction: float


class StructuralEvidence(Record):
    relationship: LineageRelationship
    allocated_ids: tuple[str, ...]
    retired_ids: tuple[str, ...]


class Change(Record):
    id: str
    kind: ChangeKind
    entity: EntityKind
    before: tuple[Occurrence, ...] = ()
    after: tuple[Occurrence, ...] = ()
    fields: tuple[FieldChange, ...] = ()
    before_value: dict[str, JsonValue] | None = None
    after_value: dict[str, JsonValue] | None = None
    evidence: Literal["document", "correspondence", "identity", "lineage"]
    score: float | None = None
    speaker_key_agrees: bool | None = None
    descendant_changes: bool = False
    structure: StructuralEvidence | None = None


class Uncertainty(Record):
    reason: Literal["ambiguous", "budget", "transformation"]
    before: tuple[Occurrence, ...] = ()
    after: tuple[Occurrence, ...] = ()
    score: float | None = None


class Unchanged(Record):
    before: Occurrence
    after: Occurrence


class Diagnostic(Record):
    code: str
    message: str


class SemanticDiffSummary(Record):
    counts: dict[str, int]
    unchanged: dict[str, int]
    change_records: int
    omitted_changes: int
    ambiguous_occurrences: int
    unresolved_occurrences: int
    omitted_uncertainties: int
    omitted_diagnostics: int
    omitted_text_details: int
    omitted_unchanged: int


class SemanticDiffResult(Record):
    version: Literal["1"] = "1"
    mode: Mode
    status: Literal["complete", "partial", "unresolved"]
    lineage_id: str | None = None
    before_revision_id: str | None = None
    after_revision_id: str | None = None
    changes: tuple[Change, ...]
    uncertainty: tuple[Uncertainty, ...]
    unchanged: tuple[Unchanged, ...]
    candidates: tuple[Candidate, ...]
    conflicts: tuple[tuple[int, ...], ...]
    diagnostics: tuple[Diagnostic, ...]
    summary: SemanticDiffSummary


# Preserve a scene anchor when stable action and heading gain or lose their first speaker.
_DIFF_SCENES = SceneMatchingConfig(
    weights=SimilarityWeights(
        action=0.41, heading=0.30, dialogue=0.20, characters=0.09, context=0.10
    )
)


@dataclass(frozen=True)
class SemanticDiffConfig:
    scene: SceneMatchingConfig = _DIFF_SCENES
    elements: ElementMatchingConfig | None = None
    transformations: TransformationConfig = TransformationConfig()
    snapshots: SnapshotLimits = SnapshotLimits()
    text_details: bool = True
    max_text_chars: int = 4_096
    max_text_work: int = 1_000_000
    max_changes: int = 25_000
    max_change_bytes: int = 32 * 1024 * 1024
    max_uncertainties: int = 10_000
    max_diagnostics: int = 100
    include_unchanged: bool = False
    max_unchanged: int = 10_000

    def __post_init__(self) -> None:
        for name in (
            "max_text_chars",
            "max_text_work",
            "max_changes",
            "max_uncertainties",
            "max_diagnostics",
            "max_change_bytes",
            "max_unchanged",
        ):
            limit = getattr(self, name)
            if type(limit) is not int or limit < 0:
                raise ValueError(f"{name} must be a non-negative integer")
