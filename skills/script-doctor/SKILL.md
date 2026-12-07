---
name: script-doctor
description: "Deliver studio-grade screenplay coverage, pacing audits, dialogue polish, and structural critique using rtfs."
---

# script-doctor

Perform structured screenplay coverage and actionable script doctoring on local or fetched screenplays without flooding context.

## When to Use

- The user asks for script coverage, feedback, pacing notes, or dialogue polish on a screenplay.
- Evaluating a draft's act structure, scene economy, or character voice balance.

## Workflow

### 1. Gather Quantitative Baseline

Run `rtfs stats` and `rtfs breakdown` first to establish objective metrics (scene count, character line distribution, location count, estimated runtime):

```bash
rtfs stats ./draft.fountain
rtfs breakdown ./draft.fountain
```

For remote scripts:

```bash
rtfs stats "Title"
```

### 2. Read Scenes in Bounded Chunks

Never dump an entire feature script at once. Inspect scenes in 10-scene windows using `--scene-range` (or `get_scenes` via `rtfs mcp`):

```bash
rtfs get "Title" --scene-range "1-10" --format fountain
rtfs get "Title" --scene-range "11-20" --format fountain
```

For a local file, parse to JSON or Fountain and slice by scene, or filter by character:

```bash
rtfs parse ./draft.pdf --format fountain --output ./draft.fountain
```

### 3. Deliver Studio Coverage

Structure the critique as:

1. **Logline & Premise Hook**: 1–2 sentences capturing protagonist, inciting incident, stakes, and central conflict.
2. **Act & Pacing Map**: Scene-range breakdown (Act I, IIa, Midpoint, IIb, Act III) flagging slow stretches, late inciting incidents, or rushed climaxes.
3. **Character Voice & Talk-Time Audit**: Compare `rtfs stats` line counts against dramatic weight; flag characters who sound interchangeable or disappear mid-act.
4. **On-the-Nose Dialogue & Scene Economy**: Cite exact scene numbers (`Scene 14`, `Scene 27`) where exposition can be cut, subtext sharpened, or scenes entered later / exited earlier.
5. **Top 5 Actionable Rewrite Notes**: Prioritized by impact on story and producibility.
