from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from rtfs.core.models import (
    Action,
    Dialogue,
    Scene,
    ScriptDocument,
    ScriptMetadata,
    Transition,
)


class _StrictModel(BaseModel):
    model_config = ConfigDict(strict=True)


class SourceSpan(_StrictModel):
    page: int | None = Field(default=None, ge=1)
    line_start: int | None = Field(default=None, ge=1)
    line_end: int | None = Field(default=None, ge=1)
    char_start: int | None = Field(default=None, ge=0)
    char_end: int | None = Field(default=None, ge=0)
    bbox: tuple[float, float, float, float] | None = None


class InlineSpan(_StrictModel):
    text: str
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strike: bool = False


class ActionV2(_StrictModel):
    type: Literal["action"] = "action"
    id: str
    text: str
    inline_spans: list[InlineSpan] = Field(default_factory=list)
    span: SourceSpan | None = None


class DialogueV2(_StrictModel):
    type: Literal["dialogue"] = "dialogue"
    id: str
    character: str
    parentheticals: list[str] = Field(default_factory=list)
    lines: list[str] = Field(default_factory=list)
    inline_spans: list[InlineSpan] = Field(default_factory=list)
    dual: bool = False
    span: SourceSpan | None = None


class DualDialogueGroup(_StrictModel):
    type: Literal["dual_dialogue"] = "dual_dialogue"
    id: str
    turns: list[DialogueV2] = Field(default_factory=list)
    span: SourceSpan | None = None


class TransitionV2(_StrictModel):
    type: Literal["transition"] = "transition"
    id: str
    text: str
    span: SourceSpan | None = None


class NoteElement(_StrictModel):
    type: Literal["note"] = "note"
    id: str
    text: str
    span: SourceSpan | None = None


class SectionElement(_StrictModel):
    type: Literal["section"] = "section"
    id: str
    level: int = Field(default=1, ge=1, le=6)
    text: str
    span: SourceSpan | None = None


class SynopsisElement(_StrictModel):
    type: Literal["synopsis"] = "synopsis"
    id: str
    text: str
    span: SourceSpan | None = None


class ShotElement(_StrictModel):
    type: Literal["shot"] = "shot"
    id: str
    text: str
    span: SourceSpan | None = None


class LyricElement(_StrictModel):
    type: Literal["lyric"] = "lyric"
    id: str
    text: str
    span: SourceSpan | None = None


class PageBreakElement(_StrictModel):
    type: Literal["page_break"] = "page_break"
    id: str
    page_number: int | None = Field(default=None, ge=1)
    span: SourceSpan | None = None


SceneElementV2 = Annotated[
    ActionV2
    | DialogueV2
    | DualDialogueGroup
    | TransitionV2
    | NoteElement
    | SectionElement
    | SynopsisElement
    | ShotElement
    | LyricElement
    | PageBreakElement,
    Field(discriminator="type"),
]


class SceneV2(_StrictModel):
    id: str
    scene_number: int = Field(..., ge=1)
    external_scene_number: str | None = None
    heading: str
    int_ext: str | None = None
    location: str | None = None
    time_of_day: str | None = None
    elements: list[SceneElementV2] = Field(default_factory=list)
    span: SourceSpan | None = None


class RevisionMetadata(_StrictModel):
    color: str | None = None
    date: str | None = None
    label: str | None = None
    page_numbers: list[int] = Field(default_factory=list)


class TitlePageMetadata(_StrictModel):
    title: str | None = None
    credit: str | None = None
    author: str | None = None
    source: str | None = None
    draft_date: str | None = None
    contact: str | None = None
    copyright: str | None = None
    extra: dict[str, str] = Field(default_factory=dict)


class ScriptMetadataV2(_StrictModel):
    title: str
    year: int | None = None
    media_type: Literal["movie", "tv"] = "movie"
    writers: list[str] = Field(default_factory=list)
    source: str
    format: Literal["screenplay", "transcript", "fdx", "fountain"] = "screenplay"
    url: str
    title_page: TitlePageMetadata | None = None
    revisions: list[RevisionMetadata] = Field(default_factory=list)


class ScriptDocumentV2(_StrictModel):
    schema_version: Literal["2.0"] = "2.0"
    metadata: ScriptMetadataV2
    scenes: list[SceneV2] = Field(default_factory=list)


class ParseDiagnostic(_StrictModel):
    severity: Literal["info", "warning", "error"] = "warning"
    code: str
    message: str
    span: SourceSpan | None = None


class ParseResult(_StrictModel):
    document: ScriptDocumentV2
    diagnostics: list[ParseDiagnostic] = Field(default_factory=list)
    parser_name: str
    parser_version: str = "1.0"
    completeness: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class DowngradeLoss(_StrictModel):
    code: str
    message: str
    scene_number: int | None = None
    element_id: str | None = None


