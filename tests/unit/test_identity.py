from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import cast

import pytest

from rtfs import parse_file_v2
from rtfs.core.identity import (
    STRICT,
    TOLERANT,
    NormalizationConfig,
    NormalizationProfile,
    canonical_document_v2,
    character_cue_features,
    extract_document_features,
    extract_scene_features,
    fingerprint_document_v2,
    fingerprint_element_v2,
    fingerprint_scene_heading,
    fingerprint_scene_v2,
    normalize_scene_heading,
    normalize_text,
)
from rtfs.core.intelligence import compute_script_fingerprint
from rtfs.core.models import Action, Dialogue, Scene, ScriptDocument, ScriptMetadata, Transition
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
    SceneElementV2,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
    SectionElement,
    ShotElement,
    SourceSpan,
    SynopsisElement,
    TitlePageMetadata,
    TransitionV2,
    generate_v2_json_schema,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "identity"


def _scene(*elements: SceneElementV2) -> SceneV2:
    return SceneV2(
        id="scene-1", scene_number=1, heading="INT. KITCHEN - NIGHT", elements=list(elements)
    )


def _document(*scenes: SceneV2) -> ScriptDocumentV2:
    return ScriptDocumentV2(
        metadata=ScriptMetadataV2(title="Kettle", source="local", url="file:///kettle"),
        scenes=list(scenes),
    )


def _dialogue(character: str = "McClane (V.O.)") -> DialogueV2:
    return DialogueV2(
        id="dialogue",
        character=character,
        segments=[
            DialogueSegment(kind="parenthetical", text="softly"),
            DialogueSegment(kind="line", text="Ça va?"),
            DialogueSegment(kind="parenthetical", text="later"),
            DialogueSegment(kind="line", text="İyiyim."),
        ],
    )


def test_canonical_document_matches_sha256_and_preserves_ast() -> None:
    doc = _document(_scene(_dialogue(), ActionV2(id="act", text="The kettle sings.")))
    before = doc.model_dump(mode="json")
    canonical = canonical_document_v2(doc)
    assert canonical == canonical_document_v2(doc)
    assert fingerprint_document_v2(doc) == hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert fingerprint_document_v2(doc) == fingerprint_document_v2(doc.model_copy(deep=True))
    envelope = json.loads(canonical)
    assert envelope["entity"] == "document"
    assert envelope["normalization_version"] == envelope["fingerprint_version"] == "1"
    assert envelope["content"]["scenes"][0]["elements"][0]["cue"] == {
        "name": "McClane",
        "modifiers": ["V.O."],
    }
    features = extract_document_features(doc, config=STRICT)
    assert features.document_fingerprint == fingerprint_document_v2(doc)
    assert features.scenes[0] == extract_scene_features(doc.scenes[0], config=STRICT)
    assert doc.model_dump(mode="json") == before
    assert generate_v2_json_schema() == json.loads(
        (FIXTURES.parents[2] / "docs" / "schema.v2.json").read_text(encoding="utf-8")
    )


def test_hash_seed_independence_and_optional_import_isolation() -> None:
    code = """
import builtins

original_import = builtins.__import__

def guarded(name, *args, **kwargs):
    if name.split('.')[0] in {'fastembed', 'fitz', 'pymupdf', 'selectolax', 'httpx', 'diskcache',
                              'fastapi', 'mcp', 'redis', 'typer', 'torch'}:
        raise AssertionError(name)
    return original_import(name, *args, **kwargs)

builtins.__import__ = guarded

from rtfs.core.identity import NormalizationConfig, canonical_document_v2, extract_document_features
from rtfs.core.models_v2 import ScriptDocumentV2, ScriptMetadataV2, TitlePageMetadata

metadata = ScriptMetadataV2(title='İstanbul', source='local', url='',
    title_page=TitlePageMetadata(extra={x: x for x in {'ç', 'a', '東京'}}))
doc = ScriptDocumentV2(metadata=metadata)
config = NormalizationConfig('tolerant', aliases={x: 'Bob' for x in {'Robert', 'Rob'}})
print(canonical_document_v2(doc))
print(extract_document_features(doc, config=config).document_fingerprint)
"""
    results = [
        subprocess.check_output(
            [sys.executable, "-c", code],
            env={**os.environ, "PYTHONHASHSEED": seed, "PYTHONIOENCODING": "utf-8"},
        )
        for seed in ("1", "943")
    ]
    assert results[0] == results[1]


