from __future__ import annotations

from array import array
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, fields
from itertools import islice
from typing import Literal

from rtfs.core.identity.assignment import Pair, _inversions
from rtfs.core.identity.canonical import CanonicalObject, _canonical_element, _fingerprint
from rtfs.core.identity.features import _tokens
from rtfs.core.identity.matching import SceneOccurrence, _expand_unresolved, _solve
from rtfs.core.identity.normalization import STRICT, TOLERANT, NormalizationConfig
from rtfs.core.identity.similarity import SceneMatchingConfig, _intersection
from rtfs.core.models_v2 import (
    DialogueSegment,
    DialogueV2,
    DualDialogueGroup,
    SceneElementV2,
    SceneV2,
)

Side = Literal["base", "target"]
Method = Literal["exact_content", "similarity", "anchored_segment"]


@dataclass(frozen=True)
class ElementMatchingConfig:
    normalization: NormalizationConfig = TOLERANT
    minimum_score: float = 0.70
    ambiguity_margin: float = 0.04
    max_elements_per_scope: int = 256
    max_feature_nodes: int = 80_000
    max_feature_chars: int = 8_000_000
    max_pair_evaluations: int = 300_000
    max_alignment_cells: int = 1_000_000
    max_assignment_work: int = 5_000_000
    max_nested_scopes: int = 50_000

    def __post_init__(self) -> None:
        if self.normalization.profile != "tolerant":
            raise ValueError("Element matching requires tolerant normalization")
        for name in ("minimum_score", "ambiguity_margin"):
            if not 0 <= getattr(self, name) <= 1:
                raise ValueError(f"{name} must be finite and in [0, 1]")
        for field in fields(self):
            if field.name.startswith("max_"):
                value = getattr(self, field.name)
                if type(value) is not int or value < 1:
                    raise ValueError(f"{field.name} must be a positive integer")


@dataclass(frozen=True)
class ElementOccurrence:
    side: Side
    scene: SceneOccurrence | None
    path: tuple[int, ...]
    element_type: str
    parser_element_id: str | None


@dataclass(frozen=True)
class ElementSimilarity:
    score: float
    method: Method
    token_overlap: float | None
    character_overlap: float | None = None
    cue_agreement: bool | None = None
    ordered_segments: float | None = None
    neighbor_agreement: bool = False
    exact_turn_containment: float | None = None


@dataclass(frozen=True)
class ElementMatch:
    base: ElementOccurrence
    target: ElementOccurrence
    similarity: ElementSimilarity
    content_changed: bool
    formatting_changed: bool
    index_shifted: bool
    relative_order_changed: bool = False
    nested: ElementMatchingResult | None = None


@dataclass(frozen=True)
class AmbiguousElementMatch:
    base: ElementOccurrence
    target: ElementOccurrence
    similarity: ElementSimilarity


@dataclass(frozen=True)
class ElementMatchingResult:
    matches: tuple[ElementMatch, ...] = ()
    ambiguous: tuple[AmbiguousElementMatch, ...] = ()
    unmatched_base: tuple[ElementOccurrence, ...] = ()
    unmatched_target: tuple[ElementOccurrence, ...] = ()
    unresolved_base: tuple[ElementOccurrence, ...] = ()
    unresolved_target: tuple[ElementOccurrence, ...] = ()
    limit: str | None = None
    unresolved_base_omitted: int = 0
    unresolved_target_omitted: int = 0


@dataclass
class ElementWork:
    feature_nodes: int = 0
    feature_chars: int = 0
    alignment_cells: int = 0
    pair_evaluations: int = 0
    assignment_work: int = 0
    nested_scopes: int = 0
    transformation_probes: int = 0
    transformation_alignment_cells: int = 0


@dataclass(frozen=True)
class _Node:
    ref: ElementOccurrence
    strict: CanonicalObject
    tolerant: CanonicalObject
    strict_fingerprint: str
    tolerant_fingerprint: str
    tokens: Counter[str]
    token_count: int
    characters: Counter[str]
    children: tuple[_Node, ...]

    @property
    def informative(self) -> bool:
        return bool(self.tokens or self.tolerant.get("page_number") is not None)


