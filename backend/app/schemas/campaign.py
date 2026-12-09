from math import isfinite
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.test_plan import FixedLoadPlan
from app.schemas.external_targets import ExternalTargetDraft, is_exact_path
from app.services.workload_limits import WorkloadLimitExceededError, parse_duration_seconds, validate_workload_limits

POLICY = "local-doubling-midpoint-v1"
TARGET = "http://127.0.0.1:8080"
FIXTURE = "http://127.0.0.1:8082"
ENDPOINTS = {"/products", "/categories"}
MAX_CAMPAIGN_VUS = 20


class CampaignConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: str
    plan: FixedLoadPlan
    min_vus: Annotated[int, Field(strict=True, ge=1, le=MAX_CAMPAIGN_VUS)]
    max_vus: Annotated[int, Field(strict=True, ge=1, le=MAX_CAMPAIGN_VUS)]
    tolerance: Annotated[int, Field(strict=True, ge=1, le=MAX_CAMPAIGN_VUS)]
    max_experiments: Annotated[int, Field(strict=True, ge=1, le=8)]
    time_budget_s: Annotated[int, Field(strict=True, ge=1, le=120)]

    @model_validator(mode="after")
    def validate_limits(self):
        if not self.min_vus <= self.plan.target_vus <= self.max_vus:
            raise ValueError("Require min VUs <= initial VUs <= max VUs")
        if self.tolerance > max(1, self.max_vus - self.min_vus):
            raise ValueError("Tolerance exceeds the configured interval")
        if self.plan.payload_strategy.value != "normal" or self.plan.test_type.value != "baseline":
            raise ValueError("Only baseline fixed load with normal request configuration is supported")
        try:
            duration = parse_duration_seconds(self.plan.duration)
            validate_workload_limits(self.plan.model_copy(update={"target_vus": self.max_vus}))
        except WorkloadLimitExceededError as exc:
            raise ValueError(str(exc)) from None
        if not 2 <= duration <= 10:
            raise ValueError("Campaign probe duration must be between 2 and 10 seconds")
        if self.time_budget_s < duration + 6:
            raise ValueError("Budget must cover at least one probe and its preparation margin")
        endpoints = self.plan.selected_endpoints
        if self.target not in {TARGET, FIXTURE}:
            if (ExternalTargetDraft.normalize_origin(self.target) != self.target or not self.target.endswith(".example")
                    or self.max_vus > 2 or self.max_experiments > 2 or duration > 5 or not duration.is_integer()
                    or not all(is_exact_path(path) for path in endpoints)):
                raise ValueError("Campaign is outside the isolated HTTPS probe envelope")
            allowed = set(endpoints)
        else:
            allowed = {"/products"} if self.target == FIXTURE else ENDPOINTS
        if len(endpoints) != len(set(endpoints)) or not set(endpoints) <= allowed:
            raise ValueError("Select distinct approved read-only GET endpoints")
        if not all(isfinite(weight) and 0 < weight <= 1000
                   for weight in (self.plan.endpoint_weights or {}).values()):
            raise ValueError("Endpoint weights must be finite and no greater than 1000")
        return self


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
