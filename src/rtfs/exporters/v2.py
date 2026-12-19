from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from typing import Literal
from xml.sax.saxutils import escape as _xml_escape

from pydantic import BaseModel, ConfigDict, Field

from rtfs.core.models_v2 import (
    ActionV2,
    DialogueSegment,
    DialogueV2,
    DualDialogueGroup,
    InlineSpan,
    LyricElement,
    NoteElement,
    PageBreakElement,
    SceneElementV2,
    ScriptDocumentV2,
    SectionElement,
    ShotElement,
    SynopsisElement,
    TransitionV2,
    validate_ast_v2,
)
from rtfs.parsers.base import is_scene_heading, is_transition
from rtfs.parsers.fountain import _CHAR_CUED_RE

_INVALID_XML10_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


class ExportLoss(BaseModel):
    """Typed record of semantic, provenance, or normalization loss during AST v2 export."""

    model_config = ConfigDict(strict=True)

    code: str
    message: str
    severity: Literal["info", "warning", "error"] = "warning"
    category: Literal["semantic", "provenance", "normalization"] = "semantic"
    scene_number: int | None = None
    element_id: str | None = None
    field_path: str | None = None


class ExportResult(BaseModel):
    """Typed result returned by all native AST v2 exporters."""

    model_config = ConfigDict(strict=True)

    content: str
    format: Literal["json", "fountain", "fdx", "txt"]
    media_type: str
    losses: list[ExportLoss] = Field(default_factory=list)
    schema_version: str = "2.0"


class StrictExportError(ValueError):
    """Raised when strict=True export encounters unsupported semantic data."""

    def __init__(self, message: str, losses: list[ExportLoss]) -> None:
        super().__init__(message)
        self.losses = losses


def _check_strict(strict: bool, fmt: str, losses: list[ExportLoss]) -> None:
    if not strict:
        return
    semantic = [loss for loss in losses if loss.category == "semantic"]
    if semantic:
        codes = ", ".join(sorted({loss.code for loss in semantic}))
        raise StrictExportError(
            f"Strict {fmt} export rejected due to semantic losses: {codes}",
            losses=semantic,
        )


def _canonical_segments(dlg: DialogueV2) -> list[DialogueSegment]:
    """Return canonical ordered dialogue segments, falling back to legacy lines/parentheticals."""
    if dlg.segments:
        return dlg.segments
    segs: list[DialogueSegment] = []
    for p in dlg.parentheticals:
        segs.append(DialogueSegment(kind="parenthetical", text=p))
    for ln in dlg.lines:
        segs.append(DialogueSegment(kind="line", text=ln))
    return segs


def _render_fountain_inline(
    text: str,
    inline_spans: list[InlineSpan],
    losses: list[ExportLoss],
    *,
    scene_number: int | None,
    element_id: str,
) -> str:
    if not inline_spans:
        return text
    parts: list[str] = []
    for sp in inline_spans:
        chunk = sp.text
        if sp.strike:
            losses.append(
                ExportLoss(
                    code="strike_formatting_dropped",
                    message="Strikethrough formatting is not supported in standard Fountain.",
                    severity="warning",
                    category="semantic",
                    scene_number=scene_number,
                    element_id=element_id,
                    field_path="inline_spans.strike",
                )
            )
        if sp.bold and sp.italic:
            chunk = f"***{chunk}***"
        elif sp.bold:
            chunk = f"**{chunk}**"
        elif sp.italic:
            chunk = f"*{chunk}*"
        if sp.underline:
            chunk = f"_{chunk}_"
        parts.append(chunk)
    return "".join(parts)


def export_json_v2(doc: ScriptDocumentV2, *, indent: int | None = 2) -> ExportResult:
    """Losslessly serialize ScriptDocumentV2 to deterministic, Unicode-safe JSON."""
    errors = validate_ast_v2(doc)
    if errors:
        raise ValueError(f"Invalid ScriptDocumentV2: {'; '.join(errors)}")
    payload = json.dumps(
        doc.model_dump(mode="json"),
        indent=indent,
        sort_keys=True,
        ensure_ascii=False,
    )
    return ExportResult(
        content=payload,
        format="json",
        media_type="application/json",
        losses=[],
        schema_version=doc.schema_version,
    )