@pytest.mark.parametrize("config", [STRICT, TOLERANT])
def test_parser_provenance_is_excluded(config: NormalizationConfig) -> None:
    original = _document(_scene(_dialogue()))
    original.preamble = [NoteElement(id="note", text="A rehearsal script")]
    altered = original.model_copy(deep=True)
    altered.metadata.source = "pdf import"
    altered.metadata.format = "transcript"
    altered.metadata.url = "https://example.test/revision"
    altered.preamble[0].id = "alternate-note"
    scene = altered.scenes[0]
    scene.id = "pdf-id"
    scene.scene_number = 99
    scene.span = SourceSpan(page=3, bbox=(10.0, 20.0, 50.0, 60.0))
    scene.location = "Parser-derived location"
    scene.int_ext = "INT"
    scene.time_of_day = "Evening"
    element = cast(DialogueV2, scene.elements[0])
    element.id = "pdf-dialogue"
    element.span = SourceSpan(page=4)
    element.segments[0].span = SourceSpan(line_start=28, char_start=104)
    assert canonical_document_v2(original, config=config) == canonical_document_v2(
        altered, config=config
    )


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (ActionV2(id="a", text="Wait!"), ActionV2(id="a", text="Wait?")),
        (_dialogue("Alice"), _dialogue("Bob")),
        (_dialogue("Alice (V.O.)"), _dialogue("Alice (O.S.)")),
        (NoteElement(id="e", text="Wait."), SynopsisElement(id="e", text="Wait.")),
        (SynopsisElement(id="e", text="Wait."), ShotElement(id="e", text="Wait.")),
        (ShotElement(id="e", text="Wait."), LyricElement(id="e", text="Wait.")),
        (TransitionV2(id="t", text="CUT TO:"), TransitionV2(id="t", text="DISSOLVE TO:")),
        (SectionElement(id="s", text="Act", level=1), SectionElement(id="s", text="Act", level=2)),
        (PageBreakElement(id="p"), PageBreakElement(id="p", page_number=1)),
        (DualDialogueGroup(id="g", turns=[_dialogue()]), _dialogue()),
    ],
)
def test_semantic_element_differences_survive_both_profiles(
    first: SceneElementV2, second: SceneElementV2
) -> None:
    for config in (STRICT, TOLERANT):
        assert fingerprint_element_v2(first, config=config) != fingerprint_element_v2(
            second, config=config
        )


@pytest.mark.parametrize(("index", "text"), [(0, "loudly"), (1, "Bonjour?")])
def test_dialogue_segment_text_is_semantic(index: int, text: str) -> None:
    original = _dialogue()
    changed = original.model_copy(deep=True)
    changed.segments[index].text = text
    for config in (STRICT, TOLERANT):
        assert fingerprint_element_v2(original, config=config) != fingerprint_element_v2(
            changed, config=config
        )


def test_segments_win_over_inconsistent_summaries_and_legacy_fallback() -> None:
    dialogue = _dialogue()
    contradictory = dialogue.model_copy(
        update={
            "lines": ["Stale text"],
            "parentheticals": ["Stale parenthetical"],
            "inline_spans": [InlineSpan(text="Stale formatting", bold=True)],
        }
    )
    assert fingerprint_element_v2(dialogue) == fingerprint_element_v2(contradictory)

    legacy = DialogueV2(id="old", character="Ana", parentheticals=["softly"], lines=["Hello."])
    ordered = DialogueV2(
        id="new",
        character="Ana",
        segments=[
            DialogueSegment(kind="parenthetical", text="softly"),
            DialogueSegment(kind="line", text="Hello."),
        ],
    )
    assert fingerprint_element_v2(legacy) == fingerprint_element_v2(ordered)
    ordered.segments.reverse()
    assert fingerprint_element_v2(legacy) != fingerprint_element_v2(ordered)


