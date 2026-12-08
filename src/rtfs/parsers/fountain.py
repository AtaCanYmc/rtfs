from __future__ import annotations

import re

from rtfs.core.models import (
    Action,
    Dialogue,
    RawScript,
    Scene,
    ScriptDocument,
    Transition,
)
from rtfs.parsers.base import BaseParser, is_scene_heading, is_transition

_TITLE_KEY_RE = re.compile(
    r"^(Title|Credit|Author|Authors|Source|Draft date|Contact|Copyright)\s*:\s*(.*)$",
    re.IGNORECASE,
)
_BONEYARD_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_NOTE_RE = re.compile(r"\[\[.*?\]\]", re.DOTALL)
_PAGE_BREAK_RE = re.compile(r"^={3,}\s*$")
_CENTERED_RE = re.compile(r"^>\s*(.+?)\s*<$")
_SCENE_NUMBER_RE = re.compile(r"\s*#([^#\s]+)#\s*$")
_FORCED_HEADING_RE = re.compile(r"^\.(?!\.)(.+)$")
_FORCED_TRANSITION_RE = re.compile(r"^>\s*(.+)$")
_FORCED_CHAR_RE = re.compile(r"^@(.+?)(?:\s*(\^))?$")
_CHAR_CUED_RE = re.compile(r"^([A-ZÇĞİÖŞÜ0-9][A-ZÇĞİÖŞÜ0-9 .'\-()]+?)(?:\s*(\^))?$")


class FountainParser(BaseParser):
    """Parse Fountain (.fountain) screenplay text into a canonical ScriptDocument."""

    def parse(self, raw: RawScript) -> ScriptDocument:
        text = (
            raw.content.decode("utf-8", errors="replace")
            if isinstance(raw.content, bytes)
            else raw.content
        )
        text = _BONEYARD_RE.sub("", text)
        text = _NOTE_RE.sub("", text)
        lines = text.splitlines()
        metadata = raw.metadata.model_copy()

        idx = 0
        # Parse optional Fountain title-page key: value block (including indented multiline values)
        last_key: str | None = None
        while idx < len(lines):
            line = lines[idx]
            if not line.strip():
                idx += 1
                break
            m = _TITLE_KEY_RE.match(line)
            if m:
                key, val = m.group(1).lower(), m.group(2).strip()
                last_key = key
                if key == "title" and val:
                    metadata.title = val
                elif key in {"author", "authors"} and val:
                    metadata.writers = [w.strip() for w in re.split(r"[,&]", val) if w.strip()]
                idx += 1
                continue
            if last_key and (line.startswith("   ") or line.startswith("\t")):
                cont = line.strip()
                if last_key in {"author", "authors"} and cont:
                    metadata.writers.extend(w.strip() for w in re.split(r"[,&]", cont) if w.strip())
                elif last_key == "title" and cont:
                    metadata.title = f"{metadata.title} {cont}".strip()
                idx += 1
                continue
            break

        scenes: list[Scene] = []
        current_scene: Scene | None = None
        i = idx

        def ensure_scene(heading: str = "SCENE 1") -> Scene:
            nonlocal current_scene
            if current_scene is None:
                current_scene = Scene(scene_number=len(scenes) + 1, heading=heading)
                scenes.append(current_scene)
            return current_scene

        while i < len(lines):
            stripped = lines[i].strip()
            if not stripped:
                i += 1
                continue

            if _PAGE_BREAK_RE.match(stripped) or stripped.startswith(("#", "=")):
                i += 1
                continue

            if stripped.startswith("~"):
                ensure_scene().elements.append(Action(text=stripped[1:].strip()))
                i += 1
                continue

            centered_m = _CENTERED_RE.match(stripped)
            if centered_m:
                ensure_scene().elements.append(Action(text=centered_m.group(1).strip()))
                i += 1
                continue

            forced_h = _FORCED_HEADING_RE.match(stripped)
            if forced_h or is_scene_heading(stripped):
                heading = forced_h.group(1).strip() if forced_h else stripped
                heading = _SCENE_NUMBER_RE.sub("", heading).strip()
                current_scene = Scene(scene_number=len(scenes) + 1, heading=heading)
                scenes.append(current_scene)
                i += 1
                continue

            forced_t = _FORCED_TRANSITION_RE.match(stripped)
            if forced_t or is_transition(stripped):
                t_text = forced_t.group(1).strip() if forced_t else stripped
                ensure_scene().elements.append(Transition(text=t_text))
                i += 1
                continue

            # Character cue: @FORCED or uppercase line followed by non-empty dialogue/parenthetical
            prev_blank = i == 0 or not lines[i - 1].strip()
            next_non_blank = i + 1 < len(lines) and bool(lines[i + 1].strip())
            forced_char_m = (
                _FORCED_CHAR_RE.match(stripped) if (prev_blank and next_non_blank) else None
            )
            char_m = forced_char_m or (
                _CHAR_CUED_RE.match(stripped) if (prev_blank and next_non_blank) else None
            )
            if char_m and any(c.isalpha() for c in char_m.group(1)):
                character = char_m.group(1).strip()
                dual = bool(char_m.group(2))
                i += 1
                parenthetical: str | None = None
                dlg_lines: list[str] = []
                while i < len(lines) and lines[i].strip():
                    d_line = lines[i].strip()
                    if (
                        d_line.startswith("(")
                        and d_line.endswith(")")
                        and not dlg_lines
                        and parenthetical is None
                    ):
                        parenthetical = d_line[1:-1].strip()
                    else:
                        dlg_lines.append(d_line)
                    i += 1
                if dlg_lines:
                    ensure_scene().elements.append(
                        Dialogue(
                            character=character,
                            parenthetical=parenthetical,
                            lines=" ".join(dlg_lines),
                            dual=dual,
                        )
                    )
                continue

            # Default: Action
            ensure_scene().elements.append(Action(text=stripped))
            i += 1

        return ScriptDocument(metadata=metadata, scenes=scenes)
