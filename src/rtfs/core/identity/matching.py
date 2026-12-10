from __future__ import annotations

import math
from collections import defaultdict, deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Literal

from rtfs.core.identity.assignment import Pair, _components, _maximum_weight_assignment
from rtfs.core.identity.canonical import FINGERPRINT_VERSION, fingerprint_scene_v2
from rtfs.core.identity.features import DocumentFeatures, SceneFeatures, extract_document_features
from rtfs.core.identity.normalization import NORMALIZATION_VERSION, normalize_text
from rtfs.core.identity.similarity import (
    DEFAULT_MATCHING_CONFIG,
    SceneMatchingConfig,
    SceneSimilarity,
    _score,
    _signals,
)
from rtfs.core.models_v2 import ScriptDocumentV2


@dataclass(frozen=True)
class SceneOccurrence:
    parser_scene_id: str
    index: int


@dataclass(frozen=True)
class PreparedScenes:
    tolerant: DocumentFeatures
    strict_fingerprints: tuple[str, ...]


MatchMethod = Literal["exact_content", "similarity"]


@dataclass(frozen=True)
class SceneMatchCandidate:
    base: SceneOccurrence
    target: SceneOccurrence
    method: MatchMethod
    similarity: SceneSimilarity

    @property
    def score(self) -> float:
        return self.similarity.score


@dataclass(frozen=True)
class SceneMatch:
    candidate: SceneMatchCandidate
    strict_content_changed: bool
    index_shift: int
    relative_order_changed: bool = False

    @property
    def base(self) -> SceneOccurrence:
        return self.candidate.base

    @property
    def target(self) -> SceneOccurrence:
        return self.candidate.target


@dataclass(frozen=True)
class AmbiguousSceneMatch:
    base: tuple[SceneOccurrence, ...]
    target: tuple[SceneOccurrence, ...]
    candidates: tuple[SceneMatchCandidate, ...]
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class CandidateGenerationReport:
    exact_pairs: int = 0
    posting_visits: int = 0
    omitted_fuzzy_keys: int = 0
    index_entries: int = 0
    generated_pairs: int = 0
    scored_pairs: int = 0
    retained_pairs: int = 0
    eligible_pairs: int = 0
    below_threshold_pairs: int = 0
    pruned_pairs: int = 0
    budget_exhausted: bool = False


@dataclass(frozen=True)
class AssignmentReport:
    optimal_for_retained_graph: bool
    components_solved: int = 0
    ambiguity_checks: int = 0
    objective: float = 0.0
    work_units: int = 0
    max_rows: int = 0
    max_columns: int = 0


@dataclass(frozen=True)
class SceneMatchingResult:
    matches: tuple[SceneMatch, ...]
    ambiguous: tuple[AmbiguousSceneMatch, ...]
    unmatched_base: tuple[SceneOccurrence, ...]
    unmatched_target: tuple[SceneOccurrence, ...]
    unresolved_base: tuple[SceneOccurrence, ...]
    unresolved_target: tuple[SceneOccurrence, ...]
    candidates: CandidateGenerationReport
    assignment: AssignmentReport
    diagnostics: tuple[str, ...]


def prepare_scene_matching(
    doc: ScriptDocumentV2, *, config: SceneMatchingConfig = DEFAULT_MATCHING_CONFIG
) -> PreparedScenes:
    """Prepare tolerant features and strict comparison hashes for a native v2 document."""
    if len(doc.scenes) > config.max_document_scenes:
        raise ValueError("Document exceeds max_document_scenes")
    return PreparedScenes(
        extract_document_features(doc, config=config.normalization),
        tuple(fingerprint_scene_v2(scene) for scene in doc.scenes),
    )


def _occurrences(
    doc: ScriptDocumentV2 | PreparedScenes, config: SceneMatchingConfig
) -> tuple[SceneOccurrence, ...]:
    if isinstance(doc, ScriptDocumentV2):
        return tuple(SceneOccurrence(scene.id, index) for index, scene in enumerate(doc.scenes))
    features = doc.tolerant
    if (
        features.normalization_version != NORMALIZATION_VERSION
        or features.fingerprint_version != FINGERPRINT_VERSION
        or features.config != config.normalization
    ):
        raise ValueError("Precomputed scene features have an incompatible fingerprint policy")
    if len(features.scenes) != len(doc.strict_fingerprints) or any(
        index != scene.scene_index for index, scene in enumerate(features.scenes)
    ):
        raise ValueError("Precomputed scene features have inconsistent occurrences")
    return tuple(
        SceneOccurrence(scene.parser_scene_id, index) for index, scene in enumerate(features.scenes)
    )


