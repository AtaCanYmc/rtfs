---
name: script-corpus
description: "Build screenplay NLP/ML JSONL datasets and extract quantitative writer/director Style DNA using rtfs batch, parse, and schema."
---

# script-corpus

Build clean, schema-validated screenplay corpora and analyze writer/director Style DNA across multiple scripts.

## When to Use

- Creating `.jsonl` datasets from screenplays for NLP, RAG, or fine-tuning.
- Comparing a writer's or director's filmography for pacing, dialogue-to-action ratio, and character networks.

## Workflow

### 1. Batch Fetch & Export

Create a `queries.txt` file (one title or URL per line) and run `rtfs batch`:

```bash
rtfs batch queries.txt --output-dir ./corpus --format json --concurrency 3 --mermaid
```

Add `--allow-transcript` if TV episode transcripts are acceptable fallbacks.

### 2. Stream to JSONL for ML/NLP

Convert local scripts into line-delimited JSONL records:

```bash
rtfs parse ./script.pdf --format jsonl --output ./corpus.jsonl
```

Inspect the canonical `ScriptDocument` contract with:

```bash
rtfs schema
```

### 3. Extract Style DNA

Combine `rtfs stats` and `--mermaid` character interaction diagrams across the corpus to report:

- **Pacing**: Average scenes per script and estimated scene length.
- **Dialogue-to-Action Ratio**: Talk-heavy vs. visual storytelling balance.
- **Character Network**: Centrality and recurring ensemble patterns from Mermaid interaction graphs.
