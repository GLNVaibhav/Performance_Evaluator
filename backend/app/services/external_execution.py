"""Binds a short external baseline to the catalog and administrator pin."""

import hashlib
import json
from contextvars import ContextVar
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.schemas.enums import TestType
from app.schemas.external_targets import ExternalTargetDraft
from app.schemas.test_plan import FixedLoadPlan, TargetConfig, TestPlan
from app.services.external_egress import (
    EgressPolicyError, GATEWAY_MEASUREMENT_POLICY, GATEWAY_PACING_S,
    PinnedTarget, gateway_key, gateway_origin, load_pins,
)
from app.services.workload_limits import parse_duration_seconds
from app.storage.models import ExternalTargetRecord


@dataclass(frozen=True)
class ExternalExecution:
    pin: PinnedTarget
    binding: str


active_external: ContextVar[ExternalExecution | None] = ContextVar("active_external", default=None)


def pin_for(target: ExternalTargetDraft) -> PinnedTarget:
    gateway_origin()
    gateway_key()
    for pin in load_pins().values():
        if pin.origin == target.origin:
            return pin
    raise EgressPolicyError("This HTTPS origin has no administrator-approved egress pin")


def validate_preview(target: ExternalTargetDraft, plan: TestPlan) -> None:
    if (
        not isinstance(plan, FixedLoadPlan) or plan.test_type != TestType.baseline
        or plan.target_vus != 1 or parse_duration_seconds(plan.duration) > target.max_duration_s
        or not set(plan.selected_endpoints) <= set(target.get_paths)
    ):
        raise EgressPolicyError("External policy requires an enrolled GET path and a one-VU baseline within the duration limit")


def approve_external(db: Session, plan: TestPlan, target: TargetConfig) -> ExternalExecution:
    row = db.scalar(select(ExternalTargetRecord).where(ExternalTargetRecord.origin == target.base_url))
    if row is None or not row.enabled or target.auth is not None or target.openapi_url is not None:
        raise EgressPolicyError("An enabled external target is required without headers or an OpenAPI override")
    draft = ExternalTargetDraft.model_validate_json(row.config_json)
    validate_preview(draft, plan)
    pin = pin_for(draft)
    if not set(plan.selected_endpoints) <= pin.paths:
        raise EgressPolicyError("The selected paths are outside the administrator-approved egress policy")
    frozen = json.dumps([row.id, row.revision, row.config_json, pin.identifier,
                         GATEWAY_MEASUREMENT_POLICY, GATEWAY_PACING_S])
    return ExternalExecution(pin, hashlib.sha256(frozen.encode("utf-8")).hexdigest())
