from __future__ import annotations

import re

from rtfs.core.models import RawScript
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueSegment,
    DialogueV2,
    DualDialogueGroup,
    InlineSpan,
    LyricElement,
    NoteElement,
    PageBreakElement,
    ParseResult,
    SceneElementV2,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
    SectionElement,
    SourceSpan,
    SynopsisElement,
    TitlePageMetadata,
    TransitionV2,
    make_deterministic_id,
)
from rtfs.parsers.base import is_scene_heading, is_transition
from rtfs.parsers.fountain import (
    _CENTERED_RE,
    _CHAR_CUED_RE,
    _FORCED_CHAR_RE,
    _FORCED_HEADING_RE,
    _FORCED_TRANSITION_RE,
    _PAGE_BREAK_RE,
    _SCENE_NUMBER_RE,
    _TITLE_KEY_RE,
)

_INLINE_STYLE_RE = re.compile(r"(\*\*\*[^*]+\*\*\*|\*\*[^*]+\*\*|\*[^*]+\*|_[^_]+_)")
_SECTION_RE = re.compile(r"^(#{1,6})\s*(.+)$")
_NOTE_LINE_RE = re.compile(r"^\[\[(.+)\]\]$")


def _parse_inline_spans(text: str) -> list[InlineSpan]:
    if "*" not in text and "_" not in text:
        return []
    spans: list[InlineSpan] = []
    pos = 0
    for m in _INLINE_STYLE_RE.finditer(text):
        if m.start() > pos:
            spans.append(InlineSpan(text=text[pos : m.start()]))
        token = m.group(1)
        if token.startswith("***") and token.endswith("***"):
            spans.append(InlineSpan(text=token[3:-3], bold=True, italic=True))
        elif token.startswith("**") and token.endswith("**"):
            spans.append(InlineSpan(text=token[2:-2], bold=True))
        elif token.startswith("_") and token.endswith("_"):
            spans.append(InlineSpan(text=token[1:-1], underline=True))
        else:
            spans.append(InlineSpan(text=token[1:-1], italic=True))
        pos = m.end()
    if pos < len(text):
        spans.append(InlineSpan(text=text[pos:]))
    return spans


