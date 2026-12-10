from __future__ import annotations

import hashlib
import json
from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, fields
from typing import Literal

from rtfs.core.identity.elements import (
    ElementMatch,
    ElementMatchingConfig,
    ElementMatchingResult,
    ElementOccurrence,
    ElementWork,
    Side,
    _align,
    _Node,
    _prepare,
    _refs,
    _unresolved,
)
from rtfs.core.identity.matching import (
    SceneMatchingResult,
    SceneOccurrence,
    match_scenes,
)
from rtfs.core.identity.normalization import normalize_scene_heading
from rtfs.core.identity.similarity import (
    DEFAULT_MATCHING_CONFIG,
    SceneMatchingConfig,
    _intersection,
)
from rtfs.core.models_v2 import ScriptDocumentV2


@dataclass(frozen=True)
class TransformationConfig:
    minimum_coverage: float = 0.65
    minimum_ordered_fraction: float = 0.85
    minimum_fragment_matches: int = 2
    minimum_distinctive_tokens: int = 4
    max_probes: int = 5_000
    max_alignment_cells: int = 150_000
    max_candidates: int = 64

    def __post_init__(self) -> None:
        for name in ("minimum_coverage", "minimum_ordered_fraction"):
            if not 0 < getattr(self, name) <= 1:
                raise ValueError(f"{name} must be in (0, 1]")
        for name in (
            "minimum_fragment_matches",
            "minimum_distinctive_tokens",
            "max_probes",
            "max_alignment_cells",
            "max_candidates",
        ):
            if type(getattr(self, name)) is not int or getattr(self, name) < 1:
                raise ValueError(f"{name} must be a positive integer")


@dataclass(frozen=True)
class SceneEvidence:
    base_digest: str
    target_digest: str
    policy_digest: str
    result: SceneMatchingResult


@dataclass(frozen=True)
class SceneElementCorrespondence:
    base: SceneOccurrence
    target: SceneOccurrence
    elements: ElementMatchingResult


@dataclass(frozen=True)
class SceneTransformationCandidate:
    kind: Literal["split", "merge"]
    base: tuple[SceneOccurrence, ...]
    target: tuple[SceneOccurrence, ...]
    anchor: tuple[SceneOccurrence, SceneOccurrence] | None
    base_coverage: float
    target_coverage: float
    ordered_fraction: float
    heading_compatibility: float
    character_compatibility: float | None
    score: float
    elements: tuple[ElementMatch, ...]
    unmatched_base: tuple[ElementOccurrence, ...]
    unmatched_target: tuple[ElementOccurrence, ...]
    uncertain_base: tuple[ElementOccurrence, ...]
    uncertain_target: tuple[ElementOccurrence, ...]


@dataclass(frozen=True)
class DocumentCorrespondenceResult:
    scene_evidence: SceneEvidence
    scene_elements: tuple[SceneElementCorrespondence, ...]
    preamble: ElementMatchingResult
    transformations: tuple[SceneTransformationCandidate, ...]
    transformation_conflicts: tuple[tuple[int, ...], ...]
    transformation_complete: bool
    work: ElementWork
    diagnostics: tuple[str, ...]

    @property
    def scenes(self) -> SceneMatchingResult:
        return self.scene_evidence.result


