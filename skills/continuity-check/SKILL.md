---
name: continuity-check
description: "Audit cross-scene character, location, and prop continuity across a screenplay or draft revision using rtfs."
---

# continuity-check

Track character appearances, location time-of-day shifts, and prop continuity across scenes.

## Workflow

1. Run production breakdown and draft diff:

   ```bash
   rtfs breakdown ./script.fountain --json
   rtfs diff draft_v1.fountain draft_v2.fountain
   rtfs parse ./script.fountain --format json
   ```

2. Flag: characters disappearing mid-sequence without exit, `DAY`/`NIGHT` mismatches at identical locations, and props introduced without payoff.
