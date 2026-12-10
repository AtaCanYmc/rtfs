"""Hand-authored inputs and labels for 19A. Labels use zero-based AST locations."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from rtfs.core.models import RawScript, ScriptMetadata
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueSegment,
    DialogueV2,
    DualDialogueGroup,
    InlineSpan,
    LyricElement,
    NoteElement,
    PageBreakElement,
    RevisionMetadata,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
    SectionElement,
    ShotElement,
    SourceSpan,
    SynopsisElement,
    TitlePageMetadata,
    TransitionV2,
)
from rtfs.core.revision import SemanticDiffConfig
from rtfs.exporters.v2 import export_fdx_v2
from rtfs.identity import IdentityDecision, IdentityEngine, SceneMatchingConfig
from rtfs.parsers.fdx_v2 import FdxParserV2
from rtfs.parsers.fountain_v2 import FountainParserV2

Address = tuple[int | None, tuple[int, ...]]
Field = tuple[str, Any, Any]

BEATS = (
    "Brass gears rattle against the rusted casing.",
    "Ivory shutters tremble beside the balcony.",
    "Green curtains fall across the stage.",
    "Amber lanterns flicker above the rafters.",
    "Marble tiles crack beneath the piano.",
    "Paper cranes drift through the skylight.",
)
DOC = (None, ())
S0 = (0, ())
E0 = (0, (0,))
P0 = (None, (0,))


@dataclass(frozen=True)
class Label:
    kind: str
    entity: str
    before: tuple[Address, ...]
    after: tuple[Address, ...]
    fields: tuple[Field, ...] = ()


def placed(kind, entity, left=None, right=None, *fields):
    return Label(
        kind,
        entity,
        () if left is None else (left,),
        () if right is None else (right,),
        fields,
    )


@dataclass
class Scenario:
    name: str
    before: ScriptDocumentV2
    after: ScriptDocumentV2
    expected: list[Label] = field(default_factory=list)
    status: str = "complete"
    config: SemanticDiffConfig = field(default_factory=SemanticDiffConfig)
    identity: str | None = None
    candidate: str | None = None
    detail_omitted: bool = False
    provenance_control: bool = False


def scene(index, *beats, heading=None):
    return SceneV2(
        id=f"s{index}",
        scene_number=index + 1,
        heading=heading or f"INT. GALLERY {index} - NIGHT",
        elements=[ActionV2(id=f"s{index}-a{j}", text=beat) for j, beat in enumerate(beats)],
    )


def doc(*scenes):
    return ScriptDocumentV2(
        metadata=ScriptMetadataV2(title="Gallery", source="fixture", url=""), scenes=list(scenes)
    )


def parse_inline(content, format):
    parser = FountainParserV2() if format == "fountain" else FdxParserV2()
    return parser.parse_v2(
        RawScript(
            content=content,
            content_type=format,
            metadata=ScriptMetadata(title="Gallery", source="fixture", url=""),
        )
    ).document


def snapshots(case):
    engine = IdentityEngine()
    a = engine.initialize(case.before, lineage_id="gallery", revision_id="A")
    if case.identity in ("split", "merge"):
        staged = engine.advance(case.before, case.after, base_snapshot=a, target_revision_id="B")
        (pending,) = staged.pending
        continuation = (pending.target if case.identity == "split" else pending.base)[0]
        decision = IdentityDecision(
            kind="accept_transformation",
            context_key=staged.context_key,
            candidate_index=0,
            continuation=continuation,
        )
        decisions = (decision,)
    else:
        decisions = ()
    target = engine.advance(
        case.before, case.after, base_snapshot=a, target_revision_id="B", decisions=decisions
    ).snapshot
    if target is None:
        raise AssertionError(f"Identity fixture {case.name} did not finalize")
    if case.identity == "invalid":
        a = a.model_copy(update={"checksum": "0" * 64})
    return {"before_snapshot": a, "after_snapshot": target}


def structural(kind):
    single = doc(scene(0, *BEATS, heading="INT. THEATER - NIGHT"))
    fragments = doc(
        scene(0, *BEATS[:4], heading="INT. THEATER - NIGHT"),
        scene(1, *BEATS[4:], heading="EXT. GARDEN - DAY"),
    )
    return (single, fragments) if kind == "split" else (fragments, single)


def _document_cases():
    a = doc(scene(0, *BEATS))
    yield Scenario("identical populated", a, a)
    yield Scenario("identical empty", doc(), doc())
    for name, key, value in (
        ("literal Turkish case", "title", "GALLERY"),
        ("writer credit", "writers", ["İpek Yılmaz", "Renée"]),
        ("release year", "year", 2002),
        ("series metadata", "media_type", "tv"),
    ):
        b = a.model_copy(deep=True)
        setattr(b.metadata, key, value)
        yield Scenario(
            name,
            a,
            b,
            [
                placed(
                    "modified",
                    "document",
                    DOC,
                    DOC,
                    (
                        key,
                        getattr(a.metadata, key),
                        value,
                    ),
                )
            ],
        )
    b = a.model_copy(deep=True)
    b.metadata.title_page = TitlePageMetadata(
        title="Gallery",
        credit="Written by",
        author="İpek",
        extra={"Art": "R. Wu"},
    )
    title_page = {
        "title": "Gallery",
        "credit": "Written by",
        "author": "İpek",
        "source": None,
        "draft_date": None,
        "contact": None,
        "copyright": None,
        "extra": [["Art", "R. Wu"]],
    }
    yield Scenario(
        "title page",
        a,
        b,
        [placed("modified", "document", DOC, DOC, ("title_page", None, title_page))],
    )
    b = a.model_copy(deep=True)
    b.metadata.revisions = [RevisionMetadata(label="Blue", color="blue", page_numbers=[3, 1, 3])]
    yield Scenario(
        "revision metadata",
        a,
        b,
        [
            placed(
                "modified",
                "document",
                DOC,
                DOC,
                (
                    "revisions",
                    [],
                    [{"label": "Blue", "color": "blue", "date": None, "page_numbers": [1, 3]}],
                ),
            )
        ],
    )
    for key, value in (
        ("source", "local"),
        ("url", "file:///tmp/gallery"),
        ("format", "fdx"),
    ):
        b = a.model_copy(deep=True)
        setattr(b.metadata, key, value)
        yield Scenario(f"provenance {key}", a, b, provenance_control=True)
    b = a.model_copy(deep=True)
    b.scenes[0].id = "regenerated"
    b.scenes[0].scene_number = 90
    b.scenes[0].elements[0].id = "new-parser-action"
    b.scenes[0].elements[0].span = SourceSpan(page=3, bbox=(1.0, 2.0, 3.0, 4.0))
    yield Scenario(
        "provenance IDs, offsets, coordinates and ordinal", a, b, provenance_control=True
    )
    a = parse_inline("INT. KITCHEN - DAY\n\nA nickel kettle rocks on the stove.", "fountain")
    b = parse_inline(export_fdx_v2(a).content, "fdx")
    yield Scenario("Fountain and FDX same semantics", a, b, provenance_control=True)


def _scene_cases():
    a = doc(scene(0, *BEATS[:2]), scene(1, *BEATS[2:4]), scene(2, *BEATS[4:]))
    third = scene(3, "An owl gazes at the telescope.", "A white comet streaks past Jupiter.")
    for index in range(4):
        items = a.scenes.copy()
        items.insert(index, third)
        b = doc(*items)
        address = (index, ())
        yield Scenario(f"scene insertion {index}", a, b, [placed("added", "scene", None, address)])
        yield Scenario(f"scene deletion {index}", b, a, [placed("removed", "scene", address)])
    reversal = doc(*reversed(a.scenes))
    yield Scenario(
        "reverse all scenes",
        a,
        reversal,
        [placed("reordered", "scene", (i, ()), (2 - i, ())) for i in (0, 1, 2)],
    )
    for key, value in (
        ("external_scene_number", "4B"),
        ("location", "North Gallery"),
        ("int_ext", "EXT"),
        ("time_of_day", "DAWN"),
        ("heading", "INT. GALLERY 0 - DAWN"),
    ):
        b = a.model_copy(deep=True)
        setattr(b.scenes[0], key, value)
        yield Scenario(
            f"scene {key}",
            a,
            b,
            [
                placed(
                    "modified",
                    "scene",
                    S0,
                    S0,
                    (key, getattr(a.scenes[0], key), value),
                )
            ],
        )
    b = reversal.model_copy(deep=True)
    b.scenes[2].external_scene_number = "A1"
    yield Scenario(
        "identity modified and reversed",
        a,
        b,
        [placed("reordered", "scene", (i, ()), (2 - i, ())) for i in (0, 1, 2)]
        + [placed("modified", "scene", S0, (2, ()), ("external_scene_number", None, "A1"))],
        identity="verified",
    )
    b = a.model_copy(deep=True)
    b.metadata.title = "Gallery Draft"
    yield Scenario("invalid snapshot binding checksum", a, b, identity="invalid")
    repeated = doc(scene(4, *BEATS), scene(5, *BEATS, heading="INT. GALLERY 4 - NIGHT"))
    yield Scenario("ambiguous repeated scenes", repeated, repeated, status="unresolved")
    yield Scenario(
        "exhausted scene candidates with independent edit",
        repeated,
        repeated.model_copy(
            update={"metadata": ScriptMetadataV2(title="Draft", source="fixture", url="")}
        ),
        [placed("modified", "document", DOC, DOC, ("title", "Gallery", "Draft"))],
        status="partial",
        config=SemanticDiffConfig(scene=SceneMatchingConfig(max_pair_evaluations=1)),
    )


def _element_cases():
    text = "The silver lantern swings above the stairs."
    for cls, target in (
        (ActionV2, "The silver lantern swings above the stairs again."),
        (TransitionV2, "DISSOLVE TO THE SILVER LANTERN:"),
        (ShotElement, "CLOSE ON the silver lantern above the stairs."),
        (SectionElement, "The silver lantern swings above the stairs again."),
        (SynopsisElement, "The silver lantern swings above the stairs again."),
        (NoteElement, "The silver lantern swings above the stairs again."),
        (LyricElement, "The silver lantern swings above the stairs again."),
    ):
        literal = "CUT TO THE SILVER LANTERN:" if cls is TransitionV2 else text
        a = doc(scene(0, *BEATS))
        a.scenes[0].elements.insert(0, cls(id="special-element", text=literal))
        b = a.model_copy(deep=True)
        b.scenes[0].elements[0].text = target
        yield Scenario(
            f"edited {cls.__name__}",
            a,
            b,
            [
                placed("modified", "scene_element", E0, E0, ("text", literal, target)),
                placed("modified", "scene", S0, S0),
            ],
        )
    a = doc(scene(0, *BEATS))
    a.scenes[0].elements.insert(0, PageBreakElement(id="page", page_number=3))
    b = a.model_copy(deep=True)
    b.scenes[0].elements[0].page_number = 4
    yield Scenario(
        "page number metadata",
        a,
        b,
        [
            placed("modified", "scene_element", E0, E0, ("page_number", 3, 4)),
            placed("modified", "scene", S0, S0),
        ],
    )
    a = doc(scene(0, *BEATS))
    b = a.model_copy(deep=True)
    b.scenes[0].elements = (
        b.scenes[0].elements[1:2] + b.scenes[0].elements[:1] + b.scenes[0].elements[2:]
    )
    yield Scenario(
        "element reorder",
        a,
        b,
        [
            placed("reordered", "scene_element", E0, (0, (1,))),
            placed("reordered", "scene_element", (0, (1,)), E0),
            placed("modified", "scene", S0, S0),
        ],
    )
    b = a.model_copy(deep=True)
    b.scenes[0].elements.insert(1, NoteElement(id="note", text="Check the applause cue."))
    yield Scenario(
        "element insertion",
        a,
        b,
        [
            placed("added", "scene_element", None, (0, (1,))),
            placed("modified", "scene", S0, S0),
        ],
    )
    yield Scenario(
        "element deletion",
        b,
        a,
        [
            placed("removed", "scene_element", (0, (1,))),
            placed("modified", "scene", S0, S0),
        ],
    )
    a = doc()
    a.preamble = [ActionV2(id="pre", text=text)]
    b = doc()
    b.preamble = [ActionV2(id="pre", text=text, inline_spans=[InlineSpan(text=text, italic=True)])]
    yield Scenario(
        "intro formatting",
        a,
        b,
        [
            placed(
                "modified",
                "preamble_element",
                P0,
                P0,
                (
                    "inline",
                    None,
                    [[text, False, True, False, False]],
                ),
            ),
        ],
    )
    c = doc()
    c.preamble = [
        ActionV2(
            id="pre",
            text=text,
            inline_spans=[
                InlineSpan(text=text[:10], italic=True),
                InlineSpan(text=text[10:], italic=True),
            ],
        )
    ]
    yield Scenario("equivalent format runs", b, c, provenance_control=True)
    yield Scenario("preamble insertion", doc(), a, [placed("added", "preamble_element", None, P0)])
    yield Scenario("preamble deletion", a, doc(), [placed("removed", "preamble_element", P0)])
    a = doc(scene(0, BEATS[0], BEATS[0], *BEATS[1:]))
    yield Scenario("ambiguous repeated elements", a, a, status="partial")


def _dialogue_cases():
    cue_line = "Carry the silver lantern quietly upstairs."
    other_line = "Watch the shadow above the red curtain."
    a = doc(scene(0, *BEATS))
    speaker = DialogueV2(
        id="talk",
        character="ALICE",
        segments=[
            DialogueSegment(kind="parenthetical", text="(very softly)"),
            DialogueSegment(kind="line", text=cue_line),
            DialogueSegment(kind="line", text=other_line),
        ],
    )
    talking = a.model_copy(deep=True)
    talking.scenes[0].elements.insert(0, speaker)
    aggregate = [placed("modified", "scene_element", E0, E0), placed("modified", "scene", S0, S0)]
    yield Scenario(
        "dialogue added",
        a,
        talking,
        [
            placed("added", "scene_element", None, E0),
            placed("modified", "scene", S0, S0),
        ],
    )
    yield Scenario(
        "dialogue removed",
        talking,
        a,
        [
            placed("removed", "scene_element", E0),
            placed("modified", "scene", S0, S0),
        ],
    )
    cases = (
        ("cue case", "Alice", None, (("cue", "ALICE", "Alice"),)),
        (
            "cue modifier",
            "ALICE (O.S.)",
            None,
            (
                ("cue", "ALICE", "ALICE (O.S.)"),
                ("modifiers", [], ["O.S."]),
            ),
        ),
        ("parenthetical edit", None, (0, "(very softly, then pause)"), ()),
        ("dialogue text edit", None, (1, "Carry the silver lantern quietly upstairs now."), ()),
    )
    for name, cue, edit, fields in cases:
        b = talking.model_copy(deep=True)
        event = b.scenes[0].elements[0]
        if cue is not None:
            event.character = cue
            expected = [
                placed("modified", "scene_element", E0, E0, *fields),
                aggregate[1],
            ]
        else:
            index, text = edit
            old = event.segments[index].text
            event.segments[index].text = text
            ref = (0, (0, index))
            expected = [
                placed("modified", "dialogue_segment", ref, ref, ("text", old, text)),
                *aggregate,
            ]
        yield Scenario(name, talking, b, expected)
    b = talking.model_copy(deep=True)
    b.scenes[0].elements[0].segments.pop(0)
    yield Scenario(
        "remove parenthetical",
        talking,
        b,
        [
            placed("removed", "dialogue_segment", (0, (0, 0))),
            *aggregate,
        ],
    )
    yield Scenario(
        "add parenthetical",
        b,
        talking,
        [
            placed("added", "dialogue_segment", None, (0, (0, 0))),
            *aggregate,
        ],
    )
    b = talking.model_copy(deep=True)
    segs = b.scenes[0].elements[0].segments
    segs[1], segs[2] = segs[2], segs[1]
    yield Scenario(
        "line reorder",
        talking,
        b,
        [
            placed("reordered", "dialogue_segment", (0, (0, 1)), (0, (0, 2))),
            placed("reordered", "dialogue_segment", (0, (0, 2)), (0, (0, 1))),
            *aggregate,
        ],
    )
    b = talking.model_copy(deep=True)
    delivery = b.scenes[0].elements[0]
    delivery.lines = [cue_line, other_line]
    delivery.parentheticals = ["(very softly)"]
    delivery.segments = []
    yield Scenario("legacy lists with equivalent per-kind content", talking, b)
    a.scenes[0].elements.insert(
        0,
        DualDialogueGroup(
            id="dual",
            turns=[
                speaker.model_copy(deep=True),
                DialogueV2(id="bob", character="BOB", lines=["Follow the shadows."]),
            ],
        ),
    )
    b = a.model_copy(deep=True)
    b.scenes[0].elements[0].turns.reverse()
    yield Scenario(
        "reorder dual turns",
        a,
        b,
        [
            placed("reordered", "dual_turn", (0, (0, 0)), (0, (0, 1))),
            placed("reordered", "dual_turn", (0, (0, 1)), (0, (0, 0))),
            *aggregate,
        ],
    )


def scenarios():
    yield from _document_cases()
    yield from _scene_cases()
    yield from _element_cases()
    yield from _dialogue_cases()
    for kind in ("split", "merge"):
        a, b = structural(kind)
        yield Scenario(f"unaccepted {kind}", a, b, status="unresolved", candidate=kind)
        a_ids = (S0,) if kind == "split" else (S0, (1, ()))
        b_ids = (S0, (1, ())) if kind == "split" else (S0,)
        expected = [Label(kind, "scene", a_ids, b_ids)]
        for index in (0, 1):
            x, y = (0, (index + 4,)), (1, (index,))
            if kind == "merge":
                x, y = y, x
            expected.append(placed("reparented", "scene_element", x, y))
        yield Scenario(f"accepted {kind}", a, b, expected, identity=kind)
    a, b = doc(), doc()
    a.metadata.title, b.metadata.title = "α" * 5_000, "β" + "α" * 4_999
    yield Scenario(
        "long Unicode text alignment fallback",
        a,
        b,
        [
            placed("modified", "document", DOC, DOC, ("title", a.metadata.title, b.metadata.title)),
        ],
        detail_omitted=True,
    )
