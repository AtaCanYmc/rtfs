---
name: shot-list
description: "Convert screenplays into production breakdowns, stripboard location schedules, shot lists, and cast Day-Out-of-Days using rtfs."
---

# shot-list

Transform a screenplay into actionable pre-production documents: location breakdowns, shot lists, and cast Day-Out-of-Days (DOOD).

## When to Use

- A filmmaker, AD, or DP wants a production breakdown, shooting schedule, or shot list from a script.
- Estimating runtime, location count, or cast continuity across scenes.

## Workflow

### 1. Run Production Breakdown

Start with `rtfs breakdown` on the local script to extract locations, character continuity, and the `~1pg/min` runtime estimate:

```bash
rtfs breakdown ./script.pdf
```

### 2. Inspect Target Scenes or Locations

Pull specific scenes or locations for detailed shot planning:

```bash
rtfs get "Title" --location "DINER" --format fountain
rtfs get "Title" --scene-range "1-8" --format fountain
```

### 3. Generate Pre-Production Deliverables

Produce the requested artifacts clearly in Markdown tables:

- **Stripboard / Location Grouping**: Group scenes by `INT/EXT`, `LOCATION`, and `DAY/NIGHT` to minimize company moves.
- **Scene Shot List**:
  `| Shot # | Scene | Size (WS/MS/CU) | Movement | Lens / Lighting | Props / SFX / VFX | Audio |`
- **Cast Day-Out-of-Days (DOOD)**: Matrix of characters vs. shooting days (`SW` Start/Work, `W` Work, `WF` Work/Finish, `H` Hold).
