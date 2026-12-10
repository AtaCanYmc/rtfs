"""Offline identity corpus execution and regression reporting."""

from __future__ import annotations

import hashlib
import platform
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import fields, is_dataclass, replace
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, Protocol

from pydantic import TypeAdapter

from rtfs.benchmark.identity_metrics import aggregate_identity_metrics, measure_correspondences
from rtfs.benchmark.identity_models import (
    Artifact,
    Category,
    ExpectedOutcome,
    ExpectedTransformation,
    FixtureDocument,
    FixtureDocuments,
    IdentityBenchmarkCase,
    IdentityBenchmarkComparison,
    IdentityBenchmarkReport,
    IdentityCaseResult,
    IdentityManifest,
    IdentityMetric,
    IdentityStep,
    IdentityStepResult,
    NodeStatus,
    Pair,
    PathRef,
    Split,
)
from rtfs.core.identity.snapshot import DEFAULT_LIMITS, _check_json, _seal
from rtfs.core.models import RawScript, ScriptMetadata
from rtfs.core.models_v2 import (
    DialogueV2,
    DualDialogueGroup,
    ParseResult,
    SceneElementV2,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
    validate_ast_v2,
)
from rtfs.identity import (
    FINGERPRINT_VERSION,
    IDENTITY_POLICY_VERSION,
    NORMALIZATION_VERSION,
    DocumentCorrespondenceResult,
    ElementMatchingConfig,
    ElementMatchingResult,
    ElementOccurrence,
    IdentityDecision,
    IdentityEngine,
    IdentityOccurrence,
    IdentitySnapshot,
    LineageConfig,
    LineageUpdateResult,
    NormalizationConfig,
    SceneMatchingConfig,
    dump_identity_snapshot,
    load_identity_snapshot,
)

CATEGORIES: tuple[Category, ...] = (
    "scene",
    "element",
    "segment",
    "turn",
    "preamble",
    "split",
    "merge",
    "identity",
    "parents",
)
TARGETS: dict[Category, tuple[float, float]] = {
    "scene": (0.98, 0.90),
    "element": (0.98, 0.90),
    "identity": (0.99, 0.90),
}
INTEGRITY = (
    "false_inheritance",
    "incorrect_allocation",
    "duplicate_active_ids",
    "deleted_id_reuse",
    "branch_collision",
    "invalid_parent",
    "incorrect_tombstone",
    "incorrect_lineage_edge",
    "stale_snapshot_accepted",
    "invalid_decision_accepted",
    "invalid_history_accepted",
    "corrupt_snapshot_accepted",
    "partial_publication",
    "serialization_failure",
    "replay_failure",
)

NodeKinds = dict[PathRef, Category]
States = dict[PathRef, NodeStatus]


def _read(path: Path, limit: int = 16 * 1024 * 1024) -> bytes:
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"Identity corpus artifact exceeds byte limit: {path}")
    _check_json(raw, DEFAULT_LIMITS)
    return raw


def _artifact(root: Path, entry: Artifact) -> bytes:
    path = (root / entry.file).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"Identity corpus artifact escapes manifest directory: {entry.file}")
    data = _read(path)
    if hashlib.sha256(data).hexdigest() != entry.sha256:
        raise ValueError(f"Identity corpus checksum mismatch: {entry.file}")
    return data


class _NativeParser(Protocol):
    def parse_v2(self, raw: RawScript) -> ParseResult: ...


def _fixture_document(
    name: str, spec: FixtureDocument, catalog: FixtureDocuments
) -> ScriptDocumentV2:
    if spec.format != "ast":
        from rtfs.parsers.fdx_v2 import FdxParserV2
        from rtfs.parsers.fountain_v2 import FountainParserV2
        from rtfs.parsers.html_v2 import HtmlScreenplayParserV2
        from rtfs.parsers.transcript_v2 import TranscriptParserV2

        assert spec.text is not None
        parsers: dict[str, _NativeParser] = {
            "fountain": FountainParserV2(),
            "fdx": FdxParserV2(),
            "html": HtmlScreenplayParserV2(),
            "text": TranscriptParserV2(),
        }
        result = parsers[spec.format].parse_v2(
            RawScript(
                content=spec.text,
                content_type=spec.format,
                metadata=ScriptMetadata(
                    title=spec.title,
                    source="identity-corpus",
                    url=f"fixture:{name}",
                    format="transcript" if spec.format == "text" else "screenplay",
                ),
            )
        )
        if not result.native_v2:
            raise ValueError(f"Fixture {name} did not parse natively")
        return result.document

    def item(element: SceneElementV2, parser_id: str) -> SceneElementV2:
        update: dict[str, object] = {"id": parser_id}
        if isinstance(element, DualDialogueGroup):
            update["turns"] = [
                turn.model_copy(update={"id": f"{parser_id}-{i}"})
                for i, turn in enumerate(element.turns)
            ]
        return element.model_copy(update=update)

    scenes = []
    for i, key in enumerate(spec.scenes):
        if key not in catalog.scenes:
            raise ValueError(f"Unknown fixture scene {key!r} in {name}")
        scene = catalog.scenes[key]
        scenes.append(
            SceneV2(
                id=f"{name}-s{i}",
                scene_number=i + 1,
                heading=scene.heading,
                external_scene_number=scene.external_scene_number,
                elements=[item(el, f"{name}-s{i}-e{j}") for j, el in enumerate(scene.elements)],
            )
        )
    return ScriptDocumentV2(
        metadata=ScriptMetadataV2(
            title=spec.title, source="identity-corpus", url=f"fixture:{name}"
        ),
        scenes=scenes,
        preamble=[item(el, f"{name}-p{i}") for i, el in enumerate(spec.preamble)],
    )


