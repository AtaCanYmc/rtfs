from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from rtfs import parse_file_v2
from rtfs.core.identity import (
    ElementMatchingConfig,
    IdentityDecision,
    IdentityEngine,
    IdentitySnapshot,
    LineageConfig,
    NormalizationConfig,
    SceneMatchingConfig,
    SnapshotLimits,
    dump_identity_snapshot,
    load_identity_snapshot,
    validate_identity_snapshot,
)
from rtfs.core.identity.snapshot import DEFAULT_LIMITS, _seal
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueSegment,
    DialogueV2,
    DualDialogueGroup,
    InlineSpan,
    NoteElement,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
    SourceSpan,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "identity"
BEATS = (
    "Copper gears clatter against the casing.",
    "Ivory shutters rattle beside the balcony.",
    "Blue curtains fall across the stage.",
    "Amber lamps flicker above the rafters.",
    "Marble tiles crack beneath the piano.",
    "Paper cranes drift through the skylight.",
)


def _scene(i: int, *texts: str, heading: str | None = None) -> SceneV2:
    return SceneV2(
        id=f"scene-{i}",
        scene_number=i + 1,
        heading=heading or f"INT. ROOM {i} - DAY",
        elements=[ActionV2(id=f"action-{i}-{j}", text=text) for j, text in enumerate(texts)],
    )


def _doc(*scenes: SceneV2) -> ScriptDocumentV2:
    return ScriptDocumentV2(
        metadata=ScriptMetadataV2(title="Lineage", source="local", url=""), scenes=list(scenes)
    )


def _ids(snapshot: IdentitySnapshot) -> dict[tuple[int | None, tuple[int, ...]], str]:
    return {b.occurrence.location: b.logical_id for b in snapshot.bindings}


def test_initialization_duplicate_nodes_and_hierarchy() -> None:
    base = _doc(
        _scene(0, BEATS[0], BEATS[0], heading="INT. ROOM - DAY"),
        _scene(1, BEATS[0], BEATS[0], heading="INT. ROOM - DAY"),
        _scene(2),
    )
    base.preamble = [NoteElement(id="preamble", text="Opening notes.")]
    base.scenes[0].elements.append(
        DualDialogueGroup(
            id="group",
            turns=[
                DialogueV2(id="turn-1", character="ANA", lines=["Hello there."]),
                DialogueV2(
                    id="turn-2",
                    character="BOB",
                    segments=[DialogueSegment(kind="line", text="Hi.")],
                ),
            ],
        )
    )
    engine = IdentityEngine()
    original = base.model_dump()
    root = engine.initialize(base, lineage_id="script", revision_id="A")
    assert root == engine.initialize(base, lineage_id="script", revision_id="A")
    assert base.model_dump() == original
    assert len(set(_ids(root).values())) == len(root.bindings) == len(root.allocations) == 13
    bindings = {b.occurrence.location: b for b in root.bindings}
    assert bindings[None, (0,)].parent_logical_id is None
    assert bindings[0, (2, 1)].parent_logical_id == bindings[0, (2,)].logical_id
    assert bindings[0, (2, 1, 0)].parent_logical_id == bindings[0, (2, 1)].logical_id
    assert bindings[0, (2, 1, 0)].occurrence.parser_id is None
    assert bindings[0, (2, 0, 0)].occurrence.element_type == "line"
    assert root != engine.initialize(base, lineage_id="independent", revision_id="A")
    assert engine.initialize(_doc(), lineage_id="empty", revision_id="A").bindings == ()


