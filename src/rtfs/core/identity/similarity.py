from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from rtfs.core.identity.features import SceneFeatures, _tokens
from rtfs.core.identity.normalization import TOLERANT, NormalizationConfig

FeatureName = Literal["dialogue", "action", "heading", "characters", "context"]
EvidenceAvailability = Literal[
    "both_missing", "both_empty", "one_missing", "one_empty", "available"
]


@dataclass(frozen=True)
class SimilarityWeights:
    dialogue: float = 0.30
    action: float = 0.25
    heading: float = 0.20
    characters: float = 0.15
    context: float = 0.10

    def __post_init__(self) -> None:
        weights = self._items()
        if any(not math.isfinite(weight) or weight < 0 for _, weight in weights):
            raise ValueError("Similarity weights must be finite and non-negative")
        total = sum(weight for _, weight in weights)
        if not math.isfinite(total) or total == 0:
            raise ValueError("Similarity weights must have a positive finite sum")
        if self.dialogue == self.action == 0:
            raise ValueError("Similarity requires at least one weighted body-text signal")

    def _items(self) -> tuple[tuple[FeatureName, float], ...]:
        return (
            ("dialogue", self.dialogue),
            ("action", self.action),
            ("heading", self.heading),
            ("characters", self.characters),
            ("context", self.context),
        )


@dataclass(frozen=True)
class SceneMatchingConfig:
    normalization: NormalizationConfig = TOLERANT
    weights: SimilarityWeights = SimilarityWeights()
    minimum_score: float = 0.70
    ambiguity_margin: float = 0.04
    minimum_signal_score: float = 0.30
    minimum_signals: int = 2
    minimum_shared_tokens: int = 3
    max_document_scenes: int = 1_000
    max_evidence_chars_per_scene: int = 32_768
    max_fuzzy_posting_size: int = 24
    max_index_entries: int = 160_000
    max_posting_visits: int = 100_000
    max_pair_evaluations: int = 20_000
    max_candidates_per_scene: int = 12
    max_assignment_work: int = 5_000_000

    def __post_init__(self) -> None:
        if self.normalization.profile != "tolerant":
            raise ValueError("Scene matching requires tolerant normalization")
        for name in ("minimum_score", "ambiguity_margin", "minimum_signal_score"):
            if not 0 <= getattr(self, name) <= 1:
                raise ValueError(f"{name} must be finite and in [0, 1]")
        for name in (
            "minimum_signals",
            "minimum_shared_tokens",
            "max_document_scenes",
            "max_evidence_chars_per_scene",
            "max_fuzzy_posting_size",
            "max_index_entries",
            "max_posting_visits",
            "max_pair_evaluations",
            "max_candidates_per_scene",
            "max_assignment_work",
        ):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if self.minimum_signals > sum(weight > 0 for _, weight in self.weights._items()):
            raise ValueError("minimum_signals exceeds the number of enabled signals")


DEFAULT_MATCHING_CONFIG = SceneMatchingConfig()


@dataclass(frozen=True)
class FeatureSimilarity:
    name: FeatureName
    availability: EvidenceAvailability
    score: float | None
    effective_weight: float


@dataclass(frozen=True)
class SceneSimilarity:
    score: float
    features: tuple[FeatureSimilarity, ...]
    supporting_signals: int
    shared_body_tokens: int
    sufficient_evidence: bool


@dataclass(frozen=True)
class _Signals:
    counts: Mapping[FeatureName, Counter[str] | None]
    totals: Mapping[FeatureName, int]


def _signals(scene: SceneFeatures, context: Sequence[str] = ()) -> _Signals:
    counts: dict[FeatureName, Counter[str] | None] = {
        "dialogue": (
            Counter(token for text in scene.dialogue_text for token in _tokens(text))
            if scene.dialogue_count
            else None
        ),
        "action": (
            Counter(token for text in scene.action_text for token in _tokens(text))
            if scene.action_count
            else None
        ),
        "heading": Counter(_tokens(scene.normalized_heading)),
        "characters": (
            Counter({key: count for key, count in scene.character_frequencies if key})
            if scene.dialogue_count
            else None
        ),
        "context": Counter(context) if context else None,
    }
    return _Signals(
        counts, {name: sum(count.values()) if count else 0 for name, count in counts.items()}
    )


def _availability(left: Counter[str] | None, right: Counter[str] | None) -> EvidenceAvailability:
    if left is None and right is None:
        return "both_missing"
    if left is None or right is None:
        return "one_missing"
    if not left and not right:
        return "both_empty"
    if not left or not right:
        return "one_empty"
    return "available"


def _intersection(left: Mapping[str, int], right: Mapping[str, int]) -> int:
    if len(left) > len(right):
        left, right = right, left
    return sum(min(count, right.get(token, 0)) for token, count in left.items())


def _score(left: _Signals, right: _Signals, config: SceneMatchingConfig) -> SceneSimilarity:
    raw: list[tuple[FeatureName, EvidenceAvailability, float | None, float]] = []
    body_tokens = 0
    signals = 0
    for name, weight in config.weights._items():
        before, after = left.counts[name], right.counts[name]
        total = left.totals[name] + right.totals[name]
        shared = _intersection(before, after) if before and after else 0
        score = 2 * shared / total if total else None
        raw.append((name, _availability(before, after), score, weight if total else 0.0))
        if weight and shared and score is not None and score >= config.minimum_signal_score:
            signals += 1
        if weight and name in ("dialogue", "action"):
            body_tokens += shared
    effective_total = sum(weight for _, _, _, weight in raw)
    features = tuple(
        FeatureSimilarity(
            name, availability, score, weight / effective_total if effective_total else 0
        )
        for name, availability, score, weight in raw
    )
    return SceneSimilarity(
        score=min(
            1.0,
            math.fsum((feature.score or 0.0) * feature.effective_weight for feature in features),
        ),
        features=features,
        supporting_signals=signals,
        shared_body_tokens=body_tokens,
        sufficient_evidence=(
            signals >= config.minimum_signals and body_tokens >= config.minimum_shared_tokens
        ),
    )


def compare_scene_features(
    base: SceneFeatures,
    target: SceneFeatures,
    *,
    config: SceneMatchingConfig = DEFAULT_MATCHING_CONFIG,
) -> SceneSimilarity:
    """Score two tolerant feature records without document-level neighbor evidence."""
    return _score(_signals(base), _signals(target), config)