def _fixture_layout(document: ScriptDocumentV2) -> dict[PathRef, tuple[Category, str]]:
    found: dict[PathRef, tuple[Category, str]] = {}

    def element(ref: PathRef, node: SceneElementV2, category: Category) -> None:
        found[ref] = (category, node.type)
        if isinstance(node, DualDialogueGroup):
            for i, turn in enumerate(node.turns):
                element((*ref, i), turn, "turn")
        if isinstance(node, DialogueV2):
            segment_kinds = (
                [segment.kind for segment in node.segments]
                if node.segments
                else ["parenthetical"] * len(node.parentheticals) + ["line"] * len(node.lines)
            )
            for i, kind in enumerate(segment_kinds):
                found[(*ref, i)] = ("segment", kind)

    for i, node in enumerate(document.preamble):
        element((None, i), node, "preamble")
    for i, scene in enumerate(document.scenes):
        found[(i,)] = ("scene", "scene")
        for j, node in enumerate(scene.elements):
            element((i, j), node, "element")
    return found


def occurrence_categories(document: ScriptDocumentV2) -> NodeKinds:
    """Resolve independent oracle paths against AST structure and kinds."""
    return {path: kind for path, (kind, _) in _fixture_layout(document).items()}


def _parent(ref: PathRef) -> PathRef | None:
    return ref[:-1] if len(ref) > 1 and not (ref[0] is None and len(ref) == 2) else None


def _checked_paths(
    paths: Iterable[PathRef], known: Mapping[PathRef, object], label: str
) -> set[PathRef]:
    found = set()
    for path in paths:
        if path not in known or path in found:
            raise ValueError(f"Invalid occurrence or duplicate in {label}: {path}")
        found.add(path)
    return found


def _check_expected(
    step: IdentityStep,
    left: Mapping[PathRef, object],
    right: Mapping[PathRef, object],
) -> None:
    outcome = step.expected
    for name, pairs in (("matches", outcome.matches), ("inherit", outcome.inherit)):
        _checked_paths((a for a, _ in pairs), left, name)
        _checked_paths((b for _, b in pairs), right, name)
        if any(left[a] != right[b] for a, b in pairs):
            raise ValueError(f"Expected {name} links unlike node kinds")
        known_pairs = set(pairs)
        for a, b in pairs:
            pa, pb = _parent(a), _parent(b)
            if pa is None and pb is None:
                continue
            if pa is not None and pb is not None and (pa, pb) in known_pairs:
                continue
            if (
                name == "inherit"
                and len(a) == len(b) == 2
                and any(
                    d.action == "accept_transformation"
                    and a[0] in d.candidate.base
                    and b[0] in d.candidate.target
                    for d in step.decisions
                )
            ):
                continue
            raise ValueError(f"Expected {name} links children without eligible parents")

    for i, (scope, known) in enumerate((("base", left), ("target", right))):
        states = [
            set(p[i] for p in outcome.matches),
            _checked_paths(getattr(outcome.ambiguous, scope), known, "ambiguity"),
            _checked_paths(getattr(outcome.unresolved, scope), known, "unresolved"),
        ]
        if sum(map(len, states)) != len(set.union(*states)):
            raise ValueError("Expected correspondence states overlap")
    old = _checked_paths(outcome.deleted, left, "deletion")
    new = _checked_paths(outcome.new, right, "allocation")
    inherited_base = {a for a, _ in outcome.inherit}
    inherited_target = {b for _, b in outcome.inherit}
    if outcome.finalized:
        if (
            old & inherited_base
            or new & inherited_target
            or old | inherited_base != left.keys()
            or new | inherited_target != right.keys()
        ):
            raise ValueError(
                "Finalized expected allocation and deletion labels must cover all nodes"
            )
    elif old or new or outcome.inherit:
        raise ValueError("Pending expected revisions cannot publish identities")
    if len(set(outcome.transformations)) != len(outcome.transformations):
        raise ValueError("Duplicate expected transformation")
    for transform in outcome.transformations:
        _checked_paths(((i,) for i in transform.base), left, "transformation base")
        _checked_paths(((i,) for i in transform.target), right, "transformation target")
    grouping: set[ExpectedTransformation] = set()
    for group in outcome.conflicts:
        members = set(group)
        if (
            len(members) != len(group)
            or len(group) < 2
            or grouping & members
            or members - set(outcome.transformations)
        ):
            raise ValueError("Invalid expected transformation conflict group")
        grouping.update(members)
    used_a: set[int] = set()
    used_b: set[int] = set()
    decisions = set()
    for decision in step.decisions:
        candidate = decision.candidate
        if candidate not in outcome.transformations or candidate in decisions:
            raise ValueError("Invalid or duplicate expected transformation decision")
        decisions.add(candidate)
        if decision.action != "accept_transformation":
            continue
        if used_a.intersection(candidate.base) or used_b.intersection(candidate.target):
            raise ValueError("Conflicting expected transformation decisions")
        used_a.update(candidate.base)
        used_b.update(candidate.target)
        selected = decision.continuation
        wanted = (
            None
            if selected is None
            else (
                ((candidate.base[0],), (selected,))
                if candidate.kind == "split"
                else ((selected,), (candidate.target[0],))
            )
        )
        if outcome.finalized:
            left_scene_pairs = {
                (a, b)
                for a, b in outcome.inherit
                if len(a) == len(b) == 1 and (a[0] in candidate.base or b[0] in candidate.target)
            }
            if left_scene_pairs != ({wanted} if wanted else set()):
                raise ValueError("Expected transformation continuation conflicts with inheritance")


