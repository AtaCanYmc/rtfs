---
name: tv-bible
description: "Generate a structured TV series bible (world rules, pilot beat sheet, season arc, character dossiers) using rtfs."
---

# tv-bible

Build a showrunner-ready TV series bible from a pilot screenplay or series episodes.

## Workflow

1. Gather cast and pacing baseline:

   ```bash
   rtfs stats ./pilot.fountain --json
   rtfs breakdown ./pilot.fountain --json
   ```

2. Read the pilot in 10-scene chunks via `rtfs get "Title" --scene-range "1-10" --format fountain`.
3. Deliver: Series Logline, World & Tone Rules, Pilot Beat Sheet, Season 1 Arc, and Character Dossiers.
