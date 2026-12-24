"""Build the GitHub Pages site: copy ``docs/`` and render every guide to a themed HTML page.

Markdown in ``docs/`` stays the single source. Each ``x.md`` becomes ``x.html`` beside it, so
relative links keep working, and ``docs/README.md`` becomes ``docs.html``. Links that leave
``docs/`` point at GitHub. The build also writes the search index and the sitemap, and fails when
a guide is missing from ``NAV``.

Usage: python scripts/build_site.py [OUTPUT_DIR]   (default: build/site)
"""

from __future__ import annotations

import html
import json
import posixpath
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

from check_docs import slug
from markdown_it import MarkdownIt
from markdown_it.token import Token
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
SITE_URL = "https://atacanymc.github.io/rtfs/"
REPO_URL = "https://github.com/AtaCanYmc/rtfs"
FONTS_URL = (
    "https://fonts.googleapis.com/css2?family=Instrument+Serif&amp;family=Inter:wght@400;500;600"
    "&amp;family=JetBrains+Mono:wght@400;500;600&amp;display=swap"
)
MARKER = ".rtfs-site"

# Reading order of the docs. Every Markdown file in docs/ must appear here exactly once.
NAV: list[tuple[str, list[tuple[str, str]]]] = [
    (
        "Start",
        [
            ("README.md", "Overview"),
            ("quickstart.md", "Quick start"),
            ("guides/examples.md", "Examples"),
            ("guides/recipes.md", "Recipes"),
            ("guides/use-cases.md", "Use cases"),
        ],
    ),
    (
        "Interfaces",
        [
            ("guides/cli-and-mcp.md", "CLI and MCP"),
            ("mcp-production.md", "MCP in production"),
            ("guides/api.md", "HTTP API"),
            ("guides/skills.md", "Agent skills"),
        ],
    ),
    (
        "Engine",
        [
            ("guides/core.md", "Core and caching"),
            ("guides/parsers.md", "Parsers"),
            ("guides/ocr.md", "Scanned PDFs"),
            ("guides/providers.md", "Providers"),
            ("guides/exporters.md", "Exporters"),
            ("guides/plugin-kit.md", "Plugin kit"),
        ],
    ),
    (
        "Revisions",
        [
            ("semantic-revision.md", "Diff and patch"),
            ("semantic-identity.md", "Identity model"),
            ("guides/identity-sdk.md", "Identity SDK"),
        ],
    ),
    (
        "Reference",
        [
            ("reference/cli.md", "CLI reference"),
            ("reference/mcp.md", "MCP reference"),
            ("parser-capability-matrix.md", "Capability matrix"),
            ("adr-ast-v2.md", "AST v2 decision"),
            ("benchmarks.md", "Parser benchmarks"),
            ("identity-benchmark.md", "Identity benchmark"),
        ],
    ),
]
PAGES = [(source, label, group) for group, items in NAV for source, label in items]

BACK_LINK = re.compile(r"^\[(?:← )?Back to [^\]]*\]\([^)]*\)\s*$", re.MULTILINE)
DARK_MEDIA = re.compile(r"@media \(prefers-color-scheme: dark\) \{((?:[^{}]*\{[^{}]*\})*)\s*\}")


@dataclass
class Page:
    source: str
    title: str = ""
    description: str = ""
    body: str = ""
    toc: list[tuple[str, str]] = field(default_factory=list)
    sections: list[dict[str, str]] = field(default_factory=list)


def output_path(source: str) -> str:
    return "docs.html" if source == "README.md" else source.removesuffix(".md") + ".html"