def load_identity_corpus(
    path: Path,
) -> tuple[IdentityManifest, str, dict[str, ScriptDocumentV2], tuple[IdentityBenchmarkCase, ...]]:
    root = path.resolve().parent
    raw = _read(path)
    manifest = IdentityManifest.model_validate_json(raw)
    catalog = FixtureDocuments.model_validate_json(_artifact(root, manifest.documents))
    typed: TypeAdapter[tuple[IdentityBenchmarkCase, ...]] = TypeAdapter(
        tuple[IdentityBenchmarkCase, ...]
    )
    cases = typed.validate_json(_artifact(root, manifest.ground_truth), strict=True)
    if not cases or len({case.id for case in cases}) != len(cases):
        raise ValueError("Empty identity corpus or duplicate case identifiers")
    documents = {
        name: _fixture_document(name, fixture, catalog)
        for name, fixture in catalog.documents.items()
    }
    for name, doc in documents.items():
        if errors := validate_ast_v2(doc):
            raise ValueError(f"Invalid fixture AST {name}: {errors[0]}")
    categories = {name: _fixture_layout(doc) for name, doc in documents.items()}
    for case in cases:
        if case.root not in documents:
            raise ValueError(f"Unknown root document in {case.id}")
        known = {"root": case.root}
        used = {"root"}
        for step in case.steps:
            if step.revision in used or step.parent not in known or step.document not in documents:
                raise ValueError(f"Invalid revision relationship in {case.id}/{step.revision}")
            try:
                _check_expected(step, categories[known[step.parent]], categories[step.document])
            except ValueError as exc:
                raise ValueError(f"{case.id}/{step.revision}: {exc}") from exc
            used.add(step.revision)
            if step.expected.finalized:
                known[step.revision] = step.document
    return manifest, hashlib.sha256(raw).hexdigest(), documents, cases


def _node(ref: ElementOccurrence | IdentityOccurrence) -> PathRef:
    scene = (
        ref.scene_index
        if isinstance(ref, IdentityOccurrence)
        else (ref.scene.index if ref.scene is not None else None)
    )
    return (scene, *ref.path)


def _transformations(result: DocumentCorrespondenceResult) -> tuple[ExpectedTransformation, ...]:
    return tuple(
        ExpectedTransformation(
            kind=c.kind,
            base=tuple(ref.index for ref in c.base),
            target=tuple(ref.index for ref in c.target),
        )
        for c in result.transformations
    )


