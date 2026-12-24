from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console

from rtfs.cli.formatting import (
    build_batch_summary_table,
    build_cache_info_table,
    build_candidates_table,
    build_stats_tables,
)
from rtfs.cli.identity import identity_app
from rtfs.cli.revise import revise_app
from rtfs.core.client import VALID_EXPORT_FORMATS, RTFSClient, render_document

app = typer.Typer(
    name="rtfs",
    help="Multi-Source Movie & TV Script CLI + Python SDK",
    no_args_is_help=True,
)
cache_app = typer.Typer(
    name="cache",
    help="Inspect or clear the rtfs script cache.",
    no_args_is_help=True,
)
app.add_typer(cache_app, name="cache")
app.add_typer(identity_app, name="identity")
app.add_typer(revise_app, name="revise")

console = Console()
err_console = Console(stderr=True)


def _version_callback(value: bool) -> None:
    if value:
        from importlib.metadata import version

        typer.echo(f"rtfs {version('pyrtfs')}")
        raise typer.Exit()


@app.callback()
def main_callback(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            callback=_version_callback,
            is_eager=True,
            help="Show rtfs version and exit.",
        ),
    ] = False,
) -> None:
    """Multi-Source Movie & TV Script CLI + Python SDK."""


def _resolve_cache_url(cache_url: str | None, no_cache: bool) -> str | None:
    return "none://" if no_cache else cache_url


def _prompt_candidate_index(max_index: int) -> int:
    raw = typer.prompt(f"Select candidate [1-{max_index}]", default="1")
    try:
        choice = int(str(raw).strip())
    except ValueError as exc:
        raise ValueError(f"Invalid selection '{raw}': expected an integer 1..{max_index}") from exc
    if not (1 <= choice <= max_index):
        raise ValueError(f"Selection {choice} out of range (1..{max_index})")
    return choice


async def _run_search(
    query: str,
    source: str,
    allow_transcript: bool,
    cache_url: str | None,
    json_output: bool = False,
) -> None:
    async with RTFSClient(cache=cache_url) as client:
        results = await client.search(
            query,
            source=source,
            allow_transcript=allow_transcript,
        )
    if not results:
        err_console.print(f"[yellow]No scripts found for query:[/yellow] {query}")
        raise typer.Exit(code=1)
    if json_output:
        import json

        typer.echo(json.dumps([r.model_dump(mode="json") for r in results], indent=2))
        return
    console.print(build_candidates_table(query, results))


@app.command("search")
def search_cmd(
    query: Annotated[str, typer.Argument(help="Movie or TV title to search for")],
    source: Annotated[
        str,
        typer.Option(
            "--source",
            "-s",
            help="Provider filter: all|imsdb|scriptslug|tvwriting|subslikescript",
        ),
    ] = "all",
    allow_transcript: Annotated[
        bool,
        typer.Option("--allow-transcript", help="Include transcript fallback sources"),
    ] = False,
    cache_url: Annotated[
        str | None,
        typer.Option(
            "--cache-url",
            help="Cache URI (disk://, redis://, memory://, none://); overrides RTFS_CACHE_URL",
        ),
    ] = None,
    no_cache: Annotated[
        bool,
        typer.Option("--no-cache", help="Disable caching (shorthand for none://)"),
    ] = False,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit machine-readable JSON output"),
    ] = False,
) -> None:
    """Search across script providers and rank results."""
    try:
        resolved = _resolve_cache_url(cache_url, no_cache)
        asyncio.run(_run_search(query, source, allow_transcript, resolved, json_output))
    except (ValueError, ImportError) as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=2) from exc