def test_edit_chain_metadata_formatting_insertion_removal_and_reappearance() -> None:
    engine = IdentityEngine()
    a = _doc(_scene(0, *BEATS[:3]))
    b = a.model_copy(deep=True)
    b.metadata.title = "Production draft"
    c = b.model_copy(deep=True)
    element = c.scenes[0].elements[0]
    assert isinstance(element, ActionV2)
    element.inline_spans = [InlineSpan(text=element.text, bold=True)]
    moved = c.scenes[0].elements.pop(1)
    c.scenes[0].elements.append(moved)
    changed = c.scenes[0].elements[1]
    assert isinstance(changed, ActionV2)
    changed.text = "Blue curtains drift across the stage."
    c.scenes.append(_scene(1, *BEATS[3:]))
    d = c.model_copy(deep=True)
    removed = d.scenes.pop()
    e = d.model_copy(deep=True)
    e.scenes.append(removed)
    original = [doc.model_dump() for doc in (a, b, c, d, e)]
    s0 = engine.initialize(a, lineage_id="script", revision_id="A")
    diff = engine.advance(a, b, base_snapshot=s0, target_revision_id="B")
    assert diff.snapshot and len(diff.inherited) == 4
    assert diff.snapshot.revision.semantic_fingerprint != s0.revision.semantic_fingerprint
    edit = engine.advance(b, c, base_snapshot=diff.snapshot, target_revision_id="C")
    assert edit.snapshot and len(edit.inherited) == 4 and len(edit.allocated) == 4
    ids = _ids(edit.snapshot)
    assert ids[0, (2,)] == _ids(s0)[0, (1,)]
    assert ids[0, (1,)] == _ids(s0)[0, (2,)]
    assert edit.correspondence.scene_elements[0].elements.matches[0].formatting_changed
    deletion = engine.advance(c, d, base_snapshot=edit.snapshot, target_revision_id="D")
    assert deletion.snapshot and len(deletion.deleted) == 4
    reborn = engine.advance(d, e, base_snapshot=deletion.snapshot, target_revision_id="E")
    assert reborn.snapshot and len(reborn.allocated) == 4
    assert not ({t.logical_id for t in deletion.deleted} & set(_ids(reborn.snapshot).values()))
    assert [r.revision_id for r in reborn.snapshot.history] == ["A", "B", "C", "D", "E"]
    assert [doc.model_dump() for doc in (a, b, c, d, e)] == original


def test_moved_and_modified_scene_keeps_identity() -> None:
    base = _doc(_scene(0, *BEATS[:3]), _scene(1, *BEATS[3:]))
    target = base.model_copy(deep=True)
    target.scenes.reverse()
    el = target.scenes[1].elements[0]
    assert isinstance(el, ActionV2)
    el.text = "Copper gears chatter against the casing."
    engine = IdentityEngine()
    root = engine.initialize(base, lineage_id="script", revision_id="A")
    updated = engine.advance(base, target, base_snapshot=root, target_revision_id="B")
    assert updated.snapshot and len(updated.inherited) == len(root.bindings)
    assert _ids(root)[0, ()] == _ids(updated.snapshot)[1, ()]
    assert updated.correspondence.scenes.matches[0].strict_content_changed
    assert updated.correspondence.scenes.matches[0].relative_order_changed


def test_nested_segment_edits_and_preamble_preserve_parent_id() -> None:
    base = _doc(_scene(0, *BEATS[:3]))
    base.preamble = [NoteElement(id="pre", text="Check the brass gears after rehearsal.")]
    base.scenes[0].elements.append(
        DualDialogueGroup(
            id="dual",
            turns=[
                DialogueV2(
                    id="alice",
                    character="ALICE",
                    segments=[
                        DialogueSegment(kind="line", text="The silver curtains draw slowly."),
                        DialogueSegment(kind="parenthetical", text="quietly"),
                        DialogueSegment(kind="line", text="Bring the lantern back."),
                    ],
                ),
                DialogueV2(
                    id="bob", character="BOB", lines=["The ferry stays outside until midnight."]
                ),
            ],
        )
    )
    after = base.model_copy(deep=True)
    after.preamble[0].text = "Check the copper gears after rehearsal."
    group = after.scenes[0].elements[-1]
    assert isinstance(group, DualDialogueGroup)
    group.turns[0].segments.insert(1, DialogueSegment(kind="line", text="Take a seat."))
    group.turns[0].segments[3].text = "Bring the lantern here."
    group.turns[0].segments.pop(2)
    engine = IdentityEngine()
    root = engine.initialize(base, lineage_id="script", revision_id="A")
    update = engine.advance(base, after, base_snapshot=root, target_revision_id="B")
    assert update.snapshot
    ids = _ids(update.snapshot)
    assert ids[None, (0,)] == _ids(root)[None, (0,)]
    assert ids[0, (3, 0)] == _ids(root)[0, (3, 0)]
    assert ids[0, (3, 0, 2)] == _ids(root)[0, (3, 0, 2)]
    assert _ids(root)[0, (3, 0, 1)] in {t.logical_id for t in update.deleted}
    assert any(binding.occurrence.path == (3, 0, 1) for binding in update.allocated)
    validate_identity_snapshot(update.snapshot, after)


