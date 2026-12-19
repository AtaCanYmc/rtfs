"""Property-based fuzzing of every parser with hostile and damaged input.

Contract: a parser returns a valid document or raises ``ValueError`` (``ParseError`` and
``ScannedPdfError`` are subclasses). Any other exception is a bug. So is a pydantic
``ValidationError``, although it subclasses ``ValueError``: it means the parser built an invalid
model instead of rejecting the input.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TypeVar
from xml.sax.saxutils import escape, quoteattr

import pymupdf
import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from rtfs import render_document
from rtfs.core.aggregator import ScriptAggregator
from rtfs.core.models import RawScript, ScriptDocument, ScriptMetadata
from rtfs.core.models_v2 import ParseResult, SourceSpan, validate_ast_v2
from rtfs.exporters.v2 import (
    export_fdx_v2,
    export_fountain_v2,
    export_json_v2,
    export_txt_v2,
    load_json_v2,
)

T = TypeVar("T")
FIXTURES = Path(__file__).resolve().parents[2] / "benchmarks" / "corpus" / "fixtures"
AGGREGATOR = ScriptAggregator(cache="none://", providers={})


def _raw(content: bytes | str, content_type: str) -> RawScript:
    metadata = ScriptMetadata(title="Fuzz", source="local", url="file:///fuzz")
    return RawScript(content=content, content_type=content_type, metadata=metadata)  # type: ignore[arg-type]


def _accept(parse: Callable[[RawScript], T], raw: RawScript) -> T | None:
    try:
        return parse(raw)
    except ValidationError:
        raise
    except ValueError:
        return None


def _spans(value: object) -> Iterator[SourceSpan]:
    if isinstance(value, SourceSpan):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _spans(item)
    elif hasattr(type(value), "model_fields"):
        for name in type(value).model_fields:
            yield from _spans(getattr(value, name))


def check(content: bytes | str, content_type: str) -> None:
    raw = _raw(content, content_type)
    v1 = _accept(AGGREGATOR.parse_raw, raw)
    if v1 is not None:
        _check_v1(v1)
    v2 = _accept(AGGREGATOR.parse_raw_v2, raw)
    if v2 is not None:
        _check_v2(v2, content)


def _check_v1(doc: ScriptDocument) -> None:
    assert [scene.scene_number for scene in doc.scenes] == list(range(1, len(doc.scenes) + 1))
    assert ScriptDocument.model_validate_json(doc.model_dump_json()) == doc
    for fmt in ("json", "jsonl", "fountain", "txt", "fdx"):
        rendered = render_document(doc, fmt)
    AGGREGATOR.parse_raw(_raw(rendered, "fdx"))  # our own FDX must be well-formed


def _check_v2(result: ParseResult, content: bytes | str) -> None:
    doc = result.document
    assert validate_ast_v2(doc) == []
    assert [scene.scene_number for scene in doc.scenes] == list(range(1, len(doc.scenes) + 1))
    if isinstance(content, str):
        for span in _spans(doc):
            if span.char_start is not None and span.char_end is not None:
                assert 0 <= span.char_start <= span.char_end <= len(content)
    assert load_json_v2(export_json_v2(doc).content) == doc
    export_txt_v2(doc)
    for content_type, export in (("fountain", export_fountain_v2), ("fdx", export_fdx_v2)):
        AGGREGATOR.parse_raw_v2(_raw(export(doc).content, content_type))


# Files are decoded as UTF-8 with replacement, so lone surrogates cannot reach a parser.
TEXT = st.text(st.characters(exclude_categories=["Cs"]), max_size=30)
TOKENS = st.sampled_from(
    """