def _observe(
    result: DocumentCorrespondenceResult,
    left: NodeKinds,
    right: NodeKinds,
) -> tuple[set[Pair], States, States]:
    pairs: set[Pair] = set()
    before: States = {}
    after: States = {}

    def match(a: PathRef, b: PathRef) -> None:
        pairs.add((a, b))
        before[a] = after[b] = "matched"

    def elements(scope: ElementMatchingResult) -> None:
        for item in scope.matches:
            match(_node(item.base), _node(item.target))
            if item.nested is not None:
                elements(item.nested)
        for amb in scope.ambiguous:
            before[_node(amb.base)] = after[_node(amb.target)] = "ambiguous"
        for states, status, occurrences in (
            (before, "unmatched", scope.unmatched_base),
            (after, "unmatched", scope.unmatched_target),
            (before, "unresolved", scope.unresolved_base),
            (after, "unresolved", scope.unresolved_target),
        ):
            for occurrence in occurrences:
                states[_node(occurrence)] = "unmatched" if status == "unmatched" else "unresolved"

    scenes = result.scenes
    for scene in scenes.matches:
        match((scene.base.index,), (scene.target.index,))
    for group in scenes.ambiguous:
        before.update({(r.index,): "ambiguous" for r in group.base})
        after.update({(r.index,): "ambiguous" for r in group.target})
    before.update({(r.index,): "unmatched" for r in scenes.unmatched_base})
    after.update({(r.index,): "unmatched" for r in scenes.unmatched_target})
    before.update({(r.index,): "unresolved" for r in scenes.unresolved_base})
    after.update({(r.index,): "unresolved" for r in scenes.unresolved_target})
    elements(result.preamble)
    for paired in result.scene_elements:
        elements(paired.elements)
    for nodes, states in ((left, before), (right, after)):
        for path in nodes:
            if path not in states:
                outer = states.get(path[:-1])
                states[path] = outer if outer in ("ambiguous", "unmatched") else "unresolved"
    return pairs, before, after


def _correspondence_metrics(
    expected: ExpectedOutcome,
    result: DocumentCorrespondenceResult,
    left: NodeKinds,
    right: NodeKinds,
) -> tuple[dict[Category, IdentityMetric], list[str]]:
    pairs, before, after = _observe(result, left, right)
    scores: dict[Category, IdentityMetric] = {}
    failures = []
    if before.keys() - left.keys() or after.keys() - right.keys():
        failures.append("Correspondence referenced a foreign occurrence")
    for category in CATEGORIES[:5]:
        gold = {pair for pair in expected.matches if left[pair[0]] == category}
        predicted = {
            pair for pair in pairs if left.get(pair[0], right.get(pair[1], "element")) == category
        }
        states = [
            state
            for nodes, observed in ((left, before), (right, after))
            for path, state in observed.items()
            if nodes.get(path) == category
        ]
        score = measure_correspondences(
            gold,
            predicted,
            occurrences=len(states),
            covered=states.count("matched"),
            ambiguous=states.count("ambiguous"),
            unresolved=states.count("unresolved"),
        )
        scores[category] = score
        if score.fp or score.fn:
            failures.append(
                f"{category}: missing {sorted(gold - predicted, key=repr)!r}, "
                f"unexpected {sorted(predicted - gold, key=repr)!r}"
            )
    for side, observed in (("base", before), ("target", after)):
        for status in ("ambiguous", "unresolved"):
            gold_states = set(getattr(getattr(expected, status), side))
            got = {p for p, mark in observed.items() if mark == status}
            if gold_states != got:
                failures.append(
                    f"{side} {status}: missing {sorted(gold_states - got, key=repr)!r}, "
                    f"unexpected {sorted(got - gold_states, key=repr)!r}"
                )
    transformations = _transformations(result)
    for kind in ("split", "merge"):
        gold_trans = {x for x in expected.transformations if x.kind == kind}
        actual_trans = {x for x in transformations if x.kind == kind}
        metrics = measure_correspondences(gold_trans, actual_trans)
        scores[kind] = metrics
        if metrics.fp or metrics.fn:
            failures.append(
                f"{kind}: missing {sorted(gold_trans - actual_trans, key=repr)!r}, "
                f"unexpected {sorted(actual_trans - gold_trans, key=repr)!r}"
            )
    conflicts = {
        frozenset(transformations[i] for i in group) for group in result.transformation_conflicts
    }
    if conflicts != {frozenset(group) for group in expected.conflicts}:
        failures.append("Transformation conflict groups differ")
    return scores, failures