@pytest.mark.parametrize("scope", ["scene", "element", "segment"])
def test_ambiguity_is_staged_and_explicit_decisions_are_idempotent(scope: str) -> None:
    if scope == "scene":
        doc = _doc(*[_scene(i, *BEATS[:2], heading="INT. ROOM - DAY") for i in range(2)])
    elif scope == "element":
        doc = _doc(_scene(0, BEATS[0], BEATS[0]))
    else:
        doc = _doc(_scene(0, *BEATS[:2]))
        doc.scenes[0].elements.append(
            DialogueV2(
                id="turn",
                character="ALICE",
                lines=["Close the brass gate.", "Close the brass gate."],
            )
        )
    engine = IdentityEngine()
    root = engine.initialize(doc, lineage_id="script", revision_id="A")
    stage = engine.advance(doc, doc, base_snapshot=root, target_revision_id="B")
    assert (
        stage.snapshot is None and not stage.deleted and not stage.allocated and not stage.inherited
    )
    pending = next(item for item in stage.pending if item.proposals)
    a, b = pending.base
    x, y = pending.target
    key = stage.context_key
    accept = IdentityDecision(kind="accept", context_key=key, base=a, target=x)
    reject = IdentityDecision(kind="reject", context_key=key, base=b, target=y)
    rejected = engine.advance(
        doc, doc, base_snapshot=root, target_revision_id="B", decisions=(accept, reject)
    )
    assert rejected.snapshot is None and rejected.pending
    decisions = (
        accept,
        reject,
        IdentityDecision(kind="delete", context_key=key, base=b),
        IdentityDecision(kind="add", context_key=key, target=y),
    )
    final = engine.advance(
        doc, doc, base_snapshot=root, target_revision_id="B", decisions=decisions
    )
    again = engine.advance(
        doc,
        doc,
        base_snapshot=root,
        target_revision_id="B",
        decisions=(*reversed(decisions), accept),
    )
    assert final == again and final.snapshot
    assert _ids(final.snapshot)[x.location] == _ids(root)[a.location]
    assert _ids(final.snapshot)[y.location] != _ids(root)[b.location]
    assert any(t.occurrence == b and t.reason == "explicit" for t in final.deleted)
    with pytest.raises(ValueError, match="Stale"):
        engine.advance(
            doc, doc, base_snapshot=root, target_revision_id="other", decisions=(accept,)
        )
    conflict = IdentityDecision(kind="accept", context_key=key, base=a, target=y)
    with pytest.raises(ValueError, match="conflicts"):
        engine.advance(
            doc, doc, base_snapshot=root, target_revision_id="B", decisions=(accept, conflict)
        )


def test_ambiguous_parent_requires_its_own_decision_before_nested_inheritance() -> None:
    doc = _doc(_scene(0, *BEATS[:2]))
    doc.scenes[0].elements += [
        DialogueV2(id=f"dlg-{i}", character="ALICE", lines=["Take these silver keys."])
        for i in range(2)
    ]
    e = IdentityEngine()
    root = e.initialize(doc, lineage_id="script", revision_id="A")
    pending = e.advance(doc, doc, base_snapshot=root, target_revision_id="B")
    (group,) = pending.pending
    assert all(ref.kind == "scene_element" for ref in (*group.base, *group.target))
    assert not pending.inherited and not pending.snapshot


