from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

import rtfs
from rtfs.benchmark.roundtrip_v2 import (
    compare_documents_semantic_v2,
    evaluate_native_roundtrip_v2,
)
from rtfs.cli.main import app
from rtfs.core.models import RawScript, ScriptMetadata
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueSegment,
    DialogueV2,
    DualDialogueGroup,
    InlineSpan,
    LyricElement,
    NoteElement,
    PageBreakElement,
    RevisionMetadata,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
    SectionElement,
    ShotElement,
    SourceSpan,
    SynopsisElement,
    TitlePageMetadata,
    TransitionV2,
    validate_ast_v2,
)
from rtfs.exporters.v2 import (
    StrictExportError,
    export_fdx_v2,
    export_fountain_v2,
    export_json_v2,
    export_txt_v2,
    load_json_v2,
)
from rtfs.parsers.html_v2 import HtmlScreenplayParserV2
from rtfs.parsers.transcript_v2 import TranscriptParserV2


def _meta(title: str = "Test", fmt: str = "screenplay") -> ScriptMetadata:
    return ScriptMetadata(
        title=title,
        media_type="movie",
        source="local",
        format="transcript" if fmt == "transcript" else "screenplay",
        url="",
    )


def _rich_v2_doc() -> ScriptDocumentV2:
    meta = ScriptMetadataV2(
        title="Rich Script",
        media_type="movie",
        source="local",
        format="screenplay",
        url="",
        title_page=TitlePageMetadata(title="Rich Script", author="Ada Lovelace"),
        revisions=[RevisionMetadata(color="Blue", label="Rev 1", date="2026-01-01")],
    )
    dlg = DialogueV2(
        id="dlg-1",
        character="ALICE",
        parentheticals=["quietly", "smiling"],
        lines=["Hello.", "Are you there?"],
        segments=[
            DialogueSegment(kind="parenthetical", text="quietly"),
            DialogueSegment(kind="line", text="Hello."),
            DialogueSegment(kind="parenthetical", text="smiling"),
            DialogueSegment(kind="line", text="Are you there?"),
        ],
    )
    dual = DualDialogueGroup(
        id="dual-1",
        turns=[
            DialogueV2(
                id="dlg-2",
                character="ALICE",
                lines=["Now!"],
                segments=[DialogueSegment(kind="line", text="Now!")],
                dual=True,
            ),
            DialogueV2(
                id="dlg-3",
                character="BOB",
                lines=["Wait!"],
                segments=[DialogueSegment(kind="line", text="Wait!")],
                dual=True,
            ),
        ],
    )
    sc = SceneV2(
        id="sc-1",
        scene_number=1,
        external_scene_number="1A",
        heading="INT. LAB - NIGHT",
        elements=[
            ActionV2(
                id="act-1",
                text="A & B <glow>.",
                inline_spans=[
                    InlineSpan(text="A & B "),
                    InlineSpan(text="<glow>", bold=True),
                    InlineSpan(text="."),
                ],
            ),
            dlg,
            dual,
            NoteElement(id="nt-1", text="Fix pacing"),
            SectionElement(id="sec-1", level=1, text="ACT ONE"),
            SynopsisElement(id="syn-1", text="Opening beat"),
            LyricElement(id="lyr-1", text="La la la"),
            PageBreakElement(id="pb-1"),
            ShotElement(id="sh-1", text="CLOSE ON CONSOLE"),
            TransitionV2(id="tr-1", text="CUT TO:"),
        ],
    )
    return ScriptDocumentV2(
        metadata=meta,
        preamble=[NoteElement(id="pre-1", text="Draft note")],
        scenes=[sc],
    )


