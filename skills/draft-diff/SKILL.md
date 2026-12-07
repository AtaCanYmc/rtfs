---
name: draft-diff
description: "Forensically compare two screenplay drafts for scene additions, cuts, character talk-time shifts, and dialogue rewrites using rtfs."
---

# draft-diff

Compare two versions of a screenplay (`.fountain`, `.fdx`, `.pdf`, `.html`) at the scene and dialogue level.

## When to Use

- The user has two drafts (`v1` vs `v2`, shooting script vs early draft) and wants a revision report.
- Tracking what scenes were added, cut, or reordered, and how character dialogue shifted.

## Workflow

### 1. Run Structural & Dialogue Diff

```bash
rtfs diff draft_v1.fountain draft_v2.fdx
```

### 2. Compare Quantitative Stats

Run `rtfs stats` on both drafts to capture scene count, total dialogue blocks, and per-character line deltas:

```bash
rtfs stats draft_v1.fountain
rtfs stats draft_v2.fdx
```

### 3. Deliver Revision Report

1. **Executive Revision Summary**: Net scene delta, runtime/page shift, and major structural moves.
2. **Scene-by-Scene Changelog**: Added, cut, and modified scenes with exact scene numbers.
3. **Character Arc & Talk-Time Delta**: Characters who gained or lost significant dialogue/presence.
4. **Key Dialogue & Tone Shifts**: Notable rewrites with before/after quotes and dramatic impact.