@pytest.mark.parametrize("budget", ["scenes", "elements"])
def test_budget_unresolved_keeps_snapshot_and_tombstones_unpublished(budget: str) -> None:
    if budget == "scenes":
        config = LineageConfig(scene=SceneMatchingConfig(max_pair_evaluations=1))
        doc = _doc(_scene(0, *BEATS[:2]), _scene(1, *BEATS[2:4]))
    else:
        config = LineageConfig(element=ElementMatchingConfig(max_pair_evaluations=1))
        doc = _doc(_scene(0, *BEATS[:3]))
    e = IdentityEngine(config)
    root = e.initialize(doc, lineage_id="script", revision_id="A")
    stage = e.advance(doc, doc, base_snapshot=root, target_revision_id="B")
    assert (
        stage.snapshot is None and not stage.inherited and not stage.deleted and not stage.allocated
    )
    assert any(group.reason == "unresolved" for group in stage.pending)
    assert any("candidate" in reason or "evaluation" in reason for reason in stage.diagnostics)


def _transform_documents(
    kind: str, *, competing: bool = False
) -> tuple[ScriptDocumentV2, ScriptDocumentV2]:
    single = _doc(_scene(0, *BEATS, heading="INT. THEATER - NIGHT"))
    fragments = _doc(
        _scene(0, *BEATS[:4], heading="INT. THEATER - NIGHT"),
        _scene(1, *BEATS[4:], heading="EXT. GARDEN - DAY"),
    )
    if competing:
        fragments = _doc(
            _scene(2, *BEATS[:3], heading="EXT. PARK - DAY"),
            _scene(3, *BEATS[3:], heading="EXT. GARDEN - DAWN"),
            _scene(4, *BEATS[:3], heading="EXT. PARK - DAY"),
            _scene(5, *BEATS[3:], heading="EXT. GARDEN - DAWN"),
        )
    return (single, fragments) if kind == "split" else (fragments, single)


@pytest.mark.parametrize("kind", ["split", "merge"])
@pytest.mark.parametrize("preserve", [True, False])
def test_explicit_transformations_validate_continuation_and_reparent_elements(
    kind: str,
    preserve: bool,
) -> None:
    base, target = _transform_documents(kind)
    engine = IdentityEngine()
    root = engine.initialize(base, lineage_id="script", revision_id="A")
    stage = engine.advance(base, target, base_snapshot=root, target_revision_id="B")
    assert not stage.snapshot
    (pending,) = stage.pending
    assert pending.candidate_index == 0
    candidate = stage.correspondence.transformations[0]
    assert candidate.anchor is not None
    selected_scene = candidate.anchor[1 if kind == "split" else 0]
    side = pending.target if kind == "split" else pending.base
    continuation = (
        next(ref for ref in side if ref.scene_index == selected_scene.index) if preserve else None
    )
    choice = IdentityDecision(
        context_key=stage.context_key,
        kind="accept_transformation",
        candidate_index=0,
        continuation=continuation,
    )
    if not preserve:
        with pytest.raises(ValueError, match="confirmed scene anchor"):
            engine.advance(
                base, target, base_snapshot=root, target_revision_id="B", decisions=(choice,)
            )
        choice = choice.model_copy(update={"replace_anchor": True})
    result = engine.advance(
        base, target, base_snapshot=root, target_revision_id="B", decisions=(choice,)
    )
    assert result.snapshot
    (relation,) = result.relationships
    assert relation.kind == kind
    assert len(relation.base_ids) == (1 if kind == "split" else 2)
    assert len(relation.target_ids) == (2 if kind == "split" else 1)
    assert len(set(relation.base_ids) & set(relation.target_ids)) == int(preserve)
    assert len([pair for pair in result.inherited if pair.base.kind == "scene_element"]) == 6
    assert set(relation.base_ids) - set(relation.target_ids) <= {
        t.logical_id for t in result.deleted
    }
    validate_identity_snapshot(result.snapshot, target)


