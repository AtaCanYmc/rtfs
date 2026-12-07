from __future__ import annotations

import re
from dataclasses import dataclass

from rapidfuzz import fuzz

from rtfs.core.models import Dialogue, ScriptDocument

_SRT_BLOCK_RE = re.compile(
    r"(\d+)\s*\n"
    r"(\d{2}:\d{2}:\d{2}[,\.]\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}[,\.]\d{3})\s*\n"
    r"([\s\S]*?)(?=\n\s*\n|\Z)"
)


@dataclass(frozen=True)
class SrtCue:
    index: int
    start_ms: int
    end_ms: int
    text: str


@dataclass(frozen=True)
class AlignedDialogue:
    scene_number: int
    character: str
    lines: str
    start_ms: int | None
    end_ms: int | None
    score: float


def _ts_to_ms(ts: str) -> int:
    hms, ms_str = ts.replace(".", ",").split(",")
    h, m, s = (int(part) for part in hms.split(":"))
    return ((h * 3600) + (m * 60) + s) * 1000 + int(ms_str)


def parse_srt(srt_text: str) -> list[SrtCue]:
    """Parse SubRip (.srt) subtitle text into ordered SrtCue records."""
    cues: list[SrtCue] = []
    for match in _SRT_BLOCK_RE.finditer(srt_text.strip()):
        idx = int(match.group(1))
        start_ms = _ts_to_ms(match.group(2))
        end_ms = _ts_to_ms(match.group(3))
        text = " ".join(line.strip() for line in match.group(4).splitlines() if line.strip())
        cues.append(SrtCue(index=idx, start_ms=start_ms, end_ms=end_ms, text=text))
    return cues


def align_dialogue_to_srt(
    doc: ScriptDocument,
    srt_text: str,
    min_score: float = 55.0,
) -> list[AlignedDialogue]:
    """Deterministically align Dialogue turns to SRT cues in monotonic timeline order."""
    cues = parse_srt(srt_text)
    aligned: list[AlignedDialogue] = []
    cursor = 0

    for scene in doc.scenes:
        for el in scene.elements:
            if not isinstance(el, Dialogue):
                continue
            best_idx: int | None = None
            best_score = 0.0
            for idx in range(cursor, len(cues)):
                score = float(fuzz.token_set_ratio(el.lines.lower(), cues[idx].text.lower()))
                if score > best_score:
                    best_score = score
                    best_idx = idx
                if score >= 95.0:
                    break

            if best_idx is not None and best_score >= min_score:
                cue = cues[best_idx]
                cursor = best_idx + 1
                aligned.append(
                    AlignedDialogue(
                        scene_number=scene.scene_number,
                        character=el.character,
                        lines=el.lines,
                        start_ms=cue.start_ms,
                        end_ms=cue.end_ms,
                        score=round(best_score, 2),
                    )
                )
            else:
                aligned.append(
                    AlignedDialogue(
                        scene_number=scene.scene_number,
                        character=el.character,
                        lines=el.lines,
                        start_ms=None,
                        end_ms=None,
                        score=round(best_score, 2),
                    )
                )

    return aligned