async def _run_get(
    query_or_url: str,
    fmt: str,
    output: Path | None,
    source: str,
    allow_transcript: bool,
    cache_url: str | None,
    interactive: bool = False,
    character: str | None = None,
    location: str | None = None,
    scene_range: str | None = None,
) -> None:
    fmt_lower = fmt.lower().strip()
    if fmt_lower not in VALID_EXPORT_FORMATS:
        raise ValueError("Invalid format. Choose from: json, fountain, txt, fdx")

    async with RTFSClient(cache=cache_url) as client:
        selected = None
        if interactive and not query_or_url.startswith(("http://", "https://")):
            results = await client.search_with_fallback(
                query_or_url,
                source=source,
                allow_transcript=allow_transcript,
            )
            if not results:
                raise LookupError(f"No scripts found matching '{query_or_url}'")
            err_console.print(build_candidates_table(query_or_url, results))
            idx = _prompt_candidate_index(len(results))
            selected = results[idx - 1]

        doc = await client.get_document(
            query_or_url,
            source=source,
            allow_transcript=allow_transcript,
            selected_result=selected,
            character=character,
            location=location,
            scene_range=scene_range,
        )

    rendered = render_document(doc, fmt_lower)
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered, encoding="utf-8")
        err_console.print(f"[green]Saved {doc.metadata.title} ({fmt_lower}) to {output}[/green]")
    else:
        typer.echo(rendered, nl=False)


@app.command("get")
def get_cmd(
    query_or_url: Annotated[str, typer.Argument(help="Title query or direct script URL")],
    fmt: Annotated[
        str,
        typer.Option("--format", "-f", help="Export format: json|jsonl|fountain|txt|fdx"),
    ] = "fountain",
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Output file path (stdout if omitted)"),
    ] = None,
    source: Annotated[
        str,
        typer.Option(
            "--source",
            "-s",
            help="Provider filter: all|imsdb|scriptslug|tvwriting|subslikescript",
        ),
    ] = "all",
    allow_transcript: Annotated[
        bool,
        typer.Option("--allow-transcript", help="Allow transcript fallback sources"),
    ] = False,
    mermaid: Annotated[
        bool,
        typer.Option("--mermaid", help="Output character interaction & pacing Mermaid diagrams"),
    ] = False,
    interactive: Annotated[
        bool,
        typer.Option(
            "--interactive",
            "-i",
            help="Interactively select from ranked search candidates before downloading",
        ),
    ] = False,
    character: Annotated[
        str | None,
        typer.Option("--character", help="Filter scenes containing dialogue by character"),
    ] = None,
    location: Annotated[
        str | None,
        typer.Option("--location", help="Filter scenes matching location/heading substring"),
    ] = None,
    scene_range: Annotated[
        str | None,
        typer.Option("--scene-range", help="Filter 1-indexed scene range (e.g. '1-5' or '3')"),
    ] = None,
    cache_url: Annotated[
        str | None,
        typer.Option(
            "--cache-url",
            help="Cache URI (disk://, redis://, memory://, none://); overrides RTFS_CACHE_URL",
        ),
    ] = None,
    no_cache: Annotated[
        bool,
        typer.Option("--no-cache", help="Disable caching (shorthand for none://)"),
    ] = False,
    allowed_root: Annotated[
        list[str] | None,
        typer.Option(
            "--allowed-root",
            help="Restrict local script parsing to this directory (repeatable)",
        ),
    ] = None,
) -> None:
    """Fetch, parse, filter, and export a screenplay or transcript."""
    try:
        resolved = _resolve_cache_url(cache_url, no_cache)
        asyncio.run(
            _run_get(
                query_or_url,
                fmt,
                output,
                source,
                allow_transcript,
                resolved,
                interactive=interactive,
                character=character,
                location=location,
                scene_range=scene_range,
            )
        )
    except (LookupError, ValueError, ImportError, typer.Abort) as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@app.command("parse")
