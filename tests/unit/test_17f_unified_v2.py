from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

import rtfs
from rtfs.benchmark.roundtrip_v2 import compare_documents_semantic_v2
from rtfs.benchmark.runner import run_benchmark
from rtfs.cli.main import app
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueSegment,
    DialogueV2,
    InlineSpan,
    PageBreakElement,
    RevisionMetadata,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
    SectionElement,
    TitlePageMetadata,
)
from rtfs.exporters.v2 import (
    StrictExportError,
    export_fdx_v2,
    export_fountain_v2,
    export_txt_v2,
)


def _sample_doc() -> ScriptDocumentV2:
    meta = ScriptMetadataV2(
        title="Conformance",
        source="local",
        url="",
        title_page=TitlePageMetadata(
            title="Conformance",
            author="Ada",
            source="Original",
            draft_date="2026-01-01",
            contact="ada@example.com",
            copyright="2026",
            extra={"Custom": "Val"},
        ),
        revisions=[RevisionMetadata(color="Blue", label="Rev 1", page_numbers=[1, 2])],
    )
    return ScriptDocumentV2(
        metadata=meta,
        scenes=[
            SceneV2(
                id="sc-1",
                scene_number=1,
                external_scene_number="1",
                heading="INT. LAB - NIGHT",
                elements=[
                    ActionV2(id="act-1", text=".FORCED LOOKING ACTION"),
                    DialogueV2(
                        id="dlg-1",
                        character="ALICE",
                        parentheticals=["softly"],
                        lines=["Hello."],
                        segments=[
                            DialogueSegment(
                                kind="parenthetical",
                                text="softly",
                                inline_spans=[InlineSpan(text="softly", italic=True)],
                            ),
                            DialogueSegment(kind="line", text="Hello."),
                        ],
                    ),
                    SectionElement(id="sec-1", level=2, text="BEAT"),
                    PageBreakElement(id="pb-1", page_number=2),
                ],
            )
        ],
    )


def test_strict_export_integrity_fdx_metadata_xml_chars_fountain_escape_and_validation() -> None:
    doc = _sample_doc()

    # FDX reports title_page.* and revisions[].page_numbers losses
    fdx_res = export_fdx_v2(doc, strict=False)
    codes = {loss.code for loss in fdx_res.losses}
    assert "title_page_source_dropped" in codes
    assert "title_page_draft_date_dropped" in codes
    assert "title_page_contact_dropped" in codes
    assert "title_page_copyright_dropped" in codes
    assert "title_page_extra_dropped" in codes
    assert "revision_page_numbers_dropped" in codes
    assert 'Style="Italic"' in fdx_res.content

    # Invalid XML control char reported in lossy mode and rejected in strict mode
    bad_xml_doc = ScriptDocumentV2(
        metadata=ScriptMetadataV2(title="X", source="local", url=""),
        scenes=[
            SceneV2(
                id="sc-1",
                scene_number=1,
                heading="INT. LAB - DAY",
                elements=[ActionV2(id="act-1", text="Bad\x00char")],
            )
        ],
    )
    lossy_xml = export_fdx_v2(bad_xml_doc, strict=False)
    assert any(loss.code == "invalid_xml_chars_removed" for loss in lossy_xml.losses)
    assert "\x00" not in lossy_xml.content
    with pytest.raises(StrictExportError):
        export_fdx_v2(bad_xml_doc, strict=True)

    # Fountain escapes action starting with '.'
    f_res = export_fountain_v2(doc, strict=False)
    assert "!.FORCED LOOKING ACTION" in f_res.content

    # TXT reports title_page_metadata_dropped as semantic loss
    t_res = export_txt_v2(doc, strict=False)
    assert any(
        loss.code == "title_page_metadata_dropped" and loss.category == "semantic"
        for loss in t_res.losses
    )

    # Malformed AST (duplicate IDs) rejected by all v2 exporters
    dup_doc = ScriptDocumentV2(
        metadata=ScriptMetadataV2(title="Dup", source="local", url=""),
        scenes=[
            SceneV2(
                id="sc-1",
                scene_number=1,
                heading="INT. A - DAY",
                elements=[
                    ActionV2(id="same", text="One."),
                    ActionV2(id="same", text="Two."),
                ],
            )
        ],
    )
    with pytest.raises(ValueError, match="Duplicate element id"):
        export_fountain_v2(dup_doc)
    with pytest.raises(ValueError, match="Duplicate element id"):
        export_fdx_v2(dup_doc)
    with pytest.raises(ValueError, match="Duplicate element id"):
        export_txt_v2(dup_doc)


