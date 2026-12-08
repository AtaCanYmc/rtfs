from __future__ import annotations

import hashlib
import itertools
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from rtfs.core.models import Action, Dialogue, ScriptDocument
from rtfs.parsers.base import normalize_character_name


@dataclass(frozen=True)
class CharacterEdge:
    source: str
    target: str
    weight: int
    scenes: tuple[int, ...]


@dataclass(frozen=True)
class CharacterGraph:
    nodes: dict[str, int]
    edges: list[CharacterEdge]


def build_character_graph(doc: ScriptDocument) -> CharacterGraph:
    """Build a weighted character co-occurrence graph with scene references."""
    node_turns: dict[str, int] = defaultdict(int)
    edge_scenes: dict[tuple[str, str], list[int]] = defaultdict(list)

    for scene in doc.scenes:
        present: set[str] = set()
        for el in scene.elements:
            if isinstance(el, Dialogue):
                char = normalize_character_name(el.character)
                if char:
                    node_turns[char] += 1
                    present.add(char)
        for a, b in itertools.combinations(sorted(present), 2):
            edge_scenes[(a, b)].append(scene.scene_number)

    edges = [
        CharacterEdge(source=a, target=b, weight=len(sc), scenes=tuple(sc))
        for (a, b), sc in sorted(edge_scenes.items())
    ]
    return CharacterGraph(nodes=dict(sorted(node_turns.items())), edges=edges)


def export_graphml(graph: CharacterGraph) -> str:
    """Export CharacterGraph to GraphML XML."""
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<graphml xmlns="http://graphml.graphdrawing.org/xmlns">',
        '  <key id="turns" for="node" attr.name="turns" attr.type="int"/>',
        '  <key id="weight" for="edge" attr.name="weight" attr.type="int"/>',
        '  <graph id="rtfs" edgedefault="undirected">',
    ]
    for node, turns in graph.nodes.items():
        nid = escape(node)
        lines.append(f'    <node id="{nid}"><data key="turns">{turns}</data></node>')
    for idx, edge in enumerate(graph.edges):
        lines.append(
            f'    <edge id="e{idx}" source="{escape(edge.source)}" target="{escape(edge.target)}">'
            f'<data key="weight">{edge.weight}</data></edge>'
        )
    lines.extend(["  </graph>", "</graphml>"])
    return "\n".join(lines) + "\n"


def export_cytoscape(graph: CharacterGraph) -> dict[str, Any]:
    """Export CharacterGraph to Cytoscape.js JSON format."""
    return {
        "elements": {
            "nodes": [
                {"data": {"id": node, "label": node, "turns": turns}}
                for node, turns in graph.nodes.items()
            ],
            "edges": [
                {
                    "data": {
                        "id": f"e{idx}",
                        "source": edge.source,
                        "target": edge.target,
                        "weight": edge.weight,
                        "scenes": list(edge.scenes),
                    }
                }
                for idx, edge in enumerate(graph.edges)
            ],
        }
    }


@dataclass(frozen=True)
class CharacterTimeline:
    character: str
    scenes: tuple[int, ...]
    first_scene: int
    last_scene: int
    dialogue_turns: int
    word_count: int


def build_character_timelines(doc: ScriptDocument) -> list[CharacterTimeline]:
    """Build deterministic per-character scene presence and dialogue timelines."""
    scenes_map: dict[str, list[int]] = defaultdict(list)
    turns_map: dict[str, int] = defaultdict(int)
    words_map: dict[str, int] = defaultdict(int)

    for scene in doc.scenes:
        seen_in_scene: set[str] = set()
        for el in scene.elements:
            if isinstance(el, Dialogue):
                char = normalize_character_name(el.character)
                if not char:
                    continue
                turns_map[char] += 1
                words_map[char] += len(el.lines.split())
                if char not in seen_in_scene:
                    scenes_map[char].append(scene.scene_number)
                    seen_in_scene.add(char)

    timelines = [
        CharacterTimeline(
            character=char,
            scenes=tuple(sc),
            first_scene=sc[0],
            last_scene=sc[-1],
            dialogue_turns=turns_map[char],
            word_count=words_map[char],
        )
        for char, sc in sorted(scenes_map.items())
    ]
    return timelines


@dataclass(frozen=True)
class PacingMetrics:
    total_scenes: int
    avg_words_per_scene: float
    dialogue_to_action_ratio: float
    shortest_scene: int | None
    longest_scene: int | None


def analyze_narrative_pacing(doc: ScriptDocument) -> PacingMetrics:
    """Compute measurable pacing metrics from scene word counts and dialogue/action ratio."""
    if not doc.scenes:
        return PacingMetrics(0, 0.0, 0.0, None, None)

    scene_words: list[tuple[int, int]] = []
    dialogue_words = 0
    action_words = 0
    for scene in doc.scenes:
        w = 0
        for el in scene.elements:
            if isinstance(el, Dialogue):
                dw = len(el.lines.split())
                dialogue_words += dw
                w += dw
            elif isinstance(el, Action):
                aw = len(el.text.split())
                action_words += aw
                w += aw
        scene_words.append((scene.scene_number, w))

    total_words = sum(w for _, w in scene_words)
    shortest = min(scene_words, key=lambda x: x[1])[0]
    longest = max(scene_words, key=lambda x: x[1])[0]
    ratio = dialogue_words / max(1, action_words)
    return PacingMetrics(
        total_scenes=len(doc.scenes),
        avg_words_per_scene=round(total_words / len(doc.scenes), 2),
        dialogue_to_action_ratio=round(ratio, 3),
        shortest_scene=shortest,
        longest_scene=longest,
    )


