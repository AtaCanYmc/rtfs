from __future__ import annotations

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402


class _Markup(HTMLParser):
    """Collect link targets and element ids; script bodies are not parsed as markup."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.links: list[str] = []
        self.ids: set[str] = set()
        self.feed(text)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name in ("href", "src"):
                self.links.append(value or "")
            elif name == "id" and value:
                self.ids.add(value)


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("site")
    build_site.build(out)
    return out


def test_internal_links_and_anchors_resolve(site: Path) -> None:
    pages = {
        path.resolve(): _Markup(path.read_text(encoding="utf-8"))
        for path in site.rglob("*.html")
        if path.parent.name != "diagrams"
    }
    problems = []
    assert sum(len(page.links) for page in pages.values()) > 500
    for path, page in pages.items():
        for link in page.links:
            if re.match(r"[a-z]+:", link) or link == "/rtfs/":
                continue
            target, _, fragment = link.partition("#")
            resolved = (path.parent / unquote(target)).resolve() if target else path
            if not resolved.exists():
                problems.append(f"{path.name}: missing {link}")
            elif fragment and resolved in pages and unquote(fragment) not in pages[resolved].ids:
                problems.append(f"{path.name}: no anchor {link}")
    assert not problems, "\n".join(problems)


def test_links_from_the_repository_to_the_site_resolve(site: Path) -> None:
    sources = [ROOT / "README.md", ROOT / "packages/parser-wasm/README.md", *site.glob("*.md")]
    problems = []
    for source in sources:
        text = source.read_text(encoding="utf-8")
        for path, anchor in re.findall(
            re.escape(build_site.SITE_URL) + r"([\w./-]*)#?([\w-]*)", text
        ):
            target = site / (path or "index.html")
            if not target.is_file():
                problems.append(f"{source.name}: missing {path}")
            elif anchor and anchor not in _Markup(target.read_text(encoding="utf-8")).ids:
                problems.append(f"{source.name}: no anchor {path}#{anchor}")
    assert not problems, "\n".join(problems)


def test_every_page_is_complete(site: Path) -> None:
    for source, _, _ in build_site.PAGES:
        text = (site / build_site.output_path(source)).read_text(encoding="utf-8")
        assert text.count("<h1") == 1, source
        assert 'aria-current="page"' in text, source
        assert re.search(r'<meta name="description" content="[^"]{30,}"', text), source
        assert "Back to docs index" not in text and "Back to Documentation Index" not in text


def test_search_index_and_sitemap_cover_every_page(site: Path) -> None:
    index = json.loads((site / "search-index.json").read_text(encoding="utf-8"))
    indexed = {entry["u"].partition("#")[0] for entry in index}
    sitemap = (site / "sitemap.xml").read_text(encoding="utf-8")
    for source, _, _ in build_site.PAGES:
        url = build_site.output_path(source)
        assert url in indexed
        assert f"<loc>{build_site.SITE_URL}{url}</loc>" in sitemap


def test_diagrams_have_one_variant_per_theme(site: Path) -> None:
    light = (site / "diagrams/cache-backends.light.svg").read_text(encoding="utf-8")
    dark = (site / "diagrams/cache-backends.dark.svg").read_text(encoding="utf-8")
    assert "prefers-color-scheme" not in light + dark
    assert "#08080A" in dark and "#08080A" not in light


def test_links_outside_docs_point_to_github() -> None:
    resolve = build_site.resolve_link
    assert resolve("guides/api.md", "../README.md#x") == "../docs.html#x"
    assert resolve("guides/api.md", "core.md") == "core.html"
    assert resolve("README.md", "../README.md") == f"{build_site.REPO_URL}/blob/main/README.md"
    assert resolve("README.md", "../skills") == f"{build_site.REPO_URL}/tree/main/skills"


def test_build_refuses_a_foreign_directory(tmp_path: Path) -> None:
    (tmp_path / "keep.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(SystemExit, match="not created by this script"):
        build_site.build(tmp_path)
    assert [path.name for path in tmp_path.iterdir()] == ["keep.txt"]
