from __future__ import annotations

import html
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Literal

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
    SceneElementV2,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
    SourceSpan,
    TitlePageMetadata,
    TransitionV2,
    make_deterministic_id,
)
from rtfs.parsers.base import (
    cluster_x_positions,
    is_character_candidate,
    is_noise_line,
    is_scene_heading,
    is_transition,
    parse_character_cue,
    parse_heading,
)

MAX_HTML_CHARS = 10 * 1024 * 1024  # 10 MB decoded text limit
MAX_HTML_NESTING = 512

_SKIP_TAGS = frozenset(
    {"script", "style", "noscript", "template", "nav", "aside", "footer", "svg", "iframe", "head"}
)
_BLOCK_TAGS = frozenset(
    {
        "p",
        "div",
        "section",
        "article",
        "main",
        "li",
        "blockquote",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "tr",
        "td",
    }
)
_NOISE_TOKEN_RE = re.compile(
    r"(?:^|[-_\s])(ad|ads|advert|advertisement|cookie|consent|banner|nav|navbar|sidebar|menu|promo|social)(?:$|[-_\s])",
    re.IGNORECASE,
)
_HIDDEN_STYLE_RE = re.compile(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)", re.IGNORECASE)
_SCENE_NUM_RE = re.compile(r"^\s*(\d+[A-Z]?)\s+(.+?)(?:\s+\1)?\s*$")
_TAG_STRIP_RE = re.compile(r"<[^>]+>")
_BOLD_LINE_RE = re.compile(
    r"^(\s*)<(?:b|strong)(?:\s[^>]*)?>(.*?)</(?:b|strong)>(.*)$", re.IGNORECASE
)

_CLASS_ROLE_MAP: dict[str, str] = {
    "scene-heading": "heading",
    "scene_heading": "heading",
    "slugline": "heading",
    "action": "action",
    "character": "character",
    "dialogue": "dialogue",
    "parenthetical": "parenthetical",
    "transition": "transition",
    "shot": "shot",
    "note": "note",
}


def _line_starts(text: str) -> list[int]:
    starts = [0]
    idx = 0
    for ln in text.splitlines(keepends=True):
        idx += len(ln)
        starts.append(idx)
    return starts


def _pos_to_offset(line_starts: list[int], line: int, col: int, total_len: int) -> int:
    if line < 1:
        return 0
    if line - 1 >= len(line_starts):
        return total_len
    return min(total_len, line_starts[line - 1] + col)


def _is_hidden_attrs(attrs: dict[str, str | None]) -> bool:
    if "hidden" in attrs:
        return True
    if (attrs.get("aria-hidden") or "").strip().lower() == "true":
        return True
    style = attrs.get("style") or ""
    if _HIDDEN_STYLE_RE.search(style):
        return True
    return False


def _is_noise_container(tag: str, attrs: dict[str, str | None]) -> bool:
    if tag in _SKIP_TAGS:
        return True
    if tag == "header" and not _role_from_attrs(attrs):
        return True
    cls = attrs.get("class") or ""
    el_id = attrs.get("id") or ""
    if _NOISE_TOKEN_RE.search(cls) or _NOISE_TOKEN_RE.search(el_id):
        return True
    return False


def _role_from_attrs(attrs: dict[str, str | None]) -> str | None:
    cls = (attrs.get("class") or "").lower()
    for token in cls.split():
        if token in _CLASS_ROLE_MAP:
            return _CLASS_ROLE_MAP[token]
    data_role = (attrs.get("data-screenplay-role") or "").strip().lower()
    if data_role in _CLASS_ROLE_MAP:
        return _CLASS_ROLE_MAP[data_role]
    return None


@dataclass
class _HtmlBlock:
    role: str | None
    text: str
    inline_spans: list[InlineSpan] = field(default_factory=list)
    line_start: int | None = None
    line_end: int | None = None
    char_start: int | None = None
    char_end: int | None = None
    in_dual: bool = False
    is_bold_block: bool = False