def compute_script_fingerprint(doc: ScriptDocument) -> str:
    """Compute a format-independent SHA-256 fingerprint of normalized scene headings & text."""
    h = hashlib.sha256()
    for scene in doc.scenes:
        h.update(scene.heading.strip().upper().encode("utf-8"))
        for el in scene.elements:
            if isinstance(el, Dialogue):
                h.update(normalize_character_name(el.character).encode("utf-8"))
                h.update(" ".join(el.lines.split()).encode("utf-8"))
            elif isinstance(el, Action):
                h.update(" ".join(el.text.split()).encode("utf-8"))
    return h.hexdigest()


@dataclass(frozen=True)
class RevisionDelta:
    base_hash: str
    target_hash: str
    inserted_scenes: list[int] = field(default_factory=list)
    deleted_scenes: list[int] = field(default_factory=list)
    modified_scenes: list[int] = field(default_factory=list)
    moved_scenes: list[tuple[int, int]] = field(default_factory=list)


def _scene_digest(doc: ScriptDocument) -> list[tuple[int, str, str]]:
    out: list[tuple[int, str, str]] = []
    for s in doc.scenes:
        body = "|".join(el.lines if isinstance(el, Dialogue) else el.text for el in s.elements)
        out.append(
            (
                s.scene_number,
                s.heading.strip().upper(),
                hashlib.sha256(body.encode("utf-8")).hexdigest(),
            )
        )
    return out


def compare_revisions(base: ScriptDocument, target: ScriptDocument) -> RevisionDelta:
    """Scene-aware revision comparison detecting insertions, deletions, moves, and edits."""
    base_d = _scene_digest(base)
    target_d = _scene_digest(target)

    base_by_hash = {digest: num for num, _, digest in base_d}
    target_by_hash = {digest: num for num, _, digest in target_d}
    base_by_num = {num: (heading, digest) for num, heading, digest in base_d}
    target_by_num = {num: (heading, digest) for num, heading, digest in target_d}

    inserted: list[int] = []
    deleted: list[int] = []
    modified: list[int] = []
    moved: list[tuple[int, int]] = []

    for num, heading, digest in target_d:
        if digest in base_by_hash:
            if base_by_hash[digest] != num:
                moved.append((base_by_hash[digest], num))
        elif num in base_by_num and base_by_num[num][0] == heading:
            modified.append(num)
        else:
            inserted.append(num)

    for num, heading, digest in base_d:
        if digest not in target_by_hash:
            if num not in target_by_num or target_by_num[num][0] != heading:
                deleted.append(num)

    return RevisionDelta(
        base_hash=compute_script_fingerprint(base),
        target_hash=compute_script_fingerprint(target),
        inserted_scenes=inserted,
        deleted_scenes=deleted,
        modified_scenes=modified,
        moved_scenes=moved,
    )


class LocalCorpusIndex:
    """Lightweight SQLite-backed searchable local screenplay corpus index (stdlib sqlite3)."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self._conn = sqlite3.connect(str(db_path))
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS scenes (
                fingerprint TEXT NOT NULL,
                title TEXT NOT NULL,
                scene_number INTEGER NOT NULL,
                heading TEXT NOT NULL,
                body TEXT NOT NULL,
                PRIMARY KEY (fingerprint, scene_number)
            )
            """
        )
        self._conn.commit()

    def index_document(self, doc: ScriptDocument) -> str:
        fp = compute_script_fingerprint(doc)
        rows = []
        for s in doc.scenes:
            body = "\n".join(
                f"{el.character}: {el.lines}" if isinstance(el, Dialogue) else el.text
                for el in s.elements
            )
            rows.append((fp, doc.metadata.title, s.scene_number, s.heading, body))
        self._conn.executemany(
            "INSERT OR REPLACE INTO scenes (fingerprint, title, scene_number, heading, body) "
            "VALUES (?, ?, ?, ?, ?)",
            rows,
        )
        self._conn.commit()
        return fp

    def search(self, keyword: str, limit: int = 20) -> list[dict[str, Any]]:
        pattern = f"%{keyword.strip()}%"
        cur = self._conn.execute(
            "SELECT fingerprint, title, scene_number, heading FROM scenes "
            "WHERE body LIKE ? OR heading LIKE ? LIMIT ?",
            (pattern, pattern, max(1, limit)),
        )
        return [
            {
                "fingerprint": r[0],
                "title": r[1],
                "scene_number": r[2],
                "heading": r[3],
            }
            for r in cur.fetchall()
        ]

    def close(self) -> None:
        self._conn.close()
