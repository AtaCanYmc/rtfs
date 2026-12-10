"""Versioned input and output records for the identity evaluation corpus."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from rtfs.core.models_v2 import SceneElementV2

Split = Literal["development", "evaluation"]
Category = Literal[
    "scene", "element", "segment", "turn", "preamble", "split", "merge", "identity", "parents"
]
PathRef = Annotated[
    tuple[Annotated[int, Field(ge=0)] | None, ...], Field(min_length=1, max_length=4)
]
Pair = tuple[PathRef, PathRef]
NodeStatus = Literal["matched", "unmatched", "ambiguous", "unresolved"]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Count = Annotated[int, Field(ge=0)]
Ratio = Annotated[float, Field(ge=0, le=1)]


class _Model(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, allow_inf_nan=False)


class Artifact(_Model):
    file: str
    sha256: Digest


class IdentityManifest(_Model):
    schema_version: Literal["1"]
    corpus_version: Literal["1.0.0"]
    ground_truth_version: Literal["1"]
    license: str
    provenance: str
    documents: Artifact
    ground_truth: Artifact


class FixtureScene(_Model):
    heading: str
    external_scene_number: str | None = None
    elements: tuple[SceneElementV2, ...]


class FixtureDocument(_Model):
    title: str
    format: Literal["ast", "fountain", "fdx", "html", "text"] = "ast"
    scenes: tuple[str, ...] = ()
    preamble: tuple[SceneElementV2, ...] = ()
    text: str | None = None

    @model_validator(mode="after")
    def _source(self) -> FixtureDocument:
        if self.format == "ast":
            if self.text is not None:
                raise ValueError("AST fixture cannot also contain source text")
        elif self.text is None or self.scenes or self.preamble:
            raise ValueError("Native-format fixture requires only source text")
        return self


class FixtureDocuments(_Model):
    scenes: dict[str, FixtureScene]
    documents: dict[str, FixtureDocument]


class Occurrences(_Model):
    base: tuple[PathRef, ...]
    target: tuple[PathRef, ...]


class ExpectedTransformation(_Model):
    kind: Literal["split", "merge"]
    base: tuple[Count, ...]
    target: tuple[Count, ...]

    @model_validator(mode="after")
    def _shape(self) -> ExpectedTransformation:
        counts = (1, 2) if self.kind == "split" else (2, 1)
        if (len(self.base), len(self.target)) != counts:
            raise ValueError("Incorrect transformation cardinality")
        multi = self.target if self.kind == "split" else self.base
        if multi[1] != multi[0] + 1:
            raise ValueError("Expected transformation fragments must be adjacent and ordered")
        return self


class ExpectedDecision(_Model):
    action: Literal["accept_transformation", "reject_transformation"]
    candidate: ExpectedTransformation
    continuation: Count | None = None
    replace_anchor: bool = False

    @model_validator(mode="after")
    def _shape(self) -> ExpectedDecision:
        relevant = self.candidate.target if self.candidate.kind == "split" else self.candidate.base
        if self.continuation is not None and self.continuation not in relevant:
            raise ValueError("Continuation must be an expected candidate member")
        if self.action == "reject_transformation" and (
            self.continuation is not None or self.replace_anchor
        ):
            raise ValueError("Rejected transform cannot specify a continuation or replacement")
        return self


class ExpectedOutcome(_Model):
    matches: tuple[Pair, ...]
    ambiguous: Occurrences
    unresolved: Occurrences
    transformations: tuple[ExpectedTransformation, ...]
    conflicts: tuple[tuple[ExpectedTransformation, ...], ...] = ()
    finalized: bool
    inherit: tuple[Pair, ...]
    new: tuple[PathRef, ...]
    deleted: tuple[PathRef, ...]


Probe = Literal[
    "stale_snapshot", "invalid_parent", "corrupt_snapshot", "invalid_decision", "replay"
]


class IdentityStep(_Model):
    revision: str
    parent: str
    document: str
    expected: ExpectedOutcome
    decisions: tuple[ExpectedDecision, ...] = ()
    probes: tuple[Probe, ...] = ()


class IdentityBenchmarkCase(_Model):
    id: str
    split: Split
    description: str
    root: str
    steps: Annotated[tuple[IdentityStep, ...], Field(min_length=1)]
    aliases: dict[str, str] = Field(default_factory=dict)
    pair_budget: Annotated[int, Field(gt=0)] | None = None
    solver_budget: Annotated[int, Field(gt=0)] | None = None
    nested_budget: Annotated[int, Field(gt=0)] | None = None


class MetricRates(_Model):
    precision: Ratio | None
    recall: Ratio | None
    f1: Ratio | None
    coverage: Ratio | None
    ambiguity_rate: Ratio | None
    unresolved_rate: Ratio | None


class IdentityMetric(MetricRates):
    tp: Count
    fp: Count
    fn: Count
    occurrences: Count
    covered: Count
    ambiguous: Count
    unresolved: Count


class MetricAggregate(_Model):
    micro: IdentityMetric
    macro: MetricRates
    macro_denominators: dict[str, Count]


class IdentityStepResult(_Model):
    revision: str
    finalized: bool
    expected_finalized: bool
    metrics: dict[Category, IdentityMetric]
    integrity: dict[str, Count]
    integrity_checks: dict[str, Count]
    failures: tuple[str, ...]


class IdentityCaseResult(_Model):
    id: str
    config: dict[str, object]
    steps: tuple[IdentityStepResult, ...]


class IdentityBenchmarkReport(_Model):
    corpus_version: str
    corpus_digest: Digest
    ground_truth_version: str
    metric_version: Literal["1"] = "1"
    fingerprint_version: str
    normalization_version: str
    identity_policy_version: str
    split: Split
    environment: dict[str, str]
    cases: tuple[IdentityCaseResult, ...]
    metrics: dict[Category, MetricAggregate]
    integrity: dict[str, Count]
    integrity_checks: dict[str, Count]
    finalized: Count
    expected_finalized: Count
    revision_count: Count
    finalization_rate: Ratio
    skipped: Count = 0


class IdentityBenchmarkComparison(_Model):
    passed: bool
    regressions: tuple[str, ...]
