from __future__ import annotations

import hashlib
import json
from itertools import groupby
from typing import Any

from rtfs.core.identity.normalization import (
    NORMALIZATION_VERSION,
    STRICT,
    NormalizationConfig,
    _canonical_cue,
    normalize_scene_heading,
    normalize_text,
)
from rtfs.core.models_v2 import (
    ActionV2,
    DialogueSegment,
    DialogueV2,
    DualDialogueGroup,
    InlineSpan,
    LyricElement,
    NoteElement,
    PageBreakElement,
    SceneElementV2,
    SceneV2,
    ScriptDocumentV2,
    ScriptMetadataV2,
    SectionElement,
    ShotElement,
    SynopsisElement,
    TransitionV2,
)

FINGERPRINT_VERSION = "1"
CanonicalObject = dict[str, Any]
Style = tuple[bool, bool, bool, bool]


def _style(span: InlineSpan) -> Style:
    return span.bold, span.italic, span.underline, span.strike


def _fountain_markup(text: str, style: Style) -> str:
    bold, italic, underline, _ = style
    emphasis = "*" * (2 * bold + italic)
    marker = "_" if underline else ""
    return f"{marker}{emphasis}{text}{emphasis}{marker}"


def _inline(text: str, spans: list[InlineSpan], config: NormalizationConfig) -> CanonicalObject:
    normalized = normalize_text(text)
    if not spans:
        return {"text": normalize_text(normalized, profile=config.profile)}

    runs = [
        ("".join(span.text for span in run), style)
        for style, run in groupby((span for span in spans if span.text), key=_style)
    ]
    plain = normalize_text("".join(chunk for chunk, _ in runs))
    markup = normalize_text("".join(_fountain_markup(chunk, style) for chunk, style in runs))
    if normalized not in (plain, markup):
        markup = normalize_text(
            "".join(_fountain_markup(span.text, _style(span)) for span in spans)
        )
    agrees = normalized in (plain, markup)
    if agrees:
        normalized = plain
    payload: CanonicalObject = {"text": normalize_text(normalized, profile=config.profile)}
    if config.profile == "strict" and (not agrees or any(any(style) for _, style in runs)):
        if runs:
            payload["inline"] = [[normalize_text(chunk), *style] for chunk, style in runs]
    return payload


def _canonical_dialogue(
    dialogue: DialogueV2, config: NormalizationConfig, *, grouped: bool = False
) -> CanonicalObject:
    # Ordered segments own their content. The legacy fields are parser summaries.
    segments = dialogue.segments or [
        *(DialogueSegment(kind="parenthetical", text=text) for text in dialogue.parentheticals),
        *(DialogueSegment(kind="line", text=text) for text in dialogue.lines),
    ]
    payload: CanonicalObject = {
        "type": "dialogue",
        "cue": _canonical_cue(dialogue.character, config),
        "segments": [
            {"kind": segment.kind, **_inline(segment.text, segment.inline_spans, config)}
            for segment in segments
        ],
    }
    if not grouped:
        payload["dual"] = dialogue.dual
    if not dialogue.segments and dialogue.inline_spans and config.profile == "strict":
        inline = _inline("\n".join(dialogue.lines), dialogue.inline_spans, config).get("inline")
        if inline:
            payload["legacy_inline"] = inline
    return payload


def _canonical_element(element: SceneElementV2, config: NormalizationConfig) -> CanonicalObject:
    if isinstance(element, ActionV2):
        return {"type": "action", **_inline(element.text, element.inline_spans, config)}
    if isinstance(element, DialogueV2):
        return _canonical_dialogue(element, config)
    if isinstance(element, DualDialogueGroup):
        return {
            "type": "dual_dialogue",
            "turns": [_canonical_dialogue(turn, config, grouped=True) for turn in element.turns],
        }
    if isinstance(element, PageBreakElement):
        return {"type": "page_break", "page_number": element.page_number}
    if isinstance(element, SectionElement):
        return {
            "type": "section",
            "level": element.level,
            "text": normalize_text(element.text, profile=config.profile),
        }
    if isinstance(element, (TransitionV2, NoteElement, SynopsisElement, ShotElement, LyricElement)):
        return {"type": element.type, "text": normalize_text(element.text, profile=config.profile)}
    raise TypeError(f"Unsupported semantic AST element: {type(element).__name__}")