Index = dict[str, list[int]]


def _exact_index(scenes: tuple[SceneFeatures, ...]) -> Index:
    index: Index = defaultdict(list)
    for i, scene in enumerate(scenes):
        index[scene.content_fingerprint].append(i)
    return index


def _fuzzy_keys(scene: SceneFeatures) -> Iterable[str]:
    if scene.normalized_heading:
        yield f"heading:{scene.normalized_heading}"
    if scene.external_scene_number:
        yield f"number:{normalize_text(scene.external_scene_number, profile='tolerant')}"
    yield from (f"character:{key}" for key, _ in scene.character_frequencies if key)
    yield from (f"token:{token}" for token in dict.fromkeys(scene.lexical_tokens))


def _fuzzy_index(scenes: tuple[SceneFeatures, ...], entry_limit: int) -> tuple[Index, int, bool]:
    index: Index = defaultdict(list)
    entries = 0
    for i, scene in enumerate(scenes):
        for key in _fuzzy_keys(scene):
            if entries == entry_limit:
                return index, entries, True
            index[key].append(i)
            entries += 1
    return index, entries, False


def _discover(
    base: tuple[SceneFeatures, ...],
    target: tuple[SceneFeatures, ...],
    base_exact: Index,
    target_exact: Index,
    config: SceneMatchingConfig,
) -> tuple[
    dict[Pair, None], CandidateGenerationReport, list[tuple[list[int], list[int]]], str | None
]:
    pairs: dict[Pair, None] = {}
    visits = 0

    def add_pairs(left: list[int], right: list[int]) -> str | None:
        nonlocal visits
        for i in left:
            for j in right:
                if visits >= config.max_posting_visits:
                    return "posting_visit_limit"
                visits += 1
                pair = (i, j)
                if pair not in pairs:
                    if len(pairs) == config.max_pair_evaluations:
                        return "pair_evaluation_limit"
                    pairs[pair] = None
        return None

    limit = None
    for key in sorted(base_exact.keys() & target_exact.keys()):
        limit = add_pairs(base_exact[key], target_exact[key])
        if limit:
            break
    exact_pairs = len(pairs)
    omitted = entries = 0
    omitted_tokens: list[tuple[list[int], list[int]]] = []
    if limit is None:
        before, used, overflow = _fuzzy_index(base, config.max_index_entries)
        entries = used
        if not overflow:
            after, used, overflow = _fuzzy_index(target, config.max_index_entries - entries)
            entries += used
        if overflow:
            limit = "index_entry_limit"
        else:
            for key in sorted(before.keys() & after.keys()):
                left, right = before[key], after[key]
                if max(len(left), len(right)) > config.max_fuzzy_posting_size:
                    omitted += 1
                    if key.startswith("token:"):
                        omitted_tokens.append((left, right))
                    continue
                limit = add_pairs(left, right)
                if limit:
                    break
    return (
        pairs,
        CandidateGenerationReport(
            exact_pairs=exact_pairs,
            posting_visits=visits,
            omitted_fuzzy_keys=omitted,
            index_entries=entries,
            generated_pairs=len(pairs),
            budget_exhausted=limit is not None,
        ),
        omitted_tokens,
        limit,
    )


def _context(scenes: tuple[SceneFeatures, ...], index: int, anchors: set[str]) -> list[str]:
    return [
        f"{direction}:{scenes[neighbor].content_fingerprint}"
        for direction, neighbor in (("before", index - 1), ("after", index + 1))
        if 0 <= neighbor < len(scenes) and scenes[neighbor].content_fingerprint in anchors
    ]


def _score_pairs(
    base: tuple[SceneFeatures, ...],
    target: tuple[SceneFeatures, ...],
    occurrences: tuple[tuple[SceneOccurrence, ...], tuple[SceneOccurrence, ...]],
    pairs: Iterable[Pair],
    anchors: set[str],
    config: SceneMatchingConfig,
) -> dict[Pair, SceneMatchCandidate]:
    before = [_signals(scene, _context(base, i, anchors)) for i, scene in enumerate(base)]
    after = [_signals(scene, _context(target, j, anchors)) for j, scene in enumerate(target)]
    return {
        (i, j): SceneMatchCandidate(
            occurrences[0][i],
            occurrences[1][j],
            "exact_content"
            if base[i].content_fingerprint == target[j].content_fingerprint
            else "similarity",
            _score(before[i], after[j], config),
        )
        for i, j in pairs
    }