def test_document_element_preamble_and_dual_turn_order() -> None:
    a = _scene(_dialogue(), ActionV2(id="a", text="Rain."))
    b = _scene(ActionV2(id="b", text="Sun.")).model_copy(update={"id": "b", "scene_number": 2})
    original = _document(a, b)
    moved_a = a.model_copy(update={"scene_number": 2})
    moved_b = b.model_copy(update={"scene_number": 1})
    assert fingerprint_scene_v2(a) == fingerprint_scene_v2(moved_a)
    assert fingerprint_document_v2(original) != fingerprint_document_v2(_document(moved_b, moved_a))
    assert fingerprint_scene_v2(a) != fingerprint_scene_v2(
        a.model_copy(update={"elements": list(reversed(a.elements))})
    )

    group = DualDialogueGroup(id="g", turns=[_dialogue("Ana"), _dialogue("Bob")])
    swapped = group.model_copy(update={"turns": list(reversed(group.turns))})
    assert fingerprint_element_v2(group) != fingerprint_element_v2(swapped)
    original.preamble = [NoteElement(id="n", text="A"), NoteElement(id="m", text="B")]
    reordered = original.model_copy(update={"preamble": list(reversed(original.preamble))})
    assert extract_document_features(original).preamble_fingerprint != (
        extract_document_features(reordered).preamble_fingerprint
    )
    assert fingerprint_document_v2(original) != fingerprint_document_v2(reordered)


def test_feature_occurrences_preserve_repeated_and_empty_content() -> None:
    first = _scene(_dialogue(), _dialogue(), ActionV2(id="a", text="Işık yanar."))
    for i, item in enumerate(first.elements):
        item.id = str(i)
    repeated = first.model_copy(update={"id": "scene-2", "scene_number": 2})
    empty = _scene().model_copy(update={"id": "empty-1", "scene_number": 3, "location": ""})
    empty_again = _scene().model_copy(update={"id": "empty-2", "scene_number": 4})
    features = extract_document_features(_document(first, repeated, empty, empty_again))
    one, two, three, four = features.scenes
    assert [s.scene_index for s in features.scenes] == [0, 1, 2, 3]
    assert [s.parser_scene_id for s in features.scenes] == [
        "scene-1",
        "scene-2",
        "empty-1",
        "empty-2",
    ]
    assert one.content_fingerprint == two.content_fingerprint
    assert three.content_fingerprint == four.content_fingerprint
    assert one.character_frequencies == (("mcclane", 2),)
    assert one.dialogue_text == ("ça va?", "i\N{COMBINING DOT ABOVE}yiyim.") * 2
    assert one.action_text == ("işık yanar.",)
    assert one.lexical_tokens[-5:] == ("ça", "va", "i\N{COMBINING DOT ABOVE}yiyim", "işık", "yanar")
    assert one.ordered_element_types == ("dialogue", "dialogue", "action")
    assert one.element_fingerprints[0] == one.element_fingerprints[1]
    assert (one.element_count, one.dialogue_count, one.action_count) == (3, 2, 1)
    assert (three.normalized_location, four.normalized_location) == ("", None)
    assert four.text_length == four.element_count == 0


