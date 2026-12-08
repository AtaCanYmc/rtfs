from __future__ import annotations

from rtfs.core.intelligence import (
    LocalCorpusIndex,
    analyze_narrative_pacing,
    build_character_graph,
    build_character_timelines,
    compare_revisions,
    compute_script_fingerprint,
    export_cytoscape,
    export_graphml,
)
from rtfs.core.models import Action, Dialogue, Scene, ScriptDocument, ScriptMetadata


def _sample_doc() -> ScriptDocument:
    return ScriptDocument(
        metadata=ScriptMetadata(title="Sample", source="fountain", url="https://example.com/s"),
        scenes=[
            Scene(
                scene_number=1,
                heading="INT. LAB - DAY",
                elements=[
                    Action(text="Alice checks the terminal."),
                    Dialogue(character="ALICE (V.O.)", lines="System online."),
                    Dialogue(character="BOB", lines="Confirmed."),
                ],
            ),
            Scene(
                scene_number=2,
                heading="EXT. ROOF - NIGHT",
                elements=[
                    Dialogue(character="ALICE", lines="Look at the sky."),
                    Dialogue(character="CAROL", lines="Incredible."),
                ],
            ),
        ],
    )


def test_character_graph_and_exports() -> None:
    doc = _sample_doc()
    graph = build_character_graph(doc)
    assert graph.nodes == {"ALICE": 2, "BOB": 1, "CAROL": 1}
    assert len(graph.edges) == 2
    assert graph.edges[0].source == "ALICE"
    assert graph.edges[0].target == "BOB"
    assert graph.edges[0].weight == 1
    assert graph.edges[0].scenes == (1,)

    gml = export_graphml(graph)
    assert "<graphml" in gml
    assert 'id="ALICE"' in gml

    cy = export_cytoscape(graph)
    assert len(cy["elements"]["nodes"]) == 3
    assert len(cy["elements"]["edges"]) == 2


def test_character_timelines_and_pacing() -> None:
    doc = _sample_doc()
    timelines = {t.character: t for t in build_character_timelines(doc)}
    assert timelines["ALICE"].scenes == (1, 2)
    assert timelines["ALICE"].first_scene == 1
    assert timelines["ALICE"].last_scene == 2
    assert timelines["ALICE"].dialogue_turns == 2

    pacing = analyze_narrative_pacing(doc)
    assert pacing.total_scenes == 2
    assert pacing.avg_words_per_scene > 0
    assert pacing.dialogue_to_action_ratio > 0


def test_fingerprint_and_revision_comparison() -> None:
    base = _sample_doc()
    assert compute_script_fingerprint(base) == compute_script_fingerprint(base)

    # Swap scene 1 & 2 -> moved scenes; modify scene 1 -> modified
    target = ScriptDocument(
        metadata=base.metadata,
        scenes=[
            Scene(
                scene_number=1,
                heading="INT. LAB - DAY",
                elements=[Action(text="Alice reboots the terminal.")],
            ),
            Scene(
                scene_number=2,
                heading="EXT. ROOF - NIGHT",
                elements=base.scenes[1].elements,
            ),
        ],
    )
    delta = compare_revisions(base, target)
    assert delta.base_hash != delta.target_hash
    assert 1 in delta.modified_scenes


def test_local_corpus_index_search() -> None:
    doc = _sample_doc()
    idx = LocalCorpusIndex(":memory:")
    try:
        fp = idx.index_document(doc)
        assert len(fp) == 64
        hits = idx.search("terminal")
        assert len(hits) == 1
        assert hits[0]["scene_number"] == 1
    finally:
        idx.close()
