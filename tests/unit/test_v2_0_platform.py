from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from rtfs.cli.main import app
from rtfs.core.cache import MemoryCacheBackend
from rtfs.core.http import HttpClient
from rtfs.core.models import Dialogue, Scene, ScriptDocument, ScriptMetadata, SearchResult
from rtfs.core.patch import ScreenplayPatch, apply_patch, create_patch
from rtfs.providers.base import BaseProvider
from rtfs.providers.registry import (
    CommunityProviderIndex,
    probe_provider_health,
    verify_provider_index,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def test_parser_wasm_package_exists() -> None:
    pkg_dir = REPO_ROOT / "packages" / "parser-wasm"
    pkg_json = json.loads((pkg_dir / "package.json").read_text(encoding="utf-8"))
    assert pkg_json["name"] == "@atacanymc/parser-wasm"
    assert (pkg_dir / "src" / "index.ts").is_file()
    assert (pkg_dir / "README.md").is_file()


def test_screenplay_patch_roundtrip_and_cli(tmp_path: Path) -> None:
    meta = ScriptMetadata(
        title="Draft",
        year=2026,
        media_type="movie",
        source="local",
        format="screenplay",
        url="file://draft",
    )
    doc_a = ScriptDocument(
        metadata=meta,
        scenes=[
            Scene(
                scene_number=1,
                heading="INT. ROOM - DAY",
                elements=[Dialogue(character="ADA", lines="Hello.")],
            )
        ],
    )
    doc_b = ScriptDocument(
        metadata=meta,
        scenes=[
            Scene(
                scene_number=1,
                heading="INT. ROOM - NIGHT",
                elements=[Dialogue(character="ADA", lines="Hello, revised.")],
            ),
            Scene(
                scene_number=2,
                heading="EXT. ROOF - NIGHT",
                elements=[Dialogue(character="MAX", lines="New scene.")],
            ),
        ],
    )

    patch = create_patch(doc_a, doc_b, revision_color="Pink", author="Ada")
    assert patch.revision_color == "Pink"
    patched = apply_patch(doc_a, patch)
    assert patched == doc_b

    s_a = tmp_path / "a.fountain"
    s_b = tmp_path / "b.fountain"
    s_a.write_text("INT. ROOM - DAY\n\nADA\nHello.\n", encoding="utf-8")
    s_b.write_text("INT. ROOM - NIGHT\n\nADA\nHello, revised.\n", encoding="utf-8")

    runner = CliRunner()
    res = runner.invoke(app, ["patch", str(s_a), str(s_b), "--color", "Yellow", "--author", "Ada"])
    assert res.exit_code == 0
    cli_patch = ScreenplayPatch.model_validate_json(res.output)
    assert cli_patch.revision_color == "Yellow"
    assert cli_patch.author == "Ada"


class _HealthyMockProvider(BaseProvider):
    name = "mock"
    format = "screenplay"

    async def search(self, query: str) -> list[SearchResult]:
        return [
            SearchResult(
                title=query,
                year=2026,
                media_type="movie",
                source="mock",
                format="screenplay",
                url="https://example.com/script",
                score=100.0,
            )
        ]

    async def fetch_raw(self, result: SearchResult):  # type: ignore[override]
        raise NotImplementedError


async def test_community_provider_index_signature_and_health_probe() -> None:
    raw = (REPO_ROOT / "docs" / "providers-index.json").read_text(encoding="utf-8")
    index = CommunityProviderIndex.model_validate_json(raw)
    assert len(index.providers) == 4
    assert verify_provider_index(index) is True

    tampered = index.model_copy(update={"signature_sha256": "0" * 64})
    assert verify_provider_index(tampered) is False

    provider = _HealthyMockProvider(HttpClient(), MemoryCacheBackend())
    health = await probe_provider_health(provider, "Matrix")
    assert health["ok"] is True
    assert health["result_count"] == 1
