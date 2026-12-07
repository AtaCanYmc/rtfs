[← Back to root repository](../../README.md) · [Live Web Playground](https://atacanymc.github.io/rtfs/playground.html)

# `rtfs-parser-wasm`

[![npm](https://img.shields.io/npm/v/rtfs-parser-wasm?label=npm)](https://www.npmjs.com/package/rtfs-parser-wasm)
[![TypeScript](https://img.shields.io/badge/TypeScript-strict-3178C6.svg)](tsconfig.json)
[![License: AGPL-3.0-or-later](https://img.shields.io/badge/license-AGPL--3.0--or--later-blue.svg)](../../LICENSE)

Zero-backend WebAssembly (Pyodide) screenplay parser for browser-based editors (VS Code Web, Obsidian, Notion). Parses Fountain, Final Draft (`.fdx`), and plain-text transcripts into the canonical `ScriptDocument` JSON AST 100% client-side.

## Installation

```bash
npm install rtfs-parser-wasm pyodide
# or
pnpm add rtfs-parser-wasm pyodide
# or
bun add rtfs-parser-wasm pyodide
```

## Quick Start

```ts
import { loadPyodide } from "pyodide";
import { createRTFSParser } from "rtfs-parser-wasm";

const pyodide = await loadPyodide();
const rtfs = await createRTFSParser(pyodide);

// 1. Parse Fountain into canonical ScriptDocument JSON AST
const doc = await rtfs.parseFountain(
  "INT. LAB - DAY\n\nSparks fly.\n\nADA\nHello WASM.\n",
  "Demo",
);

// 2. Export AST to Final Draft (.fdx) XML
const fdxXml = await rtfs.exportFdx(JSON.stringify(doc));
```

## API Reference

| Function / Method | Input | Output |
| :--- | :--- | :--- |
| `createRTFSParser(pyodide)` | Pyodide runtime instance | `Promise<RTFSWasmParser>` |
| `parseFountain(content, title?)` | Fountain screenplay string | `Promise<ScriptDocument>` |
| `parseFdx(xmlContent, title?)` | Final Draft `.fdx` XML string | `Promise<ScriptDocument>` |
| `parseTranscript(content, title?)` | Plain-text transcript string | `Promise<ScriptDocument>` |
| `exportFountain(docJson)` | `ScriptDocument` JSON string | `Promise<string>` (Fountain) |
| `exportFdx(docJson)` | `ScriptDocument` JSON string | `Promise<string>` (FDX XML) |

## Canonical AST Output

Every parser returns a strict `ScriptDocument` JSON object:

```json
{
  "metadata": { "title": "Demo", "source": "wasm", "format": "screenplay" },
  "scenes": [
    {
      "scene_number": 1,
      "heading": "INT. LAB - DAY",
      "elements": [
        { "type": "action", "text": "Sparks fly." },
        { "type": "dialogue", "character": "ADA", "lines": "Hello WASM.", "dual": false }
      ]
    }
  ]
}
```

## Scope Matrix

| Capability | `rtfs-parser-wasm` (Browser / WASM) | `pyrtfs` (Python CLI / SDK / MCP) |
| :--- | :--- | :--- |
| Fountain, FDX, Transcript parsing | Yes (100% client-side) | Yes |
| Fountain & FDX export | Yes | Yes |
| PDF parsing & Tesseract OCR | No | Yes (`pymupdf`, `pyrtfs[ocr]`) |
| Provider search & FastMCP server | No | Yes (`rtfs search`, `rtfs mcp`) |