class _Workspace:
    def __init__(
        self, base: ScriptDocumentV2, target: ScriptDocumentV2, config: ElementMatchingConfig
    ) -> None:
        self.documents = {"base": base, "target": target}
        self.config = config
        self.work = ElementWork()
        self.nodes: dict[tuple[Side, int], tuple[_Node, ...] | str] = {}

    def prepare(self, side: Side, index: int) -> tuple[_Node, ...] | str:
        key = (side, index)
        if key not in self.nodes:
            scene = self.documents[side].scenes[index]
            occurrence = SceneOccurrence(scene.id, index)
            self.nodes[key] = _prepare(
                scene.elements,
                _refs(scene.elements, side, occurrence, self.config.max_elements_per_scope),
                self.config,
                self.work,
            )
        return self.nodes[key]

    def paired(self, base: SceneOccurrence, target: SceneOccurrence) -> ElementMatchingResult:
        left = self.prepare("base", base.index)
        right = self.prepare("target", target.index)
        if isinstance(left, str) or isinstance(right, str):
            before = self.documents["base"].scenes[base.index].elements
            after = self.documents["target"].scenes[target.index].elements
            limit = self.config.max_elements_per_scope
            return _unresolved(
                _refs(before, "base", base, limit),
                _refs(after, "target", target, limit),
                left if isinstance(left, str) else str(right),
                sizes=(len(before), len(after)),
            )
        return _align(left, right, self.config, self.work)

    def preamble(self) -> ElementMatchingResult:
        base, target = self.documents["base"].preamble, self.documents["target"].preamble
        limit = self.config.max_elements_per_scope
        refs_a, refs_b = _refs(base, "base", None, limit), _refs(target, "target", None, limit)
        left = _prepare(base, refs_a, self.config, self.work)
        right = _prepare(target, refs_b, self.config, self.work)
        if isinstance(left, str) or isinstance(right, str):
            return _unresolved(
                refs_a,
                refs_b,
                left if isinstance(left, str) else str(right),
                sizes=(len(base), len(target)),
            )
        return _align(left, right, self.config, self.work)


def _binding(
    base: ScriptDocumentV2,
    target: ScriptDocumentV2,
    config: SceneMatchingConfig,
) -> tuple[str, str, str]:
    policy = {
        field.name: getattr(config, field.name)
        for field in fields(config)
        if field.name not in ("normalization", "weights")
    }
    policy["binding_version"] = 1
    policy["weights"] = dict(config.weights._items())
    policy["normalization"] = config.normalization.profile
    policy["aliases"] = config.normalization.alias_digest

    def digest(doc: ScriptDocumentV2) -> str:
        result = hashlib.sha256()
        # Stream one parsed occurrence at a time, including IDs and parser provenance.
        for scene in doc.scenes:
            result.update(b"S")
            result.update(scene.model_dump_json(exclude={"elements"}).encode("utf-8"))
            result.update(b"\n")
            for el in scene.elements:
                result.update(b"E")
                result.update(el.model_dump_json().encode("utf-8"))
                result.update(b"\n")
        return result.hexdigest()

    return (
        digest(base),
        digest(target),
        hashlib.sha256(json.dumps(policy, sort_keys=True, allow_nan=False).encode()).hexdigest(),
    )


def _validate_scene_evidence(
    evidence: SceneEvidence,
    base: ScriptDocumentV2,
    target: ScriptDocumentV2,
) -> None:
    result = evidence.result
    for side, doc in (("base", base), ("target", target)):
        occurrences = [getattr(match, side) for match in result.matches]
        for group in result.ambiguous:
            occurrences.extend(getattr(group, side))
        occurrences.extend(getattr(result, f"unmatched_{side}"))
        occurrences.extend(getattr(result, f"unresolved_{side}"))
        if sorted(occurrences, key=lambda ref: ref.index) != [
            SceneOccurrence(scene.id, i) for i, scene in enumerate(doc.scenes)
        ]:
            raise ValueError("Scene evidence occurrences do not match supplied documents")


def _transform_inputs(
    scenes: SceneMatchingResult,
    kind: Literal["split", "merge"],
) -> Iterator[
    tuple[
        SceneOccurrence,
        tuple[SceneOccurrence, SceneOccurrence],
        tuple[SceneOccurrence, SceneOccurrence] | None,
    ]
]:
    base_free = {ref.index: ref for ref in scenes.unmatched_base}
    target_free = {ref.index: ref for ref in scenes.unmatched_target}
    for group in scenes.ambiguous:
        base_free.update((ref.index, ref) for ref in group.base)
        target_free.update((ref.index, ref) for ref in group.target)
    singles, multiples = (base_free, target_free) if kind == "split" else (target_free, base_free)
    adjacent = [
        (ref, multiples[i + 1]) for i, ref in sorted(multiples.items()) if i + 1 in multiples
    ]
    for match in scenes.matches:
        single, fragment = (
            (match.base, match.target) if kind == "split" else (match.target, match.base)
        )
        before, after = multiples.get(fragment.index - 1), multiples.get(fragment.index + 1)
        if before is not None:
            yield single, (before, fragment), (match.base, match.target)
        if after is not None:
            yield single, (fragment, after), (match.base, match.target)

    for _, single in sorted(singles.items()):
        for pair in adjacent:
            yield single, pair, None


