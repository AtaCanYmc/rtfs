from __future__ import annotations

import sys
from pathlib import Path

import pymupdf
import pytest
from typer.testing import CliRunner

from rtfs.cli.main import app
from rtfs.core.models import Dialogue, Scene, ScriptDocument, ScriptMetadata
from rtfs.core.srt_align import align_dialogue_to_srt, parse_srt
from rtfs.exporters.parquet_exp import export_parquet
from rtfs.exporters.pdf_exp import export_pdf
from rtfs.mcp.service import MCPService


def _sample_doc(title: str = "Studio Test") -> ScriptDocument:
    return ScriptDocument(
        metadata=ScriptMetadata(
            title=title,
            year=2026,
            media_type="movie",
            source="local",
            format="screenplay",
            url="file://studio",
        ),
        scenes=[
            Scene(
                scene_number=1,
                heading="INT. LAB - DAY",
                elements=[
                    Dialogue(character="ADA", lines="Signal locked on target."),
                    Dialogue(character="MAX", lines="Copy that, moving in."),
                ],
            )
        ],
    )


async def test_mcp_compare_filmography_and_motifs(tmp_path: Path) -> None:
    s1 = tmp_path / "alpha.fountain"
    s2 = tmp_path / "beta.fountain"
    s1.write_text("Title: Alpha\n\nINT. LAB - DAY\n\nSignal telemetry online.\n", encoding="utf-8")
    s2.write_text("Title: Beta\n\nEXT. ROOF - NIGHT\n\nSignal telemetry lost.\n", encoding="utf-8")

    service = MCPService(cache="memory://")
    comp = await service.compare_filmography([str(s1), str(s2)])
    assert len(comp["scripts"]) == 2
    assert comp["averages"]["avg_scenes"] == 1.0

    motifs = await service.find_recurring_motifs([str(s1), str(s2)], min_scripts=2)
    terms = {m["term"] for m in motifs["motifs"]}
    assert "signal" in terms
    assert "telemetry" in terms
    await service.close()


def test_export_pdf_and_cli_export_command(tmp_path: Path) -> None:
    script = tmp_path / "demo.fountain"
    script.write_text("Title: Demo\n\nINT. ROOM - DAY\n\nADA\nHello PDF.\n", encoding="utf-8")
    out_pdf = tmp_path / "demo.pdf"

    runner = CliRunner()
    res = runner.invoke(app, ["export", str(script), "--pdf", str(out_pdf)])
    assert res.exit_code == 0
    assert out_pdf.is_file()

    pdf = pymupdf.open(out_pdf)
    text = "".join(page.get_text() for page in pdf)
    pdf.close()
    assert "INT. ROOM - DAY" in text
    assert "Hello PDF." in text

    direct_pdf = export_pdf(_sample_doc(), tmp_path / "direct.pdf")
    assert direct_pdf.is_file()


def test_export_parquet_missing_pyarrow_raises_helpful_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "pyarrow", None)
    monkeypatch.setitem(sys.modules, "pyarrow.parquet", None)
    with pytest.raises(ImportError, match="Parquet export requires pyarrow"):
        export_parquet(_sample_doc(), tmp_path / "out.parquet")


def test_srt_parse_and_dialogue_alignment() -> None:
    srt = (
        "1\n00:00:01,000 --> 00:00:03,500\nSignal locked on target.\n\n"
        "2\n00:00:04,000 --> 00:00:06,200\nCopy that, moving in.\n"
    )
    cues = parse_srt(srt)
    assert len(cues) == 2
    assert cues[0].start_ms == 1000

    aligned = align_dialogue_to_srt(_sample_doc(), srt)
    assert len(aligned) == 2
    assert aligned[0].start_ms == 1000
    assert aligned[1].start_ms == 4000
    assert aligned[0].score >= 95.0
