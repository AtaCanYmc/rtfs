from __future__ import annotations

from collections import Counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from rtfs.core.models import RawScript, ScriptMetadata
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueV2,
    DualDialogueGroup,
    InlineSpan,
    PageBreakElement,
    SceneElementV2,
    ScriptDocumentV2,
    SectionElement,
)
from rtfs.exporters.v2 import (
    ExportLoss,
    export_fdx_v2,
    export_fountain_v2,
    export_json_v2,
    load_json_v2,
)
from rtfs.parsers.fdx_v2 import FdxParserV2
from rtfs.parsers.fountain_v2 import FountainParserV2


class NativeRoundTripResult(BaseModel):
    """Result of genuine native AST v2 round-trip evaluation (zero v2_to_v1 projection)."""

    model_config = ConfigDict(strict=True)

    format: Literal["json", "fountain", "fdx"]
    f1: float
    matched_tokens: int
    expected_tokens: int
    actual_tokens: int
    differences: list[str] = Field(default_factory=list)
    export_losses: list[ExportLoss] = Field(default_factory=list)


def _inline_sig(spans: list[InlineSpan]) -> str:
    if not spans:
        return ""
    # Normalize equivalent adjacent spans with identical styles
    merged: list[tuple[str, bool, bool, bool, bool]] = []
    for sp in spans:
        if not sp.text:
            continue
        style = (sp.bold, sp.italic, sp.underline, sp.strike)
        if merged and merged[-1][1:] == style:
            merged[-1] = (merged[-1][0] + sp.text, *style)
        else:
            merged.append((sp.text, *style))
    return ";".join(
        f"{txt}|{'B' if b else ''}{'I' if i else ''}{'U' if u else ''}{'S' if s else ''}"
        for txt, b, i, u, s in merged
    )


def _dialogue_tokens(prefix: str, dlg: DialogueV2) -> list[str]:
    toks = [f"{prefix}:char:{dlg.character.strip().upper()}"]
    if dlg.segments:
        for idx, seg in enumerate(dlg.segments):
            toks.append(f"{prefix}:seg[{idx}]:{seg.kind}:{seg.text.strip()}")
            if seg.inline_spans:
                toks.append(f"{prefix}:seg[{idx}]:fmt:{_inline_sig(seg.inline_spans)}")
    else:
        for idx, p in enumerate(dlg.parentheticals):
            toks.append(f"{prefix}:paren[{idx}]:{p.strip()}")
        for idx, ln in enumerate(dlg.lines):
            toks.append(f"{prefix}:line[{idx}]:{ln.strip()}")
    return toks


def _element_tokens(prefix: str, el: SceneElementV2) -> list[str]:
    if isinstance(el, ActionV2):
        toks = [f"{prefix}:action:{el.text.strip()}"]
        if el.inline_spans:
            toks.append(f"{prefix}:action:fmt:{_inline_sig(el.inline_spans)}")
        return toks
    if isinstance(el, DialogueV2):
        return _dialogue_tokens(f"{prefix}:dlg", el)
    if isinstance(el, DualDialogueGroup):
        toks = [f"{prefix}:dual:count={len(el.turns)}"]
        for t_idx, turn in enumerate(el.turns):
            toks.extend(_dialogue_tokens(f"{prefix}:dual[{t_idx}]", turn))
        return toks
    if isinstance(el, SectionElement):
        return [f"{prefix}:section:lvl={el.level}:{el.text.strip()}"]
    if isinstance(el, PageBreakElement):
        return [f"{prefix}:page_break:pg={el.page_number}"]
    if hasattr(el, "text"):
        return [f"{prefix}:{el.type}:{getattr(el, 'text', '').strip()}"]
    return [f"{prefix}:{el.type}"]


