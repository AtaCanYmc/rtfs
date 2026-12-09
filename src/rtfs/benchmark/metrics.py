from __future__ import annotations

import unicodedata
from collections import Counter
from difflib import SequenceMatcher

from rtfs.benchmark.models import ExpectedDocument, MetricResult
from rtfs.core.models import Action, Dialogue, ScriptDocument, Transition
from rtfs.core.models_v2 import ScriptDocumentV2
from rtfs.parsers.base import normalize_character_name


def _norm_text(s: str) -> str:
    return " ".join(unicodedata.normalize("NFC", s).strip().lower().split())


def compute_multiset_prf(expected: list[str], predicted: list[str]) -> MetricResult:
    """Compute precision, recall, F1 on normalized multisets (handles duplicates)."""
    if not expected and not predicted:
        return MetricResult(precision=None, recall=None, f1=None, support=0)
    exp_c = Counter(expected)
    pred_c = Counter(predicted)
    tp = sum(min(exp_c[k], pred_c[k]) for k in exp_c)
    precision = tp / len(predicted) if predicted else 0.0
    recall = tp / len(expected) if expected else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    return MetricResult(
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1=round(f1, 4),
        support=len(expected),
    )


def evaluate_roundtrip(original: ScriptDocument, reparsed: ScriptDocument) -> MetricResult:
    """Semantic round-trip F1 comparing scene-scoped headings, speakers, and element text."""
    orig_items: list[str] = []
    for s_idx, s in enumerate(original.scenes):
        orig_items.append(f"s{s_idx}:heading:{_norm_text(s.heading)}")
        for el in s.elements:
            if isinstance(el, Dialogue):
                c = normalize_character_name(el.character).lower()
                orig_items.append(f"s{s_idx}:dialogue:{c}:{_norm_text(el.lines)}")
            else:
                orig_items.append(f"s{s_idx}:{el.type}:{_norm_text(el.text)}")

    rep_items: list[str] = []
    for s_idx, s in enumerate(reparsed.scenes):
        rep_items.append(f"s{s_idx}:heading:{_norm_text(s.heading)}")
        for el in s.elements:
            if isinstance(el, Dialogue):
                c = normalize_character_name(el.character).lower()
                rep_items.append(f"s{s_idx}:dialogue:{c}:{_norm_text(el.lines)}")
            else:
                rep_items.append(f"s{s_idx}:{el.type}:{_norm_text(el.text)}")

    return compute_multiset_prf(orig_items, rep_items)


def evaluate_document(
    expected: ExpectedDocument,
    predicted: ScriptDocument,
) -> dict[str, MetricResult | float | None]:
    """Compute deterministic scene-scoped parsing quality metrics against ground truth."""
    exp_scenes = [_norm_text(s.heading) for s in expected.scenes]
    pred_scenes = [_norm_text(s.heading) for s in predicted.scenes]
    scene_metrics = compute_multiset_prf(exp_scenes, pred_scenes)

    exp_chars = [
        normalize_character_name(el.character or "").lower()
        for s in expected.scenes
        for el in s.elements
        if el.type == "dialogue" and el.character
    ]
    pred_chars = [
        normalize_character_name(el.character).lower()
        for s in predicted.scenes
        for el in s.elements
        if isinstance(el, Dialogue) and el.character
    ]
    char_metrics = compute_multiset_prf(exp_chars, pred_chars)

    # Scene-scoped element and dialogue keys prevent cross-scene speaker-swap inflation
    exp_elems = [
        f"s{s_idx}:{el.type}:{_norm_text(el.text)}"
        for s_idx, s in enumerate(expected.scenes)
        for el in s.elements
    ]
    pred_elems = [
        f"s{s_idx}:{el.type}:{_norm_text(el.lines if isinstance(el, Dialogue) else el.text)}"
        for s_idx, s in enumerate(predicted.scenes)
        for el in s.elements
    ]
    elem_micro = compute_multiset_prf(exp_elems, pred_elems)

    exp_dlg = [
        f"s{s_idx}:{normalize_character_name(el.character or '').lower()}:{_norm_text(el.text)}"
        for s_idx, s in enumerate(expected.scenes)
        for el in s.elements
        if el.type == "dialogue"
    ]
    pred_dlg = [
        f"s{s_idx}:{normalize_character_name(el.character).lower()}:{_norm_text(el.lines)}"
        for s_idx, s in enumerate(predicted.scenes)
        for el in s.elements
        if isinstance(el, Dialogue)
    ]
    dlg_prf = compute_multiset_prf(exp_dlg, pred_dlg)

    exp_stream = " ".join(_norm_text(el.text) for s in expected.scenes for el in s.elements)
    pred_stream = " ".join(
        _norm_text(el.lines if isinstance(el, Dialogue) else el.text)
        for s in predicted.scenes
        for el in s.elements
        if isinstance(el, (Action, Dialogue, Transition))
    )
    text_sim: float | None = (
        round(SequenceMatcher(None, exp_stream, pred_stream).ratio(), 4)
        if (exp_stream or pred_stream)
        else None
    )
    reading_order: float | None = (
        round(SequenceMatcher(None, exp_elems, pred_elems).ratio(), 4)
        if (exp_elems or pred_elems)
        else None
    )

    meta_acc: float | None = None
    if expected.title is not None:
        meta_acc = (
            1.0 if _norm_text(expected.title) == _norm_text(predicted.metadata.title) else 0.0
        )

    return {
        "scene_metrics": scene_metrics,
        "character_metrics": char_metrics,
        "element_micro": elem_micro,
        "dialogue_attribution_accuracy": dlg_prf.f1,
        "text_similarity": text_sim,
        "reading_order_score": reading_order,
        "metadata_accuracy": meta_acc,
    }


