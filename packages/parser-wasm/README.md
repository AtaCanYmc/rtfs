[← Back to root repository](../../README.md)

# `@atacanymc/parser-wasm`

Zero-backend WebAssembly (Pyodide) screenplay parser for browser-based editors (VS Code Web, Obsidian, Notion).

## Usage

```ts
import { loadPyodide } from "pyodide";
import { createRTFSParser } from "@atacanymc/parser-wasm";

const pyodide = await loadPyodide();
const rtfs = await createRTFSParser(pyodide);
const doc = await rtfs.parseFountain("INT. LAB - DAY\n\nADA\nHello WASM.\n", "Demo");
```