def extract_semantic_tokens_v2(doc: ScriptDocumentV2) -> list[str]:
    """Extract order-sensitive semantic tokens from ScriptDocumentV2, ignoring IDs and spans."""
    toks: list[str] = []
    if doc.metadata.title_page:
        tp = doc.metadata.title_page
        for fld in ("title", "credit", "author", "source", "draft_date", "contact", "copyright"):
            val = getattr(tp, fld)
            if val:
                toks.append(f"tp:{fld}:{val.strip()}")
        for k, v in sorted(tp.extra.items()):
            toks.append(f"tp:extra:{k.strip()}={v.strip()}")
    for r_idx, rev in enumerate(doc.metadata.revisions):
        toks.append(
            f"rev[{r_idx}]:color={rev.color}|date={rev.date}|label={rev.label}|pages={rev.page_numbers}"
        )
    for p_idx, pre_el in enumerate(doc.preamble):
        toks.extend(_element_tokens(f"pre[{p_idx}]", pre_el))
    for s_idx, sc in enumerate(doc.scenes):
        toks.append(f"sc[{s_idx}]:heading:{sc.heading.strip().upper()}")
        if sc.external_scene_number:
            toks.append(f"sc[{s_idx}]:ext_num:{sc.external_scene_number.strip()}")
        for e_idx, el in enumerate(sc.elements):
            toks.extend(_element_tokens(f"sc[{s_idx}]:el[{e_idx}]", el))
    return toks


def compare_documents_semantic_v2(
    expected: ScriptDocumentV2,
    actual: ScriptDocumentV2,
    *,
    fmt: Literal["json", "fountain", "fdx"] = "fountain",
    export_losses: list[ExportLoss] | None = None,
) -> NativeRoundTripResult:
    """Compare two ScriptDocumentV2 instances semantically without v1 projection."""
    exp_toks = extract_semantic_tokens_v2(expected)
    act_toks = extract_semantic_tokens_v2(actual)
    exp_c = Counter(exp_toks)
    act_c = Counter(act_toks)
    matched = sum((exp_c & act_c).values())
    total_exp = len(exp_toks)
    total_act = len(act_toks)
    if total_exp == 0 and total_act == 0:
        f1 = 1.0
    elif total_exp == 0 or total_act == 0 or matched == 0:
        f1 = 0.0
    else:
        prec = matched / total_act
        rec = matched / total_exp
        f1 = round(2 * prec * rec / (prec + rec), 4)

    diffs: list[str] = []
    for tok, cnt in (exp_c - act_c).items():
        diffs.append(f"missing({cnt}): {tok}")
    for tok, cnt in (act_c - exp_c).items():
        diffs.append(f"extra({cnt}): {tok}")

    return NativeRoundTripResult(
        format=fmt,
        f1=f1,
        matched_tokens=matched,
        expected_tokens=total_exp,
        actual_tokens=total_act,
        differences=diffs,
        export_losses=export_losses or [],
    )


def evaluate_native_roundtrip_v2(
    doc: ScriptDocumentV2,
    fmt: Literal["json", "fountain", "fdx"],
) -> NativeRoundTripResult:
    """Run genuine native v2 export -> native v2 parse -> semantic comparison."""
    meta_v1 = ScriptMetadata(
        title=doc.metadata.title,
        year=doc.metadata.year,
        media_type=doc.metadata.media_type,
        writers=list(doc.metadata.writers),
        source=doc.metadata.source,
        format="screenplay",
        url=doc.metadata.url,
    )
    if fmt == "json":
        exp = export_json_v2(doc)
        reparsed = load_json_v2(exp.content)
        return compare_documents_semantic_v2(doc, reparsed, fmt="json", export_losses=exp.losses)
    if fmt == "fountain":
        exp = export_fountain_v2(doc)
        raw = RawScript(content=exp.content, content_type="fountain", metadata=meta_v1)
        reparsed = FountainParserV2().parse_v2(raw).document
        return compare_documents_semantic_v2(
            doc, reparsed, fmt="fountain", export_losses=exp.losses
        )
    exp = export_fdx_v2(doc)
    raw = RawScript(content=exp.content, content_type="fdx", metadata=meta_v1)
    reparsed = FdxParserV2().parse_v2(raw).document
    return compare_documents_semantic_v2(doc, reparsed, fmt="fdx", export_losses=exp.losses)