def test_cross_scene_id_uniqueness_html_and_transcript() -> None:
    html_src = """<html><body>
    <p class='scene-heading'>INT. ROOM A - DAY</p>
    <p class='action'>Silence.</p>
    <p class='character'>ALICE</p><p class='dialogue'>Hi.</p>
    <p class='scene-heading'>INT. ROOM B - NIGHT</p>
    <p class='action'>Silence.</p>
    <p class='character'>ALICE</p><p class='dialogue'>Hi.</p>
    </body></html>"""
    h_res = HtmlScreenplayParserV2().parse_v2(
        RawScript(content=html_src, content_type="html", metadata=_meta())
    )
    assert validate_ast_v2(h_res.document) == []

    tx_src = "INT. ROOM A - DAY\nALICE: Hi.\n\nINT. ROOM B - NIGHT\nALICE: Hi.\n"
    t_res = TranscriptParserV2().parse_v2(
        RawScript(content=tx_src, content_type="text", metadata=_meta("Tx", "transcript"))
    )
    assert validate_ast_v2(t_res.document) == []


def test_recursive_validate_ast_v2_catches_preamble_and_segment_defects() -> None:
    doc = _rich_v2_doc()
    assert validate_ast_v2(doc) == []

    # Duplicate ID between preamble and scene element
    bad_pre = doc.model_copy(update={"preamble": [NoteElement(id="act-1", text="Collision")]})
    assert any("Duplicate element id" in e for e in validate_ast_v2(bad_pre))

    # Invalid segment span
    bad_seg_dlg = DialogueV2(
        id="dlg-bad",
        character="ALICE",
        lines=["Hi"],
        segments=[
            DialogueSegment(
                kind="line",
                text="Hi",
                span=SourceSpan(line_start=5, line_end=2),
            )
        ],
    )
    bad_seg_doc = ScriptDocumentV2(
        metadata=doc.metadata,
        scenes=[SceneV2(id="sc-x", scene_number=1, heading="INT. A - DAY", elements=[bad_seg_dlg])],
    )
    assert any("Invalid line span" in e for e in validate_ast_v2(bad_seg_doc))


def test_html_wrapped_transcript_strips_nested_segment_spans() -> None:
    wrapped = (
        "<html><body><div class='full-script'><p>ALICE: (softly) Hello.</p></div></body></html>"
    )
    res = HtmlScreenplayParserV2().parse_v2(
        RawScript(content=wrapped, content_type="html", metadata=_meta())
    )
    assert any(d.code == "html_transcript_normalized_spans_omitted" for d in res.diagnostics)
    dlg = res.document.scenes[0].elements[0]
    assert isinstance(dlg, DialogueV2)
    assert dlg.span is None
    assert all(seg.span is None for seg in dlg.segments)


def test_transcript_preserves_explicit_empty_scenes() -> None:
    src = "INT. EMPTY ONE - DAY\n\nEXT. EMPTY TWO - NIGHT\n"
    res = TranscriptParserV2().parse_v2(
        RawScript(content=src, content_type="text", metadata=_meta("E", "transcript"))
    )
    assert [s.heading for s in res.document.scenes] == [
        "INT. EMPTY ONE - DAY",
        "EXT. EMPTY TWO - NIGHT",
    ]


def test_native_json_v2_lossless_roundtrip_and_strict_validation() -> None:
    doc = _rich_v2_doc()
    exp = export_json_v2(doc)
    assert exp.format == "json"
    assert exp.losses == []
    loaded = load_json_v2(exp.content)
    assert loaded == doc

    with pytest.raises(ValueError, match="Unsupported ScriptDocumentV2 schema_version"):
        load_json_v2('{"schema_version": "1.0"}')


