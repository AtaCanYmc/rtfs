from __future__ import annotations

import math

import pymupdf

from rtfs.core.models import RawScript
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueSegment,
    DialogueV2,
    DualDialogueGroup,
    ParseDiagnostic,
    ParseResult,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
    SourceSpan,
    TransitionV2,
    make_deterministic_id,
)
from rtfs.parsers.base import is_scene_heading, is_transition
from rtfs.parsers.pdf.extract import PdfLine, extract_pdf_lines


def _bbox_span(lines: list[PdfLine]) -> SourceSpan | None:
    if not lines:
        return None
    pages = sorted({ln.page for ln in lines})
    if len(pages) > 1:
        # Multi-page element: preserve per-page fragments without fabricating one bbox
        frags: list[SourceSpan] = []
        for pg in pages:
            pg_span = _bbox_span([ln for ln in lines if ln.page == pg])
            if pg_span is not None:
                frags.append(pg_span)
        return SourceSpan(page=pages[0] + 1, fragments=frags)
    x0 = min(ln.x0 for ln in lines)
    y0 = min(ln.y0 for ln in lines)
    x1 = max(ln.x1 for ln in lines)
    y1 = max(ln.y1 for ln in lines)
    if not all(math.isfinite(v) for v in (x0, y0, x1, y1)) or x1 < x0 or y1 < y0:
        return SourceSpan(page=lines[0].page + 1)
    return SourceSpan(
        page=lines[0].page + 1,
        bbox=(round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)),
    )


