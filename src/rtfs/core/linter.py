from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Literal

from rtfs.core.models import Dialogue, ScriptDocument
from rtfs.parsers.base import is_scene_heading, normalize_character_name


@dataclass(frozen=True)
class LintDiagnostic:
    rule_id: str
    severity: Literal["error", "warning", "info"]
    message: str
    scene_number: int | None = None
    element_index: int | None = None
    file_path: str | None = None


@dataclass
class LintConfig:
    disabled_rules: set[str] = field(default_factory=set)
    max_dialogue_words: int = 200
    min_scenes: int = 1


def lint_document(
    doc: ScriptDocument,
    config: LintConfig | None = None,
    *,
    file_path: str | None = None,
) -> list[LintDiagnostic]:
    """Run deterministic screenplay lint rules on a ScriptDocument."""
    cfg = config or LintConfig()
    diags: list[LintDiagnostic] = []

    def _emit(
        rule_id: str,
        severity: Literal["error", "warning", "info"],
        message: str,
        scene_number: int | None = None,
        element_index: int | None = None,
    ) -> None:
        if rule_id in cfg.disabled_rules:
            return
        diags.append(
            LintDiagnostic(
                rule_id=rule_id,
                severity=severity,
                message=message,
                scene_number=scene_number,
                element_index=element_index,
                file_path=file_path,
            )
        )

    # RTFS001: Suspicious parsing completeness (too few scenes)
    if len(doc.scenes) < cfg.min_scenes:
        _emit(
            "RTFS001",
            "warning",
            f"Document has {len(doc.scenes)} scene(s) (minimum expected: {cfg.min_scenes}).",
        )

    seen_scene_nums: set[int] = set()
    char_variants: dict[str, set[str]] = defaultdict(set)

    for scene in doc.scenes:
        # RTFS002: Duplicate scene numbers
        if scene.scene_number in seen_scene_nums:
            _emit(
                "RTFS002",
                "error",
                f"Duplicate scene_number {scene.scene_number}.",
                scene_number=scene.scene_number,
            )
        seen_scene_nums.add(scene.scene_number)

        # RTFS003: Missing or invalid scene heading
        if not scene.heading.strip() or not is_scene_heading(scene.heading):
            _emit(
                "RTFS003",
                "warning",
                f"Scene {scene.scene_number} heading '{scene.heading}' is not a standard slugline.",
                scene_number=scene.scene_number,
            )

        for idx, el in enumerate(scene.elements):
            if isinstance(el, Dialogue):
                # RTFS004: Orphaned dialogue / empty lines
                if not el.lines.strip():
                    _emit(
                        "RTFS004",
                        "error",
                        f"Dialogue for '{el.character}' has empty lines.",
                        scene_number=scene.scene_number,
                        element_index=idx,
                    )
                # RTFS005: Pacing / dialogue length threshold
                word_count = len(el.lines.split())
                if word_count > cfg.max_dialogue_words:
                    _emit(
                        "RTFS005",
                        "info",
                        f"Dialogue for '{el.character}' is {word_count} words "
                        f"(threshold: {cfg.max_dialogue_words}).",
                        scene_number=scene.scene_number,
                        element_index=idx,
                    )
                # Track character variants for RTFS006
                norm = normalize_character_name(el.character)
                if norm:
                    char_variants[norm].add(el.character.strip())

    # RTFS006: Inconsistent character naming (excluding standard (V.O.)/(O.S.)/(CONT'D))
    for norm, variants in sorted(char_variants.items()):
        plain_variants = {v for v in variants if "(" not in v and "^" not in v}
        if len(plain_variants) > 1:
            _emit(
                "RTFS006",
                "warning",
                f"Inconsistent character casing/naming for '{norm}': {sorted(plain_variants)}.",
            )

    diags.sort(key=lambda d: (d.scene_number or 0, d.element_index or 0, d.rule_id))
    return diags


def format_lint_json(diags: list[LintDiagnostic]) -> str:
    payload = [
        {
            "rule_id": d.rule_id,
            "severity": d.severity,
            "message": d.message,
            "scene_number": d.scene_number,
            "element_index": d.element_index,
            "file_path": d.file_path,
        }
        for d in diags
    ]
    return json.dumps(payload, indent=2)


def format_lint_sarif(diags: list[LintDiagnostic]) -> str:
    level_map = {"error": "error", "warning": "warning", "info": "note"}
    results: list[dict[str, Any]] = []
    for d in diags:
        results.append(
            {
                "ruleId": d.rule_id,
                "level": level_map[d.severity],
                "message": {"text": d.message},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": d.file_path or "script"},
                            "region": {"startLine": d.scene_number or 1},
                        }
                    }
                ],
            }
        )
    sarif = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {"driver": {"name": "rtfs-lint", "version": "1.0"}},
                "results": results,
            }
        ],
    }
    return json.dumps(sarif, indent=2)


def format_lint_github(diags: list[LintDiagnostic]) -> str:
    level_map = {"error": "error", "warning": "warning", "info": "notice"}
    lines: list[str] = []
    for d in diags:
        file_part = f"file={d.file_path}," if d.file_path else ""
        line_num = d.scene_number or 1
        lines.append(
            f"::{level_map[d.severity]} {file_part}line={line_num},title={d.rule_id}::{d.message}"
        )
    return "\n".join(lines)