def load_json_v2(payload: str | bytes) -> ScriptDocumentV2:
    """Strictly deserialize and validate a ScriptDocumentV2 JSON payload."""
    text = payload.decode("utf-8") if isinstance(payload, bytes) else payload
    raw = json.loads(text)
    if not isinstance(raw, dict):
        raise ValueError("ScriptDocumentV2 JSON payload must be a JSON object.")
    schema_ver = raw.get("schema_version")
    if schema_ver != "2.0":
        raise ValueError(f"Unsupported ScriptDocumentV2 schema_version: {schema_ver!r}")
    # JSON mode: strict Python validation rejects the list that JSON uses for tuples such as bbox.
    doc = ScriptDocumentV2.model_validate_json(text)
    errors = validate_ast_v2(doc)
    if errors:
        raise ValueError(f"Invalid ScriptDocumentV2: {'; '.join(errors)}")
    return doc


def _validate_doc_for_export(doc: ScriptDocumentV2) -> None:
    errors = validate_ast_v2(doc)
    if errors:
        raise ValueError(f"Invalid ScriptDocumentV2: {'; '.join(errors)}")


def _needs_fountain_action_escape(line: str) -> bool:
    s = line.lstrip()
    if not s:
        return False
    if s[0] in (".", "@", "~", "=", "#", ">"):
        return True
    if is_scene_heading(s) or is_transition(s):
        return True
    return False


def _fountain_character_cue(character: str, *, dual: bool) -> str:
    cue = f"{character} ^" if dual else character
    if not _CHAR_CUED_RE.fullmatch(cue) or is_scene_heading(cue) or is_transition(cue):
        return f"@{cue}"
    return cue


def _emit_fountain_element(
    el: SceneElementV2,
    out: list[str],
    losses: list[ExportLoss],
    *,
    scene_number: int | None,
) -> None:
    if isinstance(el, ActionV2):
        rendered = _render_fountain_inline(
            el.text,
            el.inline_spans,
            losses,
            scene_number=scene_number,
            element_id=el.id,
        )
        if _needs_fountain_action_escape(rendered):
            rendered = f"!{rendered}"
        out.append(rendered)
        out.append("")
    elif isinstance(el, DialogueV2):
        out.append(_fountain_character_cue(el.character, dual=el.dual))
        for seg in _canonical_segments(el):
            if seg.kind == "parenthetical":
                p = seg.text.strip()
                out.append(p if (p.startswith("(") and p.endswith(")")) else f"({p})")
            else:
                out.append(
                    _render_fountain_inline(
                        seg.text,
                        seg.inline_spans,
                        losses,
                        scene_number=scene_number,
                        element_id=el.id,
                    )
                )
        out.append("")
    elif isinstance(el, DualDialogueGroup):
        for idx, turn in enumerate(el.turns):
            out.append(_fountain_character_cue(turn.character, dual=idx > 0))
            for seg in _canonical_segments(turn):
                if seg.kind == "parenthetical":
                    p = seg.text.strip()
                    out.append(p if (p.startswith("(") and p.endswith(")")) else f"({p})")
                else:
                    out.append(
                        _render_fountain_inline(
                            seg.text,
                            seg.inline_spans,
                            losses,
                            scene_number=scene_number,
                            element_id=turn.id,
                        )
                    )
            out.append("")
    elif isinstance(el, TransitionV2):
        txt = el.text.strip()
        out.append(txt if is_transition(txt) else f"> {txt}")
        out.append("")
    elif isinstance(el, SectionElement):
        out.append(f"{'#' * el.level} {el.text}")
        out.append("")
    elif isinstance(el, SynopsisElement):
        out.append(f"= {el.text}")
        out.append("")
    elif isinstance(el, NoteElement):
        out.append(f"[[{el.text}]]")
        out.append("")
    elif isinstance(el, LyricElement):
        out.append(f"~{el.text}")
        out.append("")
    elif isinstance(el, PageBreakElement):
        out.append("===")
        out.append("")
    elif isinstance(el, ShotElement):
        losses.append(
            ExportLoss(
                code="shot_normalized_to_action",
                message="ShotElement has no native Fountain syntax; emitted as action line.",
                severity="warning",
                category="semantic",
                scene_number=scene_number,
                element_id=el.id,
            )
        )
        out.append(el.text)
        out.append("")


