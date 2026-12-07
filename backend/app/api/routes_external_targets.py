"""Local operator catalog. These routes never resolve DNS or perform target I/O."""

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.comparison import RunId
from app.schemas.enums import TestType
from app.schemas.external_targets import (
    ExternalPlanPreview, ExternalTargetDraft, ExternalTargetState, ExternalTargetView,
    ImportedEndpoint, SpecImport, is_exact_path,
)
from app.schemas.intent import UniversalPerformanceIntent
from app.schemas.test_plan import FixedLoadPlan
from app.services.intent_compiler import compile_intent
from app.services.workload_limits import parse_duration_seconds
from app.storage.models import ExternalTargetRecord
from app.storage.repository import new_id

router = APIRouter(prefix="/targets/external", tags=["external targets"])


class ExternalTargetList(BaseModel):
    targets: list[ExternalTargetView]


class ImportedEndpoints(BaseModel):
    endpoints: list[ImportedEndpoint]


def look_up(db: Session, target_id: str) -> ExternalTargetRecord:
    record = db.get(ExternalTargetRecord, target_id)
    if record is None:
        raise HTTPException(404, "External target not found")
    return record


def view(record: ExternalTargetRecord) -> ExternalTargetView:
    target = ExternalTargetDraft.model_validate_json(record.config_json)
    return ExternalTargetView(**target.model_dump(), id=record.id, enabled=record.enabled)


@router.get("", response_model=ExternalTargetList)
def list_targets(db: Session = Depends(get_db)) -> ExternalTargetList:
    rows = db.scalars(select(ExternalTargetRecord).order_by(ExternalTargetRecord.created_at.desc()).limit(100))
    return ExternalTargetList(targets=[view(record) for record in rows])


@router.post("", status_code=201, response_model=ExternalTargetView)
def register(target: ExternalTargetDraft, db: Session = Depends(get_db)) -> ExternalTargetView:
    record = ExternalTargetRecord(id=new_id(), origin=target.origin, config_json=target.model_dump_json())
    db.add(record)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This HTTPS origin is already registered") from None
    return view(record)


@router.post("/{target_id}/state", response_model=ExternalTargetView)
def set_state(target_id: RunId, state: ExternalTargetState, db: Session = Depends(get_db)) -> ExternalTargetView:
    record = look_up(db, target_id)
    record.enabled = state.enabled
    db.commit()
    return view(record)


@router.post("/{target_id}/import-openapi", response_model=ImportedEndpoints)
def import_openapi(target_id: RunId, spec: SpecImport, db: Session = Depends(get_db)) -> ImportedEndpoints:
    target = view(look_up(db, target_id))
    if not target.enabled:
        raise HTTPException(409, "External target is disabled")
    if len(spec.document.encode("utf-8")) > 64 * 1024:
        raise HTTPException(422, "OpenAPI JSON exceeds 64 KiB")
    try:
        raw = json.loads(spec.document)
    except (ValueError, RecursionError):
        raise HTTPException(422, "Provide a valid OpenAPI JSON document") from None
    paths = raw.get("paths") if isinstance(raw, dict) else None
    version = raw.get("openapi") if isinstance(raw, dict) else None
    if not isinstance(paths, dict) or not isinstance(version, str) or not version.startswith("3."):
        raise HTTPException(422, "An OpenAPI 3 document with a paths object is required")
    enrolled = set(target.get_paths)
    return ImportedEndpoints(endpoints=[
        ImportedEndpoint(path=path, enrolled=path in enrolled)
        for path, item in sorted(paths.items())
        if is_exact_path(path) and isinstance(item, dict) and isinstance(item.get("get"), dict)
    ])


@router.post("/{target_id}/preview", response_model=ExternalPlanPreview)
def preview(target_id: RunId, intent: UniversalPerformanceIntent,
            db: Session = Depends(get_db)) -> ExternalPlanPreview:
    target = view(look_up(db, target_id))
    if not target.enabled:
        raise HTTPException(409, "External target is disabled")
    compilation = compile_intent(intent)
    plan = compilation.test_plan
    if plan is not None and (
        not isinstance(plan, FixedLoadPlan) or plan.test_type != TestType.baseline
        or plan.target_vus != 1 or parse_duration_seconds(plan.duration) > target.max_duration_s
        or not set(plan.selected_endpoints) <= set(target.get_paths)
    ):
        raise HTTPException(422, "Preview requires an enrolled GET path and a one-VU baseline within the duration limit")
    return ExternalPlanPreview(target_id=target.id, origin=target.origin, compilation=compilation)
