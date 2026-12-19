# Quick start

Install `rtfs`, parse a script, and compare two drafts. After installation, only step 5 needs the network.

[![Install RTFS and choose direct Python access or the MCP integration.](diagrams/getting-started.svg)](diagrams/getting-started.html)

## 1. Install

```bash
uv tool install --python 3.12 pyrtfs    # the command only
pip install pyrtfs                      # the command and the Python library
```

You need Python 3.11 or newer. Check the installation:

```bash
rtfs --version
rtfs doctor
```

`rtfs doctor` also lists the optional extras and tells you which are missing. The [extras table](guides/skills.md#optional-extras-matrix) explains each one.

## 2. Parse a script

Save this as `diner.fountain`:

```fountain
Title: Diner
Author: Jane Doe

INT. DINER - NIGHT

Rain taps the window.

ALICE
(quietly)
Did you bring the drive?

BOB ^
Right here.
```

Then convert it or print its structure:

```bash
rtfs parse diner.fountain --format json
rtfs parse diner.fountain --format fdx --output diner.fdx
rtfs export diner.fountain --pdf diner.pdf
```

The same commands accept `.pdf`, `.fdx`, `.html`, and `.txt` files.

## 3. Read it from Python

```python
from rtfs import parse_file

doc = parse_file("diner.fountain")
for scene in doc.scenes:
    print(scene.scene_number, scene.heading)
    for element in scene.elements:
        if element.type == "dialogue":
            print(f"  {element.character}: {element.lines}")
```

```text
1 INT. DINER - NIGHT
  ALICE: Did you bring the drive?
  BOB: Right here.
```

`parse_file` returns the stable v1 tree. Use `parse_file_v2` when you need source positions, inline formatting, or diagnostics:

```python
from rtfs import parse_file_v2

result = parse_file_v2("diner.fountain")
action = result.document.scenes[0].elements[0]
print(result.native_v2, len(result.diagnostics))
print(action.text, "| line", action.span.line_start)
```

```text
True 0
Rain taps the window. | line 6
```

## 4. Compare two drafts

Copy the file to `diner_v2.fountain` and change Alice's line to `Did you bring the encrypted drive?`.

```bash
rtfs diff diner.fountain diner_v2.fountain
```

```diff
--- Diner
+++ Diner
@@ -1,3 +1,3 @@
 INT. DINER - NIGHT
-ALICE: Did you bring the drive?
+ALICE: Did you bring the encrypted drive?
 BOB: Right here.
```

`rtfs diff` is for reading. `rtfs revise diff` returns the same comparison as JSON, with matched scenes and moves. See [Diff and patch](semantic-revision.md).

## 5. Fetch a published script

This step uses the network. `rtfs` searches public archives, ranks the matches, and caches what it downloads:

```bash
rtfs search "The Matrix"
rtfs get "The Matrix" --scene-range 1-5 --format fountain
```

## When something fails

| Error | Meaning | What to do |
| :--- | :--- | :--- |
| `ScriptNotFoundError` | No archive has a matching title. | Check the spelling, or add `--allow-transcript` to accept subtitle transcripts. |
| `ProviderError` | Every archive failed to respond. | Try again later. |
| `UnsupportedFormatError` | The file type is unknown. | Pass `--content-type pdf`, `fdx`, `html`, `text`, or `fountain`. |
| `ScannedPdfError` | The PDF holds images, not text. | Install `pyrtfs[ocr]` and `tesseract`, then add `--ocr`. See [Scanned PDFs](guides/ocr.md). |

## Next

- Connect an AI agent: [MCP in production](mcp-production.md)
- Build a dataset: [Recipes](guides/recipes.md)
- Look up a command: [CLI reference](reference/cli.md)
