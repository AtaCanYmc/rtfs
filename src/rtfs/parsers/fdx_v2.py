from __future__ import annotations

import xml.etree.ElementTree as ET

from rtfs.core.models import RawScript
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueSegment,
    DialogueV2,
    DualDialogueGroup,
    InlineSpan,
    NoteElement,
    ParseDiagnostic,
    ParseResult,
    RevisionMetadata,
    SceneElementV2,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
    ShotElement,
    TitlePageMetadata,
    TransitionV2,
    make_deterministic_id,
)
from rtfs.parsers.fdx import FdxParser


def _extract_runs(paragraph: ET.Element) -> tuple[str, list[InlineSpan]]:
    parts: list[str] = []
    spans: list[InlineSpan] = []
    has_style = False
    for text_el in paragraph.findall("Text"):
        t = text_el.text or ""
        if not t:
            continue
        parts.append(t)
        style_raw = (text_el.attrib.get("Style") or "").lower()
        bold = "bold" in style_raw
        italic = "italic" in style_raw
        underline = "underline" in style_raw
        strike = "strikeout" in style_raw or "strikethrough" in style_raw
        if bold or italic or underline or strike:
            has_style = True
        spans.append(
            InlineSpan(
                text=t,
                bold=bold,
                italic=italic,
                underline=underline,
                strike=strike,
            )
        )
    return "".join(parts).strip(), (spans if has_style else [])