def _ordered_count(matches: tuple[ElementMatch, ...], right: tuple[_Node, ...]) -> int:
    positions = {node.ref: index for index, node in enumerate(right)}
    tails: list[int] = []
    for match in matches:
        index = positions[match.target]
        slot = bisect_left(tails, index)
        if slot == len(tails):
            tails.append(index)
        else:
            tails[slot] = index
    return len(tails)


def _informative(node: _Node, config: TransformationConfig) -> bool:
    return node.token_count >= config.minimum_distinctive_tokens and len(node.tokens) >= 3


def _transform(
    work: _Workspace,
    kind: Literal["split", "merge"],
    single: SceneOccurrence,
    fragments: tuple[SceneOccurrence, SceneOccurrence],
    anchor: tuple[SceneOccurrence, SceneOccurrence] | None,
    config: TransformationConfig,
) -> SceneTransformationCandidate | str | None:
    bases, targets = ((single,), fragments) if kind == "split" else (fragments, (single,))
    left_lists = [work.prepare("base", scene.index) for scene in bases]
    right_lists = [work.prepare("target", scene.index) for scene in targets]
    for nodes in (*left_lists, *right_lists):
        if isinstance(nodes, str):
            return nodes
    left = tuple(node for nodes in left_lists if not isinstance(nodes, str) for node in nodes)
    right = tuple(node for nodes in right_lists if not isinstance(nodes, str) for node in nodes)
    if not left or not right:
        return None

    freq_a = Counter(node.tolerant_fingerprint for node in left)
    freq_b = Counter(node.tolerant_fingerprint for node in right)
    distinct = {key for key, count in freq_a.items() if count == freq_b[key] == 1}
    if not distinct:
        return None
    multiple_nodes = right if kind == "split" else left
    if any(
        not any(
            node.ref.scene == fragment
            and node.tolerant_fingerprint in distinct
            and _informative(node, config)
            for node in multiple_nodes
        )
        for fragment in fragments
    ):
        return None
    result = _align(
        left,
        right,
        work.config,
        work.work,
        transform=True,
        transformation_cells=config.max_alignment_cells,
    )
    if result.limit:
        return result.limit
    matches = result.matches
    cov_a, cov_b = len(matches) / len(left), len(matches) / len(right)
    if min(cov_a, cov_b) < config.minimum_coverage:
        return None
    ordered = _ordered_count(matches, right) / len(matches)
    if ordered < config.minimum_ordered_fraction:
        return None
    left_nodes, right_nodes = ({n.ref: n for n in nodes} for nodes in (left, right))
    contributions: Counter[SceneOccurrence] = Counter()
    exact_fragments = set()
    for match in matches:
        a, b = left_nodes[match.base], right_nodes[match.target]
        fragment = b.ref.scene if kind == "split" else a.ref.scene
        if fragment is not None and _informative(a, config) and _informative(b, config):
            contributions[fragment] += 1
            if (
                a.tolerant_fingerprint == b.tolerant_fingerprint
                and a.tolerant_fingerprint in distinct
            ):
                exact_fragments.add(fragment)
    if any(
        contributions[f] < config.minimum_fragment_matches or f not in exact_fragments
        for f in fragments
    ):
        return None

    a_head = [
        normalize_scene_heading(work.documents["base"].scenes[s.index].heading, profile="tolerant")
        for s in bases
    ]
    b_head = [
        normalize_scene_heading(
            work.documents["target"].scenes[s.index].heading, profile="tolerant"
        )
        for s in targets
    ]
    heading = sum(bool(a) and a == b for a in a_head for b in b_head) / (len(bases) * len(targets))
    char_a: Counter[str] = Counter()
    char_b: Counter[str] = Counter()
    for nodes, counter in ((left, char_a), (right, char_b)):
        for node in nodes:
            counter.update(node.characters)
    total = sum(char_a.values()) + sum(char_b.values())
    char = 2 * _intersection(char_a, char_b) / total if total else None
    score = 0.4 * cov_a + 0.4 * cov_b + 0.15 * ordered + 0.025 * heading + 0.025 * (char or 0.0)
    return SceneTransformationCandidate(
        kind,
        bases,
        targets,
        anchor,
        cov_a,
        cov_b,
        ordered,
        heading,
        char,
        score,
        matches,
        result.unmatched_base,
        result.unmatched_target,
        tuple(dict.fromkeys(candidate.base for candidate in result.ambiguous)),
        tuple(dict.fromkeys(candidate.target for candidate in result.ambiguous)),
    )


