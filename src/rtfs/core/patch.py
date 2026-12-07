from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from rtfs.core.models import Scene, ScriptDocument

RevisionColor = Literal["Blue", "Pink", "Yellow", "Green"]


class ScenePatchOp(BaseModel):
    model_config = ConfigDict(strict=True)

    op: Literal["add", "remove", "replace"]
    scene_number: int
    heading: str | None = None
    scene: Scene | None = None


class ScreenplayPatch(BaseModel):
    model_config = ConfigDict(strict=True)

    revision_color: RevisionColor = "Blue"
    author: str = ""
    base_title: str = ""
    ops: list[ScenePatchOp]


def create_patch(
    doc_a: ScriptDocument,
    doc_b: ScriptDocument,
    *,
    revision_color: RevisionColor = "Blue",
    author: str = "",
) -> ScreenplayPatch:
    """Compute deterministic scene-level patch operations from doc_a to doc_b."""
    ops: list[ScenePatchOp] = []
    scenes_a = doc_a.scenes
    scenes_b = doc_b.scenes
    common = min(len(scenes_a), len(scenes_b))

    for idx in range(common):
        if scenes_a[idx] != scenes_b[idx]:
            ops.append(
                ScenePatchOp(
                    op="replace",
                    scene_number=idx + 1,
                    heading=scenes_b[idx].heading,
                    scene=scenes_b[idx],
                )
            )

    if len(scenes_b) > len(scenes_a):
        for idx in range(common, len(scenes_b)):
            ops.append(
                ScenePatchOp(
                    op="add",
                    scene_number=idx + 1,
                    heading=scenes_b[idx].heading,
                    scene=scenes_b[idx],
                )
            )
    elif len(scenes_a) > len(scenes_b):
        for idx in range(len(scenes_a) - 1, common - 1, -1):
            ops.append(
                ScenePatchOp(
                    op="remove",
                    scene_number=idx + 1,
                    heading=scenes_a[idx].heading,
                )
            )

    return ScreenplayPatch(
        revision_color=revision_color,
        author=author,
        base_title=doc_a.metadata.title,
        ops=ops,
    )


def apply_patch(doc: ScriptDocument, patch: ScreenplayPatch) -> ScriptDocument:
    """Apply a ScreenplayPatch to doc and return a re-indexed ScriptDocument."""
    scenes = list(doc.scenes)
    for op in patch.ops:
        idx = op.scene_number - 1
        if op.op == "replace" and op.scene is not None and 0 <= idx < len(scenes):
            scenes[idx] = op.scene
        elif op.op == "add" and op.scene is not None:
            scenes.insert(min(max(0, idx), len(scenes)), op.scene)
        elif op.op == "remove" and 0 <= idx < len(scenes):
            scenes.pop(idx)

    reindexed = [
        Scene(
            scene_number=i,
            heading=s.heading,
            location=s.location,
            time_of_day=s.time_of_day,
            elements=s.elements,
        )
        for i, s in enumerate(scenes, start=1)
    ]
    return ScriptDocument(metadata=doc.metadata, scenes=reindexed)