def test_native_fountain_fdx_txt_v2_exports_and_strict_mode() -> None:
    doc = _rich_v2_doc()

    # Fountain lossy reports revisions + shot losses; strict raises StrictExportError
    f_exp = export_fountain_v2(doc)
    assert any(loss.code == "revisions_dropped" for loss in f_exp.losses)
    assert any(loss.code == "shot_normalized_to_action" for loss in f_exp.losses)
    assert "#1A#" in f_exp.content
    assert "[[Fix pacing]]" in f_exp.content
    with pytest.raises(StrictExportError):
        export_fountain_v2(doc, strict=True)

    # FDX lossy reports preamble + note/section/synopsis/lyric/page_break; preserves XML escaping
    fdx_exp = export_fdx_v2(doc)
    assert "&amp;" in fdx_exp.content
    assert "&lt;glow&gt;" in fdx_exp.content
    assert 'Number="1A"' in fdx_exp.content
    assert "<DualDialogue>" in fdx_exp.content
    assert "<Revisions>" in fdx_exp.content
    assert any(loss.code == "note_dropped" for loss in fdx_exp.losses)
    with pytest.raises(StrictExportError):
        export_fdx_v2(doc, strict=True)

    # Plain text export
    txt_exp = export_txt_v2(doc)
    assert "1A INT. LAB - NIGHT" in txt_exp.content
    assert "ALICE" in txt_exp.content
    assert any(loss.code == "revisions_dropped" for loss in txt_exp.losses)


def test_native_roundtrip_v2_and_negative_controls() -> None:
    doc = _rich_v2_doc()
    # Lossless JSON round-trip F1 == 1.0
    rt_json = evaluate_native_roundtrip_v2(doc, "json")
    assert rt_json.f1 == 1.0
    assert rt_json.differences == []

    # Clean Fountain-compatible doc round-trips through native FountainParserV2
    clean_doc = ScriptDocumentV2(
        metadata=ScriptMetadataV2(
            title="Clean",
            source="local",
            url="",
            title_page=TitlePageMetadata(title="Clean", author="Jane"),
        ),
        scenes=[
            SceneV2(
                id="sc-1",
                scene_number=1,
                external_scene_number="5",
                heading="INT. CAFE - DAY",
                elements=[
                    ActionV2(id="act-1", text="Rain falls."),
                    DialogueV2(
                        id="dlg-1",
                        character="ALICE",
                        parentheticals=["softly"],
                        lines=["Hello."],
                        segments=[
                            DialogueSegment(kind="parenthetical", text="softly"),
                            DialogueSegment(kind="line", text="Hello."),
                        ],
                    ),
                    TransitionV2(id="tr-1", text="CUT TO:"),
                ],
            )
        ],
    )
    rt_fountain = evaluate_native_roundtrip_v2(clean_doc, "fountain")
    assert rt_fountain.f1 == 1.0

    # Negative control: missing external scene number drops F1 < 1.0
    no_num = clean_doc.model_copy(
        update={"scenes": [clean_doc.scenes[0].model_copy(update={"external_scene_number": None})]}
    )
    assert compare_documents_semantic_v2(clean_doc, no_num).f1 < 1.0

    # Negative control: changed character attribution drops F1 < 1.0
    wrong_char_dlg = clean_doc.scenes[0].elements[1].model_copy(update={"character": "BOB"})
    wrong_char = clean_doc.model_copy(
        update={
            "scenes": [
                clean_doc.scenes[0].model_copy(
                    update={
                        "elements": [
                            clean_doc.scenes[0].elements[0],
                            wrong_char_dlg,
                            clean_doc.scenes[0].elements[2],
                        ]
                    }
                )
            ]
        }
    )
    assert compare_documents_semantic_v2(clean_doc, wrong_char).f1 < 1.0


def test_public_sdk_and_cli_convert_v2(tmp_path: Path) -> None:
    fountain_file = tmp_path / "sample.fountain"
    fountain_file.write_text("INT. LAB - NIGHT\n\nALICE\nHello.\n", encoding="utf-8")

    # Public SDK
    p_res = rtfs.parse_file_v2(fountain_file)
    assert p_res.native_v2 is True
    j_exp = rtfs.export_json_v2(p_res.document)
    assert rtfs.load_json_v2(j_exp.content) == p_res.document

    # CLI convert v2
    runner = CliRunner()
    out_fdx = tmp_path / "out.fdx"
    res = runner.invoke(
        app,
        [
            "convert",
            str(fountain_file),
            "--ast-version",
            "2",
            "--format",
            "fdx",
            "-o",
            str(out_fdx),
        ],
    )
    assert res.exit_code == 0, res.output
    assert "<FinalDraft" in out_fdx.read_text(encoding="utf-8")