def test_extended_semantic_comparison_negative_controls_and_inline_normalization() -> None:
    doc = _sample_doc()

    # Removing revision metadata drops F1 < 1.0
    no_rev = doc.model_copy(update={"metadata": doc.metadata.model_copy(update={"revisions": []})})
    assert compare_documents_semantic_v2(doc, no_rev).f1 < 1.0

    # Changing section level drops F1 < 1.0
    diff_sec = doc.model_copy(
        update={
            "scenes": [
                doc.scenes[0].model_copy(
                    update={
                        "elements": [
                            doc.scenes[0].elements[0],
                            doc.scenes[0].elements[1],
                            SectionElement(id="sec-1", level=3, text="BEAT"),
                            doc.scenes[0].elements[3],
                        ]
                    }
                )
            ]
        }
    )
    assert compare_documents_semantic_v2(doc, diff_sec).f1 < 1.0

    # Equivalent inline span segmentation compares equal (F1 == 1.0)
    a = ScriptDocumentV2(
        metadata=ScriptMetadataV2(title="Inline", source="local", url=""),
        scenes=[
            SceneV2(
                id="sc-1",
                scene_number=1,
                heading="INT. A - DAY",
                elements=[
                    ActionV2(
                        id="a1",
                        text="hello world",
                        inline_spans=[
                            InlineSpan(text="hello ", bold=True),
                            InlineSpan(text="world", bold=True),
                        ],
                    )
                ],
            )
        ],
    )
    b = ScriptDocumentV2(
        metadata=ScriptMetadataV2(title="Inline", source="local", url=""),
        scenes=[
            SceneV2(
                id="sc-1",
                scene_number=1,
                heading="INT. A - DAY",
                elements=[
                    ActionV2(
                        id="a2",
                        text="hello world",
                        inline_spans=[InlineSpan(text="hello world", bold=True)],
                    )
                ],
            )
        ],
    )
    assert compare_documents_semantic_v2(a, b).f1 == 1.0


def test_benchmark_native_roundtrip_and_scanned_pdf_outcome() -> None:
    report = run_benchmark("benchmarks/corpus", ast_version=2, require_native=True, repeats=1)
    assert report.mean_native_roundtrip_f1 is not None
    assert report.mean_native_roundtrip_f1 > 0.85

    scanned = next(c for c in report.cases if c.fixture_id == "en_pdf_scanned_image")
    assert scanned.parsed_ok is False
    assert scanned.expected_error is True
    assert scanned.error == "pdf_ocr_required"


def test_cross_runtime_conformance_sdk_and_cli(tmp_path: Path) -> None:
    src = "INT. LAB - NIGHT #7#\n\nALICE\n(quietly)\nHello.\n"
    f = tmp_path / "conf.fountain"
    f.write_text(src, encoding="utf-8")

    # Python SDK
    sdk_res = rtfs.parse_file_v2(f)
    assert sdk_res.native_v2 is True
    assert sdk_res.document.scenes[0].external_scene_number == "7"

    # CLI convert --ast-version 2 --format json
    runner = CliRunner()
    cli_res = runner.invoke(app, ["convert", str(f), "--ast-version", "2", "--format", "json"])
    assert cli_res.exit_code == 0, cli_res.output
    cli_doc = rtfs.load_json_v2(cli_res.output)
    assert cli_doc.scenes[0].heading == sdk_res.document.scenes[0].heading
    assert cli_doc.scenes[0].external_scene_number == "7"
    assert json.loads(cli_res.output)["schema_version"] == "2.0"


@pytest.mark.parametrize("dialogue", ["@McCLANE\nYippee.", "@McCLANE\nYippee.\n\n@Ana ^\nQuiet."])
def test_strict_fountain_preserves_forced_dialogue(tmp_path: Path, dialogue: str) -> None:
    source = tmp_path / "source.fountain"
    source.write_text(f"INT. KITCHEN - DAY\n\n{dialogue}\n", encoding="utf-8")
    original = rtfs.parse_file_v2(source).document

    exported = export_fountain_v2(original, strict=True)
    output = tmp_path / "exported.fountain"
    output.write_text(exported.content, encoding="utf-8")
    restored = rtfs.parse_file_v2(output).document

    comparison = compare_documents_semantic_v2(original, restored, fmt="fountain")
    assert comparison.f1 == 1.0, comparison.differences
    assert exported.losses == []