def test_unicode_case_whitespace_and_character_modifiers() -> None:
    assert normalize_text("Cafe\u0301\r\n\t東京") == "Café\n\t東京"
    assert normalize_text(" \tİ  ı\r\nI\u00a0i ", profile="tolerant") == "i\u0307 ı i i"
    assert normalize_text("é", profile="tolerant") != normalize_text("e", profile="tolerant")
    assert normalize_scene_heading("  INT.\tODA - GECE ", profile="tolerant") == "int. oda - gece"
    cue = character_cue_features("McCLANE (V.O.) (O.S.) (O.C.) (CONT’D) (CONTINUED)")
    assert cue.normalized_name == cue.alias_key == "mcclane"
    assert cue.modifiers == ("V.O.", "O.S.", "O.C.", "CONT'D", "CONTINUED")
    assert character_cue_features("Ana (YOUNG) (V.O.)").alias_key == "ana (young)"
    assert character_cue_features("DR.").alias_key == "dr."
    assert character_cue_features("Renée").alias_key != character_cue_features("Renee").alias_key
    composed = ActionV2(id="c", text="Café\n東京?")
    decomposed = ActionV2(id="d", text="Cafe\u0301\r\n東京?")
    assert fingerprint_element_v2(composed) == fingerprint_element_v2(decomposed)


def test_alias_config_is_validated_canonical_and_explicit() -> None:
    config = NormalizationConfig("tolerant", aliases={"Robert": "Rob", "Rob": "BOB"})
    direct = NormalizationConfig("tolerant", aliases=[("ROB", "Bob"), ("Robert", "Bob")])
    assert config.alias_digest == direct.alias_digest
    assert character_cue_features("ROBERT (V.O.)").alias_key == "robert"
    assert character_cue_features("ROBERT (V.O.)", config=config).alias_key == "bob"
    assert fingerprint_element_v2(_dialogue("Robert"), config=config) == fingerprint_element_v2(
        _dialogue("Bob"), config=direct
    )
    assert fingerprint_element_v2(_dialogue("Bob"), config=config) != fingerprint_element_v2(
        _dialogue("Bob"), config=TOLERANT
    )
    with pytest.raises(ValueError, match="Conflicting"):
        NormalizationConfig("tolerant", aliases=[("ROB", "Bob"), ("rob", "Robert")])
    with pytest.raises(ValueError, match="Cyclic"):
        NormalizationConfig("tolerant", aliases={"Robert": "Bob", "Bob": "Robert"})
    with pytest.raises(ValueError, match="non-empty"):
        NormalizationConfig("tolerant", aliases={" ": "Bob"})
    with pytest.raises(ValueError, match="require"):
        NormalizationConfig(aliases={"Robert": "Bob"})
    with pytest.raises(ValueError, match="Unsupported"):
        NormalizationConfig(cast(NormalizationProfile, "unknown"))
    with pytest.raises(TypeError):
        config.aliases["other"] = "bob"  # type: ignore[index]


def test_inline_formatting_and_profile_whitespace() -> None:
    styled = ActionV2(
        id="styled", text="**Kettle**", inline_spans=[InlineSpan(text="Kettle", bold=True)]
    )
    split = styled.model_copy(
        update={
            "inline_spans": [InlineSpan(text="Ket", bold=True), InlineSpan(text="tle", bold=True)]
        }
    )
    plain = ActionV2(id="plain", text="Kettle")
    assert fingerprint_element_v2(styled) == fingerprint_element_v2(split)
    assert fingerprint_element_v2(styled) != fingerprint_element_v2(plain)
    assert fingerprint_element_v2(styled, config=TOLERANT) == fingerprint_element_v2(
        plain, config=TOLERANT
    )
    lowercase = ActionV2(id="lc", text="  kettle\t")
    assert fingerprint_element_v2(lowercase, config=TOLERANT) == fingerprint_element_v2(
        plain, config=TOLERANT
    )
    assert fingerprint_element_v2(lowercase) != fingerprint_element_v2(plain)
    assert fingerprint_element_v2(plain) != fingerprint_element_v2(plain, config=TOLERANT)


