from __future__ import annotations

import hashlib
import platform
import sys
import time
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as pkg_version
from pathlib import Path
from typing import Literal, cast

from rtfs.benchmark.metrics import evaluate_document, evaluate_document_v2, evaluate_roundtrip
from rtfs.benchmark.models import (
    BenchmarkCaseResult,
    BenchmarkComparison,
    BenchmarkCorpusManifest,
    BenchmarkRegression,
    BenchmarkReport,
    ExpectedDocument,
    MetricResult,
)
from rtfs.core.models import RawScript, ScriptDocument, ScriptMetadata
from rtfs.exporters.fdx_exp import export_fdx
from rtfs.exporters.fountain_exp import export_fountain
from rtfs.parsers.base import BaseParser
from rtfs.parsers.fdx import FdxParser
from rtfs.parsers.fountain import FountainParser
from rtfs.parsers.html_screenplay import HtmlScreenplayParser
from rtfs.parsers.pdf import PdfScreenplayParser
from rtfs.parsers.transcript import TranscriptParser


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, int(round((p / 100.0) * (len(sorted_vals) - 1))))
    return sorted_vals[idx]


def _get_parser(fmt: str) -> BaseParser:
    parsers: dict[str, BaseParser] = {
        "fountain": FountainParser(),
        "fdx": FdxParser(),
        "text": TranscriptParser(),
        "html": HtmlScreenplayParser(),
        "pdf": PdfScreenplayParser(),
    }
    return parsers[fmt]


def _check_roundtrip(fmt: str, doc: ScriptDocument) -> tuple[bool | None, float | None]:
    if fmt == "fountain":
        exported = export_fountain(doc)
        reparsed = FountainParser().parse(
            RawScript(content=exported, content_type="fountain", metadata=doc.metadata)
        )
        rt = evaluate_roundtrip(doc, reparsed)
        return (rt.f1 == 1.0 if rt.f1 is not None else True), rt.f1
    if fmt == "fdx":
        exported = export_fdx(doc)
        reparsed = FdxParser().parse(
            RawScript(content=exported, content_type="fdx", metadata=doc.metadata)
        )
        rt = evaluate_roundtrip(doc, reparsed)
        return (rt.f1 == 1.0 if rt.f1 is not None else True), rt.f1
    return None, None


def _mean(vals: list[float]) -> float | None:
    return round(sum(vals) / len(vals), 4) if vals else None