def _above_threshold(candidate: SceneMatchCandidate, config: SceneMatchingConfig) -> bool:
    return candidate.score > 0 and candidate.score >= config.minimum_score


def _retain(
    candidates: Mapping[Pair, SceneMatchCandidate], config: SceneMatchingConfig
) -> tuple[dict[Pair, SceneMatchCandidate], list[Pair]]:
    base: dict[int, int] = defaultdict(int)
    target: dict[int, int] = defaultdict(int)
    retained: dict[Pair, SceneMatchCandidate] = {}
    pruned: list[Pair] = []
    for pair, candidate in sorted(candidates.items(), key=lambda item: (-item[1].score, item[0])):
        i, j = pair
        if (
            base[i] == config.max_candidates_per_scene
            or target[j] == config.max_candidates_per_scene
        ):
            pruned.append(pair)
            continue
        retained[pair] = candidate
        base[i] += 1
        target[j] += 1
    return retained, pruned


def _expand_unresolved(edges: Iterable[Pair], left: set[int], right: set[int]) -> None:
    base: dict[int, list[int]] = defaultdict(list)
    target: dict[int, list[int]] = defaultdict(list)
    for i, j in edges:
        base[i].append(j)
        target[j].append(i)
    queue = deque((True, i) for i in sorted(left))
    queue.extend((False, j) for j in sorted(right))
    while queue:
        is_base, index = queue.popleft()
        neighbors, opposite = (base[index], right) if is_base else (target[index], left)
        for neighbor in neighbors:
            if neighbor not in opposite:
                opposite.add(neighbor)
                queue.append((not is_base, neighbor))


@dataclass
class _Assignment:
    selected: set[Pair]
    unstable: set[Pair]
    unresolved_base: set[int]
    unresolved_target: set[int]
    report: AssignmentReport


def _solve(weights: Mapping[Pair, float], config: SceneMatchingConfig) -> _Assignment:
    selected: set[Pair] = set()
    unstable: set[Pair] = set()
    unresolved_base: set[int] = set()
    unresolved_target: set[int] = set()
    work = checks = components = max_rows = max_columns = 0
    for base, target in _components(weights):
        rows = min(len(base), len(target))
        columns = len(base) + len(target)
        solve_cost = rows * rows * columns
        # Reserve one pass per possible selected edge to certify ambiguity or abstain.
        if work + solve_cost * (1 + rows) > config.max_assignment_work:
            unresolved_base.update(base)
            unresolved_target.update(target)
            continue
        max_rows, max_columns = max(max_rows, rows), max(max_columns, columns)
        best = set(_maximum_weight_assignment(base, target, weights))
        objective = math.fsum(weights[pair] for pair in sorted(best))
        for pair in sorted(best):
            alternative = set(_maximum_weight_assignment(base, target, weights, excluded=pair))
            alternative_score = math.fsum(weights[edge] for edge in sorted(alternative))
            if objective - alternative_score <= config.ambiguity_margin + 1e-12:
                unstable.update(best ^ alternative)
        selected.update(best)
        checks += len(best)
        work += solve_cost * (1 + len(best))
        components += 1
    return _Assignment(
        selected,
        unstable,
        unresolved_base,
        unresolved_target,
        AssignmentReport(
            optimal_for_retained_graph=not unresolved_base,
            components_solved=components,
            ambiguity_checks=checks,
            objective=math.fsum(weights[pair] for pair in sorted(selected)),
            work_units=work,
            max_rows=max_rows,
            max_columns=max_columns,
        ),
    )


def _relative_order(matches: list[SceneMatch]) -> tuple[SceneMatch, ...]:
    highest = -1
    inversion: set[int] = set()
    for match in matches:
        index = match.target.index
        if index < highest:
            inversion.add(index)
        highest = max(highest, index)
    lowest = highest + 1
    for match in reversed(matches):
        index = match.target.index
        if index > lowest:
            inversion.add(index)
        lowest = min(lowest, index)
    return tuple(
        replace(match, relative_order_changed=match.target.index in inversion) for match in matches
    )