def _canonical_scene(
    scene: SceneV2, elements: list[CanonicalObject], config: NormalizationConfig
) -> CanonicalObject:
    payload: CanonicalObject = {
        "heading": normalize_scene_heading(scene.heading, profile=config.profile),
        "elements": elements,
    }
    if config.profile == "strict":
        number = scene.external_scene_number
        payload["external_scene_number"] = normalize_text(number) if number is not None else None
    return payload


def _optional_text(value: str | None) -> str | None:
    return normalize_text(value) if value is not None else None


def _canonical_metadata(metadata: ScriptMetadataV2) -> CanonicalObject:
    page = metadata.title_page
    title_page: CanonicalObject | None = None
    if page is not None:
        title_page = {
            "title": _optional_text(page.title),
            "credit": _optional_text(page.credit),
            "author": _optional_text(page.author),
            "source": _optional_text(page.source),
            "draft_date": _optional_text(page.draft_date),
            "contact": _optional_text(page.contact),
            "copyright": _optional_text(page.copyright),
            # Keep both entries if distinct input keys normalize to the same string.
            "extra": sorted((normalize_text(k), normalize_text(v)) for k, v in page.extra.items()),
        }
    return {
        "title": normalize_text(metadata.title),
        "year": metadata.year,
        "media_type": metadata.media_type,
        "writers": [normalize_text(writer) for writer in metadata.writers],
        "title_page": title_page,
        "revisions": [
            {
                "color": _optional_text(revision.color),
                "date": _optional_text(revision.date),
                "label": _optional_text(revision.label),
                "page_numbers": sorted(set(revision.page_numbers)),
            }
            for revision in metadata.revisions
        ],
    }


def _canonical_document(
    doc: ScriptDocumentV2,
    preamble: list[CanonicalObject],
    scenes: list[CanonicalObject],
    config: NormalizationConfig,
) -> CanonicalObject:
    payload: CanonicalObject = {"preamble": preamble, "scenes": scenes}
    if config.profile == "strict":
        payload["metadata"] = _canonical_metadata(doc.metadata)
    return payload


def _serialize(domain: str, content: object, config: NormalizationConfig) -> str:
    return json.dumps(
        {
            "fingerprint_version": FINGERPRINT_VERSION,
            "normalization_version": NORMALIZATION_VERSION,
            "entity": domain,
            "profile": config.profile,
            "alias_digest": config.alias_digest,
            "content": content,
        },
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def _digest(canonical: str) -> str:
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _fingerprint(domain: str, content: object, config: NormalizationConfig) -> str:
    return _digest(_serialize(domain, content, config))


def canonical_document_v2(doc: ScriptDocumentV2, *, config: NormalizationConfig = STRICT) -> str:
    """Return the versioned canonical JSON hashed by fingerprint_document_v2."""
    preamble = [_canonical_element(element, config) for element in doc.preamble]
    scenes = [
        _canonical_scene(scene, [_canonical_element(el, config) for el in scene.elements], config)
        for scene in doc.scenes
    ]
    return _serialize("document", _canonical_document(doc, preamble, scenes, config), config)


def fingerprint_document_v2(doc: ScriptDocumentV2, *, config: NormalizationConfig = STRICT) -> str:
    return _digest(canonical_document_v2(doc, config=config))


def fingerprint_scene_v2(scene: SceneV2, *, config: NormalizationConfig = STRICT) -> str:
    elements = [_canonical_element(element, config) for element in scene.elements]
    return _fingerprint("scene", _canonical_scene(scene, elements, config), config)


def fingerprint_element_v2(element: SceneElementV2, *, config: NormalizationConfig = STRICT) -> str:
    return _fingerprint("element", _canonical_element(element, config), config)


def fingerprint_scene_heading(heading: str, *, config: NormalizationConfig = STRICT) -> str:
    return _fingerprint("heading", normalize_scene_heading(heading, profile=config.profile), config)
