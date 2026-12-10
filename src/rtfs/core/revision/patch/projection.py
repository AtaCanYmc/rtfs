from __future__ import annotations

from rtfs.core.identity.canonical import _canonical_metadata, _inline
from rtfs.core.identity.normalization import STRICT, normalize_text
from rtfs.core.identity.snapshot import IdentitySnapshot, _hash
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueSegment,
    DialogueV2,
    DualDialogueGroup,
    InlineSpan,
    PageBreakElement,
    SceneV2,
    ScriptDocumentV2,
    SectionElement,
)
from rtfs.core.revision.fields import node, values
from rtfs.core.revision.models import Occurrence

from .models import (
    ActionValue,
    DialogueValue,
    Endpoint,
    GroupValue,
    Metadata,
    NodePayload,
    NodeState,
    NodeValue,
    PageBreakValue,
    PatchCompilationError,
    SceneValue,
    SectionValue,
    SegmentValue,
    StyleRun,
    TextValue,
    UpdateValue,
)


def digest(value: UpdateValue) -> str:
    return _hash(["rtfs-patch-node-1", value.model_dump(mode="json")])


def semantic_digest(metadata: str, nodes: tuple[NodeState, ...]) -> str:
    return _hash(
        [
            "rtfs-patch-semantics-1",
            metadata,
            [(node.kind, node.subtype, node.index, node.digest) for node in nodes],
        ]
    )


def _runs(text: str, spans: list[InlineSpan]) -> tuple[StyleRun, ...]:
    return tuple(
        StyleRun(text=part, bold=bold, italic=italic, underline=underline, strike=strike)
        for part, bold, italic, underline, strike in _inline(text, spans, STRICT).get("inline", ())
    )


def _value(doc: ScriptDocumentV2, ref: Occurrence) -> NodeValue:
    item = node(doc, ref)
    if isinstance(item, SceneV2):
        return SceneValue.model_validate(values(item, ref))
    if isinstance(item, ActionV2 | DialogueSegment):
        text: str = _inline(item.text, item.inline_spans, STRICT)["text"]
        style = _runs(item.text, item.inline_spans)
        if isinstance(item, ActionV2):
            return ActionValue(text=text, inline=style)
        return SegmentValue(type=item.kind, text=text, inline=style)
    if isinstance(item, DialogueV2):
        return DialogueValue(
            cue=normalize_text(item.character),
            dual=item.dual if ref.kind != "dual_turn" else None,
            representation="ordered" if item.segments else "legacy",
            inline=() if item.segments else _runs("\n".join(item.lines), item.inline_spans),
        )
    if isinstance(item, DualDialogueGroup):
        return GroupValue()
    if isinstance(item, PageBreakElement):
        return PageBreakValue(page_number=item.page_number)
    if isinstance(item, SectionElement):
        return SectionValue(text=normalize_text(item.text), level=item.level)
    assert not hasattr(item, "media_type")
    return TextValue.model_validate({"type": item.type, "text": normalize_text(item.text)})  # type: ignore[union-attr]


def project(
    document: ScriptDocumentV2,
    snapshot: IdentitySnapshot,
) -> tuple[Endpoint, Metadata, dict[str, NodePayload]]:
    from rtfs.core.identity.snapshot import _json

    # Canonical metadata already defines the editor-visible title page and revision fields.
    metadata = Metadata.model_validate_json(_json(_canonical_metadata(document.metadata)))
    if metadata.title_page is not None:
        keys = {key for key, _ in metadata.title_page.extra}
        if len(keys) != len(metadata.title_page.extra):
            raise PatchCompilationError(
                "unsupported_payload", "Title-page keys collide after NFC/LF normalization"
            )
    entries = {}
    ordered = sorted(
        snapshot.bindings,
        key=lambda row: (
            -1 if row.occurrence.scene_index is None else row.occurrence.scene_index,
            row.occurrence.path,
        ),
    )
    for binding in ordered:
        occurrence = binding.occurrence
        ref = Occurrence(
            side="before",
            kind=occurrence.kind,
            scene_index=occurrence.scene_index,
            path=occurrence.path,
            subtype=occurrence.element_type,
        )
        value = _value(document, ref)
        index = ref.path[-1] if ref.path else ref.scene_index
        assert index is not None
        state = NodeState(
            logical_id=binding.logical_id,
            kind=occurrence.kind,
            subtype=value.type,
            parent_id=binding.parent_logical_id,
            index=index,
            digest=digest(value),
        )
        entries[binding.logical_id] = NodePayload(state=state, value=value)
    nodes = tuple(entry.state for entry in entries.values())
    metadata_digest = digest(metadata)
    return (
        Endpoint(
            revision_id=snapshot.revision_id,
            revision_key=snapshot.revision.revision_key,
            snapshot_checksum=snapshot.checksum,
            ast_binding=snapshot.revision.binding_fingerprint,
            semantic_digest=semantic_digest(metadata_digest, nodes),
            metadata_digest=metadata_digest,
            nodes=nodes,
        ),
        metadata,
        entries,
    )