def _abstentions(
    candidates: Mapping[Pair, SceneMatchCandidate],
    occurrences: tuple[tuple[SceneOccurrence, ...], tuple[SceneOccurrence, ...]],
    rejected: Mapping[Pair, str],
    confirmed: set[Pair],
    unresolved_base: set[int],
    unresolved_target: set[int],
) -> tuple[AmbiguousSceneMatch, ...]:
    free_base = unresolved_base | {i for i, _ in confirmed}
    free_target = unresolved_target | {j for _, j in confirmed}
    remaining = {
        (i, j): candidate
        for (i, j), candidate in candidates.items()
        if i not in free_base and j not in free_target
    }
    grouped: dict[int, list[Pair]] = defaultdict(list)
    for i, j in remaining:
        grouped[i].append((i, j))
    groups = []
    for base, target in _components(remaining):
        pairs = sorted(pair for i in base for pair in grouped[i])
        groups.append(
            AmbiguousSceneMatch(
                tuple(occurrences[0][i] for i in base),
                tuple(occurrences[1][j] for j in target),
                tuple(remaining[pair] for pair in pairs),
                tuple(sorted({rejected.get(pair, "competing_candidates") for pair in pairs})),
            )
        )
    return tuple(groups)


def _omitted_uncertainty(
    omitted: list[tuple[list[int], list[int]]],
    pairs: Mapping[Pair, None],
    confirmed_base: set[int],
    confirmed_target: set[int],
    visit_budget: int,
) -> tuple[set[int], set[int], int]:
    left: set[int] = set()
    right: set[int] = set()
    visited_postings: set[tuple[tuple[int, ...], tuple[int, ...]]] = set()
    visits = 0
    for base, target in omitted:
        free_base = tuple(i for i in base if i not in confirmed_base)
        free_target = tuple(j for j in target if j not in confirmed_target)
        if not free_base or not free_target:
            continue
        posting = (free_base, free_target)
        if posting in visited_postings:
            continue
        visited_postings.add(posting)
        size = len(free_base) * len(free_target)
        if size <= min(len(pairs), visit_budget - visits):
            checked = 0
            for i in free_base:
                for j in free_target:
                    visits += 1
                    if (i, j) in pairs:
                        checked += 1
            if checked == size:
                continue
        left.update(free_base)
        right.update(free_target)
    return left, right, visits


def _aborted(
    occurrences: tuple[tuple[SceneOccurrence, ...], tuple[SceneOccurrence, ...]],
    reason: str,
    report: CandidateGenerationReport = CandidateGenerationReport(budget_exhausted=True),
) -> SceneMatchingResult:
    return SceneMatchingResult(
        (), (), (), (), *occurrences, report, AssignmentReport(False), (reason,)
    )


