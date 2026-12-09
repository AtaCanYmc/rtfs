from __future__ import annotations

import pymupdf
import pytest

from rtfs.benchmark.metrics import compute_bbox_iou, evaluate_document_v2
from rtfs.benchmark.models import ExpectedDocument, ExpectedElement, ExpectedScene
from rtfs.core.models import RawScript, ScriptMetadata
from rtfs.core.models_v2 import DialogueV2, validate_ast_v2
from rtfs.parsers.pdf.v2 import PdfScreenplayParserV2
from rtfs.parsers.pdf.worker import PdfWorkerManager


def _make_two_page_dialogue_pdf() -> RawScript:
    pdf = pymupdf.open()
    p1 = pdf.new_page()
    p1.insert_text((72, 100), "INT. HALL - DAY")
    p1.insert_text((200, 700), "ALICE")
    p1.insert_text((150, 720), "Page one dialogue.")
    p2 = pdf.new_page()
    p2.insert_text((150, 80), "Page two continuation.")
    pdf_bytes = pdf.tobytes()
    pdf.close()
    return RawScript(
        content=pdf_bytes,
        content_type="pdf",
        metadata=ScriptMetadata(title="Multi", source="pdf", url="https://example.com/m.pdf"),
    )


@pytest.mark.asyncio
async def test_pdf_worker_manager_parse_v2_isolated_and_shutdown() -> None:
    raw = _make_two_page_dialogue_pdf()
    mgr = PdfWorkerManager(max_workers=1, timeout=15.0)
    try:
        res = await mgr.parse_v2(raw)
        assert res.native_v2 is True
        assert res.parser_name == "PdfScreenplayParserV2"
        assert len(res.document.scenes) == 1
        assert validate_ast_v2(res.document) == []
    finally:
        await mgr.close()

    with pytest.raises(RuntimeError, match="closed"):
        await mgr.parse_v2(raw)


def test_multipage_pdf_dialogue_preserves_per_page_source_fragments() -> None:
    raw = _make_two_page_dialogue_pdf()
    res = PdfScreenplayParserV2().parse_v2(raw)
    dlg = next(e for e in res.document.scenes[0].elements if isinstance(e, DialogueV2))
    assert dlg.span is not None
    assert dlg.span.page == 1
    assert dlg.span.bbox is None  # no fabricated single cross-page bbox
    assert len(dlg.span.fragments) == 2
    assert dlg.span.fragments[0].page == 1
    assert dlg.span.fragments[0].bbox is not None
    assert dlg.span.fragments[1].page == 2
    assert dlg.span.fragments[1].bbox is not None


def test_direct_native_v2_evaluation_and_bbox_iou_negative_controls() -> None:
    raw = _make_two_page_dialogue_pdf()
    res = PdfScreenplayParserV2().parse_v2(raw)
    expected = ExpectedDocument(
        title="Multi",
        scenes=[
            ExpectedScene(
                heading="INT. HALL - DAY",
                elements=[
                    ExpectedElement(
                        type="dialogue",
                        character="ALICE",
                        text="Page one dialogue. Page two continuation.",
                    )
                ],
            )
        ],
    )
    metrics = evaluate_document_v2(expected, res.document)
    assert metrics["dialogue_attribution_accuracy"] == 1.0

    # Negative controls for bbox IoU
    box = (10.0, 10.0, 50.0, 30.0)
    assert compute_bbox_iou(box, box) == 1.0
    assert 0.0 < compute_bbox_iou(box, (20.0, 10.0, 60.0, 30.0)) < 1.0
    assert compute_bbox_iou(box, (100.0, 100.0, 120.0, 120.0)) == 0.0
