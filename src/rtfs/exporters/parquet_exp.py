from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from rtfs.core.models import Action, Dialogue, ScriptDocument


def export_parquet(
    doc: ScriptDocument,
    output_path: str | Path,
    embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
) -> Path:
    """Export scene-level corpus records (and optional embeddings) to Apache Parquet."""
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise ImportError("Parquet export requires pyarrow: pip install pyarrow") from exc

    rows: list[dict[str, Any]] = []
    texts: list[str] = []
    for scene in doc.scenes:
        parts: list[str] = []
        chars: set[str] = set()
        for el in scene.elements:
            if isinstance(el, Action):
                parts.append(el.text)
            elif isinstance(el, Dialogue):
                chars.add(el.character)
                parts.append(f"{el.character}: {el.lines}")
        scene_text = "\n".join(parts)
        texts.append(scene_text)
        rows.append(
            {
                "title": doc.metadata.title,
                "scene_number": scene.scene_number,
                "heading": scene.heading,
                "text": scene_text,
                "characters": sorted(chars),
            }
        )

    if embed_fn is not None and texts:
        embeddings = embed_fn(texts)
        for row, vec in zip(rows, embeddings, strict=True):
            row["embedding"] = vec

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pylist(rows)
    pq.write_table(table, out)
    return out
