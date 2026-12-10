from __future__ import annotations

import unicodedata
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass

from rtfs.core.identity.canonical import (
    FINGERPRINT_VERSION,
    CanonicalObject,
    _canonical_document,
    _canonical_element,
    _canonical_scene,
    _fingerprint,
)
from rtfs.core.identity.normalization import (
    NORMALIZATION_VERSION,
    TOLERANT,
    CharacterCueFeatures,
    NormalizationConfig,
    character_cue_features,
    normalize_text,
)
from rtfs.core.models_v2 import DialogueV2, DualDialogueGroup, SceneV2, ScriptDocumentV2


@dataclass(frozen=True)
class SceneFeatures:
    parser_scene_id: str
    scene_index: int
    external_scene_number: str | None
    original_heading: str
    normalized_heading: str
    normalized_location: str | None
    interior_exterior: str | None
    time_of_day: str | None
    character_cues: tuple[CharacterCueFeatures, ...]
    character_frequencies: tuple[tuple[str, int], ...]
    dialogue_text: tuple[str, ...]
    action_text: tuple[str, ...]
    ordered_element_types: tuple[str, ...]
    lexical_tokens: tuple[str, ...]
    element_count: int
    dialogue_count: int
    action_count: int
    text_length: int
    content_fingerprint: str
    heading_fingerprint: str
    element_fingerprints: tuple[str, ...]


@dataclass(frozen=True)
class DocumentFeatures:
    document_fingerprint: str
    scenes: tuple[SceneFeatures, ...]
    preamble_fingerprint: str
    normalization_version: str
    fingerprint_version: str
    config: NormalizationConfig


def _tokens(text: str) -> Iterator[str]:
    start: int | None = None
    for index, char in enumerate(text):
        if char.isalnum() or (start is not None and unicodedata.category(char).startswith("M")):
            if start is None:
                start = index
        elif start is not None:
            yield text[start:index]
            start = None
    if start is not None:
        yield text[start:]


def _scene_features(
    scene: SceneV2, scene_index: int, payload: CanonicalObject, config: NormalizationConfig
) -> SceneFeatures:
    cues: list[CharacterCueFeatures] = []
    dialogue: list[str] = []
    actions: list[str] = []
    ordered_text: list[str] = []
    elements: list[CanonicalObject] = payload["elements"]
    for original, canonical in zip(scene.elements, elements, strict=True):
        if canonical["type"] == "action":
            actions.append(canonical["text"])
            ordered_text.append(canonical["text"])
        elif isinstance(original, (DialogueV2, DualDialogueGroup)):
            turns = original.turns if isinstance(original, DualDialogueGroup) else [original]
            canonical_turns = (
                canonical["turns"] if isinstance(original, DualDialogueGroup) else [canonical]
            )
            for turn, content in zip(turns, canonical_turns, strict=True):
                cues.append(character_cue_features(turn.character, config=config))
                for segment in content["segments"]:
                    if segment["kind"] == "line":
                        dialogue.append(segment["text"])
                        ordered_text.append(segment["text"])

    def normalize_optional(value: str | None) -> str | None:
        return normalize_text(value, profile=config.profile) if value is not None else None

    frequencies = Counter(cue.alias_key for cue in cues)
    heading: str = payload["heading"]
    return SceneFeatures(
        parser_scene_id=scene.id,
        scene_index=scene_index,
        external_scene_number=scene.external_scene_number,
        original_heading=scene.heading,
        normalized_heading=heading,
        normalized_location=normalize_optional(scene.location),
        interior_exterior=normalize_optional(scene.int_ext),
        time_of_day=normalize_optional(scene.time_of_day),
        character_cues=tuple(cues),
        character_frequencies=tuple(sorted(frequencies.items())),
        dialogue_text=tuple(dialogue),
        action_text=tuple(actions),
        ordered_element_types=tuple(el["type"] for el in elements),
        lexical_tokens=tuple(token for text in ordered_text for token in _tokens(text)),
        element_count=len(elements),
        dialogue_count=len(cues),
        action_count=len(actions),
        text_length=sum(map(len, ordered_text)),
        content_fingerprint=_fingerprint("scene", payload, config),
        heading_fingerprint=_fingerprint("heading", heading, config),
        element_fingerprints=tuple(_fingerprint("element", el, config) for el in elements),
    )


def extract_scene_features(
    scene: SceneV2, *, scene_index: int = 0, config: NormalizationConfig = TOLERANT
) -> SceneFeatures:
    """Extract ordered evidence for a scene at a caller-supplied zero-based index."""
    if scene_index < 0:
        raise ValueError("scene_index must be non-negative")
    elements = [_canonical_element(el, config) for el in scene.elements]
    return _scene_features(scene, scene_index, _canonical_scene(scene, elements, config), config)


def extract_document_features(
    doc: ScriptDocumentV2, *, config: NormalizationConfig = TOLERANT
) -> DocumentFeatures:
    """Extract one feature record per scene, including duplicate and empty scenes."""
    preamble = [_canonical_element(el, config) for el in doc.preamble]
    scenes: list[CanonicalObject] = []
    features: list[SceneFeatures] = []
    for index, scene in enumerate(doc.scenes):
        elements = [_canonical_element(el, config) for el in scene.elements]
        content = _canonical_scene(scene, elements, config)
        scenes.append(content)
        features.append(_scene_features(scene, index, content, config))
    return DocumentFeatures(
        document_fingerprint=_fingerprint(
            "document", _canonical_document(doc, preamble, scenes, config), config
        ),
        scenes=tuple(features),
        preamble_fingerprint=_fingerprint("preamble", preamble, config),
        normalization_version=NORMALIZATION_VERSION,
        fingerprint_version=FINGERPRINT_VERSION,
        config=config,
    )
