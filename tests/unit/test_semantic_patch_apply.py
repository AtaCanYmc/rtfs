from __future__ import annotations

from pathlib import Path
from runpy import run_path

import pytest

from rtfs.core.models_v2 import ActionV2, validate_ast_v2
from rtfs.core.revision import (
    PatchApplyError,
    PatchValidationError,
    SemanticDiffConfig,
    apply_semantic_patch,
    compile_semantic_patch,
    dump_semantic_patch,
    load_semantic_patch,
    semantic_diff,
)
from rtfs.core.revision.patch import Order, Remove
from rtfs.core.revision.patch import apply as apply_module
from rtfs.core.revision.patch.projection import project
from rtfs.identity import IdentityEngine, LineageConfig

CORPUS_PATH = Path(__file__).resolve().parents[2] / "benchmarks/revision/scenarios.py"
FIXTURES = run_path(str(CORPUS_PATH))
PENDING = {
    "ambiguous repeated scenes",
    "exhausted scene candidates with independent edit",
    "ambiguous repeated elements",
    "unaccepted split",
    "unaccepted merge",
}
APPLICABLE = [item.name for item in FIXTURES["scenarios"]() if item.name not in PENDING]


def case(name):
    return next(item for item in FIXTURES["scenarios"]() if item.name == name)


def engine() -> IdentityEngine:
    return IdentityEngine(LineageConfig(scene=SemanticDiffConfig().scene))


def bind(item):
    if item.identity in ("split", "merge"):
        return FIXTURES["snapshots"](item)
    a = engine().initialize(item.before, lineage_id="patch-fixture", revision_id="A")
    b = engine().advance(item.before, item.after, base_snapshot=a, target_revision_id="B")
    return {"before_snapshot": a, "after_snapshot": b.snapshot}


def compiled(name):
    item = case(name)
    args = bind(item)
    return item, args, compile_semantic_patch(item.before, item.after, **args)


@pytest.mark.parametrize("name", APPLICABLE)
def test_apply_reproduces_target_semantics(name: str) -> None:
    item, args, patch = compiled(name)
    frozen = (item.before.model_dump_json(), args["before_snapshot"].model_dump_json())
    result = apply_semantic_patch(patch, item.before, snapshot=args["before_snapshot"])
    assert result.status == "applied"
    assert result.nodes == patch.header.target.nodes
    assert (result.source_revision_id, result.target_revision_id) == ("A", "B")
    assert validate_ast_v2(result.document) == []
    # Independent oracle: a fresh correspondence diff against the real target finds nothing.
    report = semantic_diff(result.document, item.after)
    assert report.summary.counts == {}
    assert report.summary.change_records == 0
    assert (item.before.model_dump_json(), args["before_snapshot"].model_dump_json()) == frozen


@pytest.mark.parametrize("name", ["dialogue text edit", "accepted split", "identical populated"])
def test_reapplying_to_target_is_idempotent(name: str) -> None:
    item, args, patch = compiled(name)
    result = apply_semantic_patch(patch, item.after, snapshot=args["after_snapshot"])
    assert result.status == "already_applied"
    assert result.document is item.after
    assert result.nodes == patch.header.target.nodes


def test_serialized_patch_applies_and_ids_are_deterministic() -> None:
    item, args, patch = compiled("scene insertion 1")
    loaded = load_semantic_patch(dump_semantic_patch(patch))
    first = apply_semantic_patch(loaded, item.before, snapshot=args["before_snapshot"])
    second = apply_semantic_patch(patch, item.before, snapshot=args["before_snapshot"])
    assert first == second
    ids = dict(first.element_ids)
    retained = {binding.logical_id for binding in args["before_snapshot"].bindings}
    allocated = [value for key, value in ids.items() if key not in retained]
    assert allocated and all(value.startswith("rtfs-") for value in allocated)
    kept = [scene.id for scene in item.before.scenes]
    assert set(kept) <= set(ids.values())


def test_drifted_revision_reports_node_conflicts() -> None:
    item, args, patch = compiled("dialogue text edit")
    drifted = item.before.model_copy(deep=True)
    action = next(
        element
        for scene in drifted.scenes
        for element in scene.elements
        if isinstance(element, ActionV2)
    )
    action.text += " Someone else edited this."
    base = args["before_snapshot"]
    other = engine().advance(item.before, drifted, base_snapshot=base, target_revision_id="C")
    with pytest.raises(PatchApplyError) as error:
        apply_semantic_patch(patch, drifted, snapshot=other.snapshot)
    assert error.value.code == "source_mismatch"
    codes = {conflict.code for conflict in error.value.conflicts}
    assert codes == {"value_mismatch"}
    (conflict,) = error.value.conflicts
    assert conflict.logical_id is not None and conflict.logical_id.startswith("scene_element:")


def test_semantically_equal_other_revision_is_refused() -> None:
    item, args, patch = compiled("dialogue text edit")
    copy = engine().advance(
        item.before, item.before, base_snapshot=args["before_snapshot"], target_revision_id="A2"
    )
    with pytest.raises(PatchApplyError) as error:
        apply_semantic_patch(patch, item.before, snapshot=copy.snapshot)
    assert [conflict.code for conflict in error.value.conflicts] == ["revision_mismatch"]


def test_other_lineage_is_refused() -> None:
    item, _, patch = compiled("dialogue text edit")
    stranger = engine().initialize(item.before, lineage_id="elsewhere", revision_id="A")
    with pytest.raises(PatchApplyError) as error:
        apply_semantic_patch(patch, item.before, snapshot=stranger)
    assert "lineage_mismatch" in {conflict.code for conflict in error.value.conflicts}


def test_snapshot_must_bind_the_document() -> None:
    item, args, patch = compiled("dialogue text edit")
    with pytest.raises(PatchValidationError) as error:
        apply_semantic_patch(patch, item.after, snapshot=args["before_snapshot"])
    assert error.value.code == "invalid_binding"


def test_tampered_patch_is_rejected_before_application() -> None:
    item, args, patch = compiled("scene deletion 0")
    bad = patch.model_copy(update={"patch_id": "0" * 64})
    with pytest.raises(PatchValidationError):
        apply_semantic_patch(bad, item.before, snapshot=args["before_snapshot"])


def _state(item, args):
    _, metadata, entries = project(item.before, args["before_snapshot"])
    return apply_module._source_state(item.before, args["before_snapshot"], metadata, entries)


def test_runtime_preconditions_report_conflicts_against_intermediate_state() -> None:
    item, args, patch = compiled("scene deletion 0")
    (removal,) = patch.operations
    assert isinstance(removal, Remove)
    state = _state(item, args)
    root = removal.nodes[0].state.logical_id
    state.lists[("children", root)].pop()
    with pytest.raises(PatchApplyError) as error:
        apply_module._remove(state, removal, apply_module._Conflicts(removal.id))
    assert error.value.code == "conflict"
    assert error.value.operation_id == removal.id
    assert {conflict.code for conflict in error.value.conflicts} == {"missing_node"}

    item, args, patch = compiled("reverse all scenes")
    (order,) = patch.operations
    assert isinstance(order, Order)
    state = _state(item, args)
    state.lists[("scenes", None)].pop()
    with pytest.raises(PatchApplyError) as error:
        apply_module._order(state, order, apply_module._Conflicts(order.id))
    assert {conflict.code for conflict in error.value.conflicts} == {"membership_mismatch"}