def parse_cmd(
    file_path: Annotated[
        Path, typer.Argument(help="Local script file (.pdf, .fdx, .fountain, .html, .txt)")
    ],
    fmt: Annotated[
        str,
        typer.Option("--format", "-f", help="Export format: json|jsonl|fountain|txt|fdx"),
    ] = "fountain",
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Output file path (stdout if omitted)"),
    ] = None,
    title: Annotated[
        str | None,
        typer.Option("--title", help="Override inferred script title"),
    ] = None,
    content_type: Annotated[
        str | None,
        typer.Option(
            "--content-type", "--type", help="Explicit parser type: pdf|fdx|html|text|fountain"
        ),
    ] = None,
    character: Annotated[
        str | None,
        typer.Option("--character", help="Filter scenes containing dialogue by character"),
    ] = None,
    location: Annotated[
        str | None,
        typer.Option("--location", help="Filter scenes matching location/heading substring"),
    ] = None,
    scene_range: Annotated[
        str | None,
        typer.Option("--scene-range", help="Filter 1-indexed scene range (e.g. '1-5' or '3')"),
    ] = None,
    ocr: Annotated[
        bool,
        typer.Option("--ocr", help="Enable Tesseract OCR for scanned PDFs (pyrtfs[ocr])"),
    ] = False,
) -> None:
    """Parse a local screenplay file offline, without provider lookup."""
    try:
        fmt_lower = fmt.lower().strip()
        if fmt_lower not in VALID_EXPORT_FORMATS:
            raise ValueError("Invalid format. Choose from: json, fountain, txt, fdx")

        explicit_type = content_type.lower().strip() if content_type else None
        valid_types = {"pdf", "fdx", "html", "text", "fountain"}
        if explicit_type is not None and explicit_type not in valid_types:
            raise ValueError("Invalid content-type. Choose from: pdf, fdx, html, text, fountain")

        client = RTFSClient(cache="none://")
        doc = client.parse_local(
            file_path,
            title=title,
            content_type=explicit_type,  # type: ignore[arg-type]
            character=character,
            location=location,
            scene_range=scene_range,
        )
        rendered = render_document(doc, fmt_lower)
        if output is not None:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(rendered, encoding="utf-8")
            err_console.print(
                f"[green]Saved {doc.metadata.title} ({fmt_lower}) to {output}[/green]"
            )
        else:
            typer.echo(rendered, nl=False)
    except (FileNotFoundError, ValueError) as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@cache_app.command("info")
def cache_info_cmd(
    cache_url: Annotated[
        str | None,
        typer.Option(
            "--cache-url",
            help="Cache URI (disk://, redis://, memory://, none://); overrides RTFS_CACHE_URL",
        ),
    ] = None,
    fmt: Annotated[
        str,
        typer.Option("--format", "-f", help="Output format: table|json"),
    ] = "table",
) -> None:
    """Display active cache backend, storage location, entry count, and size."""
    try:
        info = asyncio.run(RTFSClient.inspect_cache(cache_url))
        if fmt.lower() == "json":
            typer.echo(
                json.dumps(
                    {
                        "backend": info.backend,
                        "location": info.location,
                        "entries": info.entries,
                        "size_bytes": info.size_bytes,
                    },
                    indent=2,
                )
            )
        else:
            console.print(build_cache_info_table(info))
    except (ValueError, ImportError) as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@cache_app.command("clear")
def cache_clear_cmd(
    cache_url: Annotated[
        str | None,
        typer.Option(
            "--cache-url",
            help="Cache URI (disk://, redis://, memory://, none://); overrides RTFS_CACHE_URL",
        ),
    ] = None,
    yes: Annotated[
        bool,
        typer.Option("--yes", "-y", help="Confirm clearing cache without interactive prompt"),
    ] = True,
) -> None:
    """Clear all entries from the configured cache backend."""
    _ = yes
    try:
        info_before = asyncio.run(RTFSClient.clear_cache(cache_url))
        loc_suffix = f" ({info_before.location})" if info_before.location else ""
        console.print(f"[green]Cleared {info_before.backend} cache{loc_suffix}.[/green]")
    except (ValueError, ImportError) as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


async def _run_batch(
    queries_file: Path,
    output_dir: Path,
    fmt: str,
    concurrency: int,
    source: str,
    allow_transcript: bool,
    cache_url: str | None,
) -> None:
    async with RTFSClient(cache=cache_url) as client:
        outcomes = await client.batch_export(
            queries_file=queries_file,
            output_dir=output_dir,
            fmt=fmt,
            concurrency=concurrency,
            source=source,
            allow_transcript=allow_transcript,
        )
    console.print(build_batch_summary_table(outcomes))
    failures = sum(1 for item in outcomes if not item.ok)
    if failures == len(outcomes):
        raise LookupError(f"All {failures} batch queries failed.")