def _make_node(
    ref: ElementOccurrence,
    strict: CanonicalObject,
    tolerant: CanonicalObject,
    config: NormalizationConfig,
    original: SceneElementV2 | None = None,
) -> _Node:
    children: list[_Node] = []
    characters: Counter[str] = Counter()
    if isinstance(original, DualDialogueGroup):
        for index, turn in enumerate(original.turns):
            child = ElementOccurrence(ref.side, ref.scene, (*ref.path, index), "dialogue", turn.id)
            children.append(
                _make_node(child, strict["turns"][index], tolerant["turns"][index], config, turn)
            )
    elif isinstance(original, DialogueV2):
        character = tolerant["cue"]["name"]
        if character:
            characters[character] += 1
        for index, segment in enumerate(tolerant["segments"]):
            child = ElementOccurrence(
                ref.side, ref.scene, (*ref.path, index), segment["kind"], None
            )
            children.append(_make_node(child, strict["segments"][index], segment, config))
    tokens = Counter(_tokens(tolerant.get("text", "")))
    for child_node in children:
        tokens.update(child_node.tokens)
        characters.update(child_node.characters)
    return _Node(
        ref,
        strict,
        tolerant,
        _fingerprint("element", strict, STRICT),
        _fingerprint("element", tolerant, config),
        tokens,
        sum(tokens.values()),
        characters,
        tuple(children),
    )


def _source_nodes(element: SceneElementV2) -> Iterable[SceneElementV2 | DialogueSegment | str]:
    yield element
    if isinstance(element, DualDialogueGroup):
        for turn in element.turns:
            yield from _source_nodes(turn)
    elif isinstance(element, DialogueV2):
        if element.segments:
            yield from element.segments
        else:
            yield from element.parentheticals
            yield from element.lines


def _prepare(
    elements: Sequence[SceneElementV2],
    refs: tuple[ElementOccurrence, ...],
    config: ElementMatchingConfig,
    work: ElementWork,
) -> tuple[_Node, ...] | str:
    if len(elements) > config.max_elements_per_scope:
        return "element_scope_limit"
    for element in elements:
        for item in _source_nodes(element):
            if work.feature_nodes == config.max_feature_nodes:
                return "element_feature_limit"
            work.feature_nodes += 1
            if isinstance(item, str):
                work.feature_chars += len(item)
            else:
                if isinstance(item, DualDialogueGroup | DialogueV2) and (
                    (
                        len(item.turns)
                        if isinstance(item, DualDialogueGroup)
                        else len(item.segments) or len(item.parentheticals) + len(item.lines)
                    )
                    > config.max_elements_per_scope
                ):
                    return "element_scope_limit"
                work.feature_chars += len(getattr(item, "text", "")) + len(
                    getattr(item, "character", "")
                )
                spans = getattr(item, "inline_spans", ())
                if work.feature_nodes + len(spans) > config.max_feature_nodes:
                    return "element_feature_limit"
                work.feature_nodes += len(spans)
                work.feature_chars += sum(len(span.text) for span in spans)
            if work.feature_chars > config.max_feature_chars:
                work.feature_chars = config.max_feature_chars
                return "element_text_limit"
    return tuple(
        _make_node(
            ref,
            _canonical_element(element, STRICT),
            _canonical_element(element, config.normalization),
            config.normalization,
            element,
        )
        for ref, element in zip(refs, elements, strict=True)
    )


def _refs(
    elements: Sequence[SceneElementV2],
    side: Side,
    scene: SceneOccurrence | None,
    limit: int,
) -> tuple[ElementOccurrence, ...]:
    return tuple(
        ElementOccurrence(side, scene, (i,), el.type, el.id)
        for i, el in enumerate(islice(elements, limit))
    )


def _lcs(left: Sequence[str], right: Sequence[str]) -> tuple[Pair, ...]:
    """Maximize ordered exact anchors with deterministic traceback, after budget admission."""
    width = len(right) + 1
    table = array("I", [0]) * ((len(left) + 1) * width)
    for i, a in enumerate(left):
        for j, b in enumerate(right):
            pos = i * width + j
            table[pos + width + 1] = (
                table[pos] + 1 if a == b else max(table[pos + 1], table[pos + width])
            )
    i, j = len(left), len(right)
    pairs = []
    while i and j:
        if left[i - 1] == right[j - 1]:
            pairs.append((i - 1, j - 1))
            i -= 1
            j -= 1
        elif table[(i - 1) * width + j] >= table[i * width + j - 1]:
            i -= 1
        else:
            j -= 1
    return tuple(reversed(pairs))


