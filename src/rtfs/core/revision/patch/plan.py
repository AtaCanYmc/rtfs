from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from typing import Any

from rtfs.core.identity.snapshot import LineageRelationship

from .models import Anchor, Collection, Endpoint, Header, NodeState, PatchValidationError
from .projection import semantic_digest

Scope = tuple[str, str | None]


def _scope(row: NodeState) -> Scope:
    if row.kind == "scene":
        return ("scenes", None)
    if row.kind == "preamble_element":
        return ("preamble", None)
    return ("children", row.parent_id)


def _require(condition: object, message: str) -> None:
    if not condition:
        raise PatchValidationError("invalid_graph", message)


class Index:
    def __init__(self, endpoint: Endpoint) -> None:
        self.rows: dict[str, NodeState] = {}
        self.siblings: dict[Scope, list[str]] = defaultdict(list)
        for row in endpoint.nodes:
            _require(row.logical_id not in self.rows, "Duplicate logical identity")
            _require(row.logical_id.startswith(row.kind + ":"), "Logical identity kind mismatch")
            parent = self.rows.get(row.parent_id) if row.parent_id is not None else None
            _require(row.parent_id is None or parent is not None, "Missing or out-of-order parent")
            if row.kind == "scene":
                valid = parent is None and row.subtype == "scene"
            elif row.kind == "dialogue_segment":
                valid = (
                    parent is not None
                    and parent.subtype == "dialogue"
                    and row.subtype in ("line", "parenthetical")
                )
            elif row.kind == "dual_turn":
                valid = (
                    parent is not None
                    and parent.subtype == "dual_dialogue"
                    and row.subtype == "dialogue"
                )
            else:
                valid = row.subtype not in ("line", "parenthetical", "scene") and (
                    (parent is None and row.kind == "preamble_element")
                    or (
                        parent is not None
                        and parent.kind == "scene"
                        and row.kind == "scene_element"
                    )
                )
            _require(valid, "Invalid identity parent or subtype")
            group = self.siblings[_scope(row)]
            _require(row.index == len(group), "Sibling indices must be contiguous")
            group.append(row.logical_id)
            self.rows[row.logical_id] = row
        traversal = tuple(
            row
            for root_scope in (("preamble", None), ("scenes", None))
            for key in self.siblings.get(root_scope, ())
            for row in self.subtree(key)
        )
        _require(traversal == endpoint.nodes, "Endpoint rows must be in canonical preorder")
        _require(
            endpoint.semantic_digest == semantic_digest(endpoint.metadata_digest, endpoint.nodes),
            "Endpoint semantic digest mismatch",
        )
        for row in endpoint.nodes:
            if row.subtype == "dual_dialogue":
                _require(
                    len(self.siblings.get(("children", row.logical_id), ())) >= 2,
                    "Dual dialogue requires at least two turns",
                )

    def subtree(self, key: str) -> Iterator[NodeState]:
        yield self.rows[key]
        for child in self.siblings.get(("children", key), ()):
            yield from self.subtree(child)

    def anchor(self, row: NodeState) -> Anchor:
        scope = _scope(row)
        kind, parent = scope
        return Anchor(
            collection=Collection.model_validate({"kind": kind, "parent_id": parent}),
            after_id=self.siblings[scope][row.index - 1] if row.index else None,
        )


def _members(index: Index, roots: tuple[str, ...]) -> tuple[NodeState, ...]:
    _require(len(set(roots)) == len(roots), "Duplicate transformation roots")
    for key in roots:
        _require(
            key in index.rows and index.rows[key].kind == "scene",
            "Transformation membership must reference endpoint scenes",
        )
    _require(
        tuple(sorted(roots, key=lambda key: index.rows[key].index)) == roots,
        "Transformation members must follow endpoint order",
    )
    return tuple(item for key in roots for item in index.subtree(key))


def plan(
    header: Header, relationships: tuple[LineageRelationship, ...]
) -> Iterator[dict[str, Any]]:
    a, b = Index(header.source), Index(header.target)
    covered_a: dict[str, int] = {}
    covered_b: dict[str, int] = {}
    for i, relation in enumerate(relationships):
        expected = (1, 2) if relation.kind == "split" else (2, 1)
        intersection = set(relation.base_ids) & set(relation.target_ids)
        _require(
            relation.revision_id == header.target.revision_id
            and (len(relation.base_ids), len(relation.target_ids)) == expected
            and intersection == ({relation.continuation_id} if relation.continuation_id else set()),
            "Invalid transformation arity, continuation or revision",
        )
        before, after = _members(a, relation.base_ids), _members(b, relation.target_ids)
        prior, current = {row.logical_id for row in before}, {row.logical_id for row in after}
        _require(
            not (prior & covered_a.keys() or current & covered_b.keys()),
            "Overlapping transformations",
        )
        covered_a.update(dict.fromkeys(prior, i))
        covered_b.update(dict.fromkeys(current, i))
        yield {
            "op": "transform",
            "relationship": relation,
            "before": before,
            "after": after,
            "allocated": tuple(row.logical_id for row in after if row.logical_id not in prior),
            "retired": tuple(row.logical_id for row in before if row.logical_id not in current),
        }
    for key, row in a.rows.items():
        other = b.rows.get(key)
        if other:
            _require(row.subtype == other.subtype, "Retained identity changed subtype")
            _require(
                covered_a.get(key) == covered_b.get(key),
                "Retained identity crossed a transformation boundary",
            )
            if key not in covered_a:
                _require(row.parent_id == other.parent_id, "Unproven cross-parent movement")
    if header.source.metadata_digest != header.target.metadata_digest:
        yield {"op": "replace", "target": None}
    for key, row in a.rows.items():
        if key in covered_a:
            continue
        if key in b.rows:
            if row.digest != b.rows[key].digest:
                yield {"op": "replace", "target": row}
        elif row.parent_id is None or row.parent_id in b.rows:
            removed = tuple(a.subtree(key))
            _require(
                all(item.logical_id not in b.rows for item in removed),
                "Removal subtree contains a retained identity",
            )
            yield {"op": "remove", "nodes": removed, "previous_anchor": a.anchor(row)}
    for key, row in b.rows.items():
        if (
            key not in covered_b
            and key not in a.rows
            and (row.parent_id is None or row.parent_id in a.rows)
        ):
            inserted = tuple(b.subtree(key))
            _require(
                all(item.logical_id not in a.rows for item in inserted),
                "Insertion subtree contains a retained identity",
            )
            yield {"op": "insert", "nodes": inserted, "anchor": b.anchor(row)}
    for scope in sorted(a.siblings.keys() | b.siblings.keys(), key=lambda p: (p[0], p[1] or "")):
        kind, parent = scope
        if parent is not None and (
            parent not in a.rows or parent not in b.rows or parent in covered_a
        ):
            continue
        before_ids = tuple(a.siblings.get(scope, ()))
        after_ids = tuple(b.siblings.get(scope, ()))
        shared = set(before_ids) & set(after_ids)
        reordered = tuple(key for key in before_ids if key in shared) != tuple(
            key for key in after_ids if key in shared
        )
        if reordered or (kind == "scenes" and relationships):
            yield {
                "op": "order",
                "collection": Collection.model_validate({"kind": kind, "parent_id": parent}),
                "before": before_ids,
                "after": after_ids,
            }