class _ScreenplayHTMLCollector(HTMLParser):
    """Safe, stdlib-only HTML collector with original-input line/offset tracking."""

    def __init__(self, raw_html: str) -> None:
        super().__init__(convert_charrefs=False)
        self._raw = raw_html
        self._line_starts = _line_starts(raw_html)
        self._total_len = len(raw_html)
        self.title_text: str | None = None
        self.author_text: str | None = None
        self.diagnostics: list[ParseDiagnostic] = []

        self.pre_blocks: list[tuple[str, int, int]] = []  # (raw_inner, start_offset, start_line)
        self.blocks: list[_HtmlBlock] = []
        self.has_structured_classes = False
        self.is_full_script_transcript = False

        self._depth = 0
        self._skip_depth = 0
        self._in_title = False
        self._title_buf: list[str] = []

        self._in_pre = False
        self._pre_start_offset = 0
        self._pre_start_line = 1
        self._pre_buf: list[str] = []

        self._dual_depth = 0
        self._style_stack: list[str] = []
        self._role_stack: list[str | None] = []

        self._cur_spans: list[InlineSpan] = []
        self._cur_start_pos: tuple[int, int] | None = None
        self._cur_end_pos: tuple[int, int] | None = None
        self._cur_role: str | None = None
        self._cur_dual: bool = False

    def _current_styles(self) -> tuple[bool, bool, bool, bool]:
        bold = any(t in ("b", "strong") for t in self._style_stack)
        italic = any(t in ("i", "em") for t in self._style_stack)
        underline = "u" in self._style_stack
        strike = any(t in ("s", "del") for t in self._style_stack)
        return bold, italic, underline, strike

    def _flush_block(self) -> None:
        if not self._cur_spans:
            self._cur_start_pos = None
            self._cur_end_pos = None
            return
        raw_text = "".join(s.text for s in self._cur_spans)
        cleaned = " ".join(raw_text.split()).strip()
        if cleaned:
            ls = self._cur_start_pos[0] if self._cur_start_pos else None
            le = self._cur_end_pos[0] if self._cur_end_pos else ls
            cs = (
                _pos_to_offset(
                    self._line_starts,
                    self._cur_start_pos[0],
                    self._cur_start_pos[1],
                    self._total_len,
                )
                if self._cur_start_pos
                else None
            )
            ce = (
                _pos_to_offset(
                    self._line_starts, self._cur_end_pos[0], self._cur_end_pos[1], self._total_len
                )
                if self._cur_end_pos
                else None
            )
            if cs is not None and ce is not None and ce <= cs:
                ce = min(self._total_len, cs + len(cleaned))
            has_style = any(s.bold or s.italic or s.underline or s.strike for s in self._cur_spans)
            all_bold = bool(self._cur_spans) and all(
                s.bold for s in self._cur_spans if s.text.strip()
            )
            merged_spans = self._merge_spans(self._cur_spans) if has_style else []
            self.blocks.append(
                _HtmlBlock(
                    role=self._cur_role,
                    text=cleaned,
                    inline_spans=merged_spans,
                    line_start=ls,
                    line_end=le,
                    char_start=cs,
                    char_end=ce,
                    in_dual=self._cur_dual,
                    is_bold_block=all_bold,
                )
            )
        self._cur_spans = []
        self._cur_start_pos = None
        self._cur_end_pos = None

    @staticmethod
    def _merge_spans(spans: list[InlineSpan]) -> list[InlineSpan]:
        merged: list[InlineSpan] = []
        for s in spans:
            if not s.text:
                continue
            if (
                merged
                and merged[-1].bold == s.bold
                and merged[-1].italic == s.italic
                and merged[-1].underline == s.underline
                and merged[-1].strike == s.strike
            ):
                merged[-1] = merged[-1].model_copy(update={"text": merged[-1].text + s.text})
            else:
                merged.append(s)
        return merged

    def handle_starttag(self, tag: str, attrs_list: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        self._depth += 1
        if self._depth > MAX_HTML_NESTING:
            self.diagnostics.append(
                ParseDiagnostic(
                    severity="warning",
                    code="html_max_nesting_exceeded",
                    message=f"HTML nesting exceeded {MAX_HTML_NESTING}; ignoring deeper nodes.",
                )
            )
            self._skip_depth += 1
            return

        attrs = {k.lower(): v for k, v in attrs_list}

        if tag == "title" and self._skip_depth == 0:
            self._in_title = True
            self._title_buf = []
            return
        if tag == "meta":
            name = (attrs.get("name") or "").strip().lower()
            content = (attrs.get("content") or "").strip()
            if name == "author" and content and not self.author_text:
                self.author_text = html.unescape(content)
            return

        if self._in_pre:
            attr_str = "".join(f' {k}="{v}"' if v is not None else f" {k}" for k, v in attrs_list)
            self._pre_buf.append(f"<{tag}{attr_str}>")
            return

        if self._skip_depth > 0:
            self._skip_depth += 1
            return

        if tag != "head" and (_is_hidden_attrs(attrs) or _is_noise_container(tag, attrs)):
            self._skip_depth = 1
            return
        if tag == "head":
            # Allow <title> and <meta> inside <head>, handled above, skip other head content
            return

        cls = (attrs.get("class") or "").lower()
        if "full-script" in cls:
            self.is_full_script_transcript = True
        if "dual-dialogue" in cls or "dual_dialogue" in cls:
            self._dual_depth += 1

        if tag == "pre":
            self._flush_block()
            self._in_pre = True
            line, col = self.getpos()
            start_tag_text = self.get_starttag_text() or "<pre>"
            self._pre_start_offset = _pos_to_offset(
                self._line_starts, line, col, self._total_len
            ) + len(start_tag_text)
            self._pre_start_line = line
            self._pre_buf = []
            return

        if tag == "br":
            self._flush_block()
            return

        if tag in ("b", "strong", "i", "em", "u", "s", "del"):
            self._style_stack.append(tag)
            return

        role = _role_from_attrs(attrs)
        if role:
            self.has_structured_classes = True

        if tag in _BLOCK_TAGS or role:
            self._flush_block()
            self._role_stack.append(role)
            self._cur_role = role
            self._cur_dual = self._dual_depth > 0

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        self._depth = max(0, self._depth - 1)

        if tag == "title" and self._in_title:
            self._in_title = False
            title_val = html.unescape("".join(self._title_buf)).strip()
            if title_val:
                self.title_text = title_val
            return

        if self._in_pre:
            if tag == "pre":
                self._in_pre = False
                self.pre_blocks.append(
                    ("".join(self._pre_buf), self._pre_start_offset, self._pre_start_line)
                )
                self._pre_buf = []
            else:
                self._pre_buf.append(f"</{tag}>")
            return

        if self._skip_depth > 0:
            self._skip_depth -= 1
            return

        if tag in ("b", "strong", "i", "em", "u", "s", "del"):
            if tag in self._style_stack:
                for idx in range(len(self._style_stack) - 1, -1, -1):
                    if self._style_stack[idx] == tag:
                        self._style_stack.pop(idx)
                        break
            return

        if tag in _BLOCK_TAGS:
            self._flush_block()
            if self._role_stack:
                self._role_stack.pop()
            self._cur_role = self._role_stack[-1] if self._role_stack else None
            if self._dual_depth > 0 and tag == "div":
                self._dual_depth = max(0, self._dual_depth - 1)
            self._cur_dual = self._dual_depth > 0

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title_buf.append(data)
            return
        if self._in_pre:
            self._pre_buf.append(data)
            return
        if self._skip_depth > 0:
            return
        if not data:
            return
        pos = self.getpos()
        if self._cur_start_pos is None and data.strip():
            self._cur_start_pos = pos
        if data.strip():
            nl_count = data.count("\n")
            end_line = pos[0] + nl_count
            end_col = len(data.rsplit("\n", 1)[-1]) if nl_count else pos[1] + len(data)
            self._cur_end_pos = (end_line, end_col)
        bold, italic, underline, strike = self._current_styles()
        self._cur_spans.append(
            InlineSpan(
                text=data,
                bold=bold,
                italic=italic,
                underline=underline,
                strike=strike,
            )
        )

    def handle_entityref(self, name: str) -> None:
        raw_ent = f"&{name};"
        decoded = html.unescape(raw_ent)
        if self._in_pre:
            self._pre_buf.append(raw_ent)
        else:
            self.handle_data(decoded)

    def handle_charref(self, name: str) -> None:
        raw_ent = f"&#{name};"
        decoded = html.unescape(raw_ent)
        if self._in_pre:
            self._pre_buf.append(raw_ent)
        else:
            self.handle_data(decoded)

    def handle_comment(self, data: str) -> None:
        # Comments are ignored for screenplay content
        return

    def finalize(self) -> None:
        if self._in_pre and self._pre_buf:
            self.pre_blocks.append(
                ("".join(self._pre_buf), self._pre_start_offset, self._pre_start_line)
            )
            self._pre_buf = []
            self._in_pre = False
        self._flush_block()


def _make_span(
    line_start: int | None,
    line_end: int | None,
    char_start: int | None,
    char_end: int | None,
) -> SourceSpan | None:
    if line_start is None and char_start is None:
        return None
    if char_start is not None and char_end is not None and char_end < char_start:
        return None
    return SourceSpan(
        line_start=line_start,
        line_end=line_end if line_end is not None else line_start,
        char_start=char_start,
        char_end=char_end,
    )


def _parse_pre_block_v2(
    pre_inner: str,
    start_offset: int,
    start_line: int,
) -> list[SceneV2]:
    """Parse a `<pre>` screenplay block directly into AST v2 scenes with original SourceSpans."""
    content = re.sub(r"<br\s*/?>", "\n", pre_inner, flags=re.IGNORECASE)
    raw_lines = content.splitlines(keepends=True)

    # (indent, is_bold, clean_text, line_no, char_start, char_end)
    parsed_rows: list[tuple[int, bool, str, int, int, int]] = []
    rel_offset = 0
    for idx, raw_ln in enumerate(raw_lines):
        line_no = start_line + idx
        line_no_eol = raw_ln.rstrip("\r\n")
        expanded = line_no_eol.expandtabs(4)
        bold_match = _BOLD_LINE_RE.match(expanded)
        is_bold = False
        if bold_match:
            leading = len(bold_match.group(1))
            bold_inner = _TAG_STRIP_RE.sub("", bold_match.group(2))
            rest = _TAG_STRIP_RE.sub("", bold_match.group(3))
            clean_text = html.unescape(f"{bold_inner}{rest}").strip()
            is_bold = bool(bold_inner.strip())
        else:
            plain = html.unescape(_TAG_STRIP_RE.sub("", expanded))
            stripped = plain.lstrip(" ")
            leading = len(plain) - len(stripped)
            clean_text = stripped.strip()

        c_start = start_offset + rel_offset
        c_end = c_start + len(line_no_eol)
        rel_offset += len(raw_ln)

        if not clean_text or is_noise_line(clean_text):
            continue
        parsed_rows.append((leading, is_bold, clean_text, line_no, c_start, c_end))

    if not parsed_rows:
        return []

    clusters = cluster_x_positions([float(r[0]) for r in parsed_rows], tolerance=3.0)
    action_indent = clusters[0]
    dialogue_indent = clusters[1] if len(clusters) > 1 else action_indent + 8.0
    char_indents = [
        float(indent)
        for indent, is_bold, text, *_ in parsed_rows
        if is_character_candidate(text) and (is_bold or indent > action_indent + 4)
    ]
    char_indent = (
        sum(char_indents) / len(char_indents)
        if char_indents
        else (clusters[2] if len(clusters) > 2 else dialogue_indent + 8.0)
    )

    tagged: list[tuple[str, str, SourceSpan]] = []
    in_dialogue = False
    for indent, is_bold, text, line_no, c_start, c_end in parsed_rows:
        if is_scene_heading(text):
            kind = "heading"
            in_dialogue = False
        elif is_transition(text) or (indent > char_indent + 10 and text.isupper()):
            kind = "transition"
            in_dialogue = False
        elif (
            text.startswith("(")
            and text.endswith(")")
            and (in_dialogue or indent > action_indent + 3)
        ):
            kind = "parenthetical"
        elif is_character_candidate(text) and (
            is_bold or indent >= max(dialogue_indent + 2, action_indent + 6)
        ):
            kind = "character"
            in_dialogue = True
        elif in_dialogue and indent > action_indent + 2:
            kind = "dialogue"
        else:
            kind = "action"
            in_dialogue = False

        tagged.append(
            (
                kind,
                text,
                SourceSpan(
                    line_start=line_no,
                    line_end=line_no,
                    char_start=c_start,
                    char_end=c_end,
                ),
            )
        )

    return _build_scenes_v2_from_tagged(tagged)


def _strip_spans_recursive(el: SceneElementV2) -> SceneElementV2:
    if isinstance(el, DialogueV2):
        new_segs = [s.model_copy(update={"span": None}) for s in el.segments]
        return el.model_copy(update={"span": None, "segments": new_segs})
    if isinstance(el, DualDialogueGroup):
        new_turns = [
            t.model_copy(
                update={
                    "span": None,
                    "segments": [s.model_copy(update={"span": None}) for s in t.segments],
                }
            )
            for t in el.turns
        ]
        return el.model_copy(update={"span": None, "turns": new_turns})
    return el.model_copy(update={"span": None})


def _build_scenes_v2_from_tagged(
    tagged: Sequence[tuple[str, str, SourceSpan | None]],
    *,
    inline_map: dict[int, list[InlineSpan]] | None = None,
    dual_indices: set[int] | None = None,
) -> list[SceneV2]:
    scenes: list[SceneV2] = []
    current_scene: SceneV2 | None = None
    elem_counter = 0

    def ensure_scene(span: SourceSpan | None) -> SceneV2:
        nonlocal current_scene, elem_counter
        if current_scene is None:
            s_num = len(scenes) + 1
            current_scene = SceneV2(
                id=make_deterministic_id("sc", s_num, "OPENING"),
                scene_number=s_num,
                heading="OPENING",
                location=None,
                time_of_day=None,
                elements=[],
                span=span,
            )
        return current_scene

    i = 0
    while i < len(tagged):
        kind, text, span = tagged[i]
        inline_spans = inline_map.get(i, []) if inline_map else []
        is_dual = i in dual_indices if dual_indices else False

        if kind == "heading":
            if current_scene is not None:
                scenes.append(current_scene)
            s_num = len(scenes) + 1
            scene_num_label: str | None = None
            heading_text = text
            m_num = _SCENE_NUM_RE.match(text)
            if m_num and is_scene_heading(m_num.group(2)):
                scene_num_label = m_num.group(1)
                heading_text = m_num.group(2)
            heading, loc, tod = parse_heading(heading_text)
            current_scene = SceneV2(
                id=make_deterministic_id("sc", s_num, heading),
                scene_number=s_num,
                external_scene_number=scene_num_label,
                heading=heading,
                location=loc,
                time_of_day=tod,
                elements=[],
                span=span,
            )
            i += 1
            continue

        scene = ensure_scene(span)

        if kind == "transition":
            elem_counter += 1
            scene.elements.append(
                TransitionV2(
                    id=make_deterministic_id("tr", elem_counter, text),
                    text=text,
                    span=span,
                )
            )
            i += 1
        elif kind == "note":
            elem_counter += 1
            scene.elements.append(
                NoteElement(
                    id=make_deterministic_id("nt", elem_counter, text),
                    text=text,
                    span=span,
                )
            )
            i += 1
        elif kind == "character":
            char_name, mods = parse_character_cue(text)
            segments: list[DialogueSegment] = []
            parens: list[str] = []
            lines: list[str] = []
            all_inline: list[InlineSpan] = []
            end_span = span
            j = i + 1
            while j < len(tagged) and tagged[j][0] in ("parenthetical", "dialogue"):
                sub_kind, sub_text, sub_span = tagged[j]
                if sub_span is not None:
                    end_span = sub_span
                if sub_kind == "parenthetical":
                    p_txt = sub_text.strip("() ")
                    parens.append(p_txt)
                    segments.append(
                        DialogueSegment(kind="parenthetical", text=p_txt, span=sub_span)
                    )
                else:
                    lines.append(sub_text)
                    sub_inline = inline_map.get(j, []) if inline_map else []
                    all_inline.extend(sub_inline)
                    segments.append(
                        DialogueSegment(
                            kind="line",
                            text=sub_text,
                            inline_spans=sub_inline,
                            span=sub_span,
                        )
                    )
                j += 1

            combined_span = span
            if span is not None and end_span is not None and end_span is not span:
                combined_span = SourceSpan(
                    line_start=span.line_start,
                    line_end=end_span.line_end,
                    char_start=span.char_start,
                    char_end=end_span.char_end,
                )

            elem_counter += 1
            dlg = DialogueV2(
                id=make_deterministic_id("dlg", elem_counter, char_name or text),
                character=char_name or text,
                parentheticals=parens,
                lines=lines,
                segments=segments,
                inline_spans=all_inline,
                dual=is_dual,
                span=combined_span,
            )

            if (
                is_dual
                and scene.elements
                and isinstance(scene.elements[-1], DialogueV2)
                and scene.elements[-1].dual
            ):
                prev_dlg = scene.elements.pop()
                assert isinstance(prev_dlg, DialogueV2)
                scene.elements.append(
                    DualDialogueGroup(
                        id=make_deterministic_id(
                            "dual",
                            elem_counter,
                            f"{prev_dlg.character}:{dlg.character}",
                        ),
                        turns=[prev_dlg, dlg],
                        span=combined_span,
                    )
                )
            else:
                scene.elements.append(dlg)
            i = j
        else:
            # action, shot, or stray parenthetical/dialogue
            elem_counter += 1
            action_text = text
            scene.elements.append(
                ActionV2(
                    id=make_deterministic_id("act", elem_counter, action_text),
                    text=action_text,
                    inline_spans=inline_spans,
                    span=span,
                )
            )
            i += 1

    if current_scene is not None:
        scenes.append(current_scene)
    return scenes


class HtmlScreenplayParserV2:
    """Native AST v2 HTML screenplay parser (stdlib-only, Pyodide-safe, no external fetches)."""

    def parse_v2(self, raw: RawScript) -> ParseResult:
        raw_html = (
            raw.content.decode("utf-8", errors="replace")
            if isinstance(raw.content, bytes)
            else raw.content
        )
        if len(raw_html) > MAX_HTML_CHARS:
            raise ValueError(f"HTML input exceeds maximum allowed size ({MAX_HTML_CHARS} chars).")

        collector = _ScreenplayHTMLCollector(raw_html)
        collector.feed(raw_html)
        collector.close()
        collector.finalize()

        diagnostics = list(collector.diagnostics)
        scenes: list[SceneV2] = []

        if collector.is_full_script_transcript:
            # Delegate HTML-wrapped transcript text cleanly to TranscriptParserV2
            from rtfs.parsers.transcript_v2 import TranscriptParserV2

            plain_lines = [b.text for b in collector.blocks if b.text]
            plain_raw = RawScript(
                content="\n".join(plain_lines),
                content_type="text",
                metadata=raw.metadata,
            )
            tx_res = TranscriptParserV2().parse_v2(plain_raw)
            # Clear normalized offsets so we never report them as original HTML offsets
            cleaned_scenes: list[SceneV2] = []
            for sc in tx_res.document.scenes:
                new_elems: list[SceneElementV2] = [_strip_spans_recursive(el) for el in sc.elements]
                cleaned_scenes.append(sc.model_copy(update={"span": None, "elements": new_elems}))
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
            diagnostics.extend(tx_res.diagnostics)
            scenes = cleaned_scenes
        elif collector.pre_blocks and not collector.has_structured_classes:
            # Prefer the largest <pre> block (matches IMSDb / preformatted HTML screenplays)
            pre_inner, pre_offset, pre_line = max(
                collector.pre_blocks, key=lambda item: len(item[0])
            )
            scenes = _parse_pre_block_v2(pre_inner, pre_offset, pre_line)
        else:
            # Structured CSS-class screenplay HTML or unstructured <p>/<div> HTML
            tagged: list[tuple[str, str, SourceSpan | None]] = []
            inline_map: dict[int, list[InlineSpan]] = {}
            dual_indices: set[int] = set()
            in_dialogue = False

            for blk in collector.blocks:
                if is_noise_line(blk.text):
                    continue
                span = _make_span(blk.line_start, blk.line_end, blk.char_start, blk.char_end)
                if blk.role is not None:
                    kind = blk.role
                    in_dialogue = kind in ("character", "parenthetical", "dialogue")
                elif is_scene_heading(blk.text):
                    kind = "heading"
                    in_dialogue = False
                elif is_transition(blk.text):
                    kind = "transition"
                    in_dialogue = False
                elif blk.text.startswith("(") and blk.text.endswith(")") and in_dialogue:
                    kind = "parenthetical"
                elif is_character_candidate(blk.text) and (blk.is_bold_block or not in_dialogue):
                    kind = "character"
                    in_dialogue = True
                elif in_dialogue:
                    kind = "dialogue"
                else:
                    kind = "action"
                    in_dialogue = False

                idx = len(tagged)
                tagged.append((kind, blk.text, span))
                if blk.inline_spans:
                    inline_map[idx] = blk.inline_spans
                if blk.in_dual:
                    dual_indices.add(idx)

            scenes = _build_scenes_v2_from_tagged(
                tagged,
                inline_map=inline_map,
                dual_indices=dual_indices,
            )

        title_page = TitlePageMetadata(
            title=collector.title_text or raw.metadata.title or None,
            author=collector.author_text,
        )
        fmt: Literal["screenplay", "transcript"] = (
            "transcript" if collector.is_full_script_transcript else raw.metadata.format
        )
        meta_v2 = ScriptMetadataV2(
            title=raw.metadata.title or collector.title_text or "Untitled",
            media_type=raw.metadata.media_type,
            source=raw.metadata.source,
            format=fmt,
            url=raw.metadata.url,
            year=raw.metadata.year,
            writers=raw.metadata.writers
            or ([collector.author_text] if collector.author_text else []),
            title_page=title_page,
        )

        doc_v2 = ScriptDocumentV2(
            metadata=meta_v2,
            scenes=scenes,
        )
        return ParseResult(
            document=doc_v2,
            diagnostics=diagnostics,
            parser_name="HtmlScreenplayParserV2",
            native_v2=True,
            completeness=None,
        )
