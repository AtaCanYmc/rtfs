# Plugin kit

[Back to docs index](../README.md)

Publish a package that adds a script archive to `rtfs`. It needs one class and one entry point.

[![A BaseProvider plugin is registered as an entry point and loaded by ScriptAggregator for search and fetch.](../diagrams/plugin-entrypoint.svg)](../diagrams/plugin-entrypoint.html)

## 1. Implement `BaseProvider` (Single-File Template)

```python
from __future__ import annotations

from typing import ClassVar

from rtfs.core.models import RawScript, ScriptMetadata, SearchResult
from rtfs.providers.base import BaseProvider, compute_title_similarity


class MyArchiveProvider(BaseProvider):
    name = "my_archive"
    allowed_hosts: ClassVar[set[str]] = {"myarchive.example.org"}

    async def search(self, query: str) -> list[SearchResult]:
        html = await self.http.get_text("https://myarchive.example.org/search", params={"q": query})
        # Parse links and score titles with compute_title_similarity(query, title)
        return [
            SearchResult(
                title=query,
                url="https://myarchive.example.org/scripts/example.fountain",
                source=self.name,
                media_type="movie",
                format="screenplay",
                score=compute_title_similarity(query, query),
            )
        ]

    async def fetch_raw(self, result: SearchResult) -> RawScript:
        text = await self.http.get_text(result.url)
        return RawScript(
            content=text,
            content_type="fountain",
            metadata=ScriptMetadata(
                title=result.title,
                source=self.name,
                url=result.url,
            ),
        )
```

## 2. Register via `pyproject.toml`

```toml
[project.entry-points."rtfs.providers"]
my_archive = "my_package.provider:MyArchiveProvider"
```

Once installed (`pip install -e .`), `ScriptAggregator` discovers `my_archive` automatically:

```bash
rtfs search "Interstellar" --source my_archive
```

## MCP Integration for Custom Providers

Any provider registered under `[project.entry-points."rtfs.providers"]` is automatically discovered by `ScriptAggregator` and exposed through `MCPService`:

- `list_providers` returns your plugin's `name` and `format`.
- `search_scripts` and `get_script_overview` route queries to your plugin when `source="<provider_name>"` or `source="all"`.