def v1_to_v2(doc: ScriptDocument) -> ScriptDocumentV2:
    """Migrate a frozen v1 ScriptDocument to ScriptDocumentV2."""
    meta_v2 = ScriptMetadataV2(
        title=doc.metadata.title,
        year=doc.metadata.year,
        media_type=doc.metadata.media_type,
        writers=list(doc.metadata.writers),
        source=doc.metadata.source,
        format=doc.metadata.format,
        url=doc.metadata.url,
    )
    scenes_v2: list[SceneV2] = []
    for scene in doc.scenes:
        s_id = f"scene-{scene.scene_number}"
        elements_v2: list[SceneElementV2] = []
        for idx, el in enumerate(scene.elements, start=1):
            el_id = f"{s_id}-el-{idx}"
            if isinstance(el, Action):
                elements_v2.append(ActionV2(id=el_id, text=el.text))
            elif isinstance(el, Dialogue):
                elements_v2.append(
                    DialogueV2(
                        id=el_id,
                        character=el.character,
                        parentheticals=[el.parenthetical] if el.parenthetical else [],
                        lines=el.lines.splitlines() if el.lines else [],
                        dual=el.dual,
                    )
                )
            elif isinstance(el, Transition):
                elements_v2.append(TransitionV2(id=el_id, text=el.text))
        scenes_v2.append(
            SceneV2(
                id=s_id,
                scene_number=scene.scene_number,
                heading=scene.heading,
                location=scene.location,
                time_of_day=scene.time_of_day,
                elements=elements_v2,
            )
        )
    return ScriptDocumentV2(metadata=meta_v2, scenes=scenes_v2)


def v2_to_v1(doc: ScriptDocumentV2) -> tuple[ScriptDocument, list[DowngradeLoss]]:
    """Project ScriptDocumentV2 down to v1 ScriptDocument with explicit loss diagnostics."""
    losses: list[DowngradeLoss] = []
    if doc.metadata.title_page is not None:
        losses.append(
            DowngradeLoss(code="title_page_dropped", message="v2 title_page metadata dropped")
        )
    if doc.metadata.revisions:
        losses.append(
            DowngradeLoss(code="revisions_dropped", message="v2 revision metadata dropped")
        )

    v1_format: Literal["screenplay", "transcript"] = (
        "transcript" if doc.metadata.format == "transcript" else "screenplay"
    )
    meta_v1 = ScriptMetadata(
        title=doc.metadata.title,
        year=doc.metadata.year,
        media_type=doc.metadata.media_type,
        writers=list(doc.metadata.writers),
        source=doc.metadata.source,
        format=v1_format,
        url=doc.metadata.url,
    )
    scenes_v1: list[Scene] = []
    for scene in doc.scenes:
        if scene.external_scene_number is not None:
            losses.append(
                DowngradeLoss(
                    code="external_scene_number_dropped",
                    message=f"External scene number '{scene.external_scene_number}' dropped",
                    scene_number=scene.scene_number,
                )
            )
        elements_v1: list[Action | Dialogue | Transition] = []
        for el in scene.elements:
            if isinstance(el, ActionV2):
                if el.inline_spans:
                    losses.append(
                        DowngradeLoss(
                            code="inline_formatting_dropped",
                            message="Inline formatting spans dropped on action",
                            scene_number=scene.scene_number,
                            element_id=el.id,
                        )
                    )
                elements_v1.append(Action(text=el.text))
            elif isinstance(el, DialogueV2):
                if len(el.parentheticals) > 1:
                    losses.append(
                        DowngradeLoss(
                            code="extra_parentheticals_dropped",
                            message=f"{len(el.parentheticals) - 1} extra parenthetical(s) dropped",
                            scene_number=scene.scene_number,
                            element_id=el.id,
                        )
                    )
                elements_v1.append(
                    Dialogue(
                        character=el.character,
                        parenthetical=el.parentheticals[0] if el.parentheticals else None,
                        lines="\n".join(el.lines),
                        dual=el.dual,
                    )
                )
            elif isinstance(el, DualDialogueGroup):
                for turn in el.turns:
                    elements_v1.append(
                        Dialogue(
                            character=turn.character,
                            parenthetical=turn.parentheticals[0] if turn.parentheticals else None,
                            lines="\n".join(turn.lines),
                            dual=True,
                        )
                    )
            elif isinstance(el, TransitionV2):
                elements_v1.append(Transition(text=el.text))
            else:
                losses.append(
                    DowngradeLoss(
                        code=f"{el.type}_dropped",
                        message=f"v2 element '{el.type}' dropped in v1 projection",
                        scene_number=scene.scene_number,
                        element_id=el.id,
                    )
                )
        scenes_v1.append(
            Scene(
                scene_number=scene.scene_number,
                heading=scene.heading,
                location=scene.location,
                time_of_day=scene.time_of_day,
                elements=elements_v1,
            )
        )
    return ScriptDocument(metadata=meta_v1, scenes=scenes_v1), losses


def generate_v2_json_schema() -> dict[str, Any]:
    return ScriptDocumentV2.model_json_schema()


def serialize_v2_deterministic(doc: ScriptDocumentV2) -> str:
    return json.dumps(doc.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))


def validate_ast_v2(doc: ScriptDocumentV2) -> list[str]:
    errors: list[str] = []
    seen_ids: set[str] = set()
    for scene in doc.scenes:
        if scene.id in seen_ids:
            errors.append(f"Duplicate scene id: {scene.id}")
        seen_ids.add(scene.id)
        for el in scene.elements:
            if el.id in seen_ids:
                errors.append(f"Duplicate element id: {el.id}")
            seen_ids.add(el.id)
            if isinstance(el, DualDialogueGroup) and len(el.turns) < 2:
                errors.append(f"DualDialogueGroup '{el.id}' has fewer than 2 turns")
    return errors
