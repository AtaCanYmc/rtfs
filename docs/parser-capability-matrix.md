# Capability matrix

What each parser reads and what each exporter keeps, for AST v2.

[![The result identifies native parsing and diagnostics, then a target exporter reports semantic losses or rejects them in strict mode.](diagrams/v2-capabilities.svg)](diagrams/v2-capabilities.html)

## Native AST v2 Input Parsers

All five supported input formats now emit `ScriptDocumentV2` directly (`native_v2=True`, no `v1_to_v2()` adapter):

| Feature | Fountain (`FountainParserV2`) | FDX (`FdxParserV2`) | PDF (`PdfScreenplayParserV2`) | HTML (`HtmlScreenplayParserV2`) | Transcript (`TranscriptParserV2`) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Native AST v2 (`native_v2=True`) | Yes | Yes | Yes | Yes | Yes |
| Pyodide / Pure-Python Safe | Yes | Yes | No (PyMuPDF) | Yes (stdlib `HTMLParser`) | Yes |
| Scene headings & external numbers | Yes (`#12A#`) | Yes (`Number=`) | Yes | Yes | Explicit headings + `TRANSCRIPT` container |
| Action & Transitions | Yes (`>`, `CUT TO:`) | Yes | Yes | Yes | `[stage direction]` |
| Ordered `DialogueSegment`s | Yes | Yes | Yes | Yes | Yes |
| Dual dialogue (`DualDialogueGroup`) | Yes (`^`) | Yes (`<DualDialogue>`) | Yes (2-column) | Yes (`.dual-dialogue`) | No |
| Inline formatting (`InlineSpan`) | Bold/Italic/Underline | Bold/Italic/Underline/Strike | No | `b/strong/i/em/u/s/del` | No |
| Notes / Sections / Synopses / Lyrics | Yes | Ignored in v1 / diag in v2 | N/A | `.note` | N/A |
| Title-page metadata | Multiline + extra | Yes | No | `<title>` / `<meta name="author">` | No |
| Source mapping (`SourceSpan`) | Exact original LF/CRLF line + char offsets | XML line numbers | Page, bbox, multi-page `fragments` | Original HTML line + char offsets (`None` for normalized HTML-wrapped transcripts) | Exact original LF/CRLF line + char offsets (`None` for HTML-wrapped) |
| Document-wide unique IDs | Yes | Yes | Yes | Yes | Yes |
| Scanned PDF OCR handling | N/A | N/A | `pdf_ocr_required` diagnostic (v2) / `ScannedPdfError` (v1) / optional `ocr=True` | N/A | N/A |
| Security & resource guards | Stream-bounded | 50 MB / depth 128 / DTD-disabled | 500 pages / isolated worker process | 10 MB / depth 512 / no JS or external fetches | Stream-bounded |

## Native AST v2 Exporters (`rtfs.exporters.v2`)

All native v2 exporters operate directly on `ScriptDocumentV2` without `v2_to_v1()` projection and return a typed `ExportResult` with `ExportLoss` records (or raise `StrictExportError` when `strict=True` encounters semantic loss):

| Target Format | Entry Point | Lossless | Strict Mode | Reported Semantic Losses |
| :--- | :--- | :---: | :---: | :--- |
| JSON | `export_json_v2` / `load_json_v2` | Yes (exact structural equality) | N/A | None |
| Fountain | `export_fountain_v2` | Semantic (Fountain-supported) | Yes | `revisions_dropped`, `strike_formatting_dropped`, `shot_normalized_to_action` |
| Final Draft (`.fdx`) | `export_fdx_v2` | Semantic (FDX-supported) | Yes | `preamble_dropped`, `note_dropped`, `section_dropped`, `synopsis_dropped`, `lyric_dropped`, `page_break_dropped` |
| Plain Text (`.txt`) | `export_txt_v2` | No (human-readable) | Yes | `revisions_dropped`, `inline_formatting_dropped`, `title_page_metadata_dropped`, non-text elements |