def run_benchmark(
    corpus_dir: str | Path = "benchmarks/corpus",
    *,
    fmt_filter: str | None = None,
    language_filter: str | None = None,
    fixture_ids: set[str] | None = None,
    repeats: int = 3,
    ast_version: Literal[1, 2] = 1,
    require_native: bool = False,
) -> BenchmarkReport:
    """Execute the versioned benchmark corpus offline and return a BenchmarkReport."""
    from rtfs.core.aggregator import ScriptAggregator
    from rtfs.core.models_v2 import v2_to_v1

    root = Path(corpus_dir)
    manifest = BenchmarkCorpusManifest.model_validate_json(
        (root / "manifest.json").read_text(encoding="utf-8")
    )
    v2_agg = ScriptAggregator(cache="memory://", providers={}) if ast_version == 2 else None

    try:
        rtfs_ver = pkg_version("pyrtfs")
    except PackageNotFoundError:
        rtfs_ver = "0.0.0"

    results: list[BenchmarkCaseResult] = []
    valid_total = 0
    valid_ok = 0
    malformed_total = 0
    malformed_rejected = 0
    fp_hasher = hashlib.sha256()
    selected_ids: list[str] = []

    for case in manifest.cases:
        if fmt_filter and case.format != fmt_filter:
            continue
        if language_filter and case.language != language_filter:
            continue
        if fixture_ids and case.fixture_id not in fixture_ids:
            continue

        selected_ids.append(case.fixture_id)
        src_path = root / case.source_file
        raw_bytes = src_path.read_bytes()
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        if actual_sha != case.sha256:
            raise ValueError(
                f"Checksum mismatch for {case.fixture_id}: expected {case.sha256}, got {actual_sha}"
            )
        fp_hasher.update(f"{case.fixture_id}:{actual_sha}".encode())
        if case.ground_truth_file:
            gt_bytes = (root / case.ground_truth_file).read_bytes()
            fp_hasher.update(hashlib.sha256(gt_bytes).hexdigest().encode())

        parser = _get_parser(case.format)
        content: bytes | str = raw_bytes if case.format == "pdf" else raw_bytes.decode("utf-8")
        raw = RawScript(
            content=content,
            content_type=case.format,
            metadata=ScriptMetadata(
                title=case.fixture_id,
                source="benchmark",
                url=f"benchmark://{case.fixture_id}",
            ),
        )

        is_malformed = case.expected_outcome == "malformed" or (
            case.expect_error and case.expected_outcome == "success"
        )
        if is_malformed:
            malformed_total += 1
        elif case.expected_outcome in {"success", "valid_empty", "partial_extraction"}:
            valid_total += 1

        latencies: list[float] = []
        doc: ScriptDocument | None = None
        v2_doc_out = None
        err_str: str | None = None
        native_v2_flag: bool | None = None
        span_cov: float | None = None
        parser_name = type(parser).__name__

        if ast_version == 2 and v2_agg is not None:
            for _ in range(max(1, repeats)):
                t0 = time.perf_counter()
                try:
                    p_res = v2_agg.parse_raw_v2(raw)
                    latencies.append((time.perf_counter() - t0) * 1000.0)
                    native_v2_flag = p_res.native_v2
                    parser_name = p_res.parser_name
                    if require_native and not p_res.native_v2:
                        doc = None
                        break
                    v2_doc_out = p_res.document
                    if (
                        case.expected_outcome == "ocr_required"
                        and not v2_doc_out.scenes
                        and any(d.code == "pdf_ocr_required" for d in p_res.diagnostics)
                    ):
                        err_str = "pdf_ocr_required"
                        doc = None
                        v2_doc_out = None
                        break
                    total_nodes = len(v2_doc_out.scenes) + sum(
                        len(s.elements) for s in v2_doc_out.scenes
                    )
                    with_span = sum(1 for s in v2_doc_out.scenes if s.span is not None) + sum(
                        1 for s in v2_doc_out.scenes for e in s.elements if e.span is not None
                    )
                    span_cov = round(with_span / total_nodes, 4) if total_nodes else None
                    doc, _ = v2_to_v1(v2_doc_out)
                except Exception as exc:
                    err_str = f"{type(exc).__name__}: {exc}"
                    latencies.append((time.perf_counter() - t0) * 1000.0)
                    doc = None
                    v2_doc_out = None
                    break
            if require_native and native_v2_flag is False:
                if is_malformed:
                    malformed_total -= 1
                elif case.expected_outcome in {
                    "success",
                    "valid_empty",
                    "partial_extraction",
                }:
                    valid_total -= 1
                selected_ids.pop()
                continue
        else:
            for _ in range(max(1, repeats)):
                t0 = time.perf_counter()
                try:
                    doc = parser.parse(raw)
                    latencies.append((time.perf_counter() - t0) * 1000.0)
                except Exception as exc:
                    err_str = f"{type(exc).__name__}: {exc}"
                    latencies.append((time.perf_counter() - t0) * 1000.0)
                    doc = None
                    break

        parsed_ok = doc is not None
        if is_malformed and not parsed_ok:
            malformed_rejected += 1
        elif parsed_ok and case.expected_outcome in {
            "success",
            "valid_empty",
            "partial_extraction",
        }:
            valid_ok += 1

        sorted_lat = sorted(latencies)
        case_res = BenchmarkCaseResult(
            fixture_id=case.fixture_id,
            format=case.format,
            language=case.language,
            parser_name=parser_name,
            native_v2=native_v2_flag,
            source_span_coverage=span_cov,
            parsed_ok=parsed_ok,
            expected_error=case.expect_error,
            error=err_str,
            cold_ms=round(latencies[0], 3) if latencies else 0.0,
            p50_ms=round(_percentile(sorted_lat, 50), 3),
            p95_ms=round(_percentile(sorted_lat, 95), 3),
            size_bytes=len(raw_bytes),
        )

        if parsed_ok and doc is not None and case.ground_truth_file:
            expected = ExpectedDocument.model_validate_json(
                (root / case.ground_truth_file).read_text(encoding="utf-8")
            )
            metrics = (
                evaluate_document_v2(expected, v2_doc_out)
                if (ast_version == 2 and v2_doc_out is not None)
                else evaluate_document(expected, doc)
            )
            rt_preserved, rt_f1 = _check_roundtrip(case.format, doc)
            native_rt_f1: float | None = None
            page_acc: float | None = None
            if ast_version == 2 and v2_doc_out is not None:
                if case.format in ("fountain", "fdx"):
                    from rtfs.benchmark.roundtrip_v2 import evaluate_native_roundtrip_v2

                    native_rt_f1 = evaluate_native_roundtrip_v2(
                        v2_doc_out, cast(Literal["fountain", "fdx"], case.format)
                    ).f1
                exp_pages = [
                    (idx, s.expected_page)
                    for idx, s in enumerate(expected.scenes)
                    if s.expected_page is not None
                ]
                if exp_pages:
                    matched_pages = 0
                    for idx, ep in exp_pages:
                        if idx < len(v2_doc_out.scenes):
                            scene_span = v2_doc_out.scenes[idx].span
                            if scene_span is not None and scene_span.page == ep:
                                matched_pages += 1
                    page_acc = round(matched_pages / len(exp_pages), 4)
            case_res = case_res.model_copy(
                update={
                    "source_page_accuracy": page_acc,
                    "scene_metrics": cast(MetricResult | None, metrics["scene_metrics"]),
                    "character_metrics": cast(MetricResult | None, metrics["character_metrics"]),
                    "element_micro": cast(MetricResult | None, metrics["element_micro"]),
                    "dialogue_attribution_accuracy": cast(
                        float | None, metrics["dialogue_attribution_accuracy"]
                    ),
                    "text_similarity": cast(float | None, metrics["text_similarity"]),
                    "reading_order_score": cast(float | None, metrics["reading_order_score"]),
                    "metadata_accuracy": cast(float | None, metrics["metadata_accuracy"]),
                    "roundtrip_scene_preserved": rt_preserved,
                    "roundtrip_f1": rt_f1,
                    "native_roundtrip_f1": native_rt_f1,
                }
            )
        results.append(case_res)

    scene_f1s = [
        r.scene_metrics.f1 for r in results if r.scene_metrics and r.scene_metrics.f1 is not None
    ]
    e2e_scene_f1s = [
        (r.scene_metrics.f1 if r.scene_metrics and r.scene_metrics.f1 is not None else 0.0)
        for r in results
        if not r.expected_error
        and (not r.parsed_ok or (r.scene_metrics and r.scene_metrics.f1 is not None))
    ]
    char_f1s = [
        r.character_metrics.f1
        for r in results
        if r.character_metrics and r.character_metrics.f1 is not None
    ]
    elem_f1s = [
        r.element_micro.f1 for r in results if r.element_micro and r.element_micro.f1 is not None
    ]
    e2e_elem_f1s = [
        (r.element_micro.f1 if r.element_micro and r.element_micro.f1 is not None else 0.0)
        for r in results
        if not r.expected_error
        and (not r.parsed_ok or (r.element_micro and r.element_micro.f1 is not None))
    ]
    dlg_accs = [
        r.dialogue_attribution_accuracy
        for r in results
        if r.dialogue_attribution_accuracy is not None
    ]
    text_sims = [r.text_similarity for r in results if r.text_similarity is not None]
    order_scores = [r.reading_order_score for r in results if r.reading_order_score is not None]
    rt_f1s = [r.roundtrip_f1 for r in results if r.roundtrip_f1 is not None]
    native_rt_f1s = [r.native_roundtrip_f1 for r in results if r.native_roundtrip_f1 is not None]
    page_accs = [r.source_page_accuracy for r in results if r.source_page_accuracy is not None]

    return BenchmarkReport(
        ast_version=ast_version,
        corpus_version=manifest.corpus_version,
        corpus_fingerprint=fp_hasher.hexdigest(),
        selected_fixture_ids=selected_ids,
        rtfs_version=rtfs_ver,
        python_version=sys.version.split()[0],
        platform=platform.platform(),
        timestamp_utc=datetime.now(UTC).isoformat(),
        total_cases=len(results),
        valid_parse_success_rate=round(valid_ok / valid_total, 4) if valid_total else None,
        malformed_rejection_rate=(
            round(malformed_rejected / malformed_total, 4) if malformed_total else None
        ),
        mean_scene_f1=_mean(scene_f1s),
        end_to_end_scene_f1=_mean(e2e_scene_f1s),
        mean_character_f1=_mean(char_f1s),
        mean_element_f1=_mean(elem_f1s),
        end_to_end_element_f1=_mean(e2e_elem_f1s),
        mean_dialogue_attribution=_mean(dlg_accs),
        mean_text_similarity=_mean(text_sims),
        mean_reading_order=_mean(order_scores),
        mean_roundtrip_f1=_mean(rt_f1s),
        mean_native_roundtrip_f1=_mean(native_rt_f1s),
        mean_source_page_accuracy=_mean(page_accs),
        cases=results,
    )