@app.command("batch")
def batch_cmd(
    queries_file: Annotated[
        Path,
        typer.Argument(help="Text file containing one query or URL per line"),
    ],
    output_dir: Annotated[
        Path,
        typer.Option("--output-dir", "-o", help="Directory to write exported script files"),
    ],
    fmt: Annotated[
        str,
        typer.Option("--format", "-f", help="Export format: json|jsonl|fountain|txt|fdx"),
    ] = "fountain",
    concurrency: Annotated[
        int,
        typer.Option("--concurrency", "-c", help="Maximum concurrent downloads/parses (>= 1)"),
    ] = 3,
    source: Annotated[
        str,
        typer.Option(
            "--source",
            "-s",
            help="Provider filter: all|imsdb|scriptslug|tvwriting|subslikescript",
        ),
    ] = "all",
    allow_transcript: Annotated[
        bool,
        typer.Option("--allow-transcript", help="Allow transcript fallback sources"),
    ] = False,
    mermaid: Annotated[
        bool,
        typer.Option("--mermaid", help="Output character interaction & pacing Mermaid diagrams"),
    ] = False,
    cache_url: Annotated[
        str | None,
        typer.Option(
            "--cache-url",
            help="Cache URI (disk://, redis://, memory://, none://); overrides RTFS_CACHE_URL",
        ),
    ] = None,
    no_cache: Annotated[
        bool,
        typer.Option("--no-cache", help="Disable caching (shorthand for none://)"),
    ] = False,
    allowed_root: Annotated[
        list[str] | None,
        typer.Option(
            "--allowed-root",
            help="Restrict local script parsing to this directory (repeatable)",
        ),
    ] = None,
) -> None:
    """Batch fetch, parse, and export multiple queries from a file with concurrency limits."""
    try:
        resolved = _resolve_cache_url(cache_url, no_cache)
        asyncio.run(
            _run_batch(
                queries_file=queries_file,
                output_dir=output_dir,
                fmt=fmt,
                concurrency=concurrency,
                source=source,
                allow_transcript=allow_transcript,
                cache_url=resolved,
            )
        )
    except (FileNotFoundError, LookupError, ValueError, ImportError) as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


async def _run_stats(
    query_or_url: str,
    source: str,
    allow_transcript: bool,
    cache_url: str | None,
    json_output: bool = False,
) -> None:
    async with RTFSClient(cache=cache_url) as client:
        stats = await client.stats(
            query_or_url,
            source=source,
            allow_transcript=allow_transcript,
        )
    if json_output:
        import json
        from dataclasses import asdict

        typer.echo(json.dumps(asdict(stats), indent=2))
        return
    summary_tbl, char_tbl = build_stats_tables(stats)
    console.print(summary_tbl)
    console.print(char_tbl)


@app.command("stats")
def stats_cmd(
    query_or_url: Annotated[str, typer.Argument(help="Title query or direct script URL")],
    source: Annotated[
        str,
        typer.Option(
            "--source",
            "-s",
            help="Provider filter: all|imsdb|scriptslug|tvwriting|subslikescript",
        ),
    ] = "all",
    allow_transcript: Annotated[
        bool,
        typer.Option("--allow-transcript", help="Allow transcript fallback sources"),
    ] = False,
    mermaid: Annotated[
        bool,
        typer.Option("--mermaid", help="Output character interaction & pacing Mermaid diagrams"),
    ] = False,
    cache_url: Annotated[
        str | None,
        typer.Option(
            "--cache-url",
            help="Cache URI (disk://, redis://, memory://, none://); overrides RTFS_CACHE_URL",
        ),
    ] = None,
    no_cache: Annotated[
        bool,
        typer.Option("--no-cache", help="Disable caching (shorthand for none://)"),
    ] = False,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit machine-readable JSON output"),
    ] = False,
) -> None:
    """Compute and display scene and character dialogue analytics."""
    try:
        resolved = _resolve_cache_url(cache_url, no_cache)
        asyncio.run(_run_stats(query_or_url, source, allow_transcript, resolved, json_output))
    except (LookupError, ValueError, ImportError) as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


def _watch_paths(
    paths: list[Path],
    render_fn: Any,
    interval: float = 0.5,
    max_iterations: int | None = None,
) -> None:
    import time

    def _mtimes() -> tuple[float, ...]:
        return tuple(p.stat().st_mtime if p.exists() else 0.0 for p in paths)

    last = _mtimes()
    render_fn()
    iterations = 0
    while max_iterations is None or iterations < max_iterations:
        time.sleep(interval)
        current = _mtimes()
        if current != last:
            last = current
            render_fn()
        iterations += 1


