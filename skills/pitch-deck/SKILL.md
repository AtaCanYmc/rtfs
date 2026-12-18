---
name: pitch-deck
description: "Create a studio/investor screenplay pitch deck outline (logline, comps, visual tone, cast roles, runtime) using rtfs."
---

# pitch-deck

Turn a screenplay into a concise 10-slide studio or investor pitch deck outline.

## Workflow

1. Extract runtime, locations, and cast metrics:

   ```bash
   rtfs breakdown ./script.fountain --json
   rtfs stats ./script.fountain --json
   ```

2. Pull key set-piece scenes via `rtfs get "Title" --scene-range "1-5"`.
3. Structure slides: Title & Logline, Why Now, Tone & Comps, Protagonist & Ensemble, Story Engine, Production Scope (`~1pg/min`), and Target Audience.