def resolve_link(source: str, target: str) -> str:
    """Rewrite a link in the Markdown file ``source`` for the rendered page."""
    if re.match(r"[a-z][a-z0-9+.-]*:|#|//", target, re.IGNORECASE):
        return target
    path, _, fragment = target.partition("#")
    suffix = f"#{fragment}" if fragment else ""
    base = posixpath.dirname(source)
    resolved = posixpath.normpath(posixpath.join("docs", base, path))
    if not resolved.startswith("docs/"):
        kind = "tree" if (ROOT / resolved).is_dir() else "blob"
        return f"{REPO_URL}/{kind}/main/{resolved}{suffix}"
    inside = resolved.removeprefix("docs/")
    if inside.endswith(".md"):
        inside = output_path(inside)
    return posixpath.relpath(inside, base or ".") + suffix


def _code_block(code: str, language: str) -> str:
    try:
        lexer = get_lexer_by_name(language) if language else None
    except ClassNotFound:
        lexer = None
    body = (
        highlight(code, lexer, HtmlFormatter(nowrap=True)) if lexer else html.escape(code)
    ).rstrip("\n")
    label = html.escape(language or "text")
    return (
        f'<figure class="code"><figcaption>{label}</figcaption>'
        f'<pre tabindex="0" aria-label="{label} example"><code>{body}</code></pre></figure>\n'
    )


def _plain(tokens: list[Token]) -> str:
    return "".join(
        " " if t.type in ("softbreak", "hardbreak") else t.content
        for t in tokens
        if t.type in ("text", "code_inline", "softbreak", "hardbreak")
    )


def _image(token: Token) -> str:
    """Emit one image per theme when the SVG follows the OS theme instead of the site toggle."""
    src = str(token.attrs["src"])
    alt = html.escape(_plain(token.children or []), quote=True)
    if src.endswith(".svg") and not src.startswith("http"):
        stem = src.removesuffix(".svg")
        return (
            f'<img class="on-light" src="{stem}.light.svg" alt="{alt}" loading="lazy" />'
            f'<img class="on-dark" src="{stem}.dark.svg" alt="{alt}" loading="lazy" />'
        )
    return f'<img src="{html.escape(src, quote=True)}" alt="{alt}" loading="lazy" />'


def _drop_contents_list(tokens: list[Token]) -> list[Token]:
    """Remove a hand-written "Table of Contents" section; the page shows a generated one."""
    for index, token in enumerate(tokens):
        if token.type == "inline" and token.content == "Table of Contents":
            end = index + 2
            if end < len(tokens) and tokens[end].type.endswith("_list_open"):
                closing = tokens[end].type.replace("_open", "_close")
                end = next(
                    i
                    for i in range(end, len(tokens))
                    if tokens[i].type == closing and tokens[i].level == 0
                )
                end += 1
            return tokens[: index - 1] + tokens[end:]
    return tokens


def render(source: str) -> Page:
    page = Page(source)
    md = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])
    text = BACK_LINK.sub("", (DOCS / source).read_text(encoding="utf-8"))
    tokens = _drop_contents_list(md.parse(text))
    seen: dict[str, int] = {}
    section = {"h": "", "a": "", "b": ""}

    for index, token in enumerate(tokens):
        if token.type == "heading_open":
            inline = tokens[index + 1]
            heading = _plain(inline.children or [])
            base = slug(inline.content)
            count = seen.get(base, 0)
            seen[base] = count + 1
            anchor = base if count == 0 else f"{base}-{count}"
            token.attrSet("id", anchor)
            if token.tag == "h1" and not page.title:
                page.title = heading
            elif token.tag == "h2":
                page.toc.append((anchor, heading))
            section = {"h": "" if token.tag == "h1" else heading, "a": anchor, "b": ""}
            page.sections.append(section)
        elif token.type == "inline":
            for child in token.children or []:
                if child.type == "link_open":
                    child.attrSet("href", resolve_link(source, str(child.attrs["href"])))
                elif child.type == "image":
                    child.attrSet("src", resolve_link(source, str(child.attrs["src"])))
            previous = tokens[index - 1]
            if previous.type != "heading_open":
                prose = _plain(token.children or [])
                section["b"] = f"{section['b']} {prose}".strip()
                if previous.type == "paragraph_open" and previous.level == 0 and len(prose) > 40:
                    page.description = page.description or prose

    renderer = md.renderer
    rules = renderer.rules
    rules["fence"] = lambda toks, i, *_: _code_block(
        toks[i].content, (toks[i].info.split() or [""])[0]
    )
    rules["code_block"] = lambda toks, i, *_: _code_block(toks[i].content, "")
    rules["image"] = lambda toks, i, *_: _image(toks[i])
    rules["table_open"] = lambda *_: '<div class="table" tabindex="0"><table>\n'
    rules["table_close"] = lambda *_: "</table></div>\n"
    rules["heading_close"] = lambda toks, i, *_: (
        "</h1>\n"
        if toks[i].tag == "h1"
        else f'<a class="anchor" href="#{toks[i - 2].attrs["id"]}" '
        f'aria-label="Link to this section">#</a></{toks[i].tag}>\n'
    )
    page.body = renderer.render(tokens, md.options, {})
    if not page.description:
        page.description = f"{page.title}: {', '.join(heading for _, heading in page.toc)}"
    if len(page.description) > 155:
        page.description = page.description[:155].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"
    return page