@app.command("diff")
def diff_cmd(
    script_a: Annotated[Path, typer.Argument(help="Path to first local script")],
    script_b: Annotated[Path, typer.Argument(help="Path to second local script")],
    watch: Annotated[
        bool,
        typer.Option("--watch", "-w", help="Re-run diff when input files change"),
    ] = False,
) -> None:
    """Compare two local scripts at the scene and dialogue level."""
    from rtfs.core.diff import diff_documents

    def _run_once() -> None:
        client = RTFSClient(cache="none://")
        doc_a = client.parse_local(script_a)
        doc_b = client.parse_local(script_b)
        output = diff_documents(doc_a, doc_b)
        if output:
            typer.echo(output)
        else:
            err_console.print("[dim]No scene or dialogue differences found.[/dim]")

    try:
        if watch:
            _watch_paths([script_a, script_b], _run_once)
        else:
            _run_once()
    except (FileNotFoundError, ValueError) as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@app.command("schema")
def schema_cmd() -> None:
    """Print the ScriptDocument JSON Schema."""
    import json

    from rtfs.core.models import ScriptDocument

    typer.echo(json.dumps(ScriptDocument.model_json_schema(), indent=2))


@app.command("serve")
def serve_cmd(
    host: Annotated[str, typer.Option("--host", help="Bind host")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", help="Bind port")] = 8000,
    cache_url: Annotated[str | None, typer.Option("--cache-url", help="Cache backend URI")] = None,
) -> None:
    """Start the optional FastAPI HTTP server (requires pyrtfs[api])."""
    try:
        import uvicorn

        from rtfs.api.server import create_app

        uvicorn.run(create_app(cache_url=cache_url), host=host, port=port)
    except ImportError as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@app.command("view")
def view_cmd(
    script_path: Annotated[Path, typer.Argument(help="Path to local script")],
    diff: Annotated[
        Path | None,
        typer.Option("--diff", help="Optional second script for diff"),
    ] = None,
    character: Annotated[
        str | None,
        typer.Option("--character", help="Highlight dialogue by character"),
    ] = None,
) -> None:
    """Open an interactive terminal screenplay viewer (requires pyrtfs[tui])."""
    try:
        from rtfs.cli.tui import launch_viewer

        client = RTFSClient(cache="none://")
        doc = client.parse_local(script_path)
        diff_doc = client.parse_local(diff) if diff is not None else None
        launch_viewer(doc, diff_doc=diff_doc, highlight_character=character)
    except (FileNotFoundError, ValueError, ImportError) as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@app.command("doctor")
def doctor_cmd(
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit machine-readable JSON output"),
    ] = False,
) -> None:
    """Check Python, cache configuration, optional extras, and system binaries."""
    import importlib.util
    import json
    import os
    import shutil
    import sys

    from rich.table import Table

    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    cache_val = os.environ.get("RTFS_CACHE_URL") or "disk://~/.cache/rtfs (default)"
    extras = [
        ("mcp (pyrtfs[mcp])", "mcp"),
        ("redis (pyrtfs[redis])", "redis"),
        ("api (pyrtfs[api])", "fastapi"),
        ("ocr (pyrtfs[ocr])", "pytesseract"),
        ("semantic (pyrtfs[semantic])", "fastembed"),
        ("tui (pyrtfs[tui])", "textual"),
    ]
    extras_status = {label: importlib.util.find_spec(mod) is not None for label, mod in extras}
    tess = shutil.which("tesseract")

    if json_output:
        typer.echo(
            json.dumps(
                {
                    "python": py_ver,
                    "cache_url": cache_val,
                    "extras": extras_status,
                    "tesseract": tess,
                },
                indent=2,
            )
        )
        return

    table = Table(title="rtfs Doctor")
    table.add_column("Check", style="bold")
    table.add_column("Status")
    table.add_row("Python", py_ver)
    table.add_row("RTFS_CACHE_URL", cache_val)
    for label, installed in extras_status.items():
        table.add_row(label, "[green]installed[/green]" if installed else "[dim]missing[/dim]")
    tess_status = f"[green]{tess}[/green]" if tess else "[dim]not on PATH[/dim]"
    table.add_row("tesseract binary", tess_status)
    console.print(table)


