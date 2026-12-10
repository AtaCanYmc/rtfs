from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from runpy import run_path

import pytest

from rtfs.core.revision import (
    PatchCompilationError,
    PatchLimits,
    PatchValidationError,
    SemanticDiffConfig,
    compile_semantic_patch,
    dump_semantic_patch,
    load_semantic_patch,
    semantic_diff,
    validate_semantic_patch,
)
from rtfs.core.revision.patch import Insert, Order, Remove, Replace, Transform
from rtfs.core.revision.patch.validation import op_id, patch_id
from rtfs.identity import IdentityEngine, LineageConfig

CORPUS_PATH = Path(__file__).resolve().parents[2] / "benchmarks/revision/scenarios.py"
FIXTURES = run_path(str(CORPUS_PATH))


def case(name):
    return next(item for item in FIXTURES["scenarios"]() if item.name == name)


def bind(scenario):
    engine = IdentityEngine(LineageConfig(scene=SemanticDiffConfig().scene))
    a = engine.initialize(scenario.before, lineage_id="patch-fixture", revision_id="A")
    b = engine.advance(scenario.before, scenario.after, base_snapshot=a, target_revision_id="B")
    return a, b.snapshot


def arguments(scenario):
    a, b = bind(scenario)
    return {"before_snapshot": a, "after_snapshot": b}


@pytest.mark.parametrize(
    "name",
    [
        "identical empty",
        "identical populated",
        "provenance source",
        "Fountain and FDX same semantics",
        "equivalent format runs",
    ],
)
def test_semantic_no_op(name: str) -> None:
    item = case(name)
    patch = compile_semantic_patch(item.before, item.after, **arguments(item))
    assert not patch.operations
    assert patch.header.source.semantic_digest == patch.header.target.semantic_digest
    assert load_semantic_patch(dump_semantic_patch(patch)) == patch


def test_snapshot_binding_non_mutation_and_diff_revalidation() -> None:
    item = case("dialogue text edit")
    args = arguments(item)
    old_ast = (item.before.model_dump_json(), item.after.model_dump_json())
    old_bindings = (
        args["before_snapshot"].model_dump_json(),
        args["after_snapshot"].model_dump_json(),
    )
    result = semantic_diff(item.before, item.after, **args)
    patch = compile_semantic_patch(item.before, item.after, **args, diff=result)
    validate_semantic_patch(patch, before_document=item.before, after_document=item.after, **args)
    (update,) = patch.operations
    assert isinstance(update, Replace)
    assert update.before.text == "Carry the silver lantern quietly upstairs."
    assert update.after.text == "Carry the silver lantern quietly upstairs now."
    assert update.target is not None and update.target.kind == "dialogue_segment"
    assert update.target.parent_id is not None
    assert patch.header.source.snapshot_checksum == args["before_snapshot"].checksum
    assert patch.header.target.revision_id == "B"
    assert not update.depends_on
    assert old_ast == (item.before.model_dump_json(), item.after.model_dump_json())
    assert old_bindings == (
        args["before_snapshot"].model_dump_json(),
        args["after_snapshot"].model_dump_json(),
    )
    with pytest.raises(PatchCompilationError) as error:
        compile_semantic_patch(
            item.before, item.after, **args, diff=result.model_copy(update={"changes": ()})
        )
    assert error.value.code == "stale_diff"
    with pytest.raises(PatchCompilationError) as error:
        compile_semantic_patch(item.before, item.before, **args)
    assert error.value.code == "invalid_binding"


def test_consecutive_inserts_and_inversion_context() -> None:
    item = case("scene insertion 0")
    item.after.scenes.insert(1, FIXTURES["scene"](8, "A skiff slips behind the seawall."))
    args = arguments(item)
    patch = compile_semantic_patch(item.before, item.after, **args)
    first, second = patch.operations
    assert isinstance(first, Insert) and isinstance(second, Insert)
    assert (
        first.anchor.after_id is None and second.anchor.after_id == first.nodes[0].state.logical_id
    )
    assert [payload.state.kind for payload in first.nodes] == [
        "scene",
        "scene_element",
        "scene_element",
    ]
    assert second.depends_on == (first.id,)
    revert = case("scene deletion 0")
    reverse_patch = compile_semantic_patch(revert.before, revert.after, **arguments(revert))
    (removal,) = reverse_patch.operations
    assert isinstance(removal, Remove)
    assert removal.previous_anchor.after_id is None
    assert len(removal.nodes) == 3


