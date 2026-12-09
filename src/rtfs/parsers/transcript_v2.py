from __future__ import annotations

import html
import re
from html.parser import HTMLParser

from rtfs.core.models import RawScript
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueSegment,
    DialogueV2,
    ParseDiagnostic,
    ParseResult,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
    SourceSpan,
    make_deterministic_id,
)
from rtfs.parsers.base import is_scene_heading, parse_character_cue, parse_heading

# Unicode-aware speaker label: starts with a letter, up to 40 chars, followed by ": "
_SPEAKER_LINE_RE = re.compile(r"^([^\W\d_][^\n:]{0,39}):\s+(.+)$", re.UNICODE)
_URL_PREFIX_RE = re.compile(r"^(?:https?|ftp|mailto|file|tel)$", re.IGNORECASE)
_CLOCK_TIME_RE = re.compile(r"^\d{1,2}(?::\d{2}){1,2}$")
_METADATA_KEYS = frozenset(
    {
        "title",
        "author",
        "authors",
        "writer",
        "writers",
        "date",
        "draft",
        "episode",
        "season",
        "source",
        "url",
        "link",
        "note",
        "notes",
        "subject",
        "summary",
        "description",
        "copyright",
        "transcript",
        "language",
        "duration",
        "time",
        "location",
    }
)
_PAREN_SEGMENT_RE = re.compile(r"\(([^()]+)\)")


def _is_valid_speaker_label(label: str) -> bool:
    cleaned = label.strip()
    if not cleaned or len(cleaned) > 40:
        return False
    if _URL_PREFIX_RE.match(cleaned) or _CLOCK_TIME_RE.match(cleaned):
        return False
    if cleaned.lower() in _METADATA_KEYS:
        return False
    # Reject ordinary prose containing colons: > 4 words or ends with sentence punctuation
    words = cleaned.split()
    if len(words) > 4:
        return False
    if any(ch in cleaned for ch in (";", "!", "?", "/", "\\", "[", "]", "{", "}")):
        return False
    # Reject lowercase prose phrases like "he said" or "the rule"
    if len(words) >= 2 and all(w[0].islower() for w in words if w and w[0].isalpha()):
        return False
    return True