def export_fountain_v2(doc: ScriptDocumentV2, *, strict: bool = False) -> ExportResult:
    """Export ScriptDocumentV2 natively to Fountain without v1 projection."""
    _validate_doc_for_export(doc)
    losses: list[ExportLoss] = []
    out: list[str] = []

    if doc.metadata.revisions:
        losses.append(
            ExportLoss(
                code="revisions_dropped",
                message="Revision metadata is not representable in standard Fountain.",
                severity="warning",
                category="semantic",
                field_path="metadata.revisions",
            )
        )

    tp = doc.metadata.title_page
    if tp is not None:
        tp_lines: list[str] = []
        if tp.title:
            tp_lines.append(f"Title: {tp.title}")
        if tp.credit:
            tp_lines.append(f"Credit: {tp.credit}")
        if tp.author:
            tp_lines.append(f"Author: {tp.author}")
        if tp.source:
            tp_lines.append(f"Source: {tp.source}")
        if tp.draft_date:
            tp_lines.append(f"Draft date: {tp.draft_date}")
        if tp.contact:
            tp_lines.append(f"Contact: {tp.contact}")
        if tp.copyright:
            tp_lines.append(f"Copyright: {tp.copyright}")
        for k, v in sorted(tp.extra.items()):
            tp_lines.append(f"{k}: {v}")
        if tp_lines:
            out.extend(tp_lines)
            out.append("")

    for pre_el in doc.preamble:
        _emit_fountain_element(pre_el, out, losses, scene_number=None)

    for sc in doc.scenes:
        heading = sc.heading.strip()
        if not is_scene_heading(heading):
            heading = f".{heading}"
        if sc.external_scene_number:
            heading = f"{heading} #{sc.external_scene_number}#"
        out.append(heading)
        out.append("")
        for el in sc.elements:
            _emit_fountain_element(el, out, losses, scene_number=sc.scene_number)

    _check_strict(strict, "fountain", losses)
    content = "\n".join(out).rstrip() + ("\n" if out else "")
    return ExportResult(
        content=content,
        format="fountain",
        media_type="text/plain; charset=utf-8",
        losses=losses,
        schema_version=doc.schema_version,
    )


def _clean_xml(
    text: str,
    losses: list[ExportLoss],
    *,
    field_path: str | None = None,
    element_id: str | None = None,
    scene_number: int | None = None,
) -> str:
    cleaned, count = _INVALID_XML10_RE.subn("", text)
    if count > 0:
        losses.append(
            ExportLoss(
                code="invalid_xml_chars_removed",
                message=f"Removed {count} invalid XML 1.0 control character(s).",
                severity="warning",
                category="semantic",
                scene_number=scene_number,
                element_id=element_id,
                field_path=field_path,
            )
        )
    return cleaned


def _append_fdx_text_runs(
    para: ET.Element,
    text: str,
    inline_spans: list[InlineSpan],
    losses: list[ExportLoss],
    *,
    field_path: str | None = None,
    element_id: str | None = None,
    scene_number: int | None = None,
) -> None:
    if not inline_spans:
        t_el = ET.SubElement(para, "Text")
        t_el.text = _clean_xml(
            text, losses, field_path=field_path, element_id=element_id, scene_number=scene_number
        )
        return
    for sp in inline_spans:
        styles: list[str] = []
        if sp.bold:
            styles.append("Bold")
        if sp.italic:
            styles.append("Italic")
        if sp.underline:
            styles.append("Underline")
        if sp.strike:
            styles.append("Strikeout")
        attrs = {"Style": "+".join(styles)} if styles else {}
        t_el = ET.SubElement(para, "Text", attrs)
        t_el.text = _clean_xml(
            sp.text,
            losses,
            field_path=field_path,
            element_id=element_id,
            scene_number=scene_number,
        )


def _emit_fdx_dialogue(
    parent: ET.Element,
    dlg: DialogueV2,
    losses: list[ExportLoss],
    *,
    scene_number: int | None,
) -> None:
    char_p = ET.SubElement(parent, "Paragraph", {"Type": "Character"})
    _append_fdx_text_runs(
        char_p,
        dlg.character,
        [],
        losses,
        field_path="character",
        element_id=dlg.id,
        scene_number=scene_number,
    )
    segs = _canonical_segments(dlg)
    use_legacy_inline = not dlg.segments and bool(dlg.inline_spans)
    for seg in segs:
        if seg.kind == "parenthetical":
            p_el = ET.SubElement(parent, "Paragraph", {"Type": "Parenthetical"})
            p_txt = seg.text.strip()
            p_txt = p_txt if (p_txt.startswith("(") and p_txt.endswith(")")) else f"({p_txt})"
            _append_fdx_text_runs(
                p_el,
                p_txt,
                seg.inline_spans,
                losses,
                field_path="parenthetical",
                element_id=dlg.id,
                scene_number=scene_number,
            )
        else:
            d_el = ET.SubElement(parent, "Paragraph", {"Type": "Dialogue"})
            spans = dlg.inline_spans if use_legacy_inline else seg.inline_spans
            use_legacy_inline = False
            _append_fdx_text_runs(
                d_el,
                seg.text,
                spans,
                losses,
                field_path="dialogue",
                element_id=dlg.id,
                scene_number=scene_number,
            )


