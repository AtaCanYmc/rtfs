"""Scoring independent of RTFS matching or allocation algorithms."""

from __future__ import annotations

from collections.abc import Hashable, Iterable, Sequence
from statistics import fmean
from typing import TypeVar

from rtfs.benchmark.identity_models import IdentityMetric, MetricAggregate, MetricRates

Item = TypeVar("Item", bound=Hashable)
_RATE_FIELDS = tuple(MetricRates.model_fields)


def _rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _metric(
    tp: int,
    fp: int,
    fn: int,
    occurrences: int,
    covered: int,
    ambiguous: int,
    unresolved: int,
) -> IdentityMetric:
    return IdentityMetric(
        tp=tp,
        fp=fp,
        fn=fn,
        precision=_rate(tp, tp + fp),
        recall=_rate(tp, tp + fn),
        f1=_rate(2 * tp, 2 * tp + fp + fn),
        occurrences=occurrences,
        covered=covered,
        ambiguous=ambiguous,
        unresolved=unresolved,
        coverage=_rate(covered, occurrences),
        ambiguity_rate=_rate(ambiguous, occurrences),
        unresolved_rate=_rate(unresolved, occurrences),
    )


def measure_correspondences(
    expected: Iterable[Item],
    actual: Iterable[Item],
    *,
    occurrences: int = 0,
    covered: int = 0,
    ambiguous: int = 0,
    unresolved: int = 0,
) -> IdentityMetric:
    """A known expected pair remains a false negative when the matcher abstains."""
    gold, predicted = set(expected), set(actual)
    return _metric(
        len(gold & predicted),
        len(predicted - gold),
        len(gold - predicted),
        occurrences,
        covered,
        ambiguous,
        unresolved,
    )


def aggregate_identity_metrics(
    steps: Sequence[IdentityMetric],
    *,
    macro_cases: Sequence[IdentityMetric] | None = None,
) -> MetricAggregate:
    counts = [
        sum(getattr(m, name) for m in steps)
        for name in ("tp", "fp", "fn", "occurrences", "covered", "ambiguous", "unresolved")
    ]
    means = {}
    denominators = {}
    for name in _RATE_FIELDS:
        values = [
            value
            for item in (steps if macro_cases is None else macro_cases)
            if (value := getattr(item, name)) is not None
        ]
        means[name] = fmean(values) if values else None
        denominators[name] = len(values)
    return MetricAggregate(
        micro=_metric(*counts),
        macro=MetricRates.model_validate(means),
        macro_denominators=denominators,
    )
