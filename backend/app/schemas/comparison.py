from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

RunId = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Compatibility = Literal["COMPATIBLE", "INCOMPATIBLE", "INSUFFICIENT_EVIDENCE"]
Classification = Literal[
    "NO_MATERIAL_REGRESSION", "LATENCY_REGRESSION", "THROUGHPUT_REGRESSION",
    "ERROR_RATE_REGRESSION", "MULTIPLE_REGRESSIONS", "IMPROVEMENT",
    "INCOMPATIBLE", "INSUFFICIENT_EVIDENCE",
]


class Condition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_version: Label | None = None
    build: Label | None = None
    demo_mode: Literal["normal", "db_latency", "checkout_bottleneck", "error_injection"] | None = None


class ComparisonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    baseline_run_id: RunId
    candidate_run_id: RunId
    baseline_condition: Condition = Field(default_factory=Condition)
    candidate_condition: Condition = Field(default_factory=Condition)

    @model_validator(mode="after")
    def distinct_runs(self):
        if self.baseline_run_id == self.candidate_run_id:
            raise ValueError("Select two different runs")
        return self


class Finding(BaseModel):
    field: str
    kind: Literal["mismatch", "missing"]
    message: str


class Delta(BaseModel):
    unit: str
    baseline: float | None
    candidate: float | None
    absolute: float | None
    relative_percent: float | None
    percentage_points: float | None = None
    finding: Literal["REGRESSION", "IMPROVEMENT", "WITHIN_POLICY", "INFORMATIONAL", "UNAVAILABLE"]


class EndpointComparison(BaseModel):
    endpoint: str
    method: str
    metrics: dict[str, Delta]


class Comparison(ComparisonRequest):
    comparison_id: RunId
    created_at: datetime
    compatibility: Compatibility
    findings: list[Finding]
    classification: Classification
    policy_version: str
    metrics: dict[str, Delta]
    endpoints: list[EndpointComparison]
    http_status_share: dict[str, Delta]
    missing_evidence: list[str]
    intentional_differences: list[str]
    limitations: list[str]
    baseline_summary_sha256: str | None
    candidate_summary_sha256: str | None