def _anchor_gaps(
    anchors: Sequence[Pair],
    n: int,
    m: int,
) -> tuple[list[int], list[int], set[Pair]]:
    left, right = [-1] * n, [-1] * m
    slots: set[Pair] = set()
    i = j = -1
    for gap, (a, b) in enumerate([*anchors, (n, m)]):
        left[i + 1 : a] = [gap] * (a - i - 1)
        right[j + 1 : b] = [gap] * (b - j - 1)
        if anchors and a - i == b - j == 2:
            slots.add((i + 1, j + 1))
        i, j = a, b
    return left, right, slots


def _similarity(
    left: _Node,
    right: _Node,
    context: bool,
    slot: bool,
) -> ElementSimilarity | None:
    kind = left.ref.element_type
    if kind != right.ref.element_type:
        return None
    total = left.token_count + right.token_count
    overlap = 2 * _intersection(left.tokens, right.tokens) / total if total else None
    exact = left.tolerant_fingerprint == right.tolerant_fingerprint
    char_overlap = cue_agreement = ordered = turn_containment = None
    score = overlap or 0.0
    if kind in ("dialogue", "dual_dialogue"):
        shared = _intersection(left.characters, right.characters)
        if not shared:
            return None
        char_overlap = 2 * shared / (sum(left.characters.values()) + sum(right.characters.values()))
        if kind == "dialogue":
            if left.characters != right.characters:
                return None
            cue_agreement = left.tolerant["cue"]["modifiers"] == right.tolerant["cue"]["modifiers"]
            ordered = sum(
                a.tolerant == b.tolerant
                for a, b in zip(left.children, right.children, strict=False)
            ) / max(len(left.children), len(right.children), 1)
            score = 0.36 + 0.49 * score + 0.08 * bool(cue_agreement) + 0.07 * ordered
        else:
            score = 0.55 * char_overlap + 0.45 * score
            shared_turns = _intersection(
                Counter(turn.tolerant_fingerprint for turn in left.children),
                Counter(turn.tolerant_fingerprint for turn in right.children),
            )
            turn_containment = shared_turns / min(len(left.children), len(right.children))
            if 2 * shared_turns >= max(len(left.children), len(right.children)):
                score = max(score, 0.80 * turn_containment)
    elif kind in ("line", "parenthetical") and slot and total and not exact:
        if left.tokens and right.tokens and (overlap or kind == "parenthetical"):
            return ElementSimilarity(
                max(0.78, score), "anchored_segment", overlap, neighbor_agreement=True
            )
    if kind == "page_break" and slot and left.informative and right.informative:
        score = 0.78
    if exact and left.informative and right.informative:
        score = 1.0
    elif context and score:
        score = min(0.99, 0.94 * score + 0.06)
    # Tokenless equality is ambiguity evidence, without enough evidence for confirmation.
    if not left.informative or not right.informative:
        score = 0.0
    if not (score or exact):
        return None
    return ElementSimilarity(
        score,
        "exact_content" if exact else "similarity",
        overlap,
        char_overlap,
        cue_agreement,
        ordered,
        context,
        turn_containment,
    )


def _content(value: CanonicalObject) -> CanonicalObject:
    result = {k: v for k, v in value.items() if k not in ("inline", "legacy_inline")}
    for key in ("segments", "turns"):
        if key in result:
            result[key] = [_content(child) for child in result[key]]
    return result


def _formatting(value: CanonicalObject) -> tuple[object, ...]:
    result: list[object] = []
    for key in ("inline", "legacy_inline"):
        offset = 0
        for text, *style in value.get(key, ()):
            if any(style):
                result.append((key, offset, len(text), *style))
            offset += len(text)
    for key in ("segments", "turns"):
        for index, child in enumerate(value.get(key, ())):
            style = _formatting(child)
            if style:
                result.append((key, index, style))
    return tuple(result)


