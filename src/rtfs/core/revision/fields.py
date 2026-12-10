from __future__ import annotations

from difflib import SequenceMatcher
from typing import Literal

from pydantic import JsonValue

from rtfs.core.identity.canonical import _canonical_element, _canonical_metadata, _inline
from rtfs.core.identity.normalization import (
    STRICT,
    _canonical_cue,
    normalize_scene_heading,
    normalize_text,
)
from rtfs.core.models_v2 import (
    DialogueSegment,
    DialogueV2,
    DualDialogueGroup,
    SceneElementV2,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
)

from .models import FieldChange, Occurrence, SemanticDiffConfig, TextChange

Node = SceneV2 | SceneElementV2 | DialogueSegment | ScriptMetadataV2


def node(document: ScriptDocumentV2, ref: Occurrence) -> Node:
    if ref.kind == "document":
        return document.metadata
    scene = document.scenes[ref.scene_index] if ref.scene_index is not None else None
    if not ref.path:
        assert scene is not None
        return scene
    result = (scene.elements if scene is not None else document.preamble)[ref.path[0]]
    length = len(ref.path)
    if length > 1 and isinstance(result, DualDialogueGroup):
        result = result.turns[ref.path[1]]
        length -= 1
    if length > 1 and isinstance(result, DialogueV2):
        index = ref.path[-1]
        if result.segments:
            return result.segments[index]
        # Snapshot and correspondence both index the two legacy lists in this order.
        if index < len(result.parentheticals):
            return DialogueSegment(kind="parenthetical", text=result.parentheticals[index])
        return DialogueSegment(kind="line", text=result.lines[index - len(result.parentheticals)])
    return result


def values(item: Node, ref: Occurrence) -> dict[str, JsonValue]:
    if isinstance(item, ScriptMetadataV2):
        metadata = _canonical_metadata(item)
        if metadata["title_page"] is not None:
            page = metadata["title_page"]
            page["extra"] = [list(pair) for pair in page["extra"]]
        return metadata
    if isinstance(item, SceneV2):
        return {
            "heading": normalize_scene_heading(item.heading),
            **{
                key: normalize_text(value) if value is not None else None
                for key, value in (
                    ("external_scene_number", item.external_scene_number),
                    ("int_ext", item.int_ext),
                    ("location", item.location),
                    ("time_of_day", item.time_of_day),
                )
            },
        }
    if isinstance(item, DialogueSegment):
        return _inline(item.text, item.inline_spans, STRICT)
    if isinstance(item, DualDialogueGroup):
        return {}
    if isinstance(item, DialogueV2):
        cue = _canonical_cue(item.character, STRICT)
        modifiers = cue["modifiers"]
        assert isinstance(modifiers, list)
        legacy = (
            _inline("\n".join(item.lines), item.inline_spans, STRICT).get("inline")
            if not item.segments and item.inline_spans
            else None
        )
        return {
            "cue": normalize_text(item.character),
            "modifiers": [modifier for modifier in modifiers],
            "inline": legacy,
            **({"dual": item.dual} if ref.kind != "dual_turn" else {}),
        }
    output = _canonical_element(item, STRICT)
    output.pop("type")
    return output


class TextDetails:
    def __init__(self, config: SemanticDiffConfig) -> None:
        self.config = config
        self.remaining = config.max_text_work
        self.omitted = 0

    def field(
        self, name: str, before: JsonValue, after: JsonValue, *, metadata: bool
    ) -> FieldChange:
        category: Literal["formatting", "metadata", "content"] = (
            "formatting" if name == "inline" else "metadata" if metadata else "content"
        )
        changes: list[TextChange] = []
        detail: Literal["available", "omitted", "disabled", "inapplicable"] = "inapplicable"
        equivalent = None
        if isinstance(before, str) and isinstance(after, str):
            equivalent = normalize_text(before, profile="tolerant") == normalize_text(
                after, profile="tolerant"
            )
            work = max(1, len(before)) * max(1, len(after))
            if not self.config.text_details:
                detail = "disabled"
            elif max(len(before), len(after)) > self.config.max_text_chars or work > self.remaining:
                detail = "omitted"
                self.omitted += 1
            else:
                self.remaining -= work
                detail = "available"
                for kind, i, j, k, m in SequenceMatcher(
                    None, before, after, autojunk=False
                ).get_opcodes():
                    if kind != "equal":
                        changes.append(
                            TextChange(
                                kind=kind,
                                before_range=(i, j),
                                after_range=(k, m),
                                before=before[i:j],
                                after=after[k:m],
                            )
                        )
        return FieldChange(
            field=name,
            before=before,
            after=after,
            category=category,
            tolerant_equivalent=equivalent,
            text_changes=tuple(changes),
            text_detail=detail,
        )
