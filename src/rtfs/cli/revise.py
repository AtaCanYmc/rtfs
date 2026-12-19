"""Offline semantic revision commands: diff, compile and apply (Milestone 19D)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import typer

from rtfs.cli.identity import _atomic_write, _document, _emit, _guard_outputs, _read

revise_app = typer.Typer(
    no_args_is_help=True,
    help="Diff native AST v2 revisions, compile semantic patches, and apply them.",
)
_FORCE = Annotated[bool, typer.Option("--force", help="Replace existing output files")]
_EXIT_CODES = {
    "invalid_input": 2,
    "invalid_patch": 2,
    "invalid_snapshot": 4,
    "conflict": 6,
    "export_loss": 7,
}


@contextmanager
def _errors() -> Iterator[None]:
    from rtfs.core.revision.pipeline import error_payload

    try:
        yield
    except (OSError, ValueError) as exc:
        payload = error_payload(exc)
        code = _EXIT_CODES[payload["status"]]
        _emit(payload)
        typer.echo(f"Revision operation failed (exit {code}). See the JSON diagnostic.", err=True)
        raise typer.Exit(code) from exc


@revise_app.command("diff")
def diff(
    base: Annotated[Path, typer.Argument(help="Earlier draft")],
    target: Annotated[Path, typer.Argument(help="Later draft")],
    before_snapshot: Annotated[
        Path | None, typer.Option("--before-snapshot", help="Identity snapshot for BASE")
    ] = None,
    after_snapshot: Annotated[
        Path | None, typer.Option("--after-snapshot", help="Identity snapshot for TARGET")
    ] = None,
) -> None:
    """Print a semantic diff report. With both snapshots it uses validated identity."""
    from rtfs.core.revision import pipeline

    with _errors():
        _emit(
            pipeline.diff(
                _document(base),
                _document(target),
                before_snapshot=_read(before_snapshot) if before_snapshot else None,
                after_snapshot=_read(after_snapshot) if after_snapshot else None,
            )
        )


@revise_app.command("compile")
def compile_(
    base: Annotated[Path, typer.Argument(help="Earlier draft")],
    target: Annotated[Path, typer.Argument(help="Later draft")],
    before_snapshot: Annotated[
        Path, typer.Option("--before-snapshot", help="Identity snapshot for BASE")
    ],
    after_snapshot: Annotated[
        Path, typer.Option("--after-snapshot", help="Identity snapshot for TARGET")
    ],
    output: Annotated[Path, typer.Option("--output", "-o", help="Patch output path")],
    force: _FORCE = False,
) -> None:
    """Compile a semantic patch from BASE to TARGET and publish it atomically."""
    from rtfs.core.revision import pipeline

    with _errors():
        _guard_outputs([output], [base, target, before_snapshot, after_snapshot])
        result = pipeline.compile_patch(
            _document(base),
            _document(target),
            before_snapshot=_read(before_snapshot),
            after_snapshot=_read(after_snapshot),
        )
        patch = result.pop("patch")
        _atomic_write(output, json.dumps(patch, ensure_ascii=False, indent=2) + "\n", force=force)
        _emit({**result, "output": str(output)})


@revise_app.command("apply")
def apply(
    patch: Annotated[Path, typer.Argument(help="Compiled semantic patch JSON")],
    document: Annotated[Path, typer.Argument(help="Screenplay file, or AST v2 JSON export")],
    snapshot: Annotated[Path, typer.Option("--snapshot", help="Identity snapshot for DOCUMENT")],
    output: Annotated[Path, typer.Option("--output", "-o", help="Revised document path")],
    fmt: Annotated[
        str, typer.Option("--format", "-f", help="Output format: json|fountain|fdx|txt")
    ] = "json",
    strict: Annotated[
        bool, typer.Option("--strict", help="Reject semantic losses in the output format")
    ] = False,
    force: _FORCE = False,
) -> None:
    """Apply PATCH to its exact source DOCUMENT, all or nothing, and write the target."""
    from rtfs.core.revision import pipeline

    with _errors():
        _guard_outputs([output], [patch, document, snapshot])
        norm = fmt.strip().lower()
        if norm not in pipeline.EXPORT_FORMATS:
            raise pipeline.RevisionInputError("invalid_input", f"Unsupported format: {fmt}")
        result = pipeline.apply_patch(
            _read(patch),
            _document(document),
            snapshot=_read(snapshot),
            target_format=norm,  # type: ignore[arg-type]
            strict=strict,
        )
        content = result.pop("content")
        _atomic_write(output, content, force=force)
        _emit({**result, "output": str(output)})