def _unresolved(
    left: tuple[ElementOccurrence, ...],
    right: tuple[ElementOccurrence, ...],
    reason: str,
    *,
    sizes: tuple[int, int] | None = None,
) -> ElementMatchingResult:
    n, m = sizes if sizes is not None else (len(left), len(right))
    return ElementMatchingResult(
        unresolved_base=left,
        unresolved_target=right,
        limit=reason,
        unresolved_base_omitted=n - len(left),
        unresolved_target_omitted=m - len(right),
    )


def _select(
    left: tuple[_Node, ...],
    right: tuple[_Node, ...],
    config: ElementMatchingConfig,
    work: ElementWork,
    *,
    transform: bool = False,
    transformation_cells: int = 0,
) -> tuple[dict[Pair, ElementSimilarity], dict[Pair, ElementSimilarity], set[int], set[int]] | str:
    n, m = len(left), len(right)
    a = [node.tolerant_fingerprint for node in left]
    b = [node.tolerant_fingerprint for node in right]
    counts_a, counts_b = Counter(a), Counter(b)
    if (
        a == b
        and len(counts_a) == n
        and all(node.informative and (not node.children or node.characters) for node in left)
    ):
        if work.pair_evaluations + n > config.max_pair_evaluations:
            return "element_candidate_limit"
        work.pair_evaluations += n
        exact = {
            (i, i): _similarity(x, y, False, False)
            for i, (x, y) in enumerate(zip(left, right, strict=True))
        }
        return {pair: score for pair, score in exact.items() if score is not None}, {}, set(), set()

    unique = {key for key, count in counts_a.items() if count == 1 and counts_b[key] == 1}
    candidates_a = [(i, key) for i, key in enumerate(a) if key in unique and left[i].informative]
    candidates_b = [(j, key) for j, key in enumerate(b) if key in unique and right[j].informative]
    cells = (len(candidates_a) + 1) * (len(candidates_b) + 1)
    if work.alignment_cells + cells > config.max_alignment_cells:
        return "element_alignment_limit"
    if transform and work.transformation_alignment_cells + cells > transformation_cells:
        return "transformation_alignment_limit"
    if work.pair_evaluations + n * m > config.max_pair_evaluations:
        return "element_candidate_limit"
    work.alignment_cells += cells
    if transform:
        work.transformation_alignment_cells += cells
    work.pair_evaluations += n * m
    anchors = [
        (candidates_a[i][0], candidates_b[j][0])
        for i, j in _lcs([item[1] for item in candidates_a], [item[1] for item in candidates_b])
    ]
    gap_a, gap_b, slots = _anchor_gaps(anchors, n, m)
    groups_a, groups_b = Counter(gap_a), Counter(gap_b)
    plausible = {}
    eligible = {}
    for i, x in enumerate(left):
        for j, y in enumerate(right):
            context = gap_a[i] >= 0 and gap_a[i] == gap_b[j] and bool(anchors)
            score = _similarity(x, y, context, (i, j) in slots)
            if score is None:
                continue
            if score.score >= config.minimum_score and score.score > 0:
                eligible[i, j] = score.score
                plausible[i, j] = score
            elif score.method == "exact_content":
                plausible[i, j] = score
    residual = config.max_assignment_work - work.assignment_work
    if eligible and residual == 0:
        return "element_assignment_limit"
    assignment = _solve(
        eligible,
        SceneMatchingConfig(
            ambiguity_margin=config.ambiguity_margin, max_assignment_work=max(1, residual)
        ),
    )
    work.assignment_work += assignment.report.work_units
    unresolved_a, unresolved_b = assignment.unresolved_base, assignment.unresolved_target
    _expand_unresolved(plausible, unresolved_a, unresolved_b)
    unstable_a = {i for i, _ in assignment.unstable}
    unstable_b = {j for _, j in assignment.unstable}
    confirmed = {}
    for i, j in sorted(assignment.selected):
        if i in unstable_a or j in unstable_b or i in unresolved_a or j in unresolved_b:
            continue
        score = plausible[i, j]
        repeated = counts_a[a[i]] > 1 or counts_b[b[j]] > 1
        if not repeated or (
            score.neighbor_agreement and groups_a[gap_a[i]] == groups_b[gap_b[j]] == 1
        ):
            confirmed[i, j] = score
    taken_a = {i for i, _ in confirmed} | unresolved_a
    taken_b = {j for _, j in confirmed} | unresolved_b
    ambiguous = {
        (i, j): score
        for (i, j), score in plausible.items()
        if i not in taken_a and j not in taken_b
    }
    return confirmed, ambiguous, unresolved_a, unresolved_b


