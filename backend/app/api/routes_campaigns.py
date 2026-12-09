from time import time
import json

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.campaign import ApprovalRequest, CampaignConfig, POLICY
from app.schemas.comparison import RunId
from app.services import artifact_storage
from app.services import campaign_service as service
from app.services.campaign_policy import decide
from app.services.k6_engine.endpoint_resolver import resolve_selected_endpoints, ResolutionError
from app.services.k6_engine.openapi_loader import OpenAPILoadError, load_campaign_openapi
from app.services.regression import measurement
from app.services.target_url_safety import TargetURLSafetyError, validate_target_url_safety
from app.storage import repository
from app.storage.models import CampaignRecord

router = APIRouter(prefix="/campaigns", tags=["campaigns"])


def error(status, code):
    raise HTTPException(status, detail={"code": code})


def record(db, campaign_id):
    item = db.get(CampaignRecord, campaign_id)
    if item is None:
        error(404, "CAMPAIGN_NOT_FOUND")
    return item


@router.post("", status_code=201)
def create_campaign(config: CampaignConfig, db: Session = Depends(get_db)):
    try:
        service.validate_environment(config)
        authority, _ = service.external_authority(config, db)
        if authority is None:
            validate_target_url_safety(config.target)
            selected = resolve_selected_endpoints(load_campaign_openapi(config.target), config.plan.selected_endpoints)
            if any(item.spec.method.upper() != "GET" for item in selected):
                error(422, "TARGET_METHOD_MISMATCH")
    except (OpenAPILoadError, ResolutionError, TargetURLSafetyError, ValueError):
        error(422, "TARGET_OR_WORKLOAD_REJECTED")
    config_json = config.model_dump_json() if authority is None else json.dumps({
        "config": config.model_dump(mode="json"), "external_authority": authority,
    })
    item = CampaignRecord(id=repository.new_id(), config_json=config_json,
                          digest=service.binding(config, authority), state="AWAITING_APPROVAL", created_at=time())
    db.add(item)
    db.commit()
    return view(db, item)


def view(db, item):
    config, authority = service.stored_config(item)
    attempts = service.candidates(db, item.id)
    selected = [(a.vus, a.verdict) for a in attempts if a.verdict]
    choice = decide(config, selected)
    passing, failing = choice.highest_pass, choice.lowest_fail
    rows = []
    for a in attempts:
        run = repository.get_run(db, a.run_id)
        result = repository.get_result(db, a.run_id) if a.verdict else None
        rows.append({"run_id": a.run_id, "vus": a.vus, "sequence": a.sequence,
                     "execution_status": run.state if run else "UNAVAILABLE",
                     "execution_error": run.error_message if run else None,
                     "verdict": a.verdict, "evidence_error": a.evidence_error,
                     "p95_ms": measurement(result.p95_ms, "ms") if result else None,
                     "rps": measurement(result.rps, "req/s") if result else None,
                     "error_rate": measurement(result.error_rate, "fraction") if result else None})
    remaining = config.time_budget_s if item.deadline_at is None else max(
        0, item.deadline_at - (item.finished_at or time()))
    return {"id": item.id, "config": config, "external_authority": authority,
            "methods": service.methods(config), "digest": item.digest,
            "approved_digest": item.approved_digest, "policy": POLICY, "state": item.state,
            "reason": item.reason, "cancel_requested": item.cancel_requested, "created_at": item.created_at,
            "approved_at": item.approved_at, "started_at": item.started_at, "finished_at": item.finished_at,
            "deadline_at": item.deadline_at, "candidates": rows,
            "highest_pass": passing, "lowest_fail": failing,
            "bracket": [passing, failing] if passing is not None and failing is not None and passing < failing else None,
            "inconsistent": passing is not None and failing is not None and passing >= failing,
            "remaining_experiments": max(0, config.max_experiments - len(rows)),
            "remaining_time_s": round(remaining, 3),
            "limitation": "The boundary applies to these observed probes under their tested conditions. Untested workloads and production capacity remain unknown."}


@router.get("")
def history(db: Session = Depends(get_db)):
    return {"campaigns": [{"id": row.id, "state": row.state, "reason": row.reason,
             "created_at": row.created_at} for row in db.scalars(
        select(CampaignRecord).order_by(CampaignRecord.created_at.desc()).limit(100))]}


@router.get("/{campaign_id}")
def read_campaign(campaign_id: RunId, db: Session = Depends(get_db)):
    return view(db, record(db, campaign_id))


@router.post("/{campaign_id}/approve")
def approve(campaign_id: RunId, request: ApprovalRequest, db: Session = Depends(get_db)):
    with service.transition:
        item = record(db, campaign_id)
        config, frozen = service.stored_config(item)
        try:
            authority, _ = service.external_authority(config, db)
        except ValueError:
            error(409, "APPROVAL_INVALIDATED")
        if request.digest != item.digest or authority != frozen or service.binding(config, frozen) != item.digest:
            error(409, "CONFIGURATION_DIGEST_MISMATCH")
        if item.state != "AWAITING_APPROVAL":
            error(409, "APPROVAL_STATE_CONFLICT")
        item.state, item.approved_digest, item.approved_at = "APPROVED", request.digest, time()
        db.commit()
        return view(db, item)


@router.post("/{campaign_id}/start", status_code=202)
def start(campaign_id: RunId, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    with service.transition:
        db.execute(text("BEGIN IMMEDIATE"))
        item = record(db, campaign_id)
        if item.state == "AWAITING_APPROVAL":
            error(409, "CAMPAIGN_UNAPPROVED")
        if item.state != "APPROVED":
            error(409, "CAMPAIGN_ALREADY_STARTED_OR_TERMINAL")
        try:
            config = service.approved_config(item, db)
        except ValueError:
            error(409, "APPROVAL_INVALIDATED")
        active = db.scalar(select(func.count()).select_from(CampaignRecord).where(
            CampaignRecord.state == "RUNNING",
        ))
        if active:
            error(429, "CAMPAIGN_QUEUE_FULL")
        try:
            artifact_storage.require_capacity()
        except artifact_storage.ArtifactStorageError:
            error(507, "ARTIFACT_STORAGE_UNAVAILABLE")
        now, owner = time(), repository.new_id()
        result = db.execute(update(CampaignRecord).where(
            CampaignRecord.id == campaign_id, CampaignRecord.state == "APPROVED",
            CampaignRecord.approved_digest == item.digest, CampaignRecord.cancel_requested.is_(False),
        ).values(state="RUNNING", owner=owner, started_at=now, deadline_at=now + config.time_budget_s))
        if result.rowcount != 1:
            error(409, "CAMPAIGN_START_CONFLICT")
        db.commit()
        tasks.add_task(service.orchestrate, campaign_id, owner)
        return {"id": campaign_id, "state": "RUNNING"}


@router.post("/{campaign_id}/cancel")
def cancel(campaign_id: RunId, db: Session = Depends(get_db)):
    with service.transition:
        item = record(db, campaign_id)
        if item.state not in service.TERMINAL:
            item.cancel_requested = True
            if item.state != "RUNNING":
                item.state, item.reason, item.finished_at = "CANCELLED", "USER_CANCELLED", time()
            db.commit()
        return view(db, item)
