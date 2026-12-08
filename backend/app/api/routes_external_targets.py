"""Local operator catalog. These routes never resolve DNS or perform target I/O."""

import json

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.comparison import RunId
from app.schemas.external_targets import (
    ExactPath, ExternalPlanPreview, ExternalTargetDraft, ExternalTargetState, ExternalTargetView,
    ImportedEndpoint, SpecImport, is_exact_path,
)
from app.schemas.intent import UniversalPerformanceIntent
from app.services.intent_compiler import compile_intent
from app.services.intent_interpreter import InterpretationResult, InterpretationStatus
from app.services.interpreter_provider import get_scoped_intent_interpreter
from app.services.external_egress import GATEWAY_ERROR_STATUS, EgressPolicyError, gateway_key, gateway_origin, isolated_policy
from app.services.external_execution import pin_for, validate_preview
from app.storage.models import ExternalTargetRecord
from app.storage.repository import new_id

router = APIRouter(prefix="/targets/external", tags=["external targets"])


class ExternalTargetList(BaseModel):
    targets: list[ExternalTargetView]


class ImportedEndpoints(BaseModel):
    endpoints: list[ImportedEndpoint]


class DiscoveryCheck(BaseModel):
    path: ExactPath


class DiscoveryResult(ImportedEndpoints):
    path: str
    observed_status: int


class ExternalMission(BaseModel):
    mission: str = Field(min_length=1, max_length=2048)


class InterpretedExternalPreview(BaseModel):
    interpretation: InterpretationResult
    preview: ExternalPlanPreview | None = None


def look_up(db: Session, target_id: str) -> ExternalTargetRecord:
    record = db.get(ExternalTargetRecord, target_id)
    if record is None:
        raise HTTPException(404, "External target not found")
    return record


def view(record: ExternalTargetRecord) -> ExternalTargetView:
    target = ExternalTargetDraft.model_validate_json(record.config_json)
    executable_paths = []
    max_baseline_vus = 1
    max_duration_s = min(5, target.max_duration_s)
    if record.enabled:
        try:
            pin = pin_for(target)
            executable_paths = sorted(set(target.get_paths) & pin.paths)
            profile = isolated_policy(pin)
            if profile:
                max_baseline_vus = 2
                max_duration_s = min(profile.max_duration_s, target.max_duration_s)
        except EgressPolicyError:
            pass
    return ExternalTargetView(**{**target.model_dump(), "max_duration_s": max_duration_s},
                              id=record.id, enabled=record.enabled,
                              execution_enabled=bool(executable_paths), executable_paths=executable_paths,
                              max_baseline_vus=max_baseline_vus)


@router.get("", response_model=ExternalTargetList)
def list_targets(db: Session = Depends(get_db)) -> ExternalTargetList:
    rows = db.scalars(select(ExternalTargetRecord).order_by(ExternalTargetRecord.created_at.desc()).limit(100))
    return ExternalTargetList(targets=[view(record) for record in rows])


@router.post("", status_code=201, response_model=ExternalTargetView)
def register(target: ExternalTargetDraft, db: Session = Depends(get_db)) -> ExternalTargetView:
    if target.max_duration_s > 5:
        try:
            policy = isolated_policy(pin_for(target))
        except EgressPolicyError:
            policy = None
        if not policy or target.max_duration_s > policy.max_duration_s:
            raise HTTPException(422, "Duration exceeds the administrator-approved isolated profile")
    record = ExternalTargetRecord(id=new_id(), origin=target.origin, config_json=target.model_dump_json(),
                                  revision=new_id())
    db.add(record)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This HTTPS origin is already registered") from None
    return view(record)


@router.post("/{target_id}/state", response_model=ExternalTargetView)
def set_state(target_id: RunId, state: ExternalTargetState, db: Session = Depends(get_db)) -> ExternalTargetView:
    db.execute(text("BEGIN IMMEDIATE"))
    record = look_up(db, target_id)
    if record.enabled != state.enabled:
        record.revision = new_id()
    record.enabled = state.enabled
    db.commit()
    return view(record)