def _align(
    left: tuple[_Node, ...],
    right: tuple[_Node, ...],
    config: ElementMatchingConfig,
    work: ElementWork,
    *,
    nested: bool = False,
    transform: bool = False,
    transformation_cells: int = 0,
) -> ElementMatchingResult:
    refs_a, refs_b = tuple(node.ref for node in left), tuple(node.ref for node in right)
    if not left or not right:
        return ElementMatchingResult(unmatched_base=refs_a, unmatched_target=refs_b)
    if max(len(left), len(right)) > config.max_elements_per_scope and not transform:
        return _unresolved(refs_a, refs_b, "element_scope_limit")
    if nested:
        if work.nested_scopes >= config.max_nested_scopes:
            return _unresolved(refs_a, refs_b, "nested_scope_limit")
        work.nested_scopes += 1
    selected = _select(
        left, right, config, work, transform=transform, transformation_cells=transformation_cells
    )
    if isinstance(selected, str):
        return _unresolved(refs_a, refs_b, selected)
    confirmed, ambiguous, unresolved_a, unresolved_b = selected
    inversions = _inversions([j for _, j in confirmed])
    matches = []
    for (i, j), score in confirmed.items():
        x, y = left[i], right[j]
        children = (
            _align(x.children, y.children, config, work, nested=True)
            if not transform and (x.children or y.children)
            else None
        )
        matches.append(
            ElementMatch(
                x.ref,
                y.ref,
                score,
                x.strict_fingerprint != y.strict_fingerprint
                and _content(x.strict) != _content(y.strict),
                x.strict_fingerprint != y.strict_fingerprint
                and _formatting(x.strict) != _formatting(y.strict),
                x.ref.path[-1] != y.ref.path[-1],
                j in inversions,
                children,
            )
        )
    seen_a = unresolved_a | {i for i, _ in confirmed} | {i for i, _ in ambiguous}
    seen_b = unresolved_b | {j for _, j in confirmed} | {j for _, j in ambiguous}
    return ElementMatchingResult(
        tuple(matches),
        tuple(
            AmbiguousElementMatch(refs_a[i], refs_b[j], score)
            for (i, j), score in sorted(ambiguous.items())
        ),
        tuple(ref for i, ref in enumerate(refs_a) if i not in seen_a),
        tuple(ref for j, ref in enumerate(refs_b) if j not in seen_b),
        tuple(refs_a[i] for i in sorted(unresolved_a)),
        tuple(refs_b[j] for j in sorted(unresolved_b)),
        "element_assignment_limit" if unresolved_a or unresolved_b else None,
    )


def match_elements(
    base: SceneV2,
    target: SceneV2,
    *,
    base_index: int = 0,
    target_index: int = 0,
    config: ElementMatchingConfig = ElementMatchingConfig(),
) -> ElementMatchingResult:
    """Align elements within a caller-supplied scene pair."""
    if min(base_index, target_index) < 0:
        raise ValueError("Scene occurrence indices must be non-negative")
    work = ElementWork()
    before = _refs(
        base.elements, "base", SceneOccurrence(base.id, base_index), config.max_elements_per_scope
    )
    after = _refs(
        target.elements,
        "target",
        SceneOccurrence(target.id, target_index),
        config.max_elements_per_scope,
    )
    left = _prepare(base.elements, before, config, work)
    right = _prepare(target.elements, after, config, work)
    if isinstance(left, str) or isinstance(right, str):
        return _unresolved(
            before,
            after,
            left if isinstance(left, str) else str(right),
            sizes=(len(base.elements), len(target.elements)),
        )
    return _align(left, right, config, work)