def test_title_page_revision_and_external_number_policies() -> None:
    original = _document(_scene())
    original.metadata.title_page = TitlePageMetadata(extra={"z": "last", "a": "first"})
    original.metadata.revisions = [RevisionMetadata(label="Blue", page_numbers=[2, 1, 2])]
    reordered = original.model_copy(deep=True)
    assert reordered.metadata.title_page is not None
    reordered.metadata.title_page.extra = {"a": "first", "z": "last"}
    reordered.metadata.revisions[0].page_numbers = [1, 2]
    assert fingerprint_document_v2(original) == fingerprint_document_v2(reordered)

    metadata = original.metadata
    changes = [
        {"title": "New title"},
        {"writers": ["Ana"]},
        {"title_page": TitlePageMetadata(author="Ana", extra={"z": "last", "a": "first"})},
        {"revisions": [RevisionMetadata(label="Pink", page_numbers=[1, 2])]},
    ]
    for change in changes:
        revised_metadata = metadata.model_copy(update=change)
        metadata_changed = original.model_copy(update={"metadata": revised_metadata})
        assert fingerprint_document_v2(original) != fingerprint_document_v2(metadata_changed)
        assert fingerprint_document_v2(original, config=TOLERANT) == fingerprint_document_v2(
            metadata_changed, config=TOLERANT
        )

    numbered = original.scenes[0].model_copy(update={"external_scene_number": "12A"})
    assert fingerprint_scene_v2(original.scenes[0]) != fingerprint_scene_v2(numbered)
    assert fingerprint_scene_v2(original.scenes[0], config=TOLERANT) == fingerprint_scene_v2(
        numbered, config=TOLERANT
    )


def test_serialization_field_boundaries_and_unsupported_element() -> None:
    # The two character/line pairs both concatenate to "ABC".
    ab_c = DialogueV2(id="x", character="AB", lines=["C"])
    a_bc = DialogueV2(id="x", character="A", lines=["BC"])
    first = _document(_scene(ab_c))
    second = _document(_scene(a_bc))
    assert canonical_document_v2(first) != canonical_document_v2(second)
    assert fingerprint_document_v2(first) != fingerprint_document_v2(second)
    assert fingerprint_scene_heading("INT. KITCHEN - NIGHT") != fingerprint_scene_v2(_scene())
    with pytest.raises(TypeError, match="Unsupported semantic AST element"):
        fingerprint_element_v2(cast(SceneElementV2, object()))


def test_canonical_serialization_rejects_non_finite_in_included_fields() -> None:
    # model_copy deliberately bypasses Pydantic validation for this negative control.
    doc = _document()
    doc.metadata = doc.metadata.model_copy(update={"year": float("inf")})
    with pytest.raises(ValueError, match="Out of range float"):
        canonical_document_v2(doc)


def test_independent_fountain_and_fdx_fixtures_match_both_profiles() -> None:
    fountain = parse_file_v2(FIXTURES / "kettle.fountain", title="Kettle")
    fdx = parse_file_v2(FIXTURES / "kettle.fdx", title="Kettle")
    assert fountain.native_v2 and fdx.native_v2
    assert fountain.document.scenes[0].external_scene_number == "4A"
    assert fdx.document.scenes[0].external_scene_number == "4A"
    assert fountain.document.scenes[0].elements[0] != fdx.document.scenes[0].elements[0]
    for config in (STRICT, TOLERANT):
        assert canonical_document_v2(fountain.document, config=config) == canonical_document_v2(
            fdx.document, config=config
        )
        assert fingerprint_document_v2(fountain.document, config=config) == fingerprint_document_v2(
            fdx.document, config=config
        )


def test_legacy_fingerprint_golden() -> None:
    doc = ScriptDocument(
        metadata=ScriptMetadata(title="Legacy", source="local", url=""),
        scenes=[
            Scene(
                scene_number=1,
                heading=" int. Lab - day ",
                elements=[
                    Action(text="Door   opens."),
                    Dialogue(character=" Alice (V.O.)", lines="Wait...\r\nhere. "),
                    Transition(text="CUT TO:"),
                ],
            ),
        ],
    )
    assert compute_script_fingerprint(doc) == (
        "11ff0b34bc9b4383431e6e43bd948528df82f686d7d9041762f5c617c977d278"
    )
