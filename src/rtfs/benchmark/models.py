from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class _StrictModel(BaseModel):
    model_config = ConfigDict(strict=True)


class ExpectedElement(_StrictModel):
    type: Literal["action", "dialogue", "transition"]
    text: str = ""
    character: str | None = None
    parenthetical: str | None = None
    dual: bool = False


class ExpectedScene(_StrictModel):
    heading: str
    expected_page: int | None = None
    elements: list[ExpectedElement] = Field(default_factory=list)


class ExpectedDocument(_StrictModel):
    title: str | None = None
    writers: list[str] = Field(default_factory=list)
    scenes: list[ExpectedScene] = Field(default_factory=list)


class BenchmarkCase(_StrictModel):
    fixture_id: str
    format: Literal["fountain", "fdx", "text", "html", "pdf"]
    language: str = "en"
    source_file: str
    ground_truth_file: str | None = None
    provenance: str = "synthetic"
    license: str = "AGPL-3.0-or-later"
    difficulty: Literal["easy", "medium", "hard"] = "easy"
    characteristics: list[str] = Field(default_factory=list)
    expect_error: bool = False
    expected_outcome: Literal[
        "success",
        "valid_empty",
        "ocr_required",
        "partial_extraction",
        "malformed",
        "encrypted_or_unsupported",
    ] = "success"
    sha256: str


class BenchmarkCorpusManifest(_StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    corpus_version: str
    cases: list[BenchmarkCase] = Field(default_factory=list)


class MetricResult(_StrictModel):
    precision: float | None = None
    recall: float | None = None
    f1: float | None = None
    support: int = 0


class BenchmarkCaseResult(_StrictModel):
    fixture_id: str
    format: str
    language: str
    parser_name: str
    native_v2: bool | None = None
    source_span_coverage: float | None = None
    source_page_accuracy: float | None = None
    parsed_ok: bool
    expected_error: bool
    error: str | None = None
    scene_metrics: MetricResult | None = None
    character_metrics: MetricResult | None = None
    element_micro: MetricResult | None = None
    dialogue_attribution_accuracy: float | None = None
    text_similarity: float | None = None
    reading_order_score: float | None = None
    metadata_accuracy: float | None = None
    roundtrip_scene_preserved: bool | None = None
    roundtrip_f1: float | None = None
    native_roundtrip_f1: float | None = None
    cold_ms: float = 0.0
    p50_ms: float = 0.0
    p95_ms: float = 0.0
    size_bytes: int = 0


class BenchmarkReport(_StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    ast_version: int = 1
    corpus_version: str
    corpus_fingerprint: str = ""
    selected_fixture_ids: list[str] = Field(default_factory=list)
    rtfs_version: str
    python_version: str
    platform: str
    timestamp_utc: str
    total_cases: int
    valid_parse_success_rate: float | None = None
    malformed_rejection_rate: float | None = None
    mean_scene_f1: float | None = None
    end_to_end_scene_f1: float | None = None
    mean_character_f1: float | None = None
    mean_element_f1: float | None = None
    end_to_end_element_f1: float | None = None
    mean_dialogue_attribution: float | None = None
    mean_text_similarity: float | None = None
    mean_reading_order: float | None = None
    mean_roundtrip_f1: float | None = None
    mean_native_roundtrip_f1: float | None = None
    mean_source_page_accuracy: float | None = None
    cases: list[BenchmarkCaseResult] = Field(default_factory=list)


class BenchmarkRegression(_StrictModel):
    metric: str
    baseline: float
    current: float
    delta: float
    fixture_id: str | None = None


class BenchmarkComparison(_StrictModel):
    corpus_version: str
    regressions: list[BenchmarkRegression] = Field(default_factory=list)
    improvements: list[BenchmarkRegression] = Field(default_factory=list)
    newly_failing: list[str] = Field(default_factory=list)
    fixed_failures: list[str] = Field(default_factory=list)
    passed: bool = True
    summary: dict[str, Any] = Field(default_factory=dict)
