import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.comparison import Comparison, ComparisonRequest, Finding, RunId
from app.schemas.enums import RunState
from app.services.k6_engine.comparison_evidence import MANIFEST, digest
from app.services.regression import compare
from app.storage import repository
from app.storage.models import ComparisonRecord

from app.api.routes_analyses import persist_analysis
from app.schemas.intelligence import AnalysisRequest, AnalysisSnapshot
from app.services.ai_analyzer_provider import get_ai_analyzer
from app.services.intelligence import comparison_registry, snapshot

router = APIRouter(prefix="/comparisons", tags=["comparisons"])


def _load_side(db, run_id, side):
    run = repository.get_run(db, run_id)
    if run is None:
        raise HTTPException(404, detail={"code": "RUN_NOT_FOUND", "side": side, "run_id": run_id})
    if run.state != RunState.COMPLETED.value:
        raise HTTPException(409, detail={"code": "INVALID_RUN_STATE", "side": side, "state": run.state})

    findings = []

    def missing(field, detail):
        findings.append(Finding(field=field, kind="missing", message=f"{side}: {detail}"))

    record = repository.get_result(db, run_id)
    metrics = {}
    if record is None:
        missing("result", "completed run has no stored result")
    else:
        try:
            metrics = repository.result_record_to_schema(record).metrics.model_dump()
        except (ValidationError, ValueError, TypeError):
            missing("result", "stored measurements are invalid")

    plan_record = repository.get_plan(db, run.plan_id)
    plan = None
    try:
        if plan_record is not None:
            plan = repository.load_plan_model(plan_record).model_dump(mode="json")
    except (ValidationError, ValueError, TypeError):
        pass
    if not plan:
        missing("plan", "validated TestPlan unavailable")

    path = Path(run.artifact_dir)
    proof = {}
    try:
        proof = json.loads((path / MANIFEST).read_text(encoding="utf-8"))
        if not isinstance(proof, dict) or proof.get("version") != 1:
            raise ValueError("unsupported manifest")
    except (OSError, ValueError):
        proof = {}
        missing("provenance", "execution provenance unavailable")
    if proof and proof.get("request_config_verified") is not True:
        missing("request configuration", "effective authenticated, overridden or custom request configuration cannot be proven equivalent")
    if proof and (proof.get("engine") != "real-k6" or proof.get("measurement_policy") != "k6-summary-ms-requests-per-second-fraction-v1"):
        missing("measurement policy", "unsupported measurement definition or engine")
    methods = proof.get("methods")
    if proof and (not isinstance(methods, dict) or not plan or set(methods) != set(plan["selected_endpoints"])):
        missing("methods", "selected endpoint methods are unavailable")
        proof = {**proof, "methods": {}}
    for filename, key in (("results.json", "summary_sha256"), ("script.js", "script_sha256")):
        try:
            actual = digest(path / filename)
            if proof and proof.get(key) != actual:
                missing(filename, f"{filename} differs from the recorded artifact")
        except OSError:
            missing(filename, f"{filename} unavailable")
    return {"plan": plan, "metrics": metrics, "target": run.target_base_url, "proof": proof, "findings": findings}


@router.post("", response_model=Comparison, status_code=201)
def create_comparison(request: ComparisonRequest, db: Session = Depends(get_db)) -> Comparison:
    baseline = _load_side(db, request.baseline_run_id, "baseline")
    candidate = _load_side(db, request.candidate_run_id, "candidate")
    result = compare(request, baseline, candidate)
    db.add(ComparisonRecord(id=result.comparison_id, baseline_run_id=result.baseline_run_id,
                            candidate_run_id=result.candidate_run_id, snapshot_json=result.model_dump_json()))
    db.commit()
    return result


@router.get("/{comparison_id}", response_model=Comparison)
def get_comparison(comparison_id: RunId, db: Session = Depends(get_db)) -> Comparison:
    record = db.get(ComparisonRecord, comparison_id)
    if record is None:
        raise HTTPException(404, detail={"code": "COMPARISON_NOT_FOUND"})
    return Comparison.model_validate_json(record.snapshot_json)


@router.post("/{comparison_id}/analyze", response_model=AnalysisSnapshot)
def analyze_comparison(comparison_id: RunId, request: AnalysisRequest,
                       db: Session = Depends(get_db)) -> AnalysisSnapshot:
    comparison = get_comparison(comparison_id, db)
    return persist_analysis(db, snapshot(comparison_registry(comparison), request.mode, get_ai_analyzer()))