class FdxParserV2:
    """Native AST v2 parser for Final Draft (.fdx) XML screenplays."""

    def parse_v2(self, raw: RawScript) -> ParseResult:
        root = FdxParser()._parse_xml_safely(raw.content)
        if root.tag != "FinalDraft":
            raise ValueError(f"Invalid FDX XML: expected <FinalDraft> root, got <{root.tag}>")

        diagnostics: list[ParseDiagnostic] = []

        # Extract Revisions metadata if present
        revisions: list[RevisionMetadata] = []
        revs_el = root.find("Revisions")
        if revs_el is not None:
            for rev in revs_el.findall("Revision"):
                revisions.append(
                    RevisionMetadata(
                        color=rev.attrib.get("Color"),
                        date=rev.attrib.get("Date"),
                        label=rev.attrib.get("Name") or rev.attrib.get("ID"),
                    )
                )

        # Extract TitlePage metadata if present
        title_page: TitlePageMetadata | None = None
        tp_el = root.find("TitlePage")
        if tp_el is not None:
            tp_lines = [
                _extract_runs(p)[0] for p in tp_el.findall(".//Paragraph") if _extract_runs(p)[0]
            ]
            if tp_lines:
                credit: str | None = None
                author: str | None = None
                extra: dict[str, str] = {}
                for idx_tp, ln_tp in enumerate(tp_lines[1:], start=1):
                    low = ln_tp.lower()
                    if low in {"written by", "by", "screenplay by"}:
                        credit = ln_tp
                    elif credit is not None and author is None:
                        author = ln_tp
                    else:
                        extra[f"line_{idx_tp}"] = ln_tp
                title_page = TitlePageMetadata(
                    title=tp_lines[0],
                    credit=credit,
                    author=author,
                    extra=extra,
                )

        meta = ScriptMetadataV2(
            title=(title_page.title if title_page and title_page.title else raw.metadata.title),
            year=raw.metadata.year,
            media_type=raw.metadata.media_type,
            writers=list(raw.metadata.writers),
            source=raw.metadata.source,
            format="fdx",
            url=raw.metadata.url,
            title_page=title_page,
            revisions=revisions,
        )

        scenes: list[SceneV2] = []
        current_scene: SceneV2 | None = None
        el_counter = 0

        def ensure_scene(heading: str = "SCENE 1") -> SceneV2:
            nonlocal current_scene
            if current_scene is None:
                s_num = len(scenes) + 1
                current_scene = SceneV2(
                    id=make_deterministic_id("scene", s_num, heading),
                    scene_number=s_num,
                    heading=heading,
                )
                scenes.append(current_scene)
            return current_scene

        def _parse_dialogue_block(
            paragraphs: list[ET.Element],
            *,
            dual: bool = False,
        ) -> list[DialogueV2]:
            nonlocal el_counter
            turns: list[DialogueV2] = []
            char: str | None = None
            parens: list[str] = []
            lines: list[str] = []
            segments: list[DialogueSegment] = []

            def flush() -> None:
                nonlocal char, parens, lines, segments, el_counter
                if char and lines:
                    el_counter += 1
                    dlg_id = make_deterministic_id("dlg", el_counter, f"{char}:{' '.join(lines)}")
                    turns.append(
                        DialogueV2(
                            id=dlg_id,
                            character=char,
                            parentheticals=list(parens),
                            lines=list(lines),
                            segments=list(segments),
                            dual=dual,
                        )
                    )
                char, parens, lines, segments = None, [], [], []

            for p in paragraphs:
                ptype = p.attrib.get("Type", "")
                text, spans = _extract_runs(p)
                if ptype == "Character":
                    flush()
                    char = text
                elif ptype == "Parenthetical":
                    cleaned = text.strip("() ")
                    parens.append(cleaned)
                    segments.append(DialogueSegment(kind="parenthetical", text=cleaned))
                elif ptype == "Dialogue":
                    lines.append(text)
                    segments.append(DialogueSegment(kind="line", text=text, inline_spans=spans))
            flush()
            return turns

        content_el = root.find("Content")
        paragraphs = list(content_el.findall("Paragraph")) if content_el is not None else []
        i = 0
        while i < len(paragraphs):
            p = paragraphs[i]
            dual_el = p.find("DualDialogue")
            if dual_el is not None:
                turns = _parse_dialogue_block(list(dual_el.findall("Paragraph")), dual=True)
                if len(turns) >= 2:
                    el_counter += 1
                    grp_id = make_deterministic_id(
                        "dual", el_counter, ":".join(t.id for t in turns)
                    )
                    ensure_scene().elements.append(DualDialogueGroup(id=grp_id, turns=turns))
                else:
                    for t in turns:
                        ensure_scene().elements.append(t)
                i += 1
                continue

            ptype = p.attrib.get("Type", "")
            text, spans = _extract_runs(p)

            if ptype == "Scene Heading":
                s_num = len(scenes) + 1
                current_scene = SceneV2(
                    id=make_deterministic_id("scene", s_num, text),
                    scene_number=s_num,
                    external_scene_number=p.attrib.get("Number"),
                    heading=text,
                )
                scenes.append(current_scene)
                i += 1
                continue

            if ptype == "Character":
                block = [p]
                j = i + 1
                while j < len(paragraphs) and paragraphs[j].attrib.get("Type", "") in {
                    "Dialogue",
                    "Parenthetical",
                }:
                    block.append(paragraphs[j])
                    j += 1
                for turn in _parse_dialogue_block(block, dual=False):
                    ensure_scene().elements.append(turn)
                i = j
                continue

            if ptype == "Action":
                if text:
                    el_counter += 1
                    ensure_scene().elements.append(
                        ActionV2(
                            id=make_deterministic_id("act", el_counter, text),
                            text=text,
                            inline_spans=spans,
                        )
                    )
            elif ptype == "Transition":
                if text:
                    el_counter += 1
                    ensure_scene().elements.append(
                        TransitionV2(
                            id=make_deterministic_id("trans", el_counter, text),
                            text=text,
                        )
                    )
            elif ptype == "Shot":
                if text:
                    el_counter += 1
                    ensure_scene().elements.append(
                        ShotElement(
                            id=make_deterministic_id("shot", el_counter, text),
                            text=text,
                        )
                    )
            elif text:
                el_counter += 1
                el: SceneElementV2 = NoteElement(
                    id=make_deterministic_id("note", el_counter, text),
                    text=text,
                )
                ensure_scene().elements.append(el)
                diagnostics.append(
                    ParseDiagnostic(
                        severity="warning",
                        code="unsupported_fdx_paragraph",
                        message=(
                            f"Retained unsupported FDX paragraph Type='{ptype}' as NoteElement."
                        ),
                    )
                )
            i += 1

        return ParseResult(
            document=ScriptDocumentV2(metadata=meta, scenes=scenes),
            diagnostics=diagnostics,
            parser_name="FdxParserV2",
            parser_version="2.0",
            native_v2=True,
            completeness=None,
            confidence=None,
        )
