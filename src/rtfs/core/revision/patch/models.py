from __future__ import annotations

from dataclasses import dataclass, fields
from typing import Annotated, Literal

from pydantic import Field

from rtfs.core.identity.snapshot import Digest, Label, LineageRelationship, LogicalId, NodeKind
from rtfs.core.revision.models import Record

Format = Literal["native-ast-v2-patch-1"]
Subtype = Literal[
    "scene",
    "action",
    "dialogue",
    "dual_dialogue",
    "transition",
    "shot",
    "section",
    "synopsis",
    "note",
    "lyric",
    "page_break",
    "line",
    "parenthetical",
]


class PatchError(ValueError):
    def __init__(self, code: str, message: str, operation_id: str | None = None) -> None:
        self.code = code
        self.operation_id = operation_id
        super().__init__(message)


class PatchCompilationError(PatchError):
    """Compilation could not establish complete executable intentions."""


class PatchValidationError(PatchError):
    """The patch failed structural, graph, integrity or binding validation."""


class StyleRun(Record):
    text: str
    bold: bool
    italic: bool
    underline: bool
    strike: bool


class TitlePage(Record):
    title: str | None
    credit: str | None
    author: str | None
    source: str | None
    draft_date: str | None
    contact: str | None
    copyright: str | None
    extra: tuple[tuple[str, str], ...]


class Revision(Record):
    color: str | None
    date: str | None
    label: str | None
    page_numbers: tuple[int, ...]


class Metadata(Record):
    type: Literal["metadata"] = "metadata"
    title: str
    year: int | None
    media_type: Literal["movie", "tv"]
    writers: tuple[str, ...]
    title_page: TitlePage | None
    revisions: tuple[Revision, ...]


class SceneValue(Record):
    type: Literal["scene"] = "scene"
    heading: str
    external_scene_number: str | None
    int_ext: str | None
    location: str | None
    time_of_day: str | None


class ActionValue(Record):
    type: Literal["action"] = "action"
    text: str
    inline: tuple[StyleRun, ...]


class SegmentValue(Record):
    type: Literal["line", "parenthetical"]
    text: str
    inline: tuple[StyleRun, ...]


class DialogueValue(Record):
    type: Literal["dialogue"] = "dialogue"
    cue: str
    dual: bool | None
    representation: Literal["ordered", "legacy"]
    inline: tuple[StyleRun, ...]


class GroupValue(Record):
    type: Literal["dual_dialogue"] = "dual_dialogue"


class TextValue(Record):
    type: Literal["transition", "shot", "synopsis", "note", "lyric"]
    text: str


class SectionValue(Record):
    type: Literal["section"] = "section"
    text: str
    level: Annotated[int, Field(ge=1, le=6)]


class PageBreakValue(Record):
    type: Literal["page_break"] = "page_break"
    page_number: Annotated[int, Field(ge=1)] | None


NodeValue = Annotated[
    SceneValue
    | ActionValue
    | SegmentValue
    | DialogueValue
    | GroupValue
    | TextValue
    | SectionValue
    | PageBreakValue,
    Field(discriminator="type"),
]
UpdateValue = Annotated[
    SceneValue
    | ActionValue
    | SegmentValue
    | DialogueValue
    | GroupValue
    | TextValue
    | SectionValue
    | PageBreakValue
    | Metadata,
    Field(discriminator="type"),
]


class NodeState(Record):
    logical_id: LogicalId
    kind: NodeKind
    subtype: Subtype
    parent_id: LogicalId | None
    index: Annotated[int, Field(ge=0)]
    digest: Digest


class NodePayload(Record):
    state: NodeState
    value: NodeValue


class Endpoint(Record):
    revision_id: Label
    revision_key: Digest
    snapshot_checksum: Digest
    ast_binding: Digest
    semantic_digest: Digest
    metadata_digest: Digest
    nodes: tuple[NodeState, ...]


class Header(Record):
    format: Format
    operations_version: Literal["1"]
    ast_version: Literal["2.0"]
    normalization_version: Literal["1"]
    fingerprint_version: Literal["1"]
    identity_version: Literal["1"]
    compilation_policy: Literal["snapshot-subtrees-1"]
    lineage_id: Label
    source: Endpoint
    target: Endpoint


class Collection(Record):
    kind: Literal["scenes", "preamble", "children"]
    parent_id: LogicalId | None = None


class Anchor(Record):
    collection: Collection
    after_id: LogicalId | None


class Operation(Record):
    id: Digest
    depends_on: tuple[Digest, ...]
    preconditions: Literal["source-and-ordered-intermediate"]


class Insert(Operation):
    op: Literal["insert"] = "insert"
    anchor: Anchor
    nodes: Annotated[tuple[NodePayload, ...], Field(min_length=1)]


class Remove(Operation):
    op: Literal["remove"] = "remove"
    previous_anchor: Anchor
    nodes: Annotated[tuple[NodePayload, ...], Field(min_length=1)]


class Replace(Operation):
    op: Literal["replace"] = "replace"
    target: NodeState | None
    before: UpdateValue
    after: UpdateValue


class Order(Operation):
    op: Literal["order"] = "order"
    collection: Collection
    before: tuple[LogicalId, ...]
    after: tuple[LogicalId, ...]


class Transform(Operation):
    op: Literal["transform"] = "transform"
    relationship: LineageRelationship
    before: Annotated[tuple[NodePayload, ...], Field(min_length=1)]
    after: Annotated[tuple[NodePayload, ...], Field(min_length=1)]
    allocated: tuple[LogicalId, ...]
    retired: tuple[LogicalId, ...]


PatchOperation = Annotated[Insert | Remove | Replace | Order | Transform, Field(discriminator="op")]


class SemanticPatch(Record):
    header: Header
    operations: tuple[PatchOperation, ...]
    patch_id: Digest


@dataclass(frozen=True)
class PatchLimits:
    max_json_bytes: int = 64 * 1024 * 1024
    max_nodes: int = 80_000
    max_operations: int = 40_000
    max_dependency_edges: int = 40_000
    max_operation_bytes: int = 16 * 1024 * 1024
    max_text_chars: int = 2_000_000
    max_depth: int = 32

    def __post_init__(self) -> None:
        for item in fields(self):
            value = getattr(self, item.name)
            if type(value) is not int or not 1 <= value:
                raise ValueError(f"{item.name} must be a positive integer")
        if self.max_depth > 128:
            raise ValueError("max_depth cannot exceed 128")


DEFAULT_LIMITS = PatchLimits()