def compute_bbox_iou(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> float:
    """Compute Intersection over Union (IoU) for two axis-aligned bounding boxes."""
    ix0 = max(a[0], b[0])
    iy0 = max(a[1], b[1])
    ix1 = min(a[2], b[2])
    iy1 = min(a[3], b[3])
    inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - inter
    return round(inter / union, 4) if union > 0.0 else 0.0


def evaluate_document_v2(
    expected: ExpectedDocument,
    predicted: ScriptDocumentV2,
) -> dict[str, MetricResult | float | None]:
    """Evaluate ScriptDocumentV2 directly without projecting through v2_to_v1()."""
    from rtfs.core.models_v2 import ActionV2, DialogueV2, DualDialogueGroup, TransitionV2

    exp_scenes = [_norm_text(s.heading) for s in expected.scenes]
    pred_scenes = [_norm_text(s.heading) for s in predicted.scenes]
    scene_metrics = compute_multiset_prf(exp_scenes, pred_scenes)

    exp_chars = [
        normalize_character_name(el.character or "").lower()
        for s in expected.scenes
        for el in s.elements
        if el.type == "dialogue" and el.character
    ]
    pred_chars: list[str] = []
    pred_elems: list[str] = []
    pred_dlg: list[str] = []
    pred_texts: list[str] = []

    for s_idx, sc in enumerate(predicted.scenes):
        for el in sc.elements:
            if isinstance(el, DialogueV2):
                c = normalize_character_name(el.character).lower()
                t = _norm_text(" ".join(el.lines))
                if c:
                    pred_chars.append(c)
                pred_elems.append(f"s{s_idx}:dialogue:{t}")
                pred_dlg.append(f"s{s_idx}:{c}:{t}")
                pred_texts.append(t)
            elif isinstance(el, DualDialogueGroup):
                for turn in el.turns:
                    c = normalize_character_name(turn.character).lower()
                    t = _norm_text(" ".join(turn.lines))
                    if c:
                        pred_chars.append(c)
                    pred_elems.append(f"s{s_idx}:dialogue:{t}")
                    pred_dlg.append(f"s{s_idx}:{c}:{t}")
                    pred_texts.append(t)
            elif isinstance(el, (ActionV2, TransitionV2)):
                t = _norm_text(el.text)
                pred_elems.append(f"s{s_idx}:{el.type}:{t}")
                pred_texts.append(t)

    char_metrics = compute_multiset_prf(exp_chars, pred_chars)
    exp_elems = [
        f"s{s_idx}:{el.type}:{_norm_text(el.text)}"
        for s_idx, s in enumerate(expected.scenes)
        for el in s.elements
    ]
    elem_micro = compute_multiset_prf(exp_elems, pred_elems)

    exp_dlg = [
        f"s{s_idx}:{normalize_character_name(el.character or '').lower()}:{_norm_text(el.text)}"
        for s_idx, s in enumerate(expected.scenes)
        for el in s.elements
        if el.type == "dialogue"
    ]
    dlg_prf = compute_multiset_prf(exp_dlg, pred_dlg)

    exp_stream = " ".join(_norm_text(el.text) for s in expected.scenes for el in s.elements)
    pred_stream = " ".join(pred_texts)
    text_sim: float | None = (
        round(SequenceMatcher(None, exp_stream, pred_stream).ratio(), 4)
        if (exp_stream or pred_stream)
        else None
    )
    reading_order: float | None = (
        round(SequenceMatcher(None, exp_elems, pred_elems).ratio(), 4)
        if (exp_elems or pred_elems)
        else None
    )
    meta_acc: float | None = None
    if expected.title is not None:
        meta_acc = (
            1.0 if _norm_text(expected.title) == _norm_text(predicted.metadata.title) else 0.0
        )

    return {
        "scene_metrics": scene_metrics,
        "character_metrics": char_metrics,
        "element_micro": elem_micro,
        "dialogue_attribution_accuracy": dlg_prf.f1,
        "text_similarity": text_sim,
        "reading_order_score": reading_order,
        "metadata_accuracy": meta_acc,
    }
