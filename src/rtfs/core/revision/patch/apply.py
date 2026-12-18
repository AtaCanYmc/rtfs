"""Transactional application of semantic patches (Milestone 19C)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from dataclasses import replace as dc_replace
from typing import Literal

from rtfs.core.identity.canonical import _canonical_metadata
from rtfs.core.identity.errors import SnapshotValidationError
from rtfs.core.identity.snapshot import DEFAULT_LIMITS as SNAPSHOT_LIMITS
from rtfs.core.identity.snapshot import (
    IdentitySnapshot,
    NodeIdentityBinding,
    NodeKind,
    _json,
    validate_identity_snapshot,
)
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueSegment,
    DialogueV2,
    DualDialogueGroup,
    InlineSpan,
    LyricElement,
    NoteElement,
    PageBreakElement,
    RevisionMetadata,
    SceneElementV2,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
    SectionElement,
    ShotElement,
    SynopsisElement,
    TitlePageMetadata,
    TransitionV2,
    validate_ast_v2,
)
from rtfs.core.revision.fields import node
from rtfs.core.revision.models import Occurrence, Record

from .models import (
    DEFAULT_LIMITS,
    Anchor,
    Collection,
    Endpoint,
    Insert,
    Metadata,
    NodePayload,
    NodeState,
    NodeValue,
    Order,
    PatchError,
    PatchLimits,
    PatchValidationError,
    Remove,
    Replace,
    SemanticPatch,
    StyleRun,
    Subtype,
    Transform,
)
from .projection import _value, digest, project, semantic_digest
from .validation import validate_semantic_patch

ConflictCode = Literal[
    "lineage_mismatch",
    "revision_mismatch",
    "metadata_mismatch",
    "missing_node",
    "unexpected_node",
    "type_mismatch",
    "moved_node",
    "value_mismatch",
    "anchor_missing",
    "membership_mismatch",
    "postcondition_failed",
    "unrepresentable",
]
Scope = tuple[str, str | None]
_SCENES: Scope = ("scenes", None)
_PREAMBLE: Scope = ("preamble", None)
_TEXT_TYPES: dict[str, Callable[..., SceneElementV2]] = {
    "transition": TransitionV2,
    "shot": ShotElement,
    "synopsis": SynopsisElement,
    "note": NoteElement,
    "lyric": LyricElement,
}


class PatchConflict(Record):
    """One reason a patch cannot be applied to the supplied revision."""

    code: ConflictCode
    message: str
    operation_id: str | None = None
    logical_id: str | None = None


class PatchApplyError(PatchError):
    """Application was refused; nothing was produced and no input was changed."""

    def __init__(
        self,
        code: str,
        message: str,
        conflicts: tuple[PatchConflict, ...] = (),
        operation_id: str | None = None,
    ) -> None:
        self.conflicts = conflicts
        super().__init__(code, message, operation_id)


@dataclass(frozen=True)
class PatchApplyResult:
    """The target revision reproduced from the source revision.

    ``document`` matches the patch target's strict semantic projection and logical identity tree.
    ``element_ids`` maps each logical identity to the AST ``id`` it received; dialogue segments
    have no AST ``id`` and are omitted.
    """

    status: Literal["applied", "already_applied"]
    patch_id: str
    source_revision_id: str
    target_revision_id: str
    document: ScriptDocumentV2
    nodes: tuple[NodeState, ...]
    element_ids: tuple[tuple[str, str], ...]


@dataclass
class _Node:
    kind: NodeKind
    subtype: Subtype
    parent: str | None
    value: NodeValue
    element_id: str | None


@dataclass
class _State:
    nodes: dict[str, _Node] = field(default_factory=dict)
    lists: dict[Scope, list[str]] = field(default_factory=dict)
    metadata: Metadata | None = None

    def scope(self, logical_id: str) -> Scope:
        item = self.nodes[logical_id]
        if item.kind == "scene":
            return _SCENES
        if item.kind == "preamble_element":
            return _PREAMBLE
        return ("children", item.parent)

    def members(self, scope: Scope) -> list[str]:
        return self.lists.setdefault(scope, [])

    def subtree(self, logical_id: str) -> Iterator[str]:
        yield logical_id
        for child in self.lists.get(("children", logical_id), ()):
            yield from self.subtree(child)

    def preorder(self) -> Iterator[tuple[str, int]]:
        for root in (_PREAMBLE, _SCENES):
            for index, key in enumerate(self.lists.get(root, ())):
                yield from self._walk(key, index)

    def _walk(self, key: str, index: int) -> Iterator[tuple[str, int]]:
        yield key, index
        for position, child in enumerate(self.lists.get(("children", key), ())):
            yield from self._walk(child, position)

    def detach(self, root: str) -> None:
        self.members(self.scope(root)).remove(root)
        for key in list(self.subtree(root)):
            self.lists.pop(("children", key), None)
            del self.nodes[key]

    def attach(self, payload: NodePayload, position: int | None) -> None:
        row = payload.state
        self.nodes[row.logical_id] = _Node(
            row.kind, row.subtype, row.parent_id, payload.value, None
        )
        members = self.members(self.scope(row.logical_id))
        members.insert(len(members) if position is None else position, row.logical_id)


def _scope_of(collection: Collection) -> Scope:
    return (collection.kind, collection.parent_id)


class _Conflicts:
    def __init__(self, operation_id: str | None = None) -> None:
        self.items: list[PatchConflict] = []
        self.operation_id = operation_id

    def add(self, code: ConflictCode, message: str, logical_id: str | None = None) -> None:
        self.items.append(
            PatchConflict(
                code=code,
                message=message,
                operation_id=self.operation_id,
                logical_id=logical_id,
            )
        )

    def raise_if_any(self, code: str, message: str) -> None:
        if self.items:
            raise PatchApplyError(code, message, tuple(self.items), self.operation_id)


def _drift(actual: Endpoint, expected: Endpoint, lineage_ok: bool) -> tuple[PatchConflict, ...]:
    out = _Conflicts()
    if not lineage_ok:
        out.add("lineage_mismatch", "Snapshot lineage differs from the patch lineage")
    if actual.metadata_digest != expected.metadata_digest:
        out.add("metadata_mismatch", "Document metadata differs from the patch source")
    have = {row.logical_id: row for row in actual.nodes}
    want = {row.logical_id: row for row in expected.nodes}
    for key, row in want.items():
        other = have.get(key)
        if other is None:
            out.add("missing_node", "Patch source node is absent", key)
        elif (other.kind, other.subtype) != (row.kind, row.subtype):
            out.add("type_mismatch", "Node kind or subtype differs from the patch source", key)
        elif (other.parent_id, other.index) != (row.parent_id, row.index):
            out.add("moved_node", "Node parent or position differs from the patch source", key)
        elif other.digest != row.digest:
            out.add("value_mismatch", "Node value differs from the patch source", key)
    for key in have.keys() - want.keys():
        out.add("unexpected_node", "Node is not part of the patch source", key)
    if not out.items:
        out.add(
            "revision_mismatch",
            f"Revision {actual.revision_id!r} is semantically equal to the patch source "
            f"{expected.revision_id!r} but is not the exact bound revision",
        )
    return tuple(out.items)


def _check_live(state: _State, row: NodeState, out: _Conflicts) -> None:
    item = state.nodes.get(row.logical_id)
    if item is None:
        out.add("missing_node", "Node to change is absent", row.logical_id)
    elif (item.kind, item.subtype) != (row.kind, row.subtype):
        out.add("type_mismatch", "Node kind or subtype changed", row.logical_id)
    elif item.parent != row.parent_id:
        out.add("moved_node", "Node parent changed", row.logical_id)
    elif digest(item.value) != row.digest:
        out.add("value_mismatch", "Node value no longer matches the patch", row.logical_id)


def _check_subtrees(
    state: _State, payloads: tuple[NodePayload, ...], out: _Conflicts
) -> tuple[str, ...]:
    """Require the live subtrees of the payload roots to be exactly the payload nodes."""
    keys = {payload.state.logical_id for payload in payloads}
    roots = tuple(
        payload.state.logical_id
        for payload in payloads
        if payload.state.parent_id is None or payload.state.parent_id not in keys
    )
    for payload in payloads:
        _check_live(state, payload.state, out)
    if out.items:
        return roots
    live = [key for root in roots for key in state.subtree(root)]
    if live != [payload.state.logical_id for payload in payloads]:
        for key in set(live) - keys:
            out.add("unexpected_node", "Subtree gained a node the patch does not own", key)
        for key in keys - set(live):
            out.add("missing_node", "Node is no longer part of the subtree", key)
        if not out.items:
            out.add("membership_mismatch", "Subtree order differs from the patch payload")
    return roots


def _place(state: _State, anchor: Anchor, out: _Conflicts) -> int | None:
    scope = _scope_of(anchor.collection)
    if scope[1] is not None and scope[1] not in state.nodes:
        out.add("missing_node", "Insertion parent is absent", scope[1])
        return None
    members = state.members(scope)
    if anchor.after_id is None:
        return 0
    if anchor.after_id not in members:
        out.add("anchor_missing", "Insertion anchor is not a live sibling", anchor.after_id)
        return None
    return members.index(anchor.after_id) + 1


def _attach_subtree(
    state: _State, payloads: tuple[NodePayload, ...], position: int | None, out: _Conflicts
) -> None:
    for payload in payloads:
        if payload.state.logical_id in state.nodes:
            out.add("unexpected_node", "Inserted identity already exists", payload.state.logical_id)
    out.raise_if_any("conflict", "Insertion conflicts with the current revision")
    root, *rest = payloads
    state.attach(root, position)
    for payload in rest:
        row = payload.state
        if row.parent_id is None or row.parent_id not in state.nodes:
            out.add("missing_node", "Inserted node parent is absent", row.logical_id)
        elif len(state.members(("children", row.parent_id))) != row.index:
            out.add(
                "membership_mismatch", "Inserted child position is not contiguous", row.logical_id
            )
        else:
            state.attach(payload, None)
    out.raise_if_any("conflict", "Insertion conflicts with the current revision")


def _replace(state: _State, op: Replace, out: _Conflicts) -> None:
    if op.target is None:
        assert state.metadata is not None and op.after.type == "metadata"
        if digest(state.metadata) != digest(op.before):
            out.add("metadata_mismatch", "Metadata no longer matches the patch")
        out.raise_if_any("conflict", "Replace precondition failed")
        state.metadata = op.after
        return
    assert op.after.type != "metadata"
    # Static validation proved digest(op.before) == op.target.digest and the after shape.
    _check_live(state, op.target, out)
    out.raise_if_any("conflict", "Replace precondition failed")
    state.nodes[op.target.logical_id].value = op.after


def _remove(state: _State, op: Remove, out: _Conflicts) -> None:
    (root, *_) = _check_subtrees(state, op.nodes, out)
    out.raise_if_any("conflict", "Remove precondition failed")
    state.detach(root)


def _insert(state: _State, op: Insert, out: _Conflicts) -> None:
    position = _place(state, op.anchor, out)
    out.raise_if_any("conflict", "Insert anchor precondition failed")
    _attach_subtree(state, op.nodes, position, out)


def _transform(state: _State, op: Transform, out: _Conflicts) -> None:
    roots = _check_subtrees(state, op.before, out)
    out.raise_if_any("conflict", "Transform precondition failed")
    scenes = state.members(_SCENES)
    position = min(scenes.index(key) for key in roots)
    for key in roots:
        state.detach(key)
    groups: list[list[NodePayload]] = []
    for payload in op.after:
        if payload.state.kind == "scene":
            groups.append([])
        groups[-1].append(payload)
    for offset, group in enumerate(groups):
        _attach_subtree(state, tuple(group), position + offset, out)


def _order(state: _State, op: Order, out: _Conflicts) -> None:
    scope = _scope_of(op.collection)
    if scope[1] is not None and scope[1] not in state.nodes:
        out.add("missing_node", "Ordered collection parent is absent", scope[1])
        out.raise_if_any("conflict", "Order precondition failed")
    members = state.members(scope)
    if sorted(members) != sorted(op.after):
        for key in set(members) ^ set(op.after):
            out.add("membership_mismatch", "Collection membership differs from target order", key)
        out.raise_if_any("conflict", "Order precondition failed")
    members[:] = op.after


def _source_state(
    document: ScriptDocumentV2,
    snapshot: IdentitySnapshot,
    metadata: Metadata,
    entries: dict[str, NodePayload],
) -> _State:
    state = _State(metadata=metadata)
    for binding in snapshot.bindings:
        payload = entries[binding.logical_id]
        element = _element(document, binding)
        state.nodes[binding.logical_id] = _Node(
            payload.state.kind,
            payload.state.subtype,
            payload.state.parent_id,
            payload.value,
            getattr(element, "id", None),
        )
    for key in sorted(state.nodes, key=lambda key: entries[key].state.index):
        state.members(state.scope(key)).append(key)
    return state


def _spans(runs: tuple[StyleRun, ...]) -> list[InlineSpan]:
    return [
        InlineSpan(
            text=run.text,
            bold=run.bold,
            italic=run.italic,
            underline=run.underline,
            strike=run.strike,
        )
        for run in runs
    ]


class _Builder:
    def __init__(self, state: _State) -> None:
        self.state = state
        self.used = {item.element_id for item in state.nodes.values() if item.element_id}
        self.ids: dict[str, str] = {}
        self.locations: list[tuple[str, Occurrence]] = []

    def element_id(self, key: str) -> str:
        current = self.state.nodes[key].element_id
        if current is None:
            digest_hex = key.split(":", 1)[1]
            size = 16
            current = f"rtfs-{digest_hex[:size]}"
            while current in self.used and size < len(digest_hex):
                size += 8
                current = f"rtfs-{digest_hex[:size]}"
            self.used.add(current)
        self.ids[key] = current
        return current

    def fail(self, key: str, message: str) -> PatchApplyError:
        conflict = PatchConflict(code="unrepresentable", message=message, logical_id=key)
        return PatchApplyError("unrepresentable", message, (conflict,))

    def locate(self, key: str, scene: int | None, path: tuple[int, ...]) -> None:
        item = self.state.nodes[key]
        self.locations.append(
            (key, Occurrence(side="before", kind=item.kind, scene_index=scene, path=path))
        )

    def children(self, key: str) -> list[str]:
        return self.state.lists.get(("children", key), [])

    def segments(self, key: str, scene: int | None, path: tuple[int, ...]) -> list[DialogueSegment]:
        out = []
        for index, child in enumerate(self.children(key)):
            value = self.state.nodes[child].value
            assert value.type in ("line", "parenthetical")
            self.locate(child, scene, (*path, index))
            out.append(
                DialogueSegment(kind=value.type, text=value.text, inline_spans=_spans(value.inline))
            )
        return out

    def dialogue(self, key: str, scene: int | None, path: tuple[int, ...]) -> DialogueV2:
        value = self.state.nodes[key].value
        assert value.type == "dialogue"
        self.locate(key, scene, path)
        segments = self.segments(key, scene, path)
        parentheticals = [item.text for item in segments if item.kind == "parenthetical"]
        lines = [item.text for item in segments if item.kind == "line"]
        dual = True if value.dual is None else value.dual
        if value.representation == "ordered":
            if not segments:
                raise self.fail(key, "Ordered dialogue requires at least one segment")
            return DialogueV2(
                id=self.element_id(key),
                character=value.cue,
                parentheticals=parentheticals,
                lines=lines,
                segments=segments,
                dual=dual,
            )
        kinds = [item.kind for item in segments]
        if kinds != sorted(kinds, key=lambda kind: kind != "parenthetical") or any(
            item.inline_spans for item in segments
        ):
            raise self.fail(
                key, "Legacy dialogue cannot hold styled segments or a parenthetical after a line"
            )
        return DialogueV2(
            id=self.element_id(key),
            character=value.cue,
            parentheticals=parentheticals,
            lines=lines,
            inline_spans=_spans(value.inline),
            dual=dual,
        )

    def element(self, key: str, scene: int | None, index: int) -> SceneElementV2:
        value = self.state.nodes[key].value
        path = (index,)
        if value.type == "dialogue":
            return self.dialogue(key, scene, path)
        self.locate(key, scene, path)
        element_id = self.element_id(key)
        if value.type == "dual_dialogue":
            turns = [
                self.dialogue(turn, scene, (index, position))
                for position, turn in enumerate(self.children(key))
            ]
            return DualDialogueGroup(id=element_id, turns=turns)
        if value.type == "action":
            return ActionV2(id=element_id, text=value.text, inline_spans=_spans(value.inline))
        if value.type == "section":
            return SectionElement(id=element_id, text=value.text, level=value.level)
        if value.type == "page_break":
            return PageBreakElement(id=element_id, page_number=value.page_number)
        if value.type in _TEXT_TYPES:
            assert value.type in ("transition", "shot", "synopsis", "note", "lyric")
            return _TEXT_TYPES[value.type](id=element_id, text=value.text)
        raise self.fail(key, f"Unsupported element subtype {value.type!r}")

    def scene(self, key: str, index: int) -> SceneV2:
        value = self.state.nodes[key].value
        assert value.type == "scene"
        self.locate(key, index, ())
        return SceneV2(
            id=self.element_id(key),
            scene_number=index + 1,
            external_scene_number=value.external_scene_number,
            heading=value.heading,
            int_ext=value.int_ext,
            location=value.location,
            time_of_day=value.time_of_day,
            elements=[
                self.element(child, index, position)
                for position, child in enumerate(self.children(key))
            ],
        )

    def metadata(self, base: ScriptMetadataV2) -> ScriptMetadataV2:
        value = self.state.metadata
        assert value is not None
        page = value.title_page
        return ScriptMetadataV2(
            title=value.title,
            year=value.year,
            media_type=value.media_type,
            writers=list(value.writers),
            source=base.source,
            format=base.format,
            url=base.url,
            title_page=None
            if page is None
            else TitlePageMetadata(
                title=page.title,
                credit=page.credit,
                author=page.author,
                source=page.source,
                draft_date=page.draft_date,
                contact=page.contact,
                copyright=page.copyright,
                extra=dict(page.extra),
            ),
            revisions=[
                RevisionMetadata(
                    color=item.color,
                    date=item.date,
                    label=item.label,
                    page_numbers=list(item.page_numbers),
                )
                for item in value.revisions
            ],
        )

    def document(self, base: ScriptDocumentV2) -> ScriptDocumentV2:
        preamble = [
            self.element(key, None, index)
            for index, key in enumerate(self.state.lists.get(_PREAMBLE, ()))
        ]
        scenes = [
            self.scene(key, index) for index, key in enumerate(self.state.lists.get(_SCENES, ()))
        ]
        return ScriptDocumentV2(
            metadata=self.metadata(base.metadata), preamble=preamble, scenes=scenes
        )


def _target_rows(state: _State) -> tuple[NodeState, ...]:
    return tuple(
        NodeState(
            logical_id=key,
            kind=state.nodes[key].kind,
            subtype=state.nodes[key].subtype,
            parent_id=state.nodes[key].parent,
            index=index,
            digest=digest(state.nodes[key].value),
        )
        for key, index in state.preorder()
    )


def _verify(result: ScriptDocumentV2, builder: _Builder, patch: SemanticPatch) -> None:
    """Prove the materialized AST projects back to the target endpoint."""
    target = patch.header.target
    problems = _Conflicts()
    errors = validate_ast_v2(result)
    for error in errors:
        problems.add("unrepresentable", f"Materialized AST is invalid: {error}")
    rows = {row.logical_id: row for row in target.nodes}
    for key, ref in builder.locations:
        value = _value(result, ref)
        if digest(value) != rows[key].digest:
            problems.add("unrepresentable", "Materialized node does not reproduce its value", key)
    metadata = Metadata.model_validate_json(_json(_canonical_metadata(result.metadata)))
    if digest(metadata) != target.metadata_digest:
        problems.add("unrepresentable", "Materialized metadata does not reproduce the target")
    problems.raise_if_any("unrepresentable", "The target cannot be represented as AST v2")


def apply_semantic_patch(
    patch: SemanticPatch,
    document: ScriptDocumentV2,
    *,
    snapshot: IdentitySnapshot,
    limits: PatchLimits = DEFAULT_LIMITS,
) -> PatchApplyResult:
    """Apply a validated semantic patch to its exact source revision, all or nothing.

    The source must be the patch's bound revision: same lineage, revision, snapshot checksum,
    AST binding and semantic state. When the document already is the patch target, the input
    document is returned unchanged with status ``already_applied``. Any failed precondition
    raises :class:`PatchApplyError` with structured conflicts; inputs are never mutated.
    """
    validate_semantic_patch(patch, limits=limits)
    if not isinstance(document, ScriptDocumentV2) or not isinstance(snapshot, IdentitySnapshot):
        raise PatchValidationError(
            "invalid_binding", "A native AST v2 document and its identity snapshot are required"
        )
    try:
        validate_identity_snapshot(
            snapshot, document, limits=dc_replace(SNAPSHOT_LIMITS, max_nodes=limits.max_nodes)
        )
    except SnapshotValidationError as exc:
        raise PatchValidationError("invalid_binding", str(exc)) from exc
    header = patch.header
    endpoint, metadata, entries = project(document, snapshot)
    lineage_ok = snapshot.lineage_id == header.lineage_id
    common = {
        "patch_id": patch.patch_id,
        "source_revision_id": header.source.revision_id,
        "target_revision_id": header.target.revision_id,
    }
    if lineage_ok and endpoint == header.target:
        ids = tuple(
            (binding.logical_id, element_id)
            for binding in snapshot.bindings
            if (element_id := getattr(_element(document, binding), "id", None)) is not None
        )
        return PatchApplyResult(
            status="already_applied",
            document=document,
            nodes=header.target.nodes,
            element_ids=ids,
            **common,
        )
    if not lineage_ok or endpoint != header.source:
        conflicts = _drift(endpoint, header.source, lineage_ok)
        raise PatchApplyError(
            "source_mismatch", "The document is not the patch's source revision", conflicts
        )
    state = _source_state(document, snapshot, metadata, entries)
    for op in patch.operations:
        out = _Conflicts(op.id)
        if isinstance(op, Replace):
            _replace(state, op, out)
        elif isinstance(op, Remove):
            _remove(state, op, out)
        elif isinstance(op, Insert):
            _insert(state, op, out)
        elif isinstance(op, Transform):
            _transform(state, op, out)
        else:
            _order(state, op, out)
    rows = _target_rows(state)
    assert state.metadata is not None
    metadata_digest = digest(state.metadata)
    if (
        rows != header.target.nodes
        or metadata_digest != header.target.metadata_digest
        or semantic_digest(metadata_digest, rows) != header.target.semantic_digest
    ):
        out = _Conflicts()
        want = {row.logical_id: row for row in header.target.nodes}
        for row in rows:
            if want.get(row.logical_id) != row:
                out.add("postcondition_failed", "Result differs from the target", row.logical_id)
        if not out.items:
            out.add("postcondition_failed", "Result differs from the target endpoint")
        out.raise_if_any("postcondition_failed", "Applied state does not reproduce the target")
    builder = _Builder(state)
    result = builder.document(document)
    _verify(result, builder, patch)
    return PatchApplyResult(
        status="applied",
        document=result,
        nodes=rows,
        element_ids=tuple(
            (key, builder.ids[key]) for key, _ in state.preorder() if key in builder.ids
        ),
        **common,
    )


def _element(document: ScriptDocumentV2, binding: NodeIdentityBinding) -> object:
    occurrence = binding.occurrence
    return node(
        document,
        Occurrence(
            side="before",
            kind=occurrence.kind,
            scene_index=occurrence.scene_index,
            path=occurrence.path,
        ),
    )