def score_identity_update(
    prior: IdentitySnapshot,
    update: LineageUpdateResult,
    expected: ExpectedOutcome,
    right: NodeKinds,
) -> tuple[dict[Category, IdentityMetric], Counter[str], Counter[str], list[str]]:
    """Read actual active maps, not the engine's claimed inheritance counts."""
    failures: list[str] = []
    checks: Counter[str] = Counter()
    violations: Counter[str] = Counter()
    snapshot = update.snapshot
    previous = {b.logical_id: _node(b.occurrence) for b in prior.bindings}
    past_ids = {item.logical_id for item in prior.allocations}
    old_tombstones = {item.logical_id for item in prior.tombstones}
    active = {b.logical_id: _node(b.occurrence) for b in snapshot.bindings} if snapshot else {}
    inherited = {(previous[k], loc) for k, loc in active.items() if k in previous}
    identity = measure_correspondences(
        expected.inherit,
        inherited,
        occurrences=len(right) if expected.finalized else 0,
        covered=len({loc for _, loc in inherited} & right.keys()) if expected.finalized else 0,
    )
    checks["false_inheritance"] = len(inherited)
    advertised = {(_node(item.base), _node(item.target)) for item in update.inherited}
    violations["false_inheritance"] = len((inherited | advertised) - set(expected.inherit))
    if advertised != inherited:
        failures.append("Reported inheritance differs from active identity mappings")
    if identity.fn or identity.fp:
        failures.append(
            f"Identity pairs: missing {sorted(set(expected.inherit) - inherited, key=repr)!r}, "
            f"unexpected {sorted(inherited - set(expected.inherit), key=repr)!r}"
        )
    if bool(snapshot) != expected.finalized:
        failures.append(f"Revision finalized: expected {expected.finalized}, got {bool(snapshot)}")
    checks["partial_publication"] = int(not expected.finalized or snapshot is None)
    if (not expected.finalized or snapshot is None) and (
        snapshot or update.inherited or update.allocated or update.deleted or update.relationships
    ):
        violations["partial_publication"] = 1

    parents: set[tuple[PathRef, PathRef | None]] = set()
    expected_parents = {(ref, _parent(ref)) for ref in right} if expected.finalized else set()
    if snapshot is not None:
        checks["duplicate_active_ids"] = checks["deleted_id_reuse"] = len(snapshot.bindings)
        violations["duplicate_active_ids"] = len(snapshot.bindings) - len(active)
        violations["deleted_id_reuse"] = len(active.keys() & old_tombstones)
        new = {loc for key, loc in active.items() if key not in past_ids}
        checks["incorrect_allocation"] = len(new | set(expected.new))
        newly_active = {key for key in active if key not in past_ids}
        declared = {item.logical_id for item in update.allocated}
        revision_allocations = {
            item.logical_id
            for item in snapshot.allocations
            if item.revision_id == snapshot.revision_id
        }
        violations["incorrect_allocation"] = len(new ^ set(expected.new)) + len(
            (declared ^ newly_active) | (revision_allocations ^ newly_active)
        )
        tombstones = {
            (_node(item.occurrence), item.logical_id)
            for item in snapshot.tombstones
            if item.deletion_revision_id == snapshot.revision_id
        }
        expected_tombstones = {
            (loc, key) for key, loc in previous.items() if loc in expected.deleted
        }
        checks["incorrect_tombstone"] = len(tombstones | expected_tombstones)
        violations["incorrect_tombstone"] = len(tombstones ^ expected_tombstones)
        for binding in snapshot.bindings:
            parent_id = binding.parent_logical_id
            loc = _node(binding.occurrence)
            parent = active.get(parent_id) if parent_id is not None else None
            if parent_id is not None and parent is None:
                violations["invalid_parent"] += 1
            else:
                parents.add((loc, parent))
        checks["invalid_parent"] = len(snapshot.bindings)
    parent_score = measure_correspondences(
        expected_parents,
        parents,
        occurrences=len(expected_parents),
        covered=len(parents) if len(parents) <= len(expected_parents) else 0,
    )
    if snapshot is not None:
        violations["invalid_parent"] += parent_score.fp + parent_score.fn
    return {"identity": identity, "parents": parent_score}, violations, checks, failures


def _config(case: IdentityBenchmarkCase) -> LineageConfig:
    normalization = NormalizationConfig("tolerant", aliases=case.aliases)
    scene = SceneMatchingConfig(normalization=normalization)
    scene = replace(
        scene,
        max_pair_evaluations=case.pair_budget or scene.max_pair_evaluations,
        max_assignment_work=case.solver_budget or scene.max_assignment_work,
    )
    element = ElementMatchingConfig(normalization=normalization)
    element = replace(element, max_nested_scopes=case.nested_budget or element.max_nested_scopes)
    return LineageConfig(scene=scene, element=element)


def _json_config(item: object) -> Any:
    if isinstance(item, NormalizationConfig):
        return {
            "profile": item.profile,
            "aliases": dict(item.aliases),
            "alias_digest": item.alias_digest,
        }
    if is_dataclass(item) and not isinstance(item, type):
        return {field.name: _json_config(getattr(item, field.name)) for field in fields(item)}
    return item


def _decide(
    update: LineageUpdateResult,
    step: IdentityStep,
) -> tuple[list[IdentityDecision], list[str]]:
    candidates = _transformations(update.correspondence)
    decisions = []
    failures = []
    for directive in step.decisions:
        if directive.candidate not in candidates:
            failures.append(f"Decision candidate absent: {directive.candidate}")
            continue
        index = candidates.index(directive.candidate)
        continuation = None
        if directive.continuation is not None:
            source = update.correspondence.transformations[index]
            possible = source.target if source.kind == "split" else source.base
            ref = next(r for r in possible if r.index == directive.continuation)
            continuation = IdentityOccurrence(
                kind="scene",
                scene_index=ref.index,
                path=(),
                parser_id=ref.parser_scene_id,
                element_type=None,
            )
        decisions.append(
            IdentityDecision(
                context_key=update.context_key,
                kind=directive.action,
                candidate_index=index,
                continuation=continuation,
                replace_anchor=directive.replace_anchor,
            )
        )
    return decisions, failures


