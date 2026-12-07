from __future__ import annotations

from pathlib import Path

from rtfs.core.models import Action, Dialogue, ScriptDocument, Transition


def export_pdf(doc: ScriptDocument, output_path: str | Path) -> Path:
    """Render a ScriptDocument into a formatted US Letter screenplay PDF."""
    import pymupdf

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    pdf = pymupdf.open()
    page = pdf.new_page(width=612, height=792)
    y = 72.0

    def _ensure_space(lines_needed: int = 1) -> None:
        nonlocal page, y
        if y + lines_needed * 14.0 > 720.0:
            page = pdf.new_page(width=612, height=792)
            y = 72.0

    def _write_line(text: str, x: float, fontname: str = "cour", fontsize: float = 11.0) -> None:
        nonlocal y
        _ensure_space(1)
        page.insert_text((x, y), text, fontname=fontname, fontsize=fontsize)
        y += 14.0

    if doc.metadata.title:
        _write_line(doc.metadata.title.upper(), 72.0, fontname="cobo", fontsize=13.0)
        y += 10.0

    for scene in doc.scenes:
        _ensure_space(2)
        _write_line(scene.heading, 72.0, fontname="cobo")
        y += 6.0
        for el in scene.elements:
            if isinstance(el, Action):
                _write_line(el.text, 72.0)
                y += 4.0
            elif isinstance(el, Dialogue):
                mods = f" ({', '.join(el.modifiers)})" if el.modifiers else ""
                _write_line(f"{el.character}{mods}", 250.0, fontname="cobo")
                if el.parenthetical:
                    _write_line(f"({el.parenthetical})", 210.0)
                for line in el.lines.splitlines() or [""]:
                    _write_line(line, 180.0)
                y += 4.0
            elif isinstance(el, Transition):
                _write_line(el.text, 430.0, fontname="cobo")
                y += 4.0

    pdf.save(out)
    pdf.close()
    return out