def test_transformation_conflicts_do_not_accept_both_candidates() -> None:
    a, b = _transform_documents("split", competing=True)
    engine = IdentityEngine()
    root = engine.initialize(a, lineage_id="script", revision_id="A")
    stage = engine.advance(a, b, base_snapshot=root, target_revision_id="B")
    assert stage.snapshot is None
    assert len(stage.correspondence.transformations) == 2
    first, second = [
        IdentityDecision(
            kind="accept_transformation", context_key=stage.context_key, candidate_index=i
        )
        for i in range(2)
    ]
    with pytest.raises(ValueError, match="Conflicting accepted transformations"):
        engine.advance(a, b, base_snapshot=root, target_revision_id="B", decisions=(first, second))
    rejected = IdentityDecision(
        kind="reject_transformation", context_key=stage.context_key, candidate_index=1
    )
    accepted = engine.advance(
        a, b, base_snapshot=root, target_revision_id="B", decisions=(first, rejected)
    )
    assert accepted.snapshot and len(accepted.relationships) == 1


def test_cross_format_exact_binding_and_stale_snapshot_rejection() -> None:
    a = parse_file_v2(FIXTURES / "kettle.fountain", title="Kettle").document
    b = parse_file_v2(FIXTURES / "kettle.fdx", title="Kettle").document
    engine = IdentityEngine()
    root = engine.initialize(a, lineage_id="script", revision_id="A")
    update = engine.advance(a, b, base_snapshot=root, target_revision_id="B")
    assert update.snapshot and len(update.inherited) == len(root.bindings)
    assert root.revision.semantic_fingerprint == update.snapshot.revision.semantic_fingerprint
    assert root.revision.binding_fingerprint != update.snapshot.revision.binding_fingerprint
    with pytest.raises(ValueError, match="does not bind"):
        engine.advance(b, a, base_snapshot=root, target_revision_id="C")
    aliases = NormalizationConfig("tolerant", aliases={"Robert": "Bob"})
    incompatible = IdentityEngine(LineageConfig(scene=SceneMatchingConfig(normalization=aliases)))
    with pytest.raises(ValueError, match="Incompatible"):
        incompatible.advance(a, b, base_snapshot=root, target_revision_id="B")


def test_branches_have_distinct_allocation_namespaces_and_check_known_revision_labels() -> None:
    origin = _doc(_scene(0, *BEATS[:2]))
    x = _doc(*origin.scenes, _scene(1, *BEATS[2:4], heading="EXT. ORCHARD - NIGHT"))
    y = _doc(*origin.scenes, _scene(1, *BEATS[4:], heading="EXT. COURTYARD - DAY"))
    e = IdentityEngine()
    a = e.initialize(origin, lineage_id="script", revision_id="A")
    b = e.advance(origin, x, base_snapshot=a, target_revision_id="B")
    c = e.advance(origin, y, base_snapshot=a, target_revision_id="C")
    assert b.snapshot and c.snapshot
    assert {n.logical_id for n in b.allocated}.isdisjoint(n.logical_id for n in c.allocated)
    assert b == e.advance(
        origin, x, base_snapshot=a, target_revision_id="B", known_revisions=(b.snapshot.revision,)
    )
    with pytest.raises(ValueError, match="different revision"):
        e.advance(
            origin,
            y,
            base_snapshot=a,
            target_revision_id="B",
            known_revisions=(b.snapshot.revision,),
        )
    divergent = e.advance(origin, y, base_snapshot=a, target_revision_id="B")
    assert (
        divergent.snapshot
        and divergent.snapshot.revision.revision_key != b.snapshot.revision.revision_key
    )
    assert {n.logical_id for n in b.allocated}.isdisjoint(n.logical_id for n in divergent.allocated)
    cyclic = b.snapshot.revision.model_copy(update={"parent_revision_id": "B"})
    with pytest.raises(ValueError, match="cycles"):
        e.advance(origin, y, base_snapshot=a, target_revision_id="C", known_revisions=(cyclic,))
    with pytest.raises(ValueError, match="already exists"):
        e.advance(x, x, base_snapshot=b.snapshot, target_revision_id="A")


