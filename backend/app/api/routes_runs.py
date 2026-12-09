import hashlib
import json
import re
from pathlib import Path
from time import time

from datetime import datetime, timezone

from sqlalchemy import delete, func, select, text, update
from app.services.run_approval import plan_binding
from app.services.target_enrollment import validate_enrolled_target
from app.storage.models import RunApprovalRecord, TestRunRecord
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import ARTIFACTS_DIR
from app.schemas.comparison import RunId
from app.schemas.enums import RunState
from app.schemas.run import (
    ApprovedRunRequest, RunApprovalResponse, RunCreateRequest, RunCreateResponse, RunStatusResponse,
)
from app.schemas.test_result import (
    AIAnalysis,
    ArtifactRefs,
    GatewayMeasurements,
    TestResult,
    build_failure_localization,
    build_statistics,
)
from app.services import artifact_storage, run_service
from app.api.routes_analyses import persist_analysis
from app.schemas.intelligence import AnalysisRequest, AnalysisSnapshot
from app.services.intelligence import run_registry, snapshot
from app.services.ai_analyzer_provider import get_ai_analyzer
from app.services.engine_provider import get_performance_engine
from app.services.external_execution import approve_external
from app.services.target_url_safety import TargetURLSafetyError
from app.services.target_validation import TargetValidationError
from app.services.workload_limits import WorkloadLimitExceededError
from app.storage import repository

router = APIRouter(prefix="/runs", tags=["runs"])


class AIAnalysisResponse(BaseModel):
    """Route-local response model (same pattern as
    app/api/routes_intents.py's KnownEndpointsResponse/
    WorkloadLimitsResponse) -- explicit `available`/`reason` rather than a
    bare nullable body, so a client can tell "analysis absent" from
    "analysis present but empty" without inspecting JSON null vs. missing
    keys."""

    available: bool
    analysis: Optional[AIAnalysis] = None
    reason: Optional[str] = None
    intelligence: AnalysisSnapshot | None = None


def _authorized_plan(request: RunCreateRequest, db: Session):
    try:
        plan = run_service.resolve_plan(request)
        external = None
        if request.target.base_url.startswith("https://"):
            external = approve_external(db, plan, request.target)
        else:
            validate_enrolled_target(request.target)
        binding = plan_binding(plan, request.target, external_binding=external.binding if external else None)
        return plan, binding, external
    except run_service.PlanNotFoundError:
        raise HTTPException(404, "Named plan not found") from None
    except (TargetURLSafetyError, WorkloadLimitExceededError) as exc:
        raise HTTPException(422, str(exc)) from None
    except ValueError:
        raise HTTPException(422, "Invalid approval configuration") from None


@router.post("/approvals", response_model=RunApprovalResponse, status_code=201)
def approve_run(request: RunCreateRequest, db: Session = Depends(get_db)):
    now = int(time())
    db.execute(text("BEGIN IMMEDIATE"))
    _, binding, _ = _authorized_plan(request, db)
    db.execute(delete(RunApprovalRecord).where(
        RunApprovalRecord.expires_at <= now, RunApprovalRecord.run_id.is_(None),
    ))
    count = db.scalar(select(func.count()).select_from(RunApprovalRecord).where(
        RunApprovalRecord.run_id.is_(None),
    ))
    if count >= 16:
        raise HTTPException(429, "Too many outstanding approvals")
    recent = db.scalar(select(func.count()).select_from(RunApprovalRecord).where(
        RunApprovalRecord.expires_at > now + 240,
    ))
    if recent >= 24:
        raise HTTPException(429, "Local run approval rate exceeded")
    record = RunApprovalRecord(id=repository.new_id(), binding=binding,
                               approved_by="local-operator", expires_at=now + 300)
    db.add(record)
    db.commit()
    return RunApprovalResponse(approval_id=record.id, expires_at=record.expires_at)


