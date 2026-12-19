"""Offline semantic identity commands."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Literal

import typer
from pydantic import TypeAdapter

from rtfs.core.models_v2 import ScriptDocumentV2
from rtfs.identity import (
    FINGERPRINT_VERSION,
    NORMALIZATION_VERSION,
    IdentityDecision,
    IdentityEngine,
    IdentitySnapshot,
    LineageConfig,
    NormalizationConfig,
    SceneMatchingConfig,
    SnapshotValidationError,
    analyze_correspondence,
    dump_identity_snapshot,
    fingerprint_document_v2,
    load_identity_snapshot,
)

identity_app = typer.Typer(no_args_is_help=True, help="Match and persist native AST v2 identities.")
benchmark_app = typer.Typer(
    no_args_is_help=True, help="Run and compare offline identity evaluations."
)
identity_app.add_typer(benchmark_app, name="benchmark")
DEFAULT_MANIFEST = Path("benchmarks/identity/corpus/manifest.json")
_OUTPUT = Annotated[Path, typer.Option("--output", "-o", help="Snapshot output path")]
_FORCE = Annotated[bool, typer.Option("--force", help="Replace existing output files")]
_ALIASES = Annotated[
    Path | None, typer.Option("--aliases", help="JSON object of character aliases")
]


def _emit(payload: object) -> None:
    typer.echo(json.dumps(payload, ensure_ascii=True, allow_nan=False, indent=2))


@contextmanager
def _errors(*, snapshot: bool = False) -> Iterator[None]:
    try:
        yield
    except (OSError, ValueError) as exc:
        code = 4 if snapshot or isinstance(exc, SnapshotValidationError) else 2
        _emit({"status": "invalid_snapshot" if code == 4 else "invalid_input", "error": str(exc)})
        typer.echo(f"Identity operation failed (exit {code}). See the JSON diagnostic.", err=True)
        raise typer.Exit(code) from exc


def _read(path: Path, limit: int = 64 * 1024 * 1024) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"Input exceeds {limit} bytes: {path}")
    return data


def _atomic_write(path: Path, content: str, *, force: bool) -> None:
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=path.parent, prefix=".rtfs-", delete=False
        ) as out:
            temporary = out.name
            out.write(content.encode("utf-8"))
            out.flush()
            os.fsync(out.fileno())
        if force:
            os.replace(temporary, path)
        else:
            # The destination is installed atomically and the filesystem checks exclusivity.
            os.link(temporary, path)
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


def _guard_outputs(outputs: list[Path], protected: list[Path]) -> None:
    resolved = [path.resolve() for path in outputs]
    if len(set(resolved)) != len(resolved) or set(resolved) & {
        path.resolve() for path in protected
    }:
        raise ValueError(
            "Output paths must be distinct and cannot replace screenplay or auxiliary inputs"
        )


def _document(path: Path) -> ScriptDocumentV2:
    if path.suffix.lower() == ".json":
        from rtfs.exporters.v2 import load_json_v2

        return load_json_v2(_read(path).decode("utf-8"))
    from rtfs.core.aggregator import parse_file_v2

    parsed = parse_file_v2(path)
    if not parsed.native_v2:
        raise ValueError("Identity requires a native AST v2 parse")
    return parsed.document


def _normalization(
    aliases: Path | None, profile: Literal["strict", "tolerant"]
) -> NormalizationConfig:
    pairs: list[tuple[str, str]] = []
    if aliases is not None:
        from rtfs.core.identity.snapshot import DEFAULT_LIMITS, _check_json

        raw = _read(aliases)
        _check_json(raw, DEFAULT_LIMITS)
        values = TypeAdapter(dict[str, str]).validate_json(raw, strict=True)
        pairs = list(values.items())
    return NormalizationConfig(profile, aliases=pairs)


def _engine(aliases: Path | None) -> IdentityEngine:
    return IdentityEngine(
        LineageConfig(scene=SceneMatchingConfig(normalization=_normalization(aliases, "tolerant")))
    )


def _decisions(path: Path | None) -> list[IdentityDecision]:
    if path is None:
        return []
    from rtfs.core.identity.snapshot import DEFAULT_LIMITS, _check_json

    raw = _read(path)
    _check_json(raw, DEFAULT_LIMITS)
    return TypeAdapter(list[IdentityDecision]).validate_json(raw)


def _snapshot(path: Path, document: ScriptDocumentV2) -> IdentitySnapshot:
    try:
        return load_identity_snapshot(_read(path), document)
    except (OSError, ValueError) as exc:
        if isinstance(exc, SnapshotValidationError):
            raise
        raise SnapshotValidationError(str(exc)) from exc


@identity_app.command("fingerprint")
def fingerprint(
    document: Annotated[Path, typer.Argument(help="Screenplay file, or AST v2 JSON export")],
    profile: Annotated[
        Literal["strict", "tolerant"],
        typer.Option("--profile", help="Fingerprint profile: strict|tolerant"),
    ] = "strict",
    aliases: _ALIASES = None,
) -> None:
    """Print a versioned strict or tolerant document fingerprint as JSON."""
    with _errors():
        config = _normalization(aliases, profile)
        _emit(
            {
                "profile": profile,
                "alias_digest": config.alias_digest,
                "normalization_version": NORMALIZATION_VERSION,
                "fingerprint_version": FINGERPRINT_VERSION,
                "fingerprint": fingerprint_document_v2(_document(document), config=config),
            }
        )


@identity_app.command("match")
def match(
    base: Annotated[Path, typer.Argument(help="Earlier draft")],
    target: Annotated[Path, typer.Argument(help="Later draft")],
    aliases: _ALIASES = None,
) -> None:
    """Print scene and element correspondence, including uncertain occurrences."""
    with _errors():
        result = analyze_correspondence(
            _document(base),
            _document(target),
            scene_config=SceneMatchingConfig(normalization=_normalization(aliases, "tolerant")),
        )
        _emit(asdict(result))


@identity_app.command("init")
def initialize(
    document: Annotated[Path, typer.Argument(help="Screenplay file, or AST v2 JSON export")],
    lineage: Annotated[
        str, typer.Option("--lineage", help="Lineage name recorded in the snapshot")
    ],
    revision: Annotated[
        str, typer.Option("--revision", help="Revision name recorded in the snapshot")
    ],
    output: _OUTPUT,
    force: _FORCE = False,
    aliases: _ALIASES = None,
) -> None:
    """Create and atomically publish a new identity snapshot."""
    with _errors():
        _guard_outputs([output], [document, *([aliases] if aliases else [])])
        snapshot = _engine(aliases).initialize(
            _document(document), lineage_id=lineage, revision_id=revision
        )
        _atomic_write(output, dump_identity_snapshot(snapshot), force=force)
        _emit(
            {
                "status": "finalized",
                "revision": revision,
                "lineage": lineage,
                "output": str(output),
                "allocations": len(snapshot.allocations),
            }
        )


@identity_app.command("advance")
def advance(
    snapshot: Annotated[Path, typer.Argument(help="Identity snapshot JSON")],
    base: Annotated[Path, typer.Argument(help="Earlier draft")],
    target: Annotated[Path, typer.Argument(help="Later draft")],
    revision: Annotated[
        str, typer.Option("--revision", help="Revision name recorded in the snapshot")
    ],
    output: _OUTPUT,
    decisions: Annotated[
        Path | None, typer.Option("--decisions", help="JSON array of explicit decisions")
    ] = None,
    report: Annotated[
        Path | None, typer.Option("--report", help="Write the detailed evidence report as JSON")
    ] = None,
    force: _FORCE = False,
    aliases: _ALIASES = None,
) -> None:
    """Advance a snapshot, or print pending decisions without publishing a snapshot."""
    with _errors():
        auxiliary = [path for path in (decisions, aliases) if path is not None]
        _guard_outputs([output], [base, target, *auxiliary])
        if report is not None:
            _guard_outputs([report], [output, snapshot, base, target, *auxiliary])
        before, after = _document(base), _document(target)
        initial = _snapshot(snapshot, before)
        result = _engine(aliases).advance(
            before,
            after,
            base_snapshot=initial,
            target_revision_id=revision,
            decisions=_decisions(decisions),
        )
        detail = {
            "status": "pending" if result.snapshot is None else "resolved",
            "revision": revision,
            "lineage": initial.lineage_id,
            "context_key": result.context_key,
            "pending": [group.model_dump(mode="json") for group in result.pending],
            "diagnostics": result.diagnostics,
        }
        if result.snapshot is None:
            if report is not None:
                _atomic_write(
                    report,
                    json.dumps(
                        {**detail, "correspondence": asdict(result.correspondence)},
                        ensure_ascii=False,
                        indent=2,
                    )
                    + "\n",
                    force=force,
                )
            _emit(detail)
            typer.echo(
                "Explicit decisions are required. Use context_key from the JSON report.", err=True
            )
            raise typer.Exit(3)
        data = dump_identity_snapshot(result.snapshot)
        counts = {
            "inherited": len(result.inherited),
            "allocated": len(result.allocated),
            "deleted": len(result.deleted),
            "relationships": len(result.relationships),
        }
        if report is not None:
            evidence = {
                **detail,
                **counts,
                "correspondence": asdict(result.correspondence),
                "decisions": [decision.model_dump(mode="json") for decision in result.decisions],
                "lineage_edges": [edge.model_dump(mode="json") for edge in result.relationships],
            }
            _atomic_write(
                report, json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", force=force
            )
        _atomic_write(output, data, force=force)
        _emit({**detail, **counts, "status": "finalized", "output": str(output)})


@identity_app.command("validate")
def validate(
    snapshot: Annotated[Path, typer.Argument(help="Identity snapshot JSON")],
    document: Annotated[Path, typer.Argument(help="Screenplay file, or AST v2 JSON export")],
    revision: Annotated[
        str | None, typer.Option("--revision", help="Revision name recorded in the snapshot")
    ] = None,
    lineage: Annotated[
        str | None, typer.Option("--lineage", help="Lineage name recorded in the snapshot")
    ] = None,
) -> None:
    """Check snapshot JSON, integrity, exact document binding and optional labels."""
    with _errors(snapshot=True):
        parsed = _snapshot(snapshot, _document(document))
        if revision is not None and revision != parsed.revision_id:
            raise SnapshotValidationError("Snapshot revision does not match --revision")
        if lineage is not None and lineage != parsed.lineage_id:
            raise SnapshotValidationError("Snapshot lineage does not match --lineage")
        _emit(
            {
                "status": "valid",
                "revision": parsed.revision_id,
                "lineage": parsed.lineage_id,
                "bindings": len(parsed.bindings),
                "checksum": parsed.checksum,
            }
        )


@benchmark_app.command("run")
def run(
    manifest: Annotated[
        Path, typer.Option("--manifest", help="Corpus manifest")
    ] = DEFAULT_MANIFEST,
    split: Annotated[
        Literal["development", "evaluation"],
        typer.Option("--split", help="Corpus split: development|evaluation"),
    ] = "evaluation",
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="Write the JSON report")
    ] = None,
    markdown: Annotated[
        Path | None, typer.Option("--markdown", help="Write a Markdown report")
    ] = None,
    force: _FORCE = False,
) -> None:
    """Run a checksummed benchmark corpus split and emit a report."""
    from rtfs.benchmark.identity import render_identity_markdown, run_identity_benchmark

    with _errors():
        _guard_outputs([p for p in (output, markdown) if p is not None], [manifest])
        result = run_identity_benchmark(manifest, split=split)
        if output is not None:
            _atomic_write(output, result.model_dump_json(indent=2) + "\n", force=force)
        if markdown is not None:
            _atomic_write(markdown, render_identity_markdown(result), force=force)
        _emit(result.model_dump(mode="json"))


@benchmark_app.command("compare")
def compare(
    baseline: Annotated[Path, typer.Argument(help="Baseline JSON report")],
    current: Annotated[Path, typer.Argument(help="Current JSON report")],
) -> None:
    """Check a report against a compatible measured identity baseline."""
    from rtfs.benchmark.identity import IdentityBenchmarkReport, compare_identity_reports

    with _errors():
        expected = IdentityBenchmarkReport.model_validate_json(_read(baseline))
        actual = IdentityBenchmarkReport.model_validate_json(_read(current))
        difference = compare_identity_reports(expected, actual)
        _emit(difference.model_dump(mode="json"))
        if not difference.passed:
            raise typer.Exit(5)