@app.command("breakdown")
def breakdown_cmd(
    script_path: Annotated[Path, typer.Argument(help="Path to local script")],
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit machine-readable JSON output"),
    ] = False,
    watch: Annotated[
        bool,
        typer.Option("--watch", "-w", help="Re-run breakdown when the script changes"),
    ] = False,
) -> None:
    """Export production breakdown (locations, character continuity, ~1pg/min estimate)."""
    from rtfs.exporters.breakdown_exp import export_breakdown_json

    def _run_once() -> None:
        client = RTFSClient(cache="none://")
        doc = client.parse_local(script_path)
        typer.echo(export_breakdown_json(doc))

    try:
        if watch:
            _watch_paths([script_path], _run_once)
        else:
            _run_once()
    except (FileNotFoundError, ValueError) as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@app.command("export")
def export_cmd(
    script_path: Annotated[Path, typer.Argument(help="Path to local script")],
    pdf: Annotated[
        Path,
        typer.Option("--pdf", help="Output path for formatted screenplay PDF"),
    ],
) -> None:
    """Render a local screenplay into a formatted US Letter PDF."""
    try:
        from rtfs.exporters.pdf_exp import export_pdf

        client = RTFSClient(cache="none://")
        doc = client.parse_local(script_path)
        out = export_pdf(doc, pdf)
        console.print(f"[green]Exported PDF:[/green] {out}")
    except (FileNotFoundError, ValueError) as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@app.command("convert")
def convert_cmd(
    script_path: Annotated[Path, typer.Argument(help="Path to local script")],
    fmt: Annotated[
        str,
        typer.Option("--format", "-f", help="Target format: json|fountain|fdx|txt"),
    ] = "fountain",
    ast_version: Annotated[
        int,
        typer.Option("--ast-version", help="AST version to use: 1 (default) or 2 (native)"),
    ] = 1,
    strict: Annotated[
        bool,
        typer.Option("--strict", help="Reject semantic losses during AST v2 export"),
    ] = False,
    losses_json: Annotated[
        bool,
        typer.Option("--losses-json", help="Emit machine-readable export losses JSON to stderr"),
    ] = False,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Write converted document to file instead of stdout"),
    ] = None,
) -> None:
    """Convert a local screenplay between formats using AST v1 or native AST v2."""
    norm_fmt = fmt.strip().lower()
    if norm_fmt not in {"json", "fountain", "fdx", "txt"}:
        err_console.print("[red]Error:[/red] Invalid format. Choose from: json, fountain, fdx, txt")
        raise typer.Exit(code=2)
    if ast_version not in (1, 2):
        err_console.print("[red]Error:[/red] --ast-version must be 1 or 2")
        raise typer.Exit(code=2)

    try:
        if ast_version == 1:
            from rtfs.core.client import render_document

            client = RTFSClient(cache="none://")
            doc_v1 = client.parse_local(script_path)
            rendered = render_document(doc_v1, norm_fmt)
            if output is not None:
                output.write_text(rendered, encoding="utf-8")
            else:
                typer.echo(rendered, nl=False)
            return

        from rtfs.core.aggregator import parse_file_v2
        from rtfs.exporters.v2 import (
            StrictExportError,
            export_fdx_v2,
            export_fountain_v2,
            export_json_v2,
            export_txt_v2,
        )

        p_res = parse_file_v2(script_path)
        if norm_fmt == "json":
            exp = export_json_v2(p_res.document)
        elif norm_fmt == "fountain":
            exp = export_fountain_v2(p_res.document, strict=strict)
        elif norm_fmt == "fdx":
            exp = export_fdx_v2(p_res.document, strict=strict)
        else:
            exp = export_txt_v2(p_res.document, strict=strict)

        if losses_json:
            typer.echo(
                json.dumps([loss.model_dump(mode="json") for loss in exp.losses], indent=2),
                err=True,
            )
        if output is not None:
            output.write_text(exp.content, encoding="utf-8")
        else:
            typer.echo(exp.content, nl=False)
    except StrictExportError as exc:
        if losses_json:
            typer.echo(
                json.dumps([loss.model_dump(mode="json") for loss in exc.losses], indent=2),
                err=True,
            )
        err_console.print(f"[red]Strict export failed:[/red] {exc}")
        raise typer.Exit(code=3) from exc
    except (FileNotFoundError, ValueError) as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@app.command("patch")
