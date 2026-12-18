# ADR: Canonical Screenplay AST v2 (`ScriptDocumentV2`)

[![One input can use the stable v1 parse contract or the native v2 parse contract.](diagrams/ast-contracts.svg)](diagrams/ast-contracts.html)

## Status

Accepted

## Context

`ScriptDocument` (v1, frozen in `docs/schema.v1.json`) models screenplays as a flat list of `Scene` objects containing `Action | Dialogue | Transition`. It lacks stable element IDs, external scene numbers (`12A`, `12B`), source spans (page, line, offset, bbox), structured dialogue blocks with multiple parentheticals, explicit dual-dialogue groups, non-dialogue structural elements (notes, sections, synopses, shots, lyrics, page breaks), inline formatting, rich title-page/revision metadata, and parser diagnostics.

## Decisions & Tradeoffs

1. **Separate `models_v2.py` module; v1 frozen in `models.py`**
   - *Decision*: Keep `ScriptDocument` (v1) untouched in `src/rtfs/core/models.py` and `docs/schema.v1.json`. Introduce `ScriptDocumentV2` and `ParseResult` in `src/rtfs/core/models_v2.py` with `schema_version: Literal["2.0"] = "2.0"`.
   - *Tradeoff*: Zero breaking changes to v1 SDK/MCP/API consumers at the cost of explicit `v1_to_v2` / `v2_to_v1` projection functions.

2. **Explicit `v2_to_v1` loss diagnostics (`DowngradeLoss`)**
   - *Decision*: `v2_to_v1(doc_v2)` returns `(ScriptDocument, list[DowngradeLoss])` instead of silently dropping v2-only elements (notes, sections, synopses, shots, lyrics, page breaks, inline formatting, multiple parentheticals, external scene numbers, revisions).
   - *Tradeoff*: Callers downgrading to v1 must unpack the tuple, ensuring no silent data loss.

3. **Deterministic serialization**
   - *Decision*: All v2 models use `ConfigDict(strict=True)` and `serialize_v2_deterministic(doc)` emits `json.dumps(..., sort_keys=True, separators=(",", ":"))` so identical ASTs produce byte-identical JSON.

4. **`ParseResult` wrapper**
   - *Decision*: Wrap `document: ScriptDocumentV2`, `diagnostics: list[ParseDiagnostic]`, `parser_name`, `parser_version`, `completeness: float` (0.0–1.0), and optional calibrated `confidence: float | None`.
