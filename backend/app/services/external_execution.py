"""Binds a short external baseline to the catalog and administrator pin."""

import hashlib
import json
from contextvars import ContextVar
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import MAX_DURATION_S
from app.schemas.enums import TestType
from app.schemas.external_targets import ExternalTargetDraft
from app.schemas.test_plan import BoundarySearchPlan, FixedLoadPlan, TargetConfig, TestPlan
from app.services.external_egress import (
    EgressPolicyError, GATEWAY_MEASUREMENT_POLICY, GATEWAY_PACING_S,
    ISOLATED_POLICY, IsolatedPolicy, PinnedTarget, gateway_key, gateway_origin, isolated_policy, load_pins,
)
from app.services.workload_limits import parse_duration_seconds
from app.storage.models import ExternalTargetRecord


@dataclass(frozen=True)
class ExternalExecution:
    pin: PinnedTarget
    binding: str
    policy: IsolatedPolicy | None = None
    target_id: str = ""
    revision: str | None = None

    @property
    def isolated(self) -> bool:
        return self.policy is not None


active_external: ContextVar[ExternalExecution | None] = ContextVar("active_external", default=None)


def pin_for(target: ExternalTargetDraft) -> PinnedTarget:
    gateway_origin()
    gateway_key()
    for pin in load_pins().values():
        if pin.origin == target.origin:
            return pin
    raise EgressPolicyError("This HTTPS origin has no administrator-approved egress pin")


def external_duration(plan: TestPlan) -> float:
    if isinstance(plan, BoundarySearchPlan):
        return parse_duration_seconds(plan.ramp_duration) + parse_duration_seconds(plan.hold_duration) + 1
    return parse_duration_seconds(plan.duration)


def validate_preview(target: ExternalTargetDraft, plan: TestPlan, *, campaign: bool = False) -> None:
    if not set(plan.selected_endpoints) <= set(target.get_paths):
        raise EgressPolicyError("External workload includes a path outside the catalog")
    seconds = external_duration(plan)
    if seconds > min(target.max_duration_s, MAX_DURATION_S):
        raise EgressPolicyError("External workload exceeds the enrolled duration")
    if (not campaign and isinstance(plan, FixedLoadPlan) and plan.test_type == TestType.baseline
            and plan.target_vus == 1 and seconds <= 5):
        return
    fixed_fixture = isinstance(plan, FixedLoadPlan) and plan.test_type in {TestType.baseline, TestType.soak}
    ramp_fixture = (isinstance(plan, BoundarySearchPlan) and plan.test_type == TestType.stress
                    and plan.ramp_duration == "1s")
    if (fixed_fixture or ramp_fixture) and plan.target_vus in ({1, 2} if campaign else {2}) and seconds.is_integer():
        try:
            policy = isolated_policy(pin_for(target))
            if policy and seconds <= policy.max_duration_s:
                return
        except EgressPolicyError:
            pass
    raise EgressPolicyError("Workload is outside the authorized external profile")


def approve_external(db: Session, plan: TestPlan, target: TargetConfig, *, campaign: bool = False) -> ExternalExecution:
    row = db.scalar(select(ExternalTargetRecord).where(ExternalTargetRecord.origin == target.base_url))
    if row is None or not row.enabled or target.auth is not None or target.openapi_url is not None:
        raise EgressPolicyError("An enabled external target is required without headers or an OpenAPI override")
    draft = ExternalTargetDraft.model_validate_json(row.config_json)
    validate_preview(draft, plan, campaign=campaign)
    pin = pin_for(draft)
    if not set(plan.selected_endpoints) <= pin.paths:
        raise EgressPolicyError("The selected paths are outside the administrator-approved egress policy")
    profile = isolated_policy(pin) if campaign or plan.target_vus == 2 else None
    policy = ISOLATED_POLICY if profile else GATEWAY_MEASUREMENT_POLICY
    frozen = json.dumps([row.id, row.revision, row.config_json, pin.identifier, policy, GATEWAY_PACING_S,
                         profile.model_dump() if profile else None])
    return ExternalExecution(pin, hashlib.sha256(frozen.encode("utf-8")).hexdigest(), profile, row.id, row.revision)
