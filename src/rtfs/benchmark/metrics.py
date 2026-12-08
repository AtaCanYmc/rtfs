from __future__ import annotations

from collections import Counter
from difflib import SequenceMatcher

from rtfs.benchmark.models import ExpectedDocument, MetricResult
from rtfs.core.models import Action, Dialogue, ScriptDocument, Transition
from rtfs.parsers.base import normalize_character_name


def _norm_text(s: str) -> str:
    return " ".join(s.strip().lower().split())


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


def evaluate_document(
    expected: ExpectedDocument,
    predicted: ScriptDocument,
) -> dict[str, MetricResult | float | None]:
    """Compute deterministic parsing quality metrics against ground truth."""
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

    exp_elems = [f"{el.type}:{_norm_text(el.text)}" for s in expected.scenes for el in s.elements]
    pred_elems = [
        f"{el.type}:{_norm_text(el.lines if isinstance(el, Dialogue) else el.text)}"
        for s in predicted.scenes
        for el in s.elements
    ]
    elem_micro = compute_multiset_prf(exp_elems, pred_elems)

    # Dialogue attribution: match by (normalized character, normalized text)
    exp_dlg = [
        f"{normalize_character_name(el.character or '').lower()}:{_norm_text(el.text)}"
        for s in expected.scenes
        for el in s.elements
        if el.type == "dialogue"
    ]
    pred_dlg = [
        f"{normalize_character_name(el.character).lower()}:{_norm_text(el.lines)}"
        for s in predicted.scenes
        for el in s.elements
        if isinstance(el, Dialogue)
    ]
    dlg_prf = compute_multiset_prf(exp_dlg, pred_dlg)

    # Text preservation & reading order via SequenceMatcher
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

    # Metadata accuracy (title)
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