class FountainParserV2:
    """Native AST v2 Fountain parser preserving exact original-input SourceSpans."""

    def parse_v2(self, raw: RawScript) -> ParseResult:
        text = (
            raw.content.decode("utf-8", errors="replace")
            if isinstance(raw.content, bytes)
            else raw.content
        )
        raw_lines = text.splitlines(keepends=True)
        # Precompute (line_no_1idx, char_start, char_end_no_eol, stripped)
        indexed: list[tuple[int, int, int, str, str]] = []
        offset = 0
        for line_no, raw_ln in enumerate(raw_lines, start=1):
            no_eol = raw_ln.rstrip("\r\n")
            indexed.append((line_no, offset, offset + len(no_eol), no_eol, no_eol.strip()))
            offset += len(raw_ln)

        title_fields: dict[str, str] = {}
        idx = 0
        last_key: str | None = None
        while idx < len(indexed):
            _, _, _, no_eol, stripped = indexed[idx]
            if not stripped:
                idx += 1
                break
            m = _TITLE_KEY_RE.match(no_eol)
            if m:
                key, val = m.group(1).lower().replace(" ", "_"), m.group(2).strip()
                last_key = key
                title_fields[key] = val
                idx += 1
                continue
            if last_key and (no_eol.startswith("   ") or no_eol.startswith("\t")):
                title_fields[last_key] = f"{title_fields.get(last_key, '')} {stripped}".strip()
                idx += 1
                continue
            break

        title_page = (
            TitlePageMetadata(
                title=title_fields.get("title"),
                credit=title_fields.get("credit"),
                author=title_fields.get("author") or title_fields.get("authors"),
                source=title_fields.get("source"),
                draft_date=title_fields.get("draft_date"),
                contact=title_fields.get("contact"),
                copyright=title_fields.get("copyright"),
            )
            if title_fields
            else None
        )
        writers = (
            [w.strip() for w in re.split(r"[,&]", title_page.author) if w.strip()]
            if title_page and title_page.author
            else list(raw.metadata.writers)
        )
        meta = ScriptMetadataV2(
            title=(title_page.title if title_page and title_page.title else raw.metadata.title),
            year=raw.metadata.year,
            media_type=raw.metadata.media_type,
            writers=writers,
            source=raw.metadata.source,
            format="fountain",
            url=raw.metadata.url,
            title_page=title_page,
        )

        preamble: list[SceneElementV2] = []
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

        def append_el(el: SceneElementV2) -> None:
            if current_scene is None and isinstance(
                el, (SectionElement, SynopsisElement, NoteElement, PageBreakElement)
            ):
                preamble.append(el)
                return
            sc = ensure_scene()
            if (
                isinstance(el, DialogueV2)
                and el.dual
                and sc.elements
                and isinstance(sc.elements[-1], DialogueV2)
            ):
                prev = sc.elements.pop()
                assert isinstance(prev, DialogueV2)
                prev_dual = prev.model_copy(update={"dual": True})
                grp_id = make_deterministic_id("dual", len(sc.elements) + 1, f"{prev.id}:{el.id}")
                grp_span: SourceSpan | None = None
                if prev.span is not None and el.span is not None:
                    grp_span = SourceSpan(
                        line_start=prev.span.line_start,
                        line_end=el.span.line_end,
                        char_start=prev.span.char_start,
                        char_end=el.span.char_end,
                    )
                sc.elements.append(
                    DualDialogueGroup(id=grp_id, turns=[prev_dual, el], span=grp_span)
                )
            else:
                sc.elements.append(el)

        i = idx
        while i < len(indexed):
            line_no, c_start, c_end, _, stripped = indexed[i]
            if not stripped:
                i += 1
                continue
            span = SourceSpan(
                line_start=line_no,
                line_end=line_no,
                char_start=c_start,
                char_end=c_end,
            )

            if _PAGE_BREAK_RE.match(stripped):
                el_counter += 1
                append_el(
                    PageBreakElement(
                        id=make_deterministic_id("pb", el_counter, stripped), span=span
                    )
                )
                i += 1
                continue

            sec_m = _SECTION_RE.match(stripped)
            if sec_m:
                el_counter += 1
                append_el(
                    SectionElement(
                        id=make_deterministic_id("sec", el_counter, sec_m.group(2)),
                        level=len(sec_m.group(1)),
                        text=sec_m.group(2).strip(),
                        span=span,
                    )
                )
                i += 1
                continue

            if stripped.startswith("="):
                el_counter += 1
                syn_text = stripped[1:].strip()
                append_el(
                    SynopsisElement(
                        id=make_deterministic_id("syn", el_counter, syn_text),
                        text=syn_text,
                        span=span,
                    )
                )
                i += 1
                continue

            note_m = _NOTE_LINE_RE.match(stripped)
            if note_m:
                el_counter += 1
                append_el(
                    NoteElement(
                        id=make_deterministic_id("note", el_counter, note_m.group(1)),
                        text=note_m.group(1).strip(),
                        span=span,
                    )
                )
                i += 1
                continue

            if stripped.startswith("~"):
                el_counter += 1
                lyr = stripped[1:].strip()
                append_el(
                    LyricElement(
                        id=make_deterministic_id("lyric", el_counter, lyr),
                        text=lyr,
                        span=span,
                    )
                )
                i += 1
                continue

            centered_m = _CENTERED_RE.match(stripped)
            if centered_m:
                el_counter += 1
                ct = centered_m.group(1).strip()
                append_el(
                    ActionV2(
                        id=make_deterministic_id("act", el_counter, ct),
                        text=ct,
                        inline_spans=_parse_inline_spans(ct),
                        span=span,
                    )
                )
                i += 1
                continue

            forced_h = _FORCED_HEADING_RE.match(stripped)
            if forced_h or is_scene_heading(stripped):
                raw_h = forced_h.group(1).strip() if forced_h else stripped
                num_m = _SCENE_NUMBER_RE.search(raw_h)
                ext_num = num_m.group(1) if num_m else None
                heading = _SCENE_NUMBER_RE.sub("", raw_h).strip()
                s_num = len(scenes) + 1
                current_scene = SceneV2(
                    id=make_deterministic_id("scene", s_num, heading),
                    scene_number=s_num,
                    external_scene_number=ext_num,
                    heading=heading,
                    span=span,
                )
                scenes.append(current_scene)
                i += 1
                continue

            forced_t = _FORCED_TRANSITION_RE.match(stripped)
            if forced_t or is_transition(stripped):
                el_counter += 1
                t_text = forced_t.group(1).strip() if forced_t else stripped
                append_el(
                    TransitionV2(
                        id=make_deterministic_id("trans", el_counter, t_text),
                        text=t_text,
                        span=span,
                    )
                )
                i += 1
                continue

            prev_blank = i == 0 or not indexed[i - 1][4]
            next_non_blank = i + 1 < len(indexed) and bool(indexed[i + 1][4])
            forced_char_m = (
                _FORCED_CHAR_RE.match(stripped) if (prev_blank and next_non_blank) else None
            )
            char_m = forced_char_m or (
                _CHAR_CUED_RE.match(stripped) if (prev_blank and next_non_blank) else None
            )
            if char_m and any(c.isalpha() for c in char_m.group(1)):
                character = char_m.group(1).strip()
                dual = bool(char_m.group(2))
                start_line = line_no
                start_char = c_start
                end_line = line_no
                end_char = c_end
                i += 1
                parentheticals: list[str] = []
                dlg_lines: list[str] = []
                segments: list[DialogueSegment] = []
                while i < len(indexed) and indexed[i][4]:
                    ln_i, c_start_i, c_end_i, _, d_line = indexed[i]
                    end_line = ln_i
                    end_char = c_end_i
                    seg_span = SourceSpan(
                        line_start=ln_i,
                        line_end=ln_i,
                        char_start=c_start_i,
                        char_end=c_end_i,
                    )
                    if d_line.startswith("(") and d_line.endswith(")"):
                        p_text = d_line[1:-1].strip()
                        parentheticals.append(p_text)
                        segments.append(
                            DialogueSegment(kind="parenthetical", text=p_text, span=seg_span)
                        )
                    else:
                        dlg_lines.append(d_line)
                        segments.append(
                            DialogueSegment(
                                kind="line",
                                text=d_line,
                                inline_spans=_parse_inline_spans(d_line),
                                span=seg_span,
                            )
                        )
                    i += 1
                if dlg_lines:
                    el_counter += 1
                    append_el(
                        DialogueV2(
                            id=make_deterministic_id(
                                "dlg", el_counter, f"{character}:{' '.join(dlg_lines)}"
                            ),
                            character=character,
                            parentheticals=parentheticals,
                            lines=dlg_lines,
                            segments=segments,
                            dual=dual,
                            span=SourceSpan(
                                line_start=start_line,
                                line_end=end_line,
                                char_start=start_char,
                                char_end=end_char,
                            ),
                        )
                    )
                continue

            el_counter += 1
            append_el(
                ActionV2(
                    id=make_deterministic_id("act", el_counter, stripped),
                    text=stripped,
                    inline_spans=_parse_inline_spans(stripped),
                    span=span,
                )
            )
            i += 1

        return ParseResult(
            document=ScriptDocumentV2(metadata=meta, preamble=preamble, scenes=scenes),
            diagnostics=[],
            parser_name="FountainParserV2",
            parser_version="2.0",
            native_v2=True,
            completeness=None,
            confidence=None,
        )
