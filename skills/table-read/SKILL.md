---
name: table-read
description: "Run interactive screenplay table reads, character roleplay, audition sides, and writers' room alt-take rewrites using rtfs."
---

# table-read

Turn any screenplay into an interactive table read, audition rehearsal, or writers' room rewrite session.

## When to Use

- The user wants to read a scene aloud with the agent playing the other roles.
- The user wants to extract audition sides for a specific character.
- The user wants a writers' room "alt-take" rewriting a scene in a different genre, tone, or voice.

## Modes

### 1. Live Table Read

1. Fetch or parse the target scene range:

   ```bash
   rtfs get "Succession" --scene-range "1-5" --format fountain
   ```

   Or parse a local file with `rtfs parse ./script.fountain --format json`.
2. Ask the user which character they want to read.
3. Perform sluglines, action lines, and all other characters' dialogue line-by-line, **pausing at the user's cue** so they can deliver their line before continuing.

### 2. Writers' Room Alt-Take

1. Extract the target scene(s) using `--scene-range`.
2. Rewrite the scene in the requested style (e.g., neo-noir, multi-cam sitcom, thriller, stage play) while preserving the core dramatic beat.
3. Output valid Fountain format, and if the user wants Final Draft, convert via:

   ```bash
   rtfs parse ./alt_take.fountain --format fdx --output ./alt_take.fdx
   ```

### 3. Character Audition Sides

Extract a character's scenes and dialogue for rehearsal:

```bash
rtfs get "Arrival" --character "LOUISE" --scene-range "1-15" --format fountain
```
