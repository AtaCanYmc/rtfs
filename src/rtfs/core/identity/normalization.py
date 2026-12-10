from __future__ import annotations

import hashlib
import json
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from rtfs.parsers.base import CHAR_MODIFIER_RE

NORMALIZATION_VERSION = "1"
NormalizationProfile = Literal["strict", "tolerant"]

_MODIFIER_KEYS = {
    "VO": "V.O.",
    "OS": "O.S.",
    "OC": "O.C.",
    "CONTD": "CONT'D",
    "CONTINUED": "CONTINUED",
    "CONT": "CONT.",
    "OFF": "OFF",
    "FILTERED": "FILTERED",
    "PRELAP": "PRELAP",
    "PRE-LAP": "PRELAP",
    "ON RADIO": "ON RADIO",
}
# Remove cue notation only when testing against the known modifier vocabulary.
_MODIFIER_PUNCTUATION = str.maketrans("", "", ".'’")


def _profile(profile: NormalizationProfile) -> None:
    if profile not in ("strict", "tolerant"):
        raise ValueError(f"Unsupported normalization profile: {profile!r}")


def normalize_text(text: str, *, profile: NormalizationProfile = "strict") -> str:
    """Normalize line endings and NFC, optionally folding whitespace and case."""
    _profile(profile)
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    if profile == "tolerant":
        text = unicodedata.normalize("NFC", " ".join(text.split()).casefold())
    return text


@dataclass(frozen=True)
class CharacterCueFeatures:
    original_cue: str
    normalized_name: str
    modifiers: tuple[str, ...]
    alias_key: str


def _split_cue(cue: str) -> tuple[str, list[tuple[str, str]]]:
    cue = normalize_text(cue).strip()
    boundary = len(cue)
    modifiers: list[tuple[str, str]] = []
    for match in reversed(list(CHAR_MODIFIER_RE.finditer(cue))):
        if cue[match.end() : boundary].strip():
            break
        raw = match.group(1)
        key = " ".join(raw.upper().translate(_MODIFIER_PUNCTUATION).split())
        modifier = _MODIFIER_KEYS.get(key)
        if modifier is None or "(" in raw:
            break
        modifiers.append((raw, modifier))
        boundary = match.start()
    name = cue[:boundary].rstrip()
    if not name:
        return cue, []
    return name, list(reversed(modifiers))


def _alias_key(name: str) -> str:
    key = normalize_text(name, profile="tolerant")
    if not key:
        raise ValueError("Character alias names must be non-empty")
    return key


def _resolve_aliases(pairs: Iterable[tuple[str, str]]) -> dict[str, str]:
    links: dict[str, str] = {}
    for source, target in pairs:
        key, value = _alias_key(source), _alias_key(target)
        if key in links and links[key] != value:
            raise ValueError(f"Conflicting character alias for {key!r}")
        links[key] = value

    resolved: dict[str, str] = {}
    for source in links:
        path: dict[str, None] = {}
        target = source
        while target in links and target not in resolved:
            if target in path:
                raise ValueError(f"Cyclic character alias involving {target!r}")
            path[target] = None
            target = links[target]
        resolved.update(dict.fromkeys(path, resolved.get(target, target)))
    return resolved


@dataclass(frozen=True, init=False)
class NormalizationConfig:
    profile: NormalizationProfile
    aliases: Mapping[str, str]
    alias_digest: str

    def __init__(
        self,
        profile: NormalizationProfile = "strict",
        *,
        aliases: Mapping[str, str] | Iterable[tuple[str, str]] = (),
    ) -> None:
        _profile(profile)
        resolved = _resolve_aliases(aliases.items() if isinstance(aliases, Mapping) else aliases)
        if profile == "strict" and resolved:
            raise ValueError("Character aliases require the tolerant normalization profile")
        object.__setattr__(self, "profile", profile)
        object.__setattr__(self, "aliases", MappingProxyType(resolved))
        encoded = json.dumps(resolved, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        object.__setattr__(
            self, "alias_digest", hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        )


STRICT = NormalizationConfig()
TOLERANT = NormalizationConfig("tolerant")


def normalize_scene_heading(heading: str, *, profile: NormalizationProfile = "strict") -> str:
    """Normalize heading text without inferring location or time."""
    return normalize_text(heading, profile=profile).strip()


def character_cue_features(
    cue: str, *, config: NormalizationConfig = TOLERANT
) -> CharacterCueFeatures:
    """Extract matching keys and known suffix modifiers from the available AST cue."""
    name, modifiers = _split_cue(cue)
    key = normalize_text(name, profile="tolerant")
    return CharacterCueFeatures(
        original_cue=cue,
        normalized_name=key,
        modifiers=tuple(modifier for _, modifier in modifiers),
        alias_key=config.aliases.get(key, key),
    )


def _canonical_cue(cue: str, config: NormalizationConfig) -> dict[str, str | list[str]]:
    name, modifiers = _split_cue(cue)
    if config.profile == "strict":
        return {"name": name, "modifiers": [raw for raw, _ in modifiers]}
    key = normalize_text(name, profile="tolerant")
    return {"name": config.aliases.get(key, key), "modifiers": [mod for _, mod in modifiers]}