@router.post("", response_model=RunCreateResponse, status_code=201)
def create_run(
    request: ApprovedRunRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> RunCreateResponse:
    if request.approval_id is None:
        raise HTTPException(409, "Server-side run approval is required")
    db.execute(text("BEGIN IMMEDIATE"))
    plan, binding, external = _authorized_plan(request, db)
    approval = db.get(RunApprovalRecord, request.approval_id)
    if approval is None:
        raise HTTPException(404, "Run approval not found")
    if approval.binding != binding:
        raise HTTPException(409, "Submitted workload differs from the approved configuration")
    if approval.run_id is not None:
        existing = db.get(TestRunRecord, approval.run_id)
        return RunCreateResponse(run_id=existing.id, status=RunState(existing.state))
    if approval.expires_at <= int(time()):
        raise HTTPException(409, "Run approval has expired")
    pending = db.scalar(select(func.count()).select_from(TestRunRecord).where(
        TestRunRecord.id.in_(select(RunApprovalRecord.run_id)),
        TestRunRecord.state.in_((RunState.QUEUED.value, RunState.RUNNING.value)),
    ))
    if pending >= 4:
        raise HTTPException(429, "Execution queue is full")
    try:
        artifact_storage.require_capacity(pending_runs=pending)
        run_record = run_service.create_run(db, request, commit=False, approved_plan=plan,
                                           **({"external": external} if external else {}))
    except artifact_storage.ArtifactStorageError as exc:
        raise HTTPException(507, detail={"code": "ARTIFACT_STORAGE_UNAVAILABLE", "message": str(exc)}) from None
    except run_service.PlanNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except WorkloadLimitExceededError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except TargetURLSafetyError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except TargetValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    approval.run_id = run_record.id
    db.commit()
    background_tasks.add_task(run_service.execute_run, run_record.id, get_performance_engine())
    return RunCreateResponse(run_id=run_record.id, status=RunState(run_record.state))


@router.post("/{run_id}/cancel", response_model=RunStatusResponse)
def cancel_queued_run(run_id: RunId, db: Session = Depends(get_db)) -> RunStatusResponse:
    """Cancel individual queued work before the worker claims it."""
    db.execute(text("BEGIN IMMEDIATE"))
    approval = db.scalar(select(RunApprovalRecord).where(RunApprovalRecord.run_id == run_id))
    if approval is None:
        raise HTTPException(404, "Approved individual run not found")
    run = db.get(TestRunRecord, run_id)
    if run.state == RunState.RUNNING.value:
        raise HTTPException(409, "Active individual runs are bounded by their execution timeout")
    db.execute(update(TestRunRecord).where(
        TestRunRecord.id == run_id, TestRunRecord.state == RunState.QUEUED.value,
    ).values(state=RunState.CANCELLED.value, finished_at=datetime.now(timezone.utc)))
    db.commit()
    return get_run_status(run_id, db)


@router.get("", response_model=List[RunStatusResponse])
def list_runs(limit: int = 20, db: Session = Depends(get_db)) -> List[RunStatusResponse]:
    """Most-recent-first run history -- read-only, additive. Does not
    touch run_service, the execution lifecycle, or any protected
    boundary; reuses the exact same RunStatusResponse shape GET
    /runs/{run_id} already returns."""
    limit = max(1, min(limit, 100))
    records = repository.list_runs(db, limit=limit)
    return [
        RunStatusResponse(
            run_id=r.id,
            status=RunState(r.state),
            created_at=r.created_at,
            started_at=r.started_at,
            finished_at=r.finished_at,
            error_message=r.error_message,
        )
        for r in records
    ]


@router.get("/artifact-storage")
def artifact_storage_usage() -> dict[str, int]:
    try:
        return artifact_storage.storage_usage()
    except artifact_storage.ArtifactStorageError as exc:
        raise HTTPException(507, detail={"code": "ARTIFACT_STORAGE_UNAVAILABLE", "message": str(exc)}) from None


@router.get("/{run_id}", response_model=RunStatusResponse)
def get_run_status(run_id: str, db: Session = Depends(get_db)) -> RunStatusResponse:
    run_record = repository.get_run(db, run_id)
    if run_record is None:
        raise HTTPException(status_code=404, detail="run not found")

    return RunStatusResponse(
        run_id=run_record.id,
        status=RunState(run_record.state),
        created_at=run_record.created_at,
        started_at=run_record.started_at,
        finished_at=run_record.finished_at,
        error_message=run_record.error_message,
    )


@router.get("/{run_id}/result", response_model=TestResult)
def get_run_result(run_id: str, db: Session = Depends(get_db)) -> TestResult:
    run_record = repository.get_run(db, run_id)
    if run_record is None:
        raise HTTPException(status_code=404, detail="run not found")

    state = RunState(run_record.state)
    if state in (RunState.QUEUED, RunState.RUNNING):
        raise HTTPException(status_code=409, detail=f"run is {state.value}, result not ready yet")
    if state == RunState.CANCELLED:
        raise HTTPException(status_code=409, detail="run was cancelled, no result")
    if state == RunState.EXECUTION_ERROR:
        raise HTTPException(
            status_code=422,
            detail=f"run failed to execute (not a performance result): {run_record.error_message}",
        )

    result_record = repository.get_result(db, run_id)
    if result_record is None:
        # COMPLETED runs must always have a result; this indicates a bug in
        # run_service's completion path, not a client error.
        raise HTTPException(status_code=500, detail="run completed but no result was recorded")

    result = repository.result_record_to_schema(result_record)

    # --- Additive result-model enrichment (endpoint mix + per-endpoint
    # evidence phase). Purely assembled from data already persisted/
    # produced elsewhere -- no new computation, no LLM, no speculation. ---
    plan_record = repository.get_plan(db, run_record.plan_id)
    plan = repository.load_plan_model(plan_record) if plan_record is not None else None

    artifact_dir = Path(run_record.artifact_dir)

    def _existing_path(filename: str) -> Optional[str]:
        candidate = artifact_dir / filename
        return str(candidate) if candidate.exists() else None

    artifacts = ArtifactRefs(
        script_path=_existing_path("script.js"),
        results_json_path=_existing_path("results.json"),
        stdout_log_path=_existing_path("stdout.log"),
        stderr_log_path=_existing_path("stderr.log"),
    )

    return result.model_copy(
        update={
            "target_base_url": run_record.target_base_url,
            "plan": plan,
            "artifacts": artifacts,
            "gateway_measurements": _gateway_measurements(run_record.id),
            # Additive (Session 5): assembled fresh from the same
            # already-persisted result.metrics -- see
            # app/schemas/test_result.py::build_statistics()'s docstring
            # for why this is not a second source of truth.
            "statistics": build_statistics(result.metrics),
            # Additive (final session): same "assemble, don't recompute"
            # pattern -- cheap, deterministic, no LLM.
            "failure_localization": build_failure_localization(
                result.metrics, result.threshold_status, result.threshold_violations, plan
            ),
        }
    )


def _read_run_artifact(run_id: str, filename: str, *, limit: int = 8 * 1024 * 1024) -> bytes:
    directory = ARTIFACTS_DIR / run_id
    path = directory / filename
    try:
        if directory.resolve(strict=True) != directory or path.resolve(strict=True) != path or not path.is_file():
            raise HTTPException(404, "Artifact not found")
        with path.open("rb") as stream:
            body = stream.read(limit + 1)
    except (OSError, RuntimeError):
        raise HTTPException(404, "Artifact not found") from None
    if len(body) > limit:
        raise HTTPException(413, "Artifact exceeds download size limit")
    return body


def _gateway_measurements(run_id: str) -> GatewayMeasurements | None:
    try:
        manifest = json.loads(_read_run_artifact(run_id, "comparison-evidence.json", limit=16 * 1024))
        if manifest.get("version") != 1 or manifest.get("engine") != "real-k6":
            return None
        match = re.fullmatch(r"(external-pinned-https-paced-v[34]|external-isolated-https-v[12]):[0-9a-f]{64}",
                             manifest.get("request_policy", ""))
        if match is None:
            return None
        raw = _read_run_artifact(run_id, "results.json")
        if hashlib.sha256(raw).hexdigest() != manifest.get("summary_sha256"):
            return None
        metrics = json.loads(raw)["metrics"]

        def p95(metric: str) -> float | None:
            record = metrics.get(metric, {})
            value = record.get("p(95)") if isinstance(record, dict) else None
            return value if type(value) in (int, float) else None

        return GatewayMeasurements(
            policy=match[1], pacing_p95_ms=p95("gateway_pacing_ms"),
            connect_tls_p95_ms=p95("upstream_connect_tls_ms"),
            upstream_response_p95_ms=p95("upstream_response_ms"),
        )
    except (HTTPException, ValueError, TypeError, AttributeError, KeyError, RecursionError):
        return None


@router.get("/{run_id}/artifacts/{filename}")
def read_artifact(run_id: RunId, filename: str, db: Session = Depends(get_db)):
    media_types = {"results.json": "application/json", "script.js": "text/plain",
                   "comparison-evidence.json": "application/json", "gateway-accounting.json": "application/json"}
    run = repository.get_run(db, run_id)
    if run is None or filename not in media_types:
        raise HTTPException(404, "Artifact not found")
    body = _read_run_artifact(run_id, filename)
    return Response(body, media_type=media_types[filename], headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    })


