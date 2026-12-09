"""Single-server orchestration. Every probe uses the canonical run lifecycle."""
import hashlib
import json
import logging
import os
from pathlib import Path
from threading import Lock
from time import monotonic, time

from sqlalchemy import select, update

from app.core.config import K6_EXECUTION_TIMEOUT_S
from app.schemas.campaign import FIXTURE, POLICY, CampaignConfig
from app.schemas.run import RunCreateRequest
from app.schemas.test_plan import TargetConfig
from app.services import artifact_storage
from app.services import execution_admission as admission, run_service, target_context_store
from app.services.campaign_policy import decide
from app.services.engine_provider import get_performance_engine
from app.services.external_egress import ISOLATED_POLICY
from app.services.external_execution import approve_external
from app.services.k6_engine.comparison_evidence import MANIFEST, digest
from app.services.regression import UNITS, measurement
from app.services.workload_limits import parse_duration_seconds
from app.storage import repository
from app.storage.db import SessionLocal
from app.storage.models import CampaignRecord, CandidateRecord, TestRunRecord

logger = logging.getLogger(__name__)
transition = Lock()
TERMINAL = {"COMPLETED", "CANCELLED", "INTERRUPTED", "EXECUTION_ERROR", "INCONCLUSIVE"}


def methods(config):
    return {path: "GET" for path in config.plan.selected_endpoints}