def patch_cmd(
    script_a: Annotated[Path, typer.Argument(help="Path to base local script")],
    script_b: Annotated[Path, typer.Argument(help="Path to revised local script")],
    color: Annotated[
        str,
        typer.Option("--color", help="Final Draft revision color: Blue|Pink|Yellow|Green"),
    ] = "Blue",
    author: Annotated[
        str,
        typer.Option("--author", help="Revision author name"),
    ] = "",
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Write patch JSON to file"),
    ] = None,
) -> None:
    """Generate a revision-color ScreenplayPatch JSON between two local scripts."""
    valid_colors = {"Blue", "Pink", "Yellow", "Green"}
    normalized_color = color.strip().capitalize()
    if normalized_color not in valid_colors:
        err_console.print("[red]Error:[/red] Invalid color. Choose from: Blue, Pink, Yellow, Green")
        raise typer.Exit(code=2)

    try:
        from rtfs.core.patch import create_patch

        client = RTFSClient(cache="none://")
        doc_a = client.parse_local(script_a)
        doc_b = client.parse_local(script_b)
        patch = create_patch(
            doc_a,
            doc_b,
            revision_color=normalized_color,  # type: ignore[arg-type]
            author=author,
        )
        rendered = patch.model_dump_json(indent=2)
        if output is not None:
            output.write_text(rendered, encoding="utf-8")
            console.print(f"[green]Wrote patch:[/green] {output}")
        else:
            typer.echo(rendered)
    except (FileNotFoundError, ValueError) as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@app.command("mcp")
def mcp_cmd(
    transport: Annotated[
        str,
        typer.Option("--transport", "-t", help="MCP transport: stdio|sse|streamable-http"),
    ] = "stdio",
    host: Annotated[
        str,
        typer.Option("--host", help="Bind host for the sse and streamable-http transports"),
    ] = "127.0.0.1",
    port: Annotated[
        int,
        typer.Option("--port", help="Bind port for the sse and streamable-http transports"),
    ] = 8000,
    cache_url: Annotated[
        str | None,
        typer.Option(
            "--cache-url",
            help="Cache URI (disk://, redis://, memory://, none://); overrides RTFS_CACHE_URL",
        ),
    ] = None,
    no_cache: Annotated[
        bool,
        typer.Option("--no-cache", help="Disable caching (shorthand for none://)"),
    ] = False,
    allowed_root: Annotated[
        list[str] | None,
        typer.Option(
            "--allowed-root",
            help="Restrict local script parsing to this directory (repeatable)",
        ),
    ] = None,
    read_only: Annotated[
        bool,
        typer.Option(
            "--read-only",
            help="Omit tools that can touch the local filesystem (hosted demo surface)",
        ),
    ] = False,
) -> None:
    """Start the FastMCP server for progressive screenplay exploration.

    The sse and streamable-http transports require an API key when RTFS_API_KEYS is set.
    """
    transport_lower = transport.lower()
    if transport_lower not in {"stdio", "sse", "streamable-http"}:
        err_console.print(
            "[red]Error:[/red] Invalid transport. Choose from: stdio, sse, streamable-http"
        )
        raise typer.Exit(code=2)

    resolved = _resolve_cache_url(cache_url, no_cache)
    try:
        from rtfs.mcp.server import run_mcp_server

        run_mcp_server(
            transport=transport_lower,  # type: ignore[arg-type]
            host=host,
            port=port,
            cache_url=resolved,
            allowed_roots=allowed_root,
            read_only=read_only,
        )
    except (ImportError, ValueError) as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@app.command()