def export_fdx_v2(doc: ScriptDocumentV2, *, strict: bool = False) -> ExportResult:
    """Export ScriptDocumentV2 natively to Final Draft XML (.fdx) without v1 projection."""
    _validate_doc_for_export(doc)
    losses: list[ExportLoss] = []
    root = ET.Element("FinalDraft", {"DocumentType": "Script", "Version": "5"})
    content_el = ET.SubElement(root, "Content")

    if doc.preamble:
        for pre_el in doc.preamble:
            losses.append(
                ExportLoss(
                    code="preamble_dropped",
                    message=f"Preamble element '{pre_el.type}' is not supported in FDX Content.",
                    severity="warning",
                    category="semantic",
                    element_id=pre_el.id,
                    field_path="preamble",
                )
            )

    for sc in doc.scenes:
        sh_attrs: dict[str, str] = {"Type": "Scene Heading"}
        if sc.external_scene_number:
            sh_attrs["Number"] = _clean_xml(
                sc.external_scene_number,
                losses,
                field_path="external_scene_number",
                element_id=sc.id,
                scene_number=sc.scene_number,
            )
        sh_p = ET.SubElement(content_el, "Paragraph", sh_attrs)
        _append_fdx_text_runs(
            sh_p,
            sc.heading,
            [],
            losses,
            field_path="heading",
            element_id=sc.id,
            scene_number=sc.scene_number,
        )

        for el in sc.elements:
            if isinstance(el, ActionV2):
                p_el = ET.SubElement(content_el, "Paragraph", {"Type": "Action"})
                _append_fdx_text_runs(
                    p_el,
                    el.text,
                    el.inline_spans,
                    losses,
                    field_path="action",
                    element_id=el.id,
                    scene_number=sc.scene_number,
                )
            elif isinstance(el, DialogueV2):
                _emit_fdx_dialogue(content_el, el, losses, scene_number=sc.scene_number)
            elif isinstance(el, DualDialogueGroup):
                outer_p = ET.SubElement(content_el, "Paragraph")
                dd_el = ET.SubElement(outer_p, "DualDialogue")
                for turn in el.turns:
                    _emit_fdx_dialogue(dd_el, turn, losses, scene_number=sc.scene_number)
            elif isinstance(el, TransitionV2):
                p_el = ET.SubElement(content_el, "Paragraph", {"Type": "Transition"})
                _append_fdx_text_runs(
                    p_el,
                    el.text,
                    [],
                    losses,
                    field_path="transition",
                    element_id=el.id,
                    scene_number=sc.scene_number,
                )
            elif isinstance(el, ShotElement):
                p_el = ET.SubElement(content_el, "Paragraph", {"Type": "Shot"})
                _append_fdx_text_runs(
                    p_el,
                    el.text,
                    [],
                    losses,
                    field_path="shot",
                    element_id=el.id,
                    scene_number=sc.scene_number,
                )
            else:
                losses.append(
                    ExportLoss(
                        code=f"{el.type}_dropped",
                        message=f"Element type '{el.type}' is not supported in native FDX export.",
                        severity="warning",
                        category="semantic",
                        scene_number=sc.scene_number,
                        element_id=el.id,
                    )
                )

    tp = doc.metadata.title_page
    if tp is not None:
        if tp.title or tp.author or tp.credit:
            tp_el = ET.SubElement(root, "TitlePage")
            tp_content = ET.SubElement(tp_el, "Content")
            for val in (tp.title, tp.credit, tp.author):
                if val:
                    p_el = ET.SubElement(tp_content, "Paragraph", {"Alignment": "Center"})
                    t_el = ET.SubElement(p_el, "Text")
                    t_el.text = _clean_xml(val, losses, field_path="metadata.title_page")
        for fld in ("source", "draft_date", "contact", "copyright"):
            if getattr(tp, fld):
                losses.append(
                    ExportLoss(
                        code=f"title_page_{fld}_dropped",
                        message=f"TitlePageMetadata.{fld} is not mapped to standard FDX TitlePage.",
                        severity="warning",
                        category="semantic",
                        field_path=f"metadata.title_page.{fld}",
                    )
                )
        if tp.extra:
            losses.append(
                ExportLoss(
                    code="title_page_extra_dropped",
                    message="TitlePageMetadata.extra fields are not supported in FDX TitlePage.",
                    severity="warning",
                    category="semantic",
                    field_path="metadata.title_page.extra",
                )
            )

    if doc.metadata.revisions:
        revs_el = ET.SubElement(root, "Revisions")
        for idx, rev in enumerate(doc.metadata.revisions, start=1):
            r_attrs: dict[str, str] = {"ID": str(idx)}
            if rev.label:
                r_attrs["Name"] = _clean_xml(
                    rev.label, losses, field_path=f"metadata.revisions[{idx - 1}].label"
                )
            if rev.color:
                r_attrs["Color"] = _clean_xml(
                    rev.color, losses, field_path=f"metadata.revisions[{idx - 1}].color"
                )
            if rev.date:
                r_attrs["Date"] = _clean_xml(
                    rev.date, losses, field_path=f"metadata.revisions[{idx - 1}].date"
                )
            if rev.page_numbers:
                losses.append(
                    ExportLoss(
                        code="revision_page_numbers_dropped",
                        message="RevisionMetadata.page_numbers is not serialized in FDX Revision.",
                        severity="warning",
                        category="semantic",
                        field_path=f"metadata.revisions[{idx - 1}].page_numbers",
                    )
                )
            ET.SubElement(revs_el, "Revision", r_attrs)

    _check_strict(strict, "fdx", losses)
    ET.indent(root, space="  ")
    xml_body = ET.tostring(root, encoding="unicode", xml_declaration=False)
    # Keep XML declaration deterministic
    _ = _xml_escape  # stdlib XML escaping verified
    content = '<?xml version="1.0" encoding="UTF-8" standalone="no" ?>\n' + xml_body + "\n"
    return ExportResult(
        content=content,
        format="fdx",
        media_type="application/xml; charset=utf-8",
        losses=losses,
        schema_version=doc.schema_version,
    )