class PdfScreenplayParserV2:
    """Native AST v2 PDF parser emitting 1-indexed page and PDF-point bbox SourceSpans."""

    def __init__(self, *, max_pages: int = 500) -> None:
        self.max_pages = max_pages

    def parse_v2(self, raw: RawScript) -> ParseResult:
        if not isinstance(raw.content, bytes):
            raise ValueError("PdfScreenplayParserV2 requires bytes content")

        diagnostics: list[ParseDiagnostic] = []
        try:
            pdf_doc = pymupdf.open(stream=raw.content, filetype="pdf")
        except Exception as exc:
            raise ValueError(f"Invalid PDF document: {exc}") from exc

        try:
            page_count = len(pdf_doc)
            has_images = any(bool(pdf_doc[idx].get_images()) for idx in range(page_count))
        finally:
            pdf_doc.close()

        lines = extract_pdf_lines(raw.content, max_pages=self.max_pages)
        meta = ScriptMetadataV2(
            title=raw.metadata.title,
            year=raw.metadata.year,
            media_type=raw.metadata.media_type,
            writers=list(raw.metadata.writers),
            source=raw.metadata.source,
            format="screenplay",
            url=raw.metadata.url,
        )

        if not lines:
            code = "pdf_ocr_required" if has_images else "pdf_no_extractable_text"
            msg = (
                "PDF contains images without extractable text; OCR required."
                if has_images
                else f"PDF ({page_count} page(s)) contains no extractable text."
            )
            diagnostics.append(ParseDiagnostic(severity="warning", code=code, message=msg))
            return ParseResult(
                document=ScriptDocumentV2(metadata=meta, scenes=[]),
                diagnostics=diagnostics,
                parser_name="PdfScreenplayParserV2",
                parser_version="2.0",
                native_v2=True,
                completeness=None,
                confidence=None,
            )

        scenes: list[SceneV2] = []
        current_scene: SceneV2 | None = None
        el_counter = 0

        def ensure_scene(heading: str = "SCENE 1", span: SourceSpan | None = None) -> SceneV2:
            nonlocal current_scene
            if current_scene is None:
                s_num = len(scenes) + 1
                current_scene = SceneV2(
                    id=make_deterministic_id("scene", s_num, heading),
                    scene_number=s_num,
                    heading=heading,
                    span=span,
                )
                scenes.append(current_scene)
            return current_scene

        i = 0
        while i < len(lines):
            ln = lines[i]
            txt = ln.text.strip()
            if not txt:
                i += 1
                continue

            if is_scene_heading(txt):
                s_num = len(scenes) + 1
                current_scene = SceneV2(
                    id=make_deterministic_id("scene", s_num, txt),
                    scene_number=s_num,
                    heading=txt,
                    span=_bbox_span([ln]),
                )
                scenes.append(current_scene)
                i += 1
                continue

            if is_transition(txt):
                el_counter += 1
                ensure_scene().elements.append(
                    TransitionV2(
                        id=make_deterministic_id("trans", el_counter, txt),
                        text=txt,
                        span=_bbox_span([ln]),
                    )
                )
                i += 1
                continue

            # Dual-column simultaneous dialogue cues on the same page & Y row
            if (
                i + 1 < len(lines)
                and lines[i + 1].page == ln.page
                and abs(lines[i + 1].y0 - ln.y0) <= 6.0
                and abs(lines[i + 1].x0 - ln.x0) >= 120.0
                and txt.isupper()
                and lines[i + 1].text.strip().isupper()
                and any(c.isalpha() for c in txt)
                and any(c.isalpha() for c in lines[i + 1].text)
            ):
                left_cue, right_cue = (
                    (ln, lines[i + 1]) if ln.x0 < lines[i + 1].x0 else (lines[i + 1], ln)
                )
                mid_x = (left_cue.x0 + right_cue.x0) / 2.0
                left_lines: list[PdfLine] = []
                right_lines: list[PdfLine] = []
                i += 2
                while i < len(lines) and lines[i].page == left_cue.page:
                    cand = lines[i]
                    if is_scene_heading(cand.text.strip()) or is_transition(cand.text.strip()):
                        break
                    if cand.x0 < mid_x:
                        left_lines.append(cand)
                    else:
                        right_lines.append(cand)
                    i += 1
                if left_lines and right_lines:
                    el_counter += 1
                    t1_id = make_deterministic_id("dlg", el_counter, left_cue.text.strip())
                    el_counter += 1
                    t2_id = make_deterministic_id("dlg", el_counter, right_cue.text.strip())
                    t1 = DialogueV2(
                        id=t1_id,
                        character=left_cue.text.strip(),
                        lines=[x.text.strip() for x in left_lines],
                        segments=[
                            DialogueSegment(kind="line", text=x.text.strip(), span=_bbox_span([x]))
                            for x in left_lines
                        ],
                        dual=True,
                        span=_bbox_span([left_cue, *left_lines]),
                    )
                    t2 = DialogueV2(
                        id=t2_id,
                        character=right_cue.text.strip(),
                        lines=[x.text.strip() for x in right_lines],
                        segments=[
                            DialogueSegment(kind="line", text=x.text.strip(), span=_bbox_span([x]))
                            for x in right_lines
                        ],
                        dual=True,
                        span=_bbox_span([right_cue, *right_lines]),
                    )
                    el_counter += 1
                    grp_id = make_deterministic_id("dual", el_counter, f"{t1_id}:{t2_id}")
                    ensure_scene().elements.append(
                        DualDialogueGroup(
                            id=grp_id,
                            turns=[t1, t2],
                            span=_bbox_span([left_cue, right_cue, *left_lines, *right_lines]),
                        )
                    )
                    continue

            # Indented uppercase character cue heuristic (x0 >= 150 pt)
            if ln.x0 >= 150.0 and txt.isupper() and any(c.isalpha() for c in txt):
                char = txt
                cue_lines = [ln]
                i += 1
                parens: list[str] = []
                dlg_lines: list[str] = []
                segments: list[DialogueSegment] = []
                while (
                    i < len(lines) and lines[i].x0 >= 100.0 and not is_scene_heading(lines[i].text)
                ):
                    d_ln = lines[i]
                    d_txt = d_ln.text.strip()
                    if d_ln.x0 >= 150.0 and d_txt.isupper() and any(c.isalpha() for c in d_txt):
                        break
                    cue_lines.append(d_ln)
                    seg_span = _bbox_span([d_ln])
                    if d_txt.startswith("(") and d_txt.endswith(")"):
                        cleaned = d_txt[1:-1].strip()
                        parens.append(cleaned)
                        segments.append(
                            DialogueSegment(kind="parenthetical", text=cleaned, span=seg_span)
                        )
                    else:
                        dlg_lines.append(d_txt)
                        segments.append(DialogueSegment(kind="line", text=d_txt, span=seg_span))
                    i += 1
                if dlg_lines:
                    el_counter += 1
                    ensure_scene().elements.append(
                        DialogueV2(
                            id=make_deterministic_id(
                                "dlg", el_counter, f"{char}:{' '.join(dlg_lines)}"
                            ),
                            character=char,
                            parentheticals=parens,
                            lines=dlg_lines,
                            segments=segments,
                            span=_bbox_span(cue_lines),
                        )
                    )
                continue

            el_counter += 1
            ensure_scene().elements.append(
                ActionV2(
                    id=make_deterministic_id("act", el_counter, txt),
                    text=txt,
                    span=_bbox_span([ln]),
                )
            )
            i += 1

        return ParseResult(
            document=ScriptDocumentV2(metadata=meta, scenes=scenes),
            diagnostics=diagnostics,
            parser_name="PdfScreenplayParserV2",
            parser_version="2.0",
            native_v2=True,
            completeness=None,
            confidence=None,
        )