def lint(
    file_path: Annotated[Path, typer.Argument(help="Path to local screenplay file.")],
    fmt: Annotated[
        str, typer.Option("--format", help="Output format: rich|json|sarif|github")
    ] = "rich",
    ignore: Annotated[
        list[str] | None,
        typer.Option("--ignore", help="Rule IDs to suppress (e.g. RTFS003)"),
    ] = None,
    max_dialogue_words: Annotated[
        int,
        typer.Option(
            "--max-dialogue-words", min=1, help="Longest speech before RTFS005 reports it"
        ),
    ] = 200,
) -> None:
    """Lint a local screenplay file and emit diagnostics."""
    from rtfs.core.aggregator import parse_file
    from rtfs.core.linter import (
        LintConfig,
        format_lint_github,
        format_lint_json,
        format_lint_sarif,
        lint_document,
    )

    fmt_lower = fmt.lower().strip()
    if fmt_lower not in {"rich", "json", "sarif", "github"}:
        err_console.print(
            "[red]Error:[/red] Invalid format. Choose from: rich, json, sarif, github"
        )
        raise typer.Exit(code=2)

    try:
        doc = parse_file(file_path)
    except Exception as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    cfg = LintConfig(disabled_rules=set(ignore or ()), max_dialogue_words=max_dialogue_words)
    diags = lint_document(doc, config=cfg, file_path=str(file_path))

    if fmt_lower == "json":
        typer.echo(format_lint_json(diags))
    elif fmt_lower == "sarif":
        typer.echo(format_lint_sarif(diags))
    elif fmt_lower == "github":
        out = format_lint_github(diags)
        if out:
            typer.echo(out)
    else:
        if not diags:
            console.print("[green]No lint issues found.[/green]")
        for d in diags:
            console.print(f"[{d.severity.upper()}] {d.rule_id}: {d.message}")

    if any(d.severity == "error" for d in diags):
        raise typer.Exit(code=1)


benchmark_app = typer.Typer(help="Run and compare offline screenplay parser benchmarks.")
app.add_typer(benchmark_app, name="benchmark")


@benchmark_app.command("run")
def benchmark_run(
    corpus_dir: Annotated[Path, typer.Option("--corpus", help="Benchmark corpus directory")] = Path(
        "benchmarks/corpus"
    ),
    fmt: Annotated[str | None, typer.Option("--format", help="Filter by format")] = None,
    language: Annotated[str | None, typer.Option("--language", help="Filter by language")] = None,
    output: Annotated[Path | None, typer.Option("--output", help="Write JSON report")] = None,
    markdown: Annotated[
        Path | None, typer.Option("--markdown", help="Write Markdown summary")
    ] = None,
    repeats: Annotated[int, typer.Option("--repeats", min=1, help="Timing runs per fixture")] = 3,
    ast_version: Annotated[
        int, typer.Option("--ast-version", min=1, max=2, help="AST version to benchmark: 1|2")
    ] = 1,
    require_native: Annotated[
        bool, typer.Option("--require-native", help="Only evaluate native v2 parsers")
    ] = False,
) -> None:
    """Execute the versioned screenplay benchmark corpus offline."""
    from rtfs.benchmark import render_markdown_report, run_benchmark

    report = run_benchmark(
        corpus_dir,
        fmt_filter=fmt,
        language_filter=language,
        repeats=repeats,
        ast_version=ast_version,  # type: ignore[arg-type]
        require_native=require_native,
    )
    md = render_markdown_report(report)
    if output is not None:
        output.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
    if markdown is not None:
        markdown.write_text(md, encoding="utf-8")
    typer.echo(md)


@benchmark_app.command("compare")
def benchmark_compare(
    baseline: Annotated[Path, typer.Argument(help="Baseline JSON report")],
    current: Annotated[Path, typer.Argument(help="Current JSON report")],
    max_drop: Annotated[
        float, typer.Option("--max-drop", min=0.0, help="Largest accepted metric drop")
    ] = 0.02,
) -> None:
    """Compare two benchmark JSON reports and fail on regressions beyond --max-drop."""
    from rtfs.benchmark import BenchmarkReport, compare_reports

    base_rep = BenchmarkReport.model_validate_json(baseline.read_text(encoding="utf-8"))
    curr_rep = BenchmarkReport.model_validate_json(current.read_text(encoding="utf-8"))
    cmp = compare_reports(base_rep, curr_rep, max_drop=max_drop)
    typer.echo(cmp.model_dump_json(indent=2))
    if not cmp.passed:
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