def _conflicts(candidates: Sequence[SceneTransformationCandidate]) -> tuple[tuple[int, ...], ...]:
    lookup: dict[tuple[str, SceneOccurrence], list[int]] = defaultdict(list)
    memberships = []
    for index, candidate in enumerate(candidates):
        refs = [("base", ref) for ref in candidate.base] + [
            ("target", ref) for ref in candidate.target
        ]
        memberships.append(refs)
        for ref in refs:
            lookup[ref].append(index)
    seen: set[int] = set()
    groups = []
    for i in range(len(candidates)):
        if i in seen:
            continue
        seen.add(i)
        component = [i]
        for candidate_index in component:
            for ref in memberships[candidate_index]:
                for other in lookup.pop(ref, ()):
                    if other not in seen:
                        component.append(other)
                        seen.add(other)
        if len(component) > 1:
            groups.append(tuple(sorted(component)))
    return tuple(groups)


def _element_limits(result: ElementMatchingResult) -> Iterator[str]:
    if result.limit:
        yield result.limit
    for match in result.matches:
        if match.nested is not None:
            yield from _element_limits(match.nested)


def analyze_correspondence(
    base: ScriptDocumentV2,
    target: ScriptDocumentV2,
    *,
    scene_config: SceneMatchingConfig = DEFAULT_MATCHING_CONFIG,
    element_config: ElementMatchingConfig | None = None,
    transformation_config: TransformationConfig = TransformationConfig(),
    scene_evidence: SceneEvidence | None = None,
) -> DocumentCorrespondenceResult:
    """Analyze scene, element, and adjacent split/merge evidence without allocating identities."""
    binding = _binding(base, target, scene_config)
    if scene_evidence is None:
        scene_evidence = SceneEvidence(*binding, match_scenes(base, target, config=scene_config))
    elif binding != (
        scene_evidence.base_digest,
        scene_evidence.target_digest,
        scene_evidence.policy_digest,
    ):
        raise ValueError("Precomputed scene evidence is incompatible with documents or policy")
    _validate_scene_evidence(scene_evidence, base, target)
    config = element_config or ElementMatchingConfig(normalization=scene_config.normalization)
    workspace = _Workspace(base, target, config)
    preamble = workspace.preamble()
    scenes = scene_evidence.result
    scene_elements = tuple(
        SceneElementCorrespondence(
            match.base, match.target, workspace.paired(match.base, match.target)
        )
        for match in scenes.matches
    )
    diagnostics = set(_element_limits(preamble))
    for match in scene_elements:
        diagnostics.update(_element_limits(match.elements))

    output: list[SceneTransformationCandidate] = []
    complete = not (scenes.unresolved_base or scenes.unresolved_target)
    for kind in ("split", "merge"):
        for single, fragments, anchor in _transform_inputs(scenes, kind):
            if workspace.work.transformation_probes >= transformation_config.max_probes:
                diagnostics.add("transformation_probe_limit")
                complete = False
                break
            workspace.work.transformation_probes += 1
            candidate = _transform(
                workspace, kind, single, fragments, anchor, transformation_config
            )
            if isinstance(candidate, str):
                diagnostics.add(candidate)
                complete = False
            elif candidate is not None:
                if len(output) == transformation_config.max_candidates:
                    diagnostics.add("transformation_output_limit")
                    complete = False
                    break
                output.append(candidate)
    return DocumentCorrespondenceResult(
        scene_evidence,
        scene_elements,
        preamble,
        tuple(output),
        _conflicts(output),
        complete,
        workspace.work,
        tuple(sorted(diagnostics)),
    )