class _SimpleHTMLTextExtractor(HTMLParser):
    """Stdlib-only HTML text extractor for HTML-wrapped transcripts (Pyodide-safe)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript", "nav", "footer", "aside", "head"):
            self._skip += 1
        elif self._skip == 0 and t in ("br", "p", "div", "li"):
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript", "nav", "footer", "aside", "head"):
            self._skip = max(0, self._skip - 1)
        elif self._skip == 0 and t in ("p", "div", "li"):
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip == 0:
            self._parts.append(data)

    def get_text(self) -> str:
        return html.unescape("".join(self._parts))


def _is_html_wrapped(text: str) -> bool:
    low = text.lstrip()[:512].lower()
    return "<html" in low or "<!doctype html" in low or "full-script" in low or "<p>" in low


def _split_dialogue_segments(
    spoken_raw: str,
    *,
    line_no: int | None,
    base_char_start: int | None,
) -> tuple[list[DialogueSegment], list[str], list[str]]:
    """Split a spoken line into ordered DialogueSegments (parentheticals + dialogue lines)."""
    segments: list[DialogueSegment] = []
    parens: list[str] = []
    lines: list[str] = []

    pos = 0
    for m in _PAREN_SEGMENT_RE.finditer(spoken_raw):
        before = spoken_raw[pos : m.start()].strip()
        if before:
            b_rel = spoken_raw.find(before, pos)
            b_span = (
                SourceSpan(
                    line_start=line_no,
                    line_end=line_no,
                    char_start=base_char_start + b_rel,
                    char_end=base_char_start + b_rel + len(before),
                )
                if line_no is not None and base_char_start is not None
                else None
            )
            lines.append(before)
            segments.append(DialogueSegment(kind="line", text=before, span=b_span))

        p_text = m.group(1).strip()
        if p_text:
            p_span = (
                SourceSpan(
                    line_start=line_no,
                    line_end=line_no,
                    char_start=base_char_start + m.start(),
                    char_end=base_char_start + m.end(),
                )
                if line_no is not None and base_char_start is not None
                else None
            )
            parens.append(p_text)
            segments.append(DialogueSegment(kind="parenthetical", text=p_text, span=p_span))
        pos = m.end()

    tail = spoken_raw[pos:].strip()
    if tail:
        t_rel = spoken_raw.find(tail, pos)
        t_span = (
            SourceSpan(
                line_start=line_no,
                line_end=line_no,
                char_start=base_char_start + t_rel,
                char_end=base_char_start + t_rel + len(tail),
            )
            if line_no is not None and base_char_start is not None
            else None
        )
        lines.append(tail)
        segments.append(DialogueSegment(kind="line", text=tail, span=t_span))

    return segments, parens, lines


class TranscriptParserV2:
    """Native AST v2 transcript parser with exact original-input SourceSpans."""

    def parse_v2(self, raw: RawScript) -> ParseResult:
        text_content = (
            raw.content.decode("utf-8", errors="replace")
            if isinstance(raw.content, bytes)
            else raw.content
        )

        diagnostics: list[ParseDiagnostic] = []
        html_wrapped = _is_html_wrapped(text_content)
        if html_wrapped:
            extractor = _SimpleHTMLTextExtractor()
            extractor.feed(text_content)
            extractor.close()
            plain = extractor.get_text()
            diagnostics.append(
                ParseDiagnostic(
                    severity="info",
                    code="html_transcript_normalized_spans_omitted",
                    message=(
                        "HTML-wrapped transcript extracted from normalized text; "
                        "original HTML source spans are omitted."
                    ),
                )
            )
        else:
            plain = text_content

        raw_lines = plain.splitlines(keepends=True)
        scenes: list[SceneV2] = []
        current_scene: SceneV2 | None = None
        has_explicit_scene = False
        has_unidentified_speaker = False
        elem_counter = 0

        def ensure_scene(span: SourceSpan | None) -> SceneV2:
            nonlocal current_scene, elem_counter
            if current_scene is None:
                s_num = len(scenes) + 1
                current_scene = SceneV2(
                    id=make_deterministic_id("sc", s_num, "TRANSCRIPT"),
                    scene_number=s_num,
                    heading="TRANSCRIPT",
                    location=None,
                    time_of_day=None,
                    elements=[],
                    span=span,
                )
                elem_counter = 0
            return current_scene

        offset = 0
        prev_was_blank = True

        for line_no, raw_ln in enumerate(raw_lines, start=1):
            line_no_eol = raw_ln.rstrip("\r\n")
            line_start_offset = offset
            offset += len(raw_ln)

            stripped = line_no_eol.strip()
            if not stripped:
                prev_was_blank = True
                continue

            lead_ws = len(line_no_eol) - len(line_no_eol.lstrip())
            c_start = line_start_offset + lead_ws
            c_end = c_start + len(stripped)
            line_span: SourceSpan | None = (
                None
                if html_wrapped
                else SourceSpan(
                    line_start=line_no,
                    line_end=line_no,
                    char_start=c_start,
                    char_end=c_end,
                )
            )

            # 1. Explicit scene heading
            if is_scene_heading(stripped):
                has_explicit_scene = True
                heading, loc, tod = parse_heading(stripped)
                if current_scene is not None and current_scene.elements:
                    scenes.append(current_scene)
                    s_num = len(scenes) + 1
                    current_scene = SceneV2(
                        id=make_deterministic_id("sc", s_num, heading),
                        scene_number=s_num,
                        heading=heading,
                        location=loc,
                        time_of_day=tod,
                        elements=[],
                        span=line_span,
                    )
                    elem_counter = 0
                else:
                    s_num = len(scenes) + 1
                    current_scene = SceneV2(
                        id=make_deterministic_id("sc", s_num, heading),
                        scene_number=s_num,
                        heading=heading,
                        location=loc,
                        time_of_day=tod,
                        elements=[],
                        span=line_span,
                    )
                    elem_counter = 0
                prev_was_blank = False
                continue

            scene = ensure_scene(line_span)

            # 2. Stage direction / action in square brackets
            if stripped.startswith("[") and stripped.endswith("]") and len(stripped) > 2:
                elem_counter += 1
                action_text = stripped[1:-1].strip()
                scene.elements.append(
                    ActionV2(
                        id=make_deterministic_id("act", elem_counter, action_text),
                        text=action_text,
                        span=line_span,
                    )
                )
                prev_was_blank = False
                continue

            # 3. Speaker-labeled dialogue
            m_spk = _SPEAKER_LINE_RE.match(stripped)
            if m_spk and _is_valid_speaker_label(m_spk.group(1)):
                raw_speaker = m_spk.group(1).strip()
                spoken_raw = m_spk.group(2).strip()
                char_name, mods = parse_character_cue(raw_speaker)
                spoken_rel = stripped.find(spoken_raw, m_spk.start(2))
                base_spoken_offset = None if html_wrapped else (c_start + spoken_rel)
                segments, parens, lines = _split_dialogue_segments(
                    spoken_raw,
                    line_no=None if html_wrapped else line_no,
                    base_char_start=base_spoken_offset,
                )
                elem_counter += 1
                scene.elements.append(
                    DialogueV2(
                        id=make_deterministic_id(
                            "dlg",
                            elem_counter,
                            char_name or raw_speaker,
                        ),
                        character=char_name or raw_speaker,
                        parentheticals=parens,
                        lines=lines,
                        segments=segments,
                        span=line_span,
                    )
                )
                prev_was_blank = False
                continue

            # 4. Consecutive continuation line for the active identified speaker
            if (
                not prev_was_blank
                and scene.elements
                and isinstance(scene.elements[-1], DialogueV2)
                and scene.elements[-1].character != "UNKNOWN"
            ):
                prev_dlg = scene.elements[-1]
                segments, parens, lines = _split_dialogue_segments(
                    stripped,
                    line_no=None if html_wrapped else line_no,
                    base_char_start=None if html_wrapped else c_start,
                )
                new_segments = [*prev_dlg.segments, *segments]
                new_parens = [*prev_dlg.parentheticals, *parens]
                combined_lines = [*prev_dlg.lines, *lines]
                new_span = prev_dlg.span
                if prev_dlg.span is not None and line_span is not None:
                    new_span = SourceSpan(
                        line_start=prev_dlg.span.line_start,
                        line_end=line_span.line_end,
                        char_start=prev_dlg.span.char_start,
                        char_end=line_span.char_end,
                    )
                scene.elements[-1] = prev_dlg.model_copy(
                    update={
                        "segments": new_segments,
                        "parentheticals": new_parens,
                        "lines": combined_lines,
                        "span": new_span,
                    }
                )
                prev_was_blank = False
                continue

            # 5. Unattributed transcript line (explicitly UNKNOWN speaker, never fabricated)
            has_unidentified_speaker = True
            elem_counter += 1
            scene.elements.append(
                DialogueV2(
                    id=make_deterministic_id("dlg", elem_counter, "UNKNOWN"),
                    character="UNKNOWN",
                    parentheticals=[],
                    lines=[stripped],
                    segments=[DialogueSegment(kind="line", text=stripped, span=line_span)],
                    span=line_span,
                )
            )
            prev_was_blank = False

        if current_scene is not None and current_scene.elements:
            scenes.append(current_scene)

        if scenes and not has_explicit_scene:
            diagnostics.append(
                ParseDiagnostic(
                    severity="info",
                    code="synthetic_transcript_container",
                    message=(
                        "No explicit scene headings found; elements are grouped under a "
                        "synthetic TRANSCRIPT container."
                    ),
                )
            )
        if has_unidentified_speaker:
            diagnostics.append(
                ParseDiagnostic(
                    severity="info",
                    code="unidentified_speaker",
                    message=(
                        "One or more transcript lines had no identifiable speaker label "
                        "and were attributed to UNKNOWN."
                    ),
                )
            )

        meta_v2 = ScriptMetadataV2(
            title=raw.metadata.title,
            media_type=raw.metadata.media_type,
            source=raw.metadata.source,
            format=raw.metadata.format,
            url=raw.metadata.url,
            year=raw.metadata.year,
            writers=list(raw.metadata.writers),
        )
        doc_v2 = ScriptDocumentV2(
            metadata=meta_v2,
            scenes=scenes,
        )
        return ParseResult(
            document=doc_v2,
            diagnostics=diagnostics,
            parser_name="TranscriptParserV2",
            native_v2=True,
            completeness=None,
        )