def _lineage_edges(
    step: IdentityStep,
    previous: IdentitySnapshot,
    update: LineageUpdateResult,
) -> tuple[int, int]:
    if update.snapshot is None:
        count = sum(d.action == "accept_transformation" for d in step.decisions)
        return count, count
    base = {_node(b.occurrence): b.logical_id for b in previous.bindings}
    target = {_node(b.occurrence): b.logical_id for b in update.snapshot.bindings}
    expected = set()
    for decision in step.decisions:
        if decision.action == "accept_transformation":
            t = decision.candidate
            old = tuple(base.get((i,)) for i in t.base)
            new = tuple(target.get((i,)) for i in t.target)
            ref = decision.continuation
            continuation = (
                None if ref is None else base.get((t.base[0] if t.kind == "split" else ref,))
            )
            expected.add((t.kind, old, new, continuation))
    actual = {
        (r.kind, r.base_ids, r.target_ids, r.continuation_id)
        for r in update.snapshot.relationships
        if r.revision_id == update.snapshot.revision_id
    }
    return len(expected ^ actual), len(expected | actual)


def _probe(
    name: str,
    engine: IdentityEngine,
    before: ScriptDocumentV2,
    after: ScriptDocumentV2,
    snapshot: IdentitySnapshot,
    update: LineageUpdateResult,
    step: IdentityStep,
    decisions: list[IdentityDecision],
) -> tuple[str, bool]:
    label = {
        "replay": "replay_failure",
        "stale_snapshot": "stale_snapshot_accepted",
        "invalid_parent": "invalid_history_accepted",
        "corrupt_snapshot": "corrupt_snapshot_accepted",
        "invalid_decision": "invalid_decision_accepted",
    }[name]
    if name == "replay":
        return label, engine.advance(
            before,
            after,
            base_snapshot=snapshot,
            target_revision_id=step.revision,
            decisions=decisions,
        ) != update
    try:
        if name == "stale_snapshot":
            stale = before.model_copy(
                update={
                    "metadata": before.metadata.model_copy(
                        update={"title": before.metadata.title + " (stale)"}
                    )
                }
            )
            engine.advance(stale, after, base_snapshot=snapshot, target_revision_id="probe")
        elif name == "corrupt_snapshot":
            first = snapshot.bindings[0]
            broken = first.occurrence.model_copy(update={"parser_id": "unlisted-parser-occurrence"})
            binding = first.model_copy(update={"occurrence": broken})
            damaged = snapshot.model_copy(update={"bindings": (binding, *snapshot.bindings[1:])})
            load_identity_snapshot(_seal(damaged, DEFAULT_LIMITS).model_dump_json(), before)
        elif name == "invalid_parent":
            invalid = snapshot.revision.model_copy(
                update={"revision_id": "probe-history", "parent_revision_id": "probe-history"}
            )
            engine.advance(
                before,
                after,
                base_snapshot=snapshot,
                target_revision_id="probe",
                known_revisions=(invalid,),
            )
        else:
            wrong = IdentityDecision(
                kind="reject_transformation", context_key="0" * 64, candidate_index=0
            )
            engine.advance(
                before,
                after,
                base_snapshot=snapshot,
                target_revision_id=step.revision,
                decisions=(wrong,),
            )
    except ValueError:
        return label, False
    return label, True


def _failed_step(
    step: IdentityStep, left: NodeKinds, right: NodeKinds, reason: str
) -> IdentityStepResult:
    expected = step.expected
    scores: dict[Category, IdentityMetric] = {}
    for category in CATEGORIES[:5]:
        size = sum(kind == category for kind in left.values()) + sum(
            kind == category for kind in right.values()
        )
        scores[category] = measure_correspondences(
            (pair for pair in expected.matches if left[pair[0]] == category),
            (),
            occurrences=size,
            unresolved=size,
        )
    for kind in ("split", "merge"):
        scores[kind] = measure_correspondences(
            (t for t in expected.transformations if t.kind == kind), ()
        )
    scores["identity"] = measure_correspondences(
        expected.inherit, (), occurrences=len(right) if expected.finalized else 0
    )
    scores["parents"] = measure_correspondences(
        right if expected.finalized else (), (), occurrences=len(right) if expected.finalized else 0
    )
    return IdentityStepResult(
        revision=step.revision,
        finalized=False,
        expected_finalized=expected.finalized,
        metrics=scores,
        integrity={},
        integrity_checks={},
        failures=(reason,),
    )