def test_corrupted_snapshot_and_structure_are_rejected() -> None:
    doc = _doc(_scene(0, *BEATS[:2]))
    s = IdentityEngine().initialize(doc, lineage_id="script", revision_id="A")
    raw = dump_identity_snapshot(s)
    assert load_identity_snapshot(raw, doc) == s
    assert dump_identity_snapshot(load_identity_snapshot(raw.encode())) == raw
    for payload, message in (
        (raw.replace('"schema_version":"1"', '"schema_version":"2"'), "schema_version"),
        (raw.replace('"lineage_id":"script"', '"lineage_id":"tampered"'), "checksum"),
        (
            raw.replace('"lineage_id":"script"', '"lineage_id":"script","lineage_id":"script"'),
            "Duplicate",
        ),
        (raw.replace('"occurrence_index":0', '"occurrence_index":NaN'), "Non-finite"),
        ('{"excess":true,' + raw[1:], "excess"),
    ):
        with pytest.raises(ValueError, match=message):
            load_identity_snapshot(payload)
    corrupted = (
        (s.model_copy(update={"bindings": (*s.bindings, s.bindings[0])}), "duplicate active"),
        (
            s.model_copy(
                update={
                    "bindings": (
                        s.bindings[0],
                        s.bindings[1].model_copy(
                            update={"parent_logical_id": s.bindings[1].logical_id}
                        ),
                        s.bindings[2],
                    )
                }
            ),
            "parent",
        ),
        (s.model_copy(update={"allocations": (*s.allocations, s.allocations[0])}), "allocation"),
        (
            s.model_copy(
                update={"history": (s.revision.model_copy(update={"parent_revision_id": "A"}),)}
            ),
            "revision history",
        ),
    )
    for snapshot, message in corrupted:
        with pytest.raises(ValueError, match=message):
            load_identity_snapshot(_seal(snapshot, DEFAULT_LIMITS).model_dump_json())
    wrong = s.bindings[1].model_copy(
        update={
            "occurrence": s.bindings[1].occurrence.model_copy(update={"parser_id": "not-in-doc"})
        }
    )
    with pytest.raises(ValueError, match="invalid document occurrence"):
        load_identity_snapshot(
            _seal(
                s.model_copy(update={"bindings": (s.bindings[0], wrong, s.bindings[2])}),
                DEFAULT_LIMITS,
            ).model_dump_json(),
            doc,
        )


def test_snapshot_limits_and_ast_validation() -> None:
    doc = _doc(_scene(0, *BEATS[:2]))
    engine = IdentityEngine()
    root = engine.initialize(doc, lineage_id="script", revision_id="A")
    with pytest.raises(ValueError, match="node limit"):
        IdentityEngine(LineageConfig(limits=SnapshotLimits(max_nodes=1))).initialize(
            doc, lineage_id="script", revision_id="A"
        )
    with pytest.raises(ValueError, match="byte limit"):
        load_identity_snapshot(
            dump_identity_snapshot(root), limits=SnapshotLimits(max_snapshot_bytes=8)
        )
    with pytest.raises(ValueError, match="nesting limit"):
        load_identity_snapshot("[" * 40 + "]" * 40)
    with pytest.raises(ValueError, match="revision history limit"):
        IdentityEngine(LineageConfig(limits=SnapshotLimits(max_revisions=1))).advance(
            doc, doc, base_snapshot=root, target_revision_id="B"
        )
    with pytest.raises(ValueError, match="identifier"):
        engine.initialize(doc, lineage_id="script / invalid", revision_id="A")
    doc.scenes[0].span = SourceSpan(bbox=(0.0, 0.0, float("inf"), 1.0))
    with pytest.raises(ValueError, match="float|Non-finite"):
        engine.initialize(doc, lineage_id="script", revision_id="A")