@pytest.mark.parametrize("kind", ["split", "merge"])
def test_atomic_structure(kind: str) -> None:
    item = case(f"accepted {kind}")
    args = FIXTURES["snapshots"](item)
    patch = compile_semantic_patch(item.before, item.after, **args)
    transform, order = patch.operations
    assert isinstance(transform, Transform) and transform.relationship.kind == kind
    assert isinstance(order, Order) and order.depends_on == (transform.id,)
    assert transform.relationship.continuation_id
    assert len(transform.allocated if kind == "split" else transform.retired) == 1
    moved = {
        b.state.logical_id
        for b in transform.before
        for a in transform.after
        if b.state.logical_id == a.state.logical_id and b.state.parent_id != a.state.parent_id
    }
    assert len(moved) == 2
    validate_semantic_patch(patch, before_document=item.before, after_document=item.after, **args)


@pytest.mark.parametrize(
    "name", ["unaccepted split", "unaccepted merge", "ambiguous repeated scenes"]
)
def test_no_patch_from_pending_identity(name: str) -> None:
    item = case(name)
    args = arguments(item)
    assert args["after_snapshot"] is None
    with pytest.raises(PatchCompilationError) as exc:
        compile_semantic_patch(item.before, item.after, **args)
    assert exc.value.code == "snapshots_required"


def test_resource_limits_on_compilation_and_decoding() -> None:
    item = case("identity modified and reversed")
    args = arguments(item)
    patch = compile_semantic_patch(item.before, item.after, **args)
    for limits in (
        PatchLimits(max_nodes=1),
        PatchLimits(max_operations=1),
        PatchLimits(max_json_bytes=100),
        PatchLimits(max_operation_bytes=100),
        PatchLimits(max_text_chars=8),
        PatchLimits(max_depth=3),
    ):
        with pytest.raises(PatchCompilationError) as exc:
            compile_semantic_patch(item.before, item.after, **args, limits=limits)
        assert exc.value.code == "resource_limit"
        with pytest.raises(PatchValidationError):
            load_semantic_patch(dump_semantic_patch(patch), limits=limits)
    for value in (-1, 0, True, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="positive integer"):
            PatchLimits(max_nodes=value)


@pytest.mark.parametrize(
    "tamper",
    [
        "unknown",
        "version",
        "missing_version",
        "payload",
        "dunder",
        "digest",
        "nonfinite",
        "duplicate_key",
        "identity",
        "cycle",
        "duplicate_op",
    ],
)
def test_malformed_serialized_patch_rejected(tamper: str) -> None:
    item = case("identity modified and reversed")
    patch = compile_semantic_patch(item.before, item.after, **arguments(item))
    data = json.loads(dump_semantic_patch(patch))
    if tamper == "unknown":
        data["operations"][0]["op"] = "apply_expression"
    elif tamper == "version":
        data["header"]["format"] = "unknown"
    elif tamper == "missing_version":
        del data["header"]["format"]
    elif tamper == "payload":
        data["operations"][0]["before"]["heading"] = 1
    elif tamper == "dunder":
        data["operations"][0]["after"]["__dict__"] = {"unknown": None}
    elif tamper == "digest":
        data["patch_id"] = "0" * 64
    elif tamper == "nonfinite":
        data["operations"][0]["after"]["heading"] = float("nan")
    elif tamper == "identity":
        data["header"]["target"]["nodes"][0]["logical_id"] = "parser-1"
    elif tamper == "cycle":
        data["operations"][0]["depends_on"] = [data["operations"][1]["id"]]
    elif tamper == "duplicate_op":
        data["operations"].append(data["operations"][0])
    raw = json.dumps(data)
    if tamper == "duplicate_key":
        raw = '{"patch_id":"' + ("0" * 64) + '",' + raw[1:]
    with pytest.raises(PatchValidationError):
        load_semantic_patch(raw)