def _run_case(
    case: IdentityBenchmarkCase, docs: Mapping[str, ScriptDocumentV2]
) -> IdentityCaseResult:
    config = _config(case)
    engine = IdentityEngine(config)
    root = engine.initialize(docs[case.root], lineage_id=case.id, revision_id="root")
    versions = {"root": root}
    fixture_documents = {"root": case.root, **{step.revision: step.document for step in case.steps}}
    branches: dict[str, set[str]] = defaultdict(set)
    results = []
    for step in case.steps:
        expected = step.expected
        before, after = docs[fixture_documents[step.parent]], docs[step.document]
        left, right = occurrence_categories(before), occurrence_categories(after)
        if step.parent not in versions:
            results.append(
                _failed_step(step, left, right, f"Parent {step.parent} did not finalize")
            )
            continue
        parent = versions[step.parent]
        try:
            initial = engine.advance(
                before, after, base_snapshot=parent, target_revision_id=step.revision
            )
            scores, failures = _correspondence_metrics(
                expected, initial.correspondence, left, right
            )
            decisions, decision_failures = _decide(initial, step)
            failures.extend(decision_failures)
            updated = (
                engine.advance(
                    before,
                    after,
                    base_snapshot=parent,
                    target_revision_id=step.revision,
                    decisions=decisions,
                )
                if decisions
                else initial
            )
            lineage, integrity, checks, lineage_failures = score_identity_update(
                parent, updated, expected, right
            )
            scores.update(lineage)
            failures.extend(lineage_failures)
            integrity["incorrect_lineage_edge"], checks["incorrect_lineage_edge"] = _lineage_edges(
                step, parent, updated
            )
            if updated.snapshot is not None:
                versions[step.revision] = updated.snapshot
                allocated = {
                    record.logical_id
                    for record in updated.snapshot.allocations
                    if record.revision_id == updated.snapshot.revision_id
                }
                checks["branch_collision"] = len(allocated)
                integrity["branch_collision"] = len(allocated & branches[step.parent])
                branches[step.parent].update(allocated)
                checks["serialization_failure"] = 1
                try:
                    dumped = dump_identity_snapshot(updated.snapshot)
                    parsed = load_identity_snapshot(dumped, after)
                    integrity["serialization_failure"] = int(
                        parsed != updated.snapshot or dump_identity_snapshot(parsed) != dumped
                    )
                except ValueError:
                    integrity["serialization_failure"] = 1
            for probe in step.probes:
                code, failed = _probe(
                    probe, engine, before, after, parent, updated, step, decisions
                )
                checks[code] += 1
                integrity[code] += failed
            results.append(
                IdentityStepResult(
                    revision=step.revision,
                    finalized=updated.snapshot is not None,
                    expected_finalized=expected.finalized,
                    metrics=scores,
                    integrity=dict(integrity),
                    integrity_checks=dict(checks),
                    failures=tuple(failures),
                )
            )
        except (ValueError, RuntimeError) as exc:
            results.append(_failed_step(step, left, right, f"{type(exc).__name__}: {exc}"))
    return IdentityCaseResult(id=case.id, config=_json_config(config), steps=tuple(results))


def run_identity_benchmark(path: Path, *, split: Split = "evaluation") -> IdentityBenchmarkReport:
    manifest, digest, documents, cases = load_identity_corpus(path)
    selected = tuple(_run_case(case, documents) for case in cases if case.split == split)
    if not selected:
        raise ValueError(f"No identity corpus cases for split {split}")
    steps = [step for case in selected for step in case.steps]
    case_scores: dict[Category, list[IdentityMetric]] = defaultdict(list)
    for case in selected:
        for category in CATEGORIES:
            values = [step.metrics[category] for step in case.steps if category in step.metrics]
            if values:
                case_scores[category].append(aggregate_identity_metrics(values).micro)
    aggregates = {
        category: aggregate_identity_metrics(
            [step.metrics[category] for step in steps if category in step.metrics],
            macro_cases=case_scores[category],
        )
        for category in CATEGORIES
    }
    integrity = Counter({key: 0 for key in INTEGRITY})
    checks = Counter({key: 0 for key in INTEGRITY})
    for step in steps:
        integrity.update(step.integrity)
        checks.update(step.integrity_checks)
    try:
        release = version("pyrtfs")
    except PackageNotFoundError:
        release = "uninstalled"
    return IdentityBenchmarkReport(
        corpus_version=manifest.corpus_version,
        corpus_digest=digest,
        ground_truth_version=manifest.ground_truth_version,
        fingerprint_version=FINGERPRINT_VERSION,
        normalization_version=NORMALIZATION_VERSION,
        identity_policy_version=IDENTITY_POLICY_VERSION,
        split=split,
        environment={
            "python": platform.python_version(),
            "platform": platform.platform(),
            "pyrtfs": release,
        },
        cases=selected,
        metrics=aggregates,
        integrity=dict(integrity),
        integrity_checks=dict(checks),
        finalized=sum(step.finalized for step in steps),
        expected_finalized=sum(step.expected_finalized for step in steps),
        revision_count=len(steps),
        finalization_rate=sum(step.finalized for step in steps) / len(steps),
    )