def binding(config, authority=None):
    frozen = {"config": config.model_dump(mode="json"), "methods": methods(config), "policy": POLICY,
              "follow_redirects": False, "request_auth": "none"}
    if authority is not None:
        frozen["external_authority"] = authority
    return hashlib.sha256(json.dumps(frozen, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate_environment(config):
    if config.target == FIXTURE and os.getenv("ENABLE_LOCAL_CAMPAIGN_FIXTURE") != "1":
        raise ValueError("Controlled fixture is disabled")
    if K6_EXECUTION_TIMEOUT_S < parse_duration_seconds(config.plan.duration) + 1:
        raise ValueError("Global k6 execution timeout cannot accommodate the probe")


def stored_config(record):
    raw = json.loads(record.config_json)
    if "external_authority" in raw:
        return CampaignConfig.model_validate(raw["config"]), raw["external_authority"]
    return CampaignConfig.model_validate(raw), None


def external_authority(config, db):
    if not config.target.startswith("https://"):
        return None, None
    target = TargetConfig(base_url=config.target)
    external = approve_external(db, config.plan.model_copy(update={"target_vus": config.max_vus}),
                                target, campaign=True)
    duration = int(parse_duration_seconds(config.plan.duration))
    per_probe = duration * external.policy.starts_per_second
    return {
        "target_id": external.target_id, "revision": external.revision, "origin": config.target,
        "pin": external.pin.identifier, "paths": sorted(config.plan.selected_endpoints),
        "policy": ISOLATED_POLICY, "target_binding": external.binding,
        "max_in_flight": config.max_vus, "starts_per_second": external.policy.starts_per_second,
        "probe_duration_s": duration, "per_probe_requests": per_probe,
        "aggregate_requests": per_probe * config.max_experiments,
        "max_experiments": config.max_experiments, "time_budget_s": config.time_budget_s,
        "thresholds": config.plan.thresholds.model_dump(mode="json"),
    }, external


def approved_config(record, db):
    config, frozen = stored_config(record)
    validate_environment(config)
    authority, _ = external_authority(config, db)
    if authority != frozen or binding(config, frozen) != record.digest or record.approved_digest != record.digest:
        raise ValueError("Frozen configuration approval mismatch")
    return config


def candidates(db, campaign_id):
    return db.scalars(select(CandidateRecord).where(CandidateRecord.campaign_id == campaign_id)
                      .order_by(CandidateRecord.sequence)).all()


def finish(db, campaign_id, owner, state, reason):
    db.execute(update(CampaignRecord).where(
        CampaignRecord.id == campaign_id, CampaignRecord.owner == owner, CampaignRecord.state == "RUNNING"
    ).values(state=state, reason=reason, finished_at=time(), owner=None))
    db.commit()


def evidence(db, row):
    run = repository.get_run(db, row.run_id)
    if run is None or run.state != "COMPLETED":
        if run is not None and run.error_message == "Isolated gateway policy limited the workload":
            return None, "GATEWAY_LIMITED"
        if run is not None and run.error_message == "Incomplete isolated gateway measurements":
            return None, "INSUFFICIENT_EVIDENCE"
        return None, "RUN_NOT_COMPLETED"
    record = repository.get_result(db, row.run_id)
    if record is None or record.threshold_status not in {"PASS", "FAIL"}:
        return None, "RESULT_UNAVAILABLE"
    if any(measurement(getattr(record, k), unit) is None for k, unit in UNITS.items()):
        return None, "MEASUREMENTS_INVALID"
    if record.total_requests <= 0 or record.failed_requests > record.total_requests:
        return None, "MEASUREMENTS_INVALID"
    if run.target_base_url.startswith("https://") and record.total_requests < 4:
        return None, "INSUFFICIENT_EVIDENCE"
    directory = Path(run.artifact_dir)
    try:
        proof = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
        if (proof.get("engine") != "real-k6" or
            proof.get("summary_sha256") != digest(directory / "results.json") or
            proof.get("script_sha256") != digest(directory / "script.js")):
            return None, "ARTIFACT_UNVERIFIED"
    except (OSError, ValueError, AttributeError):
        return None, "ARTIFACT_UNAVAILABLE"
    return record.threshold_status, None


def cancelled(campaign_id, owner):
    with SessionLocal() as db:
        record = db.get(CampaignRecord, campaign_id)
        return not record or record.owner != owner or record.state != "RUNNING" or record.cancel_requested


def orchestrate(campaign_id, owner):
    acquired = admission.gate.acquire(blocking=False)
    try:
        if not acquired or admission.quarantined():
            with SessionLocal() as db:
                finish(db, campaign_id, owner, "INTERRUPTED", "ADMISSION_BUSY")
            return
        with SessionLocal() as db:
            row = db.get(CampaignRecord, campaign_id)
            if row is None or row.owner != owner or row.state != "RUNNING":
                return
            deadline = monotonic() + max(0, row.deadline_at - time())
        _run_campaign(campaign_id, owner, deadline)
    except Exception:
        logger.exception("Campaign orchestration failed")
        with SessionLocal() as db:
            finish(db, campaign_id, owner, "EXECUTION_ERROR", "CAMPAIGN_EXECUTION_ERROR")
    finally:
        if acquired:
            admission.gate.release()


def _run_campaign(campaign_id, owner, deadline):
    while True:
        with transition, SessionLocal() as db:
            row = db.get(CampaignRecord, campaign_id)
            if row is None or row.state != "RUNNING" or row.owner != owner:
                return
            if row.cancel_requested:
                finish(db, campaign_id, owner, "CANCELLED", "USER_CANCELLED")
                return
            config = approved_config(row, db)
            _, external = external_authority(config, db)
            attempts = candidates(db, campaign_id)
            if attempts and attempts[-1].evidence_error in {"GATEWAY_LIMITED", "INSUFFICIENT_EVIDENCE"}:
                finish(db, campaign_id, owner, "INCONCLUSIVE", attempts[-1].evidence_error)
                return
            choice = decide(config, [(a.vus, a.verdict) for a in attempts])
            if choice.reason:
                state = {"INCONSISTENT_EVIDENCE": "INCONCLUSIVE",
                         "EXECUTION_FAILURE": "EXECUTION_ERROR"}.get(choice.reason, "COMPLETED")
                finish(db, campaign_id, owner, state, choice.reason)
                return
            duration = parse_duration_seconds(config.plan.duration)
            if deadline - monotonic() < duration + 6:
                finish(db, campaign_id, owner, "COMPLETED", "TIME_BUDGET")
                return
            try:
                artifact_storage.require_capacity()
            except artifact_storage.ArtifactStorageError:
                finish(db, campaign_id, owner, "EXECUTION_ERROR", "ARTIFACT_STORAGE_UNAVAILABLE")
                return
            plan = config.plan.model_copy(update={"target_vus": choice.next_vus})
            run = run_service.create_run(db, RunCreateRequest(
                plan=plan, target=TargetConfig(base_url=config.target)), commit=False, external=external)
            run_id = run.id
            db.add(CandidateRecord(run_id=run_id, campaign_id=campaign_id,
                                   vus=choice.next_vus, sequence=len(attempts) + 1))
            try:
                db.commit()
            except Exception:
                target_context_store.discard(run_id)
                raise

        token = admission.probe_bounds.set(admission.ProbeBounds(
            deadline, duration, methods(config), lambda: cancelled(campaign_id, owner), external))
        try:
            run_service.execute_run(run_id, get_performance_engine())
        finally:
            admission.probe_bounds.reset(token)

        with transition, SessionLocal() as db:
            row = db.get(CampaignRecord, campaign_id)
            if row is None or row.state != "RUNNING" or row.owner != owner:
                return
            attempt = db.get(CandidateRecord, run_id)
            attempt.verdict, attempt.evidence_error = evidence(db, attempt)
            db.commit()


def interrupt_on_startup():
    """No automatic resumption. Fence local execution during the old lease."""
    now = time()
    with SessionLocal() as db:
        running = db.scalars(select(CampaignRecord).where(CampaignRecord.state == "RUNNING")).all()
        for campaign in running:
            admission.fenced_until = max(admission.fenced_until,
                                          monotonic() + max(0, (campaign.deadline_at or now) - now))
            for attempt in candidates(db, campaign.id):
                run = db.get(TestRunRecord, attempt.run_id)
                if run is not None and run.state in {"QUEUED", "RUNNING"}:
                    run.state = "EXECUTION_ERROR"
                    run.error_message = "Campaign interrupted by backend restart"
                    from datetime import datetime, timezone
                    run.finished_at = datetime.now(timezone.utc)
                    attempt.evidence_error = "INTERRUPTED"
            campaign.state, campaign.reason, campaign.owner = "INTERRUPTED", "BACKEND_RESTART", None
            campaign.finished_at = now
        # Preserve the fence across a second consecutive restart.
        lease = db.scalar(select(CampaignRecord.deadline_at).where(
            CampaignRecord.reason == "BACKEND_RESTART", CampaignRecord.deadline_at > now
        ).order_by(CampaignRecord.deadline_at.desc()).limit(1))
        if lease:
            admission.fenced_until = max(admission.fenced_until, monotonic() + lease - now)
        db.commit()