def match_scenes(
    base: ScriptDocumentV2 | PreparedScenes,
    target: ScriptDocumentV2 | PreparedScenes,
    *,
    config: SceneMatchingConfig = DEFAULT_MATCHING_CONFIG,
) -> SceneMatchingResult:
    """Propose one-to-one native v2 scene correspondences and abstain when uncertain."""
    occurrences = (_occurrences(base, config), _occurrences(target, config))
    if not all(occurrences):
        return SceneMatchingResult(
            (), (), *occurrences, (), (), CandidateGenerationReport(), AssignmentReport(True), ()
        )
    if max(map(len, occurrences)) > config.max_document_scenes:
        return _aborted(occurrences, "document_scene_limit")
    before = (
        base if isinstance(base, PreparedScenes) else prepare_scene_matching(base, config=config)
    )
    after = (
        target
        if isinstance(target, PreparedScenes)
        else prepare_scene_matching(target, config=config)
    )
    left, right = before.tolerant.scenes, after.tolerant.scenes
    if any(
        scene.text_length
        + len(scene.normalized_heading)
        + len(scene.external_scene_number or "")
        + sum(len(key) for key, _ in scene.character_frequencies)
        > config.max_evidence_chars_per_scene
        for scenes in (left, right)
        for scene in scenes
    ):
        return _aborted(occurrences, "scene_evidence_limit")

    left_index, right_index = _exact_index(left), _exact_index(right)
    anchors = {
        key
        for key, indices in left_index.items()
        if len(indices) == len(right_index.get(key, ())) == 1
        and len(left[indices[0]].lexical_tokens) >= config.minimum_shared_tokens
    }
    pairs, report, omitted_tokens, limit = _discover(left, right, left_index, right_index, config)
    if limit:
        return _aborted(occurrences, limit, report)
    scored = _score_pairs(left, right, occurrences, pairs, anchors, config)
    credible = {
        pair: candidate
        for pair, candidate in scored.items()
        if _above_threshold(candidate, config) or candidate.method == "exact_content"
    }
    retained, pruned = _retain(credible, config)
    unresolved_base = {i for i, _ in pruned}
    unresolved_target = {j for _, j in pruned}
    _expand_unresolved(credible, unresolved_base, unresolved_target)

    eligible = {
        (i, j): candidate.score
        for (i, j), candidate in retained.items()
        if i not in unresolved_base
        and j not in unresolved_target
        and candidate.similarity.sufficient_evidence
        and _above_threshold(candidate, config)
    }
    assignment = _solve(eligible, config)
    unresolved_base.update(assignment.unresolved_base)
    unresolved_target.update(assignment.unresolved_target)
    _expand_unresolved(credible, unresolved_base, unresolved_target)

    unstable_base = {i for i, _ in assignment.unstable}
    unstable_target = {j for _, j in assignment.unstable}
    accepted: set[Pair] = set()
    rejected = {
        pair: "insufficient_evidence"
        for pair, candidate in retained.items()
        if not candidate.similarity.sufficient_evidence
    }
    for i, j in sorted(assignment.selected):
        if i in unresolved_base or j in unresolved_target:
            continue
        candidate = retained[i, j]
        duplicate = (
            len(left_index[left[i].content_fingerprint]) > 1
            or len(right_index[right[j].content_fingerprint]) > 1
        )
        context = next(
            feature for feature in candidate.similarity.features if feature.name == "context"
        )
        if i in unstable_base or j in unstable_target:
            rejected[i, j] = "alternate_assignment"
        elif duplicate and not (context.score and context.effective_weight):
            rejected[i, j] = "duplicate_without_context"
        else:
            accepted.add((i, j))
    covered_base = {i for i, _ in accepted}
    covered_target = {j for _, j in accepted}
    omitted_base, omitted_target, coverage_visits = _omitted_uncertainty(
        omitted_tokens,
        pairs,
        covered_base,
        covered_target,
        config.max_posting_visits - report.posting_visits,
    )
    posting_limited = bool(omitted_base)
    if posting_limited:
        unresolved_base.update(omitted_base)
        unresolved_target.update(omitted_target)
        _expand_unresolved(
            (
                pair
                for pair in credible
                if pair[0] not in covered_base and pair[1] not in covered_target
            ),
            unresolved_base,
            unresolved_target,
        )
    ambiguous = _abstentions(
        retained, occurrences, rejected, accepted, unresolved_base, unresolved_target
    )
    resolved_base = unresolved_base | {i for i, _ in accepted}
    resolved_base.update(scene.index for group in ambiguous for scene in group.base)
    resolved_target = unresolved_target | {j for _, j in accepted}
    resolved_target.update(scene.index for group in ambiguous for scene in group.target)

    matches = _relative_order(
        [
            SceneMatch(
                retained[i, j], before.strict_fingerprints[i] != after.strict_fingerprints[j], j - i
            )
            for i, j in sorted(accepted)
        ]
    )
    diagnostics = []
    if pruned:
        diagnostics.append("candidate_degree_limit")
    if assignment.unresolved_base:
        diagnostics.append("assignment_work_limit")
    if posting_limited:
        diagnostics.append("fuzzy_posting_limit")
    return SceneMatchingResult(
        matches,
        ambiguous,
        tuple(scene for scene in occurrences[0] if scene.index not in resolved_base),
        tuple(scene for scene in occurrences[1] if scene.index not in resolved_target),
        tuple(occurrences[0][i] for i in sorted(unresolved_base)),
        tuple(occurrences[1][j] for j in sorted(unresolved_target)),
        replace(
            report,
            posting_visits=report.posting_visits + coverage_visits,
            scored_pairs=len(scored),
            retained_pairs=len(retained),
            eligible_pairs=len(eligible),
            below_threshold_pairs=sum(not _above_threshold(c, config) for c in scored.values()),
            pruned_pairs=len(pruned),
            budget_exhausted=bool(pruned) or posting_limited,
        ),
        assignment.report,
        tuple(diagnostics),
    )