def compare_reports(
    baseline: BenchmarkReport,
    current: BenchmarkReport,
    *,
    max_drop: float = 0.02,
) -> BenchmarkComparison:
    """Compare two benchmark reports strictly and flag regressions beyond max_drop."""
    if not (0.0 <= max_drop <= 1.0):
        raise ValueError(f"max_drop must be in [0.0, 1.0], got {max_drop}")
    if baseline.total_cases == 0 or current.total_cases == 0:
        raise ValueError("Cannot compare empty benchmark reports")
    if baseline.ast_version != current.ast_version:
        raise ValueError(
            f"Incompatible AST versions: baseline={baseline.ast_version} "
            f"vs current={current.ast_version}"
        )
    if baseline.corpus_version != current.corpus_version:
        raise ValueError(
            f"Incompatible corpus versions: baseline={baseline.corpus_version} "
            f"vs current={current.corpus_version}"
        )
    if baseline.corpus_fingerprint and current.corpus_fingerprint:
        if baseline.corpus_fingerprint != current.corpus_fingerprint:
            raise ValueError("Incompatible corpus fingerprints between baseline and current")
    if baseline.selected_fixture_ids != current.selected_fixture_ids:
        raise ValueError("Incompatible selected_fixture_ids between baseline and current")

    regressions: list[BenchmarkRegression] = []
    improvements: list[BenchmarkRegression] = []
    for metric_name in (
        "valid_parse_success_rate",
        "malformed_rejection_rate",
        "mean_scene_f1",
        "end_to_end_scene_f1",
        "mean_character_f1",
        "mean_element_f1",
        "end_to_end_element_f1",
        "mean_dialogue_attribution",
        "mean_text_similarity",
        "mean_reading_order",
        "mean_roundtrip_f1",
        "mean_native_roundtrip_f1",
        "mean_source_page_accuracy",
    ):
        b_val = getattr(baseline, metric_name)
        c_val = getattr(current, metric_name)
        if b_val is not None and c_val is None:
            regressions.append(
                BenchmarkRegression(metric=metric_name, baseline=b_val, current=0.0, delta=-b_val)
            )
            continue
        if b_val is None or c_val is None:
            continue
        delta = round(c_val - b_val, 4)
        item = BenchmarkRegression(metric=metric_name, baseline=b_val, current=c_val, delta=delta)
        if delta < -max_drop:
            regressions.append(item)
        elif delta > max_drop:
            improvements.append(item)

    base_map = {c.fixture_id: c for c in baseline.cases}
    curr_map = {c.fixture_id: c for c in current.cases}
    newly_failing: list[str] = []
    fixed_failures: list[str] = []
    for fid, c in curr_map.items():
        b = base_map.get(fid)
        if b is None:
            continue
        b_ok = (not b.parsed_ok) if b.expected_error else b.parsed_ok
        c_ok = (not c.parsed_ok) if c.expected_error else c.parsed_ok
        if b_ok and not c_ok:
            newly_failing.append(fid)
        elif not b_ok and c_ok:
            fixed_failures.append(fid)

    return BenchmarkComparison(
        corpus_version=current.corpus_version,
        regressions=regressions,
        improvements=improvements,
        newly_failing=newly_failing,
        fixed_failures=fixed_failures,
        passed=not regressions and not newly_failing,
        summary={"max_drop": max_drop},
    )