def test_lineage_hashseed_determinism() -> None:
    code = """
from rtfs import parse_file_v2
from rtfs.core.identity import IdentityEngine, dump_identity_snapshot
a = parse_file_v2("tests/fixtures/identity/kettle.fountain", title="İstanbul").document
b = parse_file_v2("tests/fixtures/identity/kettle.fdx", title="İstanbul").document
engine = IdentityEngine()
base = engine.initialize(a, lineage_id="benchmark", revision_id="r1")
target = engine.advance(a, b, base_snapshot=base, target_revision_id="r2")
print(dump_identity_snapshot(target.snapshot))
"""
    observed = [
        subprocess.check_output(
            [sys.executable, "-c", code],
            cwd=ROOT,
            env={**os.environ, "PYTHONHASHSEED": seed, "PYTHONIOENCODING": "utf-8"},
        )
        for seed in ("18", "930")
    ]
    assert observed[0] == observed[1]
    assert json.loads(observed[0])["history"][-1]["revision_id"] == "r2"


def test_split_with_dialogue_reparents_turn_and_preserves_segment_identity() -> None:
    base, target = _transform_documents("split")
    dialogue = DialogueV2(
        id="moving-dialogue",
        character="ALICE",
        segments=[DialogueSegment(kind="line", text="Bring the silver lantern upstairs now.")],
    )
    base.scenes[0].elements[4] = dialogue
    target.scenes[1].elements[0] = dialogue.model_copy(deep=True)
    engine = IdentityEngine()
    root = engine.initialize(base, lineage_id="script", revision_id="A")
    stage = engine.advance(base, target, base_snapshot=root, target_revision_id="B")
    (group,) = stage.pending
    continuation = next(ref for ref in group.target if ref.scene_index == 0)
    selected = IdentityDecision(
        kind="accept_transformation",
        context_key=stage.context_key,
        candidate_index=group.candidate_index,
        continuation=continuation,
    )
    outcome = engine.advance(
        base, target, base_snapshot=root, target_revision_id="B", decisions=(selected,)
    )
    assert outcome.snapshot
    ids = _ids(outcome.snapshot)
    assert ids[1, (0,)] == _ids(root)[0, (4,)]
    assert ids[1, (0, 0)] == _ids(root)[0, (4, 0)]
    binding = next(
        binding for binding in outcome.snapshot.bindings if binding.occurrence.location == (1, (0,))
    )
    assert binding.parent_logical_id == ids[1, ()]
    assert ids[1, ()] != _ids(root)[0, ()]
    validate_identity_snapshot(outcome.snapshot, target)


def test_stale_decision_refuses_different_content_at_same_target_label() -> None:
    doc = _doc(_scene(0, BEATS[0], BEATS[0]))
    engine = IdentityEngine()
    root = engine.initialize(doc, lineage_id="script", revision_id="A")
    stage = engine.advance(doc, doc, base_snapshot=root, target_revision_id="B")
    proposal = stage.pending[0].proposals[0]
    decision = IdentityDecision(
        kind="accept", context_key=stage.context_key, base=proposal.base, target=proposal.target
    )
    edited = doc.model_copy(deep=True)
    edited.metadata.title = "New title"
    with pytest.raises(ValueError, match="Stale"):
        engine.advance(
            doc, edited, base_snapshot=root, target_revision_id="B", decisions=(decision,)
        )


def test_independently_labeled_revision_histories() -> None:
    output = subprocess.check_output(
        [sys.executable, str(ROOT / "scripts" / "evaluate_identity_lineage.py")],
        cwd=ROOT,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    report = json.loads(output)
    assert report["failed_cases"] == 0
    assert report["counts"]["false_inheritance"] == 0
    assert report["counts"]["transitive_expected"] > 0
    assert report["counts"]["pending_expected"] > 0
    assert (
        report["counts"]["split_decisions_expected"]
        == report["counts"]["merge_decisions_expected"]
        == 2
    )


def test_direct_ast_type_and_field_mutations_are_validated() -> None:
    doc = _doc(_scene(0, *BEATS[:2]))
    engine = IdentityEngine()
    with pytest.raises(ValueError, match="nesting limit"):
        IdentityEngine(LineageConfig(limits=SnapshotLimits(max_json_depth=4))).initialize(
            doc, lineage_id="script", revision_id="A"
        )
    doc.scenes[0].scene_number = 0
    with pytest.raises(ValueError, match="scene_number"):
        engine.initialize(doc, lineage_id="script", revision_id="A")