def compare_identity_reports(
    baseline: IdentityBenchmarkReport,
    current: IdentityBenchmarkReport,
) -> IdentityBenchmarkComparison:
    for field in (
        "corpus_version",
        "corpus_digest",
        "ground_truth_version",
        "metric_version",
        "fingerprint_version",
        "normalization_version",
        "identity_policy_version",
        "split",
    ):
        if getattr(baseline, field) != getattr(current, field):
            raise ValueError(f"Incompatible identity reports: {field}")
    regressions = []
    before = {c.id: c for c in baseline.cases}
    after = {c.id: c for c in current.cases}
    if len(before) != len(baseline.cases) or len(after) != len(current.cases):
        raise ValueError("Duplicate report case identifiers")
    if before.keys() != after.keys():
        regressions.append(
            f"Case sets differ: missing {sorted(before.keys() - after.keys())}, "
            f"unexpected {sorted(after.keys() - before.keys())}"
        )
    if (
        baseline.revision_count != current.revision_count
        or baseline.expected_finalized != current.expected_finalized
    ):
        regressions.append("Revision denominator changed")
    if current.skipped or baseline.skipped != current.skipped:
        regressions.append("Unexpected skipped evaluations")
    if current.finalized < baseline.finalized:
        regressions.append("Finalized revision count regressed")
    for name in sorted(before.keys() & after.keys()):
        old, new = before[name], after[name]
        if old.config != new.config:
            raise ValueError(f"Incompatible matcher configuration for {name}")
        if [s.revision for s in old.steps] != [s.revision for s in new.steps]:
            regressions.append(f"{name}: revision identifiers changed")
            continue
        for first, second in zip(old.steps, new.steps, strict=True):
            label = f"{name}/{second.revision}"
            if set(second.failures) - set(first.failures):
                regressions.append(f"{label}: new case failure")
            if any(second.integrity.values()):
                regressions.append(f"{label}: integrity violation")
            if first.metrics.keys() != second.metrics.keys():
                regressions.append(f"{label}: evaluated categories changed")
            for category in first.metrics.keys() & second.metrics.keys():
                a, b = first.metrics[category], second.metrics[category]
                if (a.occurrences, a.tp + a.fn) != (b.occurrences, b.tp + b.fn):
                    regressions.append(f"{label}/{category}: denominator changed")
                if b.fp > a.fp or b.fn > a.fn or b.unresolved > a.unresolved:
                    regressions.append(f"{label}/{category}: correspondence regressed")
    if current.integrity_checks != baseline.integrity_checks:
        regressions.append("Integrity check denominators changed")
    if any(current.integrity.values()):
        regressions.append("Hard integrity requirements failed")
    for category in CATEGORIES:
        before_metric, after_metric = baseline.metrics.get(category), current.metrics.get(category)
        if before_metric is None or after_metric is None:
            regressions.append(f"Missing aggregate for {category}")
            continue
        for field in ("precision", "recall"):
            old, new = getattr(before_metric.micro, field), getattr(after_metric.micro, field)
            if old is not None and (new is None or new < old):
                regressions.append(f"{category} micro {field} regressed")
        if current.split == "evaluation" and category in TARGETS:
            for field, threshold in zip(("precision", "recall"), TARGETS[category], strict=True):
                value = getattr(after_metric.micro, field)
                if value is None or value < threshold:
                    regressions.append(f"{category} {field} below target {threshold:.2f}")
    return IdentityBenchmarkComparison(passed=not regressions, regressions=tuple(regressions))


def render_identity_markdown(report: IdentityBenchmarkReport) -> str:
    def rate(value: float | None) -> str:
        return "N/A" if value is None else f"{value:.3f}"

    lines = [
        f"# Identity benchmark {report.corpus_version} ({report.split})",
        "",
        f"Finalized revisions: **{report.finalized}/{report.revision_count}** "
        f"({report.finalization_rate:.1%}, expected {report.expected_finalized}).",
        "",
        "| Category | TP | FP | FN | Micro precision | Micro recall | Micro F1 | "
        "Macro F1 | Coverage | Ambiguous | Unresolved |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for category, metric in report.metrics.items():
        m = metric.micro
        lines.append(
            f"| {category} | {m.tp} | {m.fp} | {m.fn} | {rate(m.precision)} | {rate(m.recall)} | "
            f"{rate(m.f1)} | {rate(metric.macro.f1)} | {rate(m.coverage)} | "
            f"{m.ambiguous} | {m.unresolved} |"
        )
    lines += ["", "## Integrity", ""]
    lines.extend(
        f"- {key}: {num} violations in {report.integrity_checks.get(key, 0)} checks."
        for key, num in report.integrity.items()
    )
    failures = [(case.id, step) for case in report.cases for step in case.steps if step.failures]
    lines += ["", "## Case failures", ""]
    if not failures:
        lines.append("None.")
    for name, step in failures:
        lines.extend(f"- `{name}/{step.revision}` {item}" for item in step.failures)
    return "\n".join(lines) + "\n"