def test_resealed_bad_anchor_or_missing_operation_fails_static_coverage() -> None:
    item = case("scene insertion 1")
    patch = compile_semantic_patch(item.before, item.after, **arguments(item))
    (insert,) = patch.operations
    assert isinstance(insert, Insert)
    bad = insert.model_copy(update={"anchor": insert.anchor.model_copy(update={"after_id": None})})
    bad = bad.model_copy(update={"id": op_id(bad)})
    for operations in ((bad,), ()):
        mismatched = patch.model_copy(
            update={
                "operations": operations,
                "patch_id": patch_id(patch.header, operations),
            }
        )
        with pytest.raises(PatchValidationError, match="operation"):
            validate_semantic_patch(mismatched)


def test_unrelated_and_omitted_alignment() -> None:
    item = case("long Unicode text alignment fallback")
    args = arguments(item)
    diff = semantic_diff(item.before, item.after, **args)
    assert diff.summary.omitted_text_details == 1
    patch = compile_semantic_patch(item.before, item.after, **args, diff=diff)
    assert "β" in dump_semantic_patch(patch)
    unrelated = IdentityEngine().initialize(item.after, lineage_id="unrelated", revision_id="B")
    with pytest.raises(PatchCompilationError, match="ancestor"):
        compile_semantic_patch(
            item.before,
            item.after,
            before_snapshot=args["before_snapshot"],
            after_snapshot=unrelated,
        )


def test_deterministic_across_hash_seeds() -> None:
    script = f"""
from runpy import run_path
from rtfs.core.revision import compile_semantic_patch, dump_semantic_patch
from rtfs.identity import IdentityEngine
m = run_path({str(CORPUS_PATH)!r})
s = next(s for s in m['scenarios']() if s.name == 'identity modified and reversed')
e = IdentityEngine()
a = e.initialize(s.before, lineage_id='patch', revision_id='A')
b = e.advance(s.before, s.after, base_snapshot=a, target_revision_id='B').snapshot
patch = compile_semantic_patch(s.before, s.after, before_snapshot=a, after_snapshot=b)
print(dump_semantic_patch(patch))
"""
    outputs = [
        subprocess.check_output(
            [sys.executable, "-c", script], env={**os.environ, "PYTHONHASHSEED": seed}
        )
        for seed in ("1", "991")
    ]
    assert outputs[0] == outputs[1]


def test_checked_in_fountain_example_and_schema() -> None:
    from rtfs import parse_file_v2
    from rtfs.core.revision import SemanticPatch

    repo = Path(__file__).resolve().parents[2]
    base = repo / "benchmarks" / "patch"
    a = parse_file_v2(base / "example-before.fountain", title="Gallery").document
    b = parse_file_v2(base / "example-after.fountain", title="Gallery").document
    for document in (a, b):
        document.metadata.url = ""
    engine = IdentityEngine(LineageConfig(scene=SemanticDiffConfig().scene))
    root = engine.initialize(a, lineage_id="gallery", revision_id="A")
    final = engine.advance(a, b, base_snapshot=root, target_revision_id="B").snapshot
    patch = compile_semantic_patch(a, b, before_snapshot=root, after_snapshot=final)
    assert [operation.op for operation in patch.operations] == ["replace", "insert", "order"]
    assert dump_semantic_patch(patch) + "\n" == (base / "example-patch.json").read_text()
    schema_path = repo / "docs" / "schema.semantic-patch.v1.json"
    assert json.loads(schema_path.read_bytes()) == SemanticPatch.model_json_schema()


def test_policy_rejects_multihop_instead_of_flattening_provenance() -> None:
    item = case("identical populated")
    a, b = bind(item)
    assert b
    engine = IdentityEngine(LineageConfig(scene=SemanticDiffConfig().scene))
    c = engine.advance(item.after, item.after, base_snapshot=b, target_revision_id="C").snapshot
    assert c
    with pytest.raises(PatchCompilationError) as exc:
        compile_semantic_patch(item.before, item.after, before_snapshot=a, after_snapshot=c)
    assert exc.value.code == "unsupported_history"


def test_normalized_title_page_key_collisions_fail_losslessly() -> None:
    from rtfs.core.models_v2 import TitlePageMetadata

    item = case("identical empty")
    item.after.metadata.title_page = TitlePageMetadata(
        extra={"René": "actor", "Rene\u0301": "writer"}
    )
    with pytest.raises(PatchCompilationError) as exc:
        compile_semantic_patch(item.before, item.after, **arguments(item))
    assert exc.value.code == "unsupported_payload"