INT. HOUSE - DAY|EXT. FIELD|İÇ. EV - GECE|.FORCED|I/E CAR|INT.|CUT TO:|> FADE OUT.|> centered <
BOB|@McCOY|BOB (V.O.)|BOB ^|ALICE (CONT'D) ^|(beat)|()|(|~lyric|= synopsis|=|# Section|#|###### x
[[note]]|[[]]|===|/* boneyard|*/|**bold**|*|_|Title: X|Author: A & B|Title:|   indented|\t|1.|12A
CONTINUED:|(MORE)|BOB: Hello.|[music]|♪ la ♪|- Hi.|00:00:01,000 --> 00:00:02,000|#1#
""".strip("\n")
    .replace("\n", "|")
    .split("|")
)
LINE = st.one_of(TOKENS, TEXT, st.builds(str.__add__, TOKENS, TEXT))
EOL = st.sampled_from(["\n", "\n\n", "\r\n", "\r", "\x0b", "\x0c", "\x1c", "\x85", "\u2028"])
SCRIPT = st.lists(st.tuples(LINE, EOL), max_size=25).map(
    lambda pairs: "".join(line + eol for line, eol in pairs)
)


@st.composite
def mutated(draw: st.DrawFn, *suffixes: str) -> bytes:
    """A corpus fixture with a few slices deleted, duplicated or overwritten."""
    paths = sorted(p for p in FIXTURES.iterdir() if p.suffix in suffixes)
    data = bytearray(draw(st.sampled_from(paths)).read_bytes())
    for _ in range(draw(st.integers(1, 6))):
        start = draw(st.integers(0, len(data)))
        end = min(len(data), start + draw(st.integers(0, 40)))
        data[start:end] = draw(
            st.one_of(st.binary(max_size=20), st.just(bytes(data[start:end]) * 2))
        )
    return bytes(data)


def mutated_text(*suffixes: str) -> st.SearchStrategy[str]:
    return mutated(*suffixes).map(lambda data: data.decode("utf-8", errors="replace"))


@given(st.one_of(SCRIPT, mutated_text(".fountain")))
def test_fountain(content: str) -> None:
    check(content, "fountain")


@given(st.one_of(SCRIPT, mutated_text(".txt")))
def test_transcript(content: str) -> None:
    check(content, "text")


HTML_TAG = st.sampled_from(
    "pre b p div span br i table td script style title h1 body html a center noscript".split()
)
HTML_CLASS = st.sampled_from(["", "scrtext", "character", "dialogue", "scene-heading", "action"])
HTML = st.recursive(
    LINE,
    lambda inner: st.builds(
        lambda tag, cls, kids, close: (
            f'<{tag} class="{cls}">{"".join(kids)}' + (f"</{tag}>" if close else "")
        ),
        HTML_TAG,
        HTML_CLASS,
        st.lists(st.one_of(inner, EOL), max_size=5),
        st.booleans(),
    ),
    max_leaves=25,
)


@given(st.one_of(HTML, mutated_text(".html")))
def test_html(content: str) -> None:
    check(content, "html")


XML_TEXT = LINE.map(lambda s: "".join(c for c in s if c in "\t\n" or c >= " "))
XML_TEXT = XML_TEXT.map(lambda s: s.replace("\ufffe", "").replace("\uffff", ""))
FDX_TYPE = st.sampled_from(
    ["Scene Heading", "Action", "Character", "Parenthetical", "Dialogue", "Transition", "Shot"]
    + ["General", "", "Title", "Writer", "character"]
)
FDX_TAG = st.sampled_from(["DualDialogue", "Column", "ScriptNote", "SceneProperties", "Summary"])
FDX_STYLE = st.sampled_from(["", "Bold", "Italic+Underline", "Strikeout", "Nope"])
RUNS = st.lists(st.tuples(FDX_STYLE, XML_TEXT), max_size=3).map(
    lambda runs: "".join(f'<Text Style="{style}">{escape(text)}</Text>' for style, text in runs)
)
PARAGRAPHS = st.recursive(
    st.builds(
        lambda kind, number, runs: (
            f"<Paragraph Type={quoteattr(kind)} Number={quoteattr(number)}>{runs}</Paragraph>"
        ),
        FDX_TYPE,
        st.sampled_from(["", "1", "12A"]),
        RUNS,
    ),
    lambda inner: st.builds(
        lambda kind, tag, kids: (
            f"<Paragraph Type={quoteattr(kind)}><{tag}>{''.join(kids)}</{tag}></Paragraph>"
        ),
        FDX_TYPE,
        FDX_TAG,
        st.lists(inner, max_size=5),
    ),
    max_leaves=12,
)
FDX = st.builds(
    lambda body, title, revision: (
        f"<FinalDraft><Content>{''.join(body)}</Content>"
        f"<TitlePage><Content>{''.join(title)}</Content></TitlePage>"
        f"<Revisions><Revision Color={quoteattr(revision)}/></Revisions></FinalDraft>"
    ),
    st.lists(PARAGRAPHS, max_size=10),
    st.lists(PARAGRAPHS, max_size=4),
    st.sampled_from(["", "Blue", "Nope"]),
)


@given(st.one_of(FDX, mutated_text(".fdx"), mutated(".fdx")))
def test_fdx(content: bytes | str) -> None:
    check(content, "fdx")


def test_generated_fdx_is_accepted() -> None:
    """Guard the generator: if its XML stopped parsing, test_fdx would pass without testing."""
    from hypothesis import find

    content = find(FDX, lambda xml: "Scene Heading" in xml and "DualDialogue" in xml)
    assert AGGREGATOR.parse_raw(_raw(content, "fdx")) is not None


# Helvetica draws Latin-1 only, and PyMuPDF scans the whole font (0.5 s) for anything beyond it.
PDF_LINE = LINE.map(lambda s: s.encode("latin-1", errors="replace").decode("latin-1"))


@st.composite
def pdf_pages(draw: st.DrawFn) -> bytes:
    """A real PDF with script-like lines at arbitrary coordinates, on and off the page."""
    position = st.one_of(
        st.sampled_from([72.0, 108.0, 180.0, 252.0, 400.0]), st.floats(-50, 900, width=32)
    )
    with pymupdf.open() as doc:
        for _ in range(draw(st.integers(1, 3))):
            page = doc.new_page(
                width=draw(st.sampled_from([612, 50, 2000])),
                height=draw(st.sampled_from([792, 50, 2000])),
            )
            for line in draw(st.lists(PDF_LINE, max_size=12)):
                size = draw(st.sampled_from([1, 12, 72]))
                page.insert_text((draw(position), draw(position)), line, fontsize=size)
        return doc.tobytes()


@pytest.mark.filterwarnings("ignore")
@given(st.one_of(pdf_pages(), mutated(".pdf"), st.binary(max_size=200)))
def test_pdf(content: bytes) -> None:
    check(content, "pdf")