def _sidebar(current: str, up: str) -> str:
    groups = []
    marks = {True: ' aria-current="page"', False: ""}
    for group, items in NAV:
        links = "".join(
            f'<li><a href="{up}{output_path(source)}"{marks[source == current]}>'
            f"{html.escape(label)}</a></li>"
            for source, label in items
        )
        groups.append(f"<h2>{html.escape(group)}</h2><ul>{links}</ul>")
    return "".join(groups)


def _neighbor(index: int, up: str, rel: str, caption: str) -> str:
    if not 0 <= index < len(PAGES):
        return "<span></span>"
    source, label, _ = PAGES[index]
    return (
        f'<a rel="{rel}" href="{up}{output_path(source)}"><span>{caption}</span>'
        f"{html.escape(label)}</a>"
    )


def page_html(page: Page) -> str:
    index = next(i for i, entry in enumerate(PAGES) if entry[0] == page.source)
    _, label, group = PAGES[index]
    url = output_path(page.source)
    up = "../" * url.count("/")
    title = html.escape(f"{label} | rtfs docs", quote=True)
    description = html.escape(page.description, quote=True)
    toc = "".join(f'<li><a href="#{a}">{html.escape(h)}</a></li>' for a, h in page.toc)
    toc_html = (
        f'<nav class="toc" aria-label="On this page"><h2>On this page</h2><ol>{toc}</ol></nav>'
        if len(page.toc) > 1
        else '<div class="toc"></div>'
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{title}</title>
  <meta name="description" content="{description}" />
  <link rel="canonical" href="{SITE_URL}{url}" />
  <link rel="alternate" type="text/markdown" href="{posixpath.basename(page.source)}" />
  <link rel="icon" type="image/svg+xml" href="{up}favicon.svg" />
  <link rel="manifest" href="{up}site.webmanifest" />
  <meta property="og:type" content="article" />
  <meta property="og:site_name" content="rtfs" />
  <meta property="og:title" content="{title}" />
  <meta property="og:description" content="{description}" />
  <meta property="og:url" content="{SITE_URL}{url}" />
  <meta property="og:image" content="{SITE_URL}social-preview.png" />
  <meta name="twitter:card" content="summary_large_image" />
  <script>
    (function () {{
      const saved = localStorage.getItem('rtfs-theme');
      const dark = saved ? saved === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
      document.documentElement.classList.toggle('dark', dark);
      document.documentElement.classList.add('js');
    }})();
  </script>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link rel="stylesheet" href="{FONTS_URL}" />
  <link rel="stylesheet" href="{up}assets/docs.css" />
  <script src="{up}assets/docs.js" data-root="{up}" defer></script>
</head>
<body>
  <a class="skip" href="#content">Skip to content</a>
  <header class="bar">
    <div class="wrap">
      <button id="menu" type="button" aria-expanded="false" aria-controls="sidebar">Menu</button>
      <a class="wordmark" href="{up}index.html">rtfs</a>
      <a class="section" href="{up}docs.html">Docs</a>
      <button id="search-open" type="button">Search<kbd>/</kbd></button>
      <a class="hide-sm" href="{up}playground.html">Playground</a>
      <a class="hide-sm" href="{REPO_URL}">GitHub</a>
      <button id="theme" type="button" aria-label="Toggle color theme">
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <circle cx="12" cy="12" r="8" /><path d="M12 4a8 8 0 0 1 0 16Z" />
        </svg>
      </button>
    </div>
  </header>
  <div class="wrap layout">
    <nav id="sidebar" aria-label="Documentation">{_sidebar(page.source, up)}</nav>
    <main id="content" tabindex="-1">
      <p class="eyebrow">{html.escape(group)} // <span>{index + 1:02d} of {len(PAGES)}</span></p>
      <article>
{page.body}
      </article>
      <nav class="pager" aria-label="Previous and next page">
        {_neighbor(index - 1, up, "prev", "Previous")}
        {_neighbor(index + 1, up, "next", "Next")}
      </nav>
      <footer>
        <a href="{REPO_URL}/edit/main/docs/{page.source}">Edit this page</a>
        <a href="{REPO_URL}/issues">Report a problem</a>
        <span>AGPL-3.0</span>
      </footer>
    </main>
    {toc_html}
  </div>
  <dialog id="search" aria-label="Search the docs">
    <input type="search" placeholder="Search the docs" aria-label="Search the docs"
      autocomplete="off" spellcheck="false" />
    <ul></ul>
    <p role="status"></p>
  </dialog>
</body>
</html>
"""


def _theme_variants(svg: Path) -> None:
    """Write light and dark copies, so a diagram follows the site toggle and not only the OS."""
    text = svg.read_text(encoding="utf-8")
    svg.with_suffix(".light.svg").write_text(DARK_MEDIA.sub("", text), encoding="utf-8")
    svg.with_suffix(".dark.svg").write_text(DARK_MEDIA.sub(r"\1", text), encoding="utf-8")


def build(out: Path) -> list[str]:
    """Build the site into ``out`` and return the URL paths of all indexable pages."""
    sources = {path.relative_to(DOCS).as_posix() for path in DOCS.rglob("*.md")}
    listed = [source for source, _, _ in PAGES]
    if sources != set(listed) or len(listed) != len(sources):
        raise SystemExit(
            f"NAV in scripts/build_site.py does not match docs/: {sorted(sources ^ set(listed))}"
        )
    if out.exists() and any(out.iterdir()) and not (out / MARKER).exists():
        raise SystemExit(f"{out} is not empty and was not created by this script")
    shutil.copytree(DOCS, out, dirs_exist_ok=True)
    (out / MARKER).touch()
    for svg in (DOCS / "diagrams").glob("*.svg"):
        _theme_variants(out / "diagrams" / svg.name)

    index: list[dict[str, str]] = []
    for source, label, _ in PAGES:
        page = render(source)
        url = output_path(source)
        (out / url).write_text(page_html(page), encoding="utf-8")
        index += [
            {"p": label, "h": s["h"], "u": f"{url}#{s['a']}", "b": s["b"][:600]}
            for s in page.sections
        ]
    (out / "search-index.json").write_text(
        json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    urls = ["", "playground.html", *(output_path(source) for source in listed)]
    entries = "".join(f"  <url><loc>{SITE_URL}{url}</loc></url>\n" for url in urls)
    (out / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{entries}</urlset>\n',
        encoding="utf-8",
    )
    return urls


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build" / "site"
    print(f"Built {len(build(target))} pages in {target}")