def inspect_openapi(document: str | bytes, target: ExternalTargetView) -> list[ImportedEndpoint]:
    try:
        if len(document if isinstance(document, bytes) else document.encode("utf-8")) > 64 * 1024:
            raise HTTPException(422, "OpenAPI JSON exceeds 64 KiB")
        raw = json.loads(document)
    except (ValueError, RecursionError):
        raise HTTPException(422, "Provide a valid OpenAPI JSON document") from None
    paths = raw.get("paths") if isinstance(raw, dict) else None
    version = raw.get("openapi") if isinstance(raw, dict) else None
    if not isinstance(paths, dict) or not isinstance(version, str) or not version.startswith("3."):
        raise HTTPException(422, "An OpenAPI 3 document with a paths object is required")
    enrolled = set(target.get_paths)
    return [
        ImportedEndpoint(path=path, enrolled=path in enrolled)
        for path, item in sorted(paths.items())
        if is_exact_path(path) and isinstance(item, dict) and isinstance(item.get("get"), dict)
    ]


@router.post("/{target_id}/import-openapi", response_model=ImportedEndpoints)
def import_openapi(target_id: RunId, spec: SpecImport, db: Session = Depends(get_db)) -> ImportedEndpoints:
    target = view(look_up(db, target_id))
    if not target.enabled:
        raise HTTPException(409, "External target is disabled")
    return ImportedEndpoints(endpoints=inspect_openapi(spec.document, target))


@router.post("/{target_id}/check", response_model=DiscoveryResult)
def check_path(target_id: RunId, check: DiscoveryCheck, db: Session = Depends(get_db)) -> DiscoveryResult:
    target = view(look_up(db, target_id))
    if check.path not in target.executable_paths:
        raise HTTPException(422, "This path is outside the active gateway scope")
    try:
        pin = pin_for(target)
        url = f"{gateway_origin()}/targets/{pin.identifier}{check.path}"
        headers = {"X-Perf-External-Key": gateway_key()}
        with httpx.stream("GET", url, headers=headers, timeout=8,
                          trust_env=False, follow_redirects=False) as response:
            status = response.status_code
            if status == GATEWAY_ERROR_STATUS:
                raise HTTPException(502, "Gateway rejected the check or could not reach the approved peer")
            endpoints = []
            if check.path == "/openapi.json" and status == 200:
                body = bytearray()
                for chunk in response.iter_raw():
                    if len(body) + len(chunk) > 64 * 1024:
                        raise HTTPException(422, "OpenAPI JSON exceeds 64 KiB")
                    body.extend(chunk)
                endpoints = inspect_openapi(bytes(body), target)
    except (httpx.HTTPError, EgressPolicyError):
        raise HTTPException(502, "External gateway unavailable") from None
    return DiscoveryResult(path=check.path, observed_status=status, endpoints=endpoints)


def preview_for(target: ExternalTargetView, intent: UniversalPerformanceIntent) -> ExternalPlanPreview:
    if not target.enabled:
        raise HTTPException(409, "External target is disabled")
    compilation = (compile_intent(intent, stress_ramp_duration="1s", isolated_ramp_down=True)
                   if target.max_baseline_vus == 2 else compile_intent(intent))
    plan = compilation.test_plan
    if plan is not None:
        try:
            validate_preview(target, plan)
        except EgressPolicyError as exc:
            raise HTTPException(422, str(exc)) from None
    executable = plan is not None and set(plan.selected_endpoints) <= set(target.executable_paths)
    return ExternalPlanPreview(target_id=target.id, origin=target.origin, compilation=compilation,
                               execution_enabled=executable)


@router.post("/{target_id}/preview", response_model=ExternalPlanPreview)
def preview(target_id: RunId, intent: UniversalPerformanceIntent,
            db: Session = Depends(get_db)) -> ExternalPlanPreview:
    return preview_for(view(look_up(db, target_id)), intent)


@router.post("/{target_id}/interpret-preview", response_model=InterpretedExternalPreview)
def interpret_preview(target_id: RunId, request: ExternalMission,
                      db: Session = Depends(get_db)) -> InterpretedExternalPreview:
    target = view(look_up(db, target_id))
    if not target.enabled:
        raise HTTPException(409, "External target is disabled")
    mission = request.mission.strip()
    if not mission:
        raise HTTPException(422, "Enter a mission")
    # No target I/O and no approval here. The provider receives the supplied
    # text and enrolled paths, not origin, pin, reference or gateway key.
    result = get_scoped_intent_interpreter(target.get_paths, min(5, target.max_duration_s)).interpret(mission)
    plan = None
    if result.status == InterpretationStatus.COMPLETE and result.intent is not None:
        plan = preview_for(target, result.intent)
    return InterpretedExternalPreview(interpretation=result, preview=plan)