def export_txt_v2(doc: ScriptDocumentV2, *, strict: bool = False) -> ExportResult:
    """Export ScriptDocumentV2 to deterministic, human-readable plain text."""
    _validate_doc_for_export(doc)
    losses: list[ExportLoss] = []
    out: list[str] = []

    if doc.preamble:
        for pre_el in doc.preamble:
            losses.append(
                ExportLoss(
                    code="preamble_dropped",
                    message=f"Preamble element '{pre_el.type}' is omitted in plain-text export.",
                    severity="warning",
                    category="semantic",
                    element_id=pre_el.id,
                    field_path="preamble",
                )
            )
    if doc.metadata.title_page is not None:
        losses.append(
            ExportLoss(
                code="title_page_metadata_dropped",
                message="Structured title page metadata is omitted in plain-text export.",
                severity="warning",
                category="semantic",
                field_path="metadata.title_page",
            )
        )
    if doc.metadata.revisions:
        losses.append(
            ExportLoss(
                code="revisions_dropped",
                message="Revision metadata is not representable in plain-text export.",
                severity="warning",
                category="semantic",
                field_path="metadata.revisions",
            )
        )

    for sc in doc.scenes:
        heading = (
            f"{sc.external_scene_number} {sc.heading}" if sc.external_scene_number else sc.heading
        )
        out.append(heading)
        out.append("")
        for el in sc.elements:
            if isinstance(el, ActionV2):
                if el.inline_spans:
                    losses.append(
                        ExportLoss(
                            code="inline_formatting_dropped",
                            message="Inline formatting is stripped in plain-text export.",
                            severity="info",
                            category="normalization",
                            scene_number=sc.scene_number,
                            element_id=el.id,
                        )
                    )
                out.append(el.text)
                out.append("")
            elif isinstance(el, DialogueV2):
                out.append(f"    {el.character}")
                for seg in _canonical_segments(el):
                    if seg.kind == "parenthetical":
                        out.append(f"      ({seg.text.strip('() ')})")
                    else:
                        out.append(f"    {seg.text}")
                out.append("")
            elif isinstance(el, DualDialogueGroup):
                for turn in el.turns:
                    out.append(f"    {turn.character} [DUAL]")
                    for seg in _canonical_segments(turn):
                        if seg.kind == "parenthetical":
                            out.append(f"      ({seg.text.strip('() ')})")
                        else:
                            out.append(f"    {seg.text}")
                    out.append("")
            elif isinstance(el, TransitionV2):
                out.append(f"        {el.text}")
                out.append("")
            elif isinstance(el, ShotElement):
                out.append(el.text)
                out.append("")
            else:
                losses.append(
                    ExportLoss(
                        code=f"{el.type}_dropped",
                        message=f"Element '{el.type}' omitted in plain-text export.",
                        severity="warning",
                        category="semantic",
                        scene_number=sc.scene_number,
                        element_id=el.id,
                    )
                )

    _check_strict(strict, "txt", losses)
    content = "\n".join(out).rstrip() + ("\n" if out else "")
    return ExportResult(
        content=content,
        format="txt",
        media_type="text/plain; charset=utf-8",
        losses=losses,
        schema_version=doc.schema_version,
    )
