# RTFS Parser Capability Matrix

| Feature | Fountain | FDX (v5) | PDF | HTML (IMSDb) | Transcript |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Scene headings & numbers | Yes (`#12A#` stripped) | Yes | Yes | Yes | Heuristic |
| Action & Transitions | Yes (`>`, `CUT TO:`) | Yes | Yes | Yes | Yes |
| Dialogue & Parentheticals | Yes | Yes | Yes | Yes | Yes |
| Dual dialogue | Yes (`^`) | Yes (`<DualDialogue>`) | Yes (2-column) | No | No |
| Forced characters (`@`) | Yes | N/A | N/A | N/A | N/A |
| Centered text (`> ... <`) | Yes (as Action) | Yes | Heuristic | No | No |
| Lyrics (`~`) | Yes (as Action) | No | No | No | No |
| Boneyard (`/* ... */`) & Notes (`[[...]]`) | Stripped | Ignored in v1 | N/A | N/A | N/A |
| Sections (`#`) & Synopsis (`=`) | Skipped in v1 | Ignored in v1 | N/A | N/A | N/A |
| Title-page metadata | Multiline | Yes | No | Partial | No |
| Page-size-aware header/footer | N/A | N/A | Yes (Letter & A4) | N/A | N/A |
| Scanned PDF OCR fallback | N/A | N/A | Optional (`ocr=True`) | N/A | N/A |
| Depth / Size / Page guards | Stream-bounded | 50 MB / depth 128 | 500 pages | Stream-bounded | Stream-bounded |