@router.post("/{run_id}/analyze", response_model=AIAnalysisResponse)
def analyze_run(
    run_id: str, request: AnalysisRequest | None = None, db: Session = Depends(get_db),
) -> AIAnalysisResponse:
    run = repository.get_run(db, run_id)
    if run is None:
        raise HTTPException(404, detail="run not found")
    if run.state != RunState.COMPLETED.value:
        raise HTTPException(409, detail={"code": "INVALID_RUN_STATE", "state": run.state})
    record = repository.get_result(db, run_id)
    if record is None:
        raise HTTPException(409, detail={"code": "MEASUREMENTS_MISSING"})
    try:
        result = repository.result_record_to_schema(record)
    except (ValidationError, ValueError, TypeError):
        raise HTTPException(409, detail={"code": "MEASUREMENTS_INVALID"}) from None
    plan_record = repository.get_plan(db, run.plan_id)
    try:
        plan = repository.load_plan_model(plan_record) if plan_record else None
    except (ValidationError, ValueError, TypeError):
        plan = None
    registry = run_registry(run_id, result, plan, Path(run.artifact_dir))
    analysis = persist_analysis(db, snapshot(registry, (request or AnalysisRequest()).mode, get_ai_analyzer()))
    # Retain the legacy response shape as a projection of validated observations.
    available = analysis.mode == "validated_provider"
    legacy = AIAnalysis(
        summary=analysis.summary, severity="none" if result.threshold_status.value == "PASS" else "high",
        confidence="low", limitations=registry.limitations,
        findings=[{"statement": f.text, "evidence_ref": f.evidence_ids[0]}
                  for f in analysis.findings if f.category == "OBSERVED"],
    ) if available else None
    return AIAnalysisResponse(available=available, analysis=legacy,
                              reason=analysis.fallback_reason, intelligence=analysis)
