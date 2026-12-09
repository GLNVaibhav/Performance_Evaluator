from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictStr

Category = Literal["OBSERVED", "INFERRED", "UNKNOWN", "RECOMMENDATION"]


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["deterministic", "provider"] = "provider"


class Evidence(BaseModel):
    id: str
    source_id: str
    path: str
    metric: str
    value: StrictFloat | StrictStr
    unit: str
    kind: Literal["measured", "configured", "derived", "provenance"]
    endpoint: str | None = None
    direction: Literal["increase", "decrease", "unchanged"] | None = None


class Registry(BaseModel):
    version: str = "performance-evidence-v1"
    context: Literal["run", "comparison"]
    subject_id: str
    entries: list[Evidence]
    limitations: list[str]
    insufficient: bool = False


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    evidence_id: str
    source_id: str
    metric: str
    value: StrictFloat | StrictStr
    unit: str
    kind: Literal["measured", "configured", "derived", "provenance"]
    endpoint: str | None
    direction: Literal["increase", "decrease", "unchanged"] | None
    category: Literal["OBSERVED"]


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claims: list[Claim] = Field(min_length=1, max_length=24)


class Insight(BaseModel):
    category: Category
    text: str
    evidence_ids: list[str]


class AnalysisSnapshot(BaseModel):
    id: str
    created_at: datetime
    registry: Registry
    policy_version: str = "typed-evidence-v1"
    mode: Literal["deterministic", "validated_provider"]
    status: Literal["accepted", "insufficient_evidence"]
    validation_status: Literal["not_requested", "accepted", "rejected", "unavailable"]
    provider: str | None = None
    fallback_reason: str | None = None
    validation_findings: list[str]
    provider_evidence_ids: list[str] = Field(default_factory=list)
    summary: str
    findings: list[Insight]