def render_markdown_report(report: BenchmarkReport) -> str:
    """Render a concise Markdown summary table for CI and docs."""
    lines = [
        f"# RTFS Benchmark Report (corpus `{report.corpus_version}`)",
        "",
        f"- **RTFS**: `{report.rtfs_version}` | **Python**: `{report.python_version}`",
        f"- **Valid Parse Rate**: `{report.valid_parse_success_rate}` | "
        f"**Malformed Rejection**: `{report.malformed_rejection_rate}`",
        f"- **End-to-End Scene F1**: `{report.end_to_end_scene_f1}` | "
        f"**End-to-End Element F1**: `{report.end_to_end_element_f1}` | "
        f"**Round-Trip F1**: `{report.mean_roundtrip_f1}`",
        "",
        "| Fixture | Format | Lang | OK | Scene F1 | Char F1 | Elem F1 | RT F1 | p50 (ms) |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for c in report.cases:
        ok = "PASS" if (c.parsed_ok != c.expected_error) else "FAIL"
        sf1 = c.scene_metrics.f1 if c.scene_metrics else "-"
        cf1 = c.character_metrics.f1 if c.character_metrics else "-"
        ef1 = c.element_micro.f1 if c.element_micro else "-"
        rtf1 = c.roundtrip_f1 if c.roundtrip_f1 is not None else "-"
        lines.append(
            f"| `{c.fixture_id}` | {c.format} | {c.language} | {ok} | "
            f"{sf1} | {cf1} | {ef1} | {rtf1} | {c.p50_ms:.2f} |"
        )
    return "\n".join(lines) + "\n"
