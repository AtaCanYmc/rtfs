"""Versioned native AST v2 content fingerprints and matching features."""

from rtfs.core.identity.canonical import (
    FINGERPRINT_VERSION,
    canonical_document_v2,
    fingerprint_document_v2,
    fingerprint_element_v2,
    fingerprint_scene_heading,
    fingerprint_scene_v2,
)
from rtfs.core.identity.features import (
    DocumentFeatures,
    SceneFeatures,
    extract_document_features,
    extract_scene_features,
)
from rtfs.core.identity.normalization import (
    NORMALIZATION_VERSION,
    STRICT,
    TOLERANT,
    CharacterCueFeatures,
    NormalizationConfig,
    NormalizationProfile,
    character_cue_features,
    normalize_scene_heading,
    normalize_text,
)

__all__ = [
    "FINGERPRINT_VERSION",
    "NORMALIZATION_VERSION",
    "STRICT",
    "TOLERANT",
    "CharacterCueFeatures",
    "DocumentFeatures",
    "NormalizationConfig",
    "NormalizationProfile",
    "SceneFeatures",
    "canonical_document_v2",
    "character_cue_features",
    "extract_document_features",
    "extract_scene_features",
    "fingerprint_document_v2",
    "fingerprint_element_v2",
    "fingerprint_scene_heading",
    "fingerprint_scene_v2",
    "normalize_scene_heading",
    "normalize_text",
]
