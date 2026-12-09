from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import pytest

from app.schemas.comparison import ComparisonRequest, Finding
from app.schemas.enums import ResultClassification
from app.schemas.test_plan import FixedLoadPlan
from app.schemas.test_result import MetricsSummary
from app.services.regression import compare, delta
from app.storage import repository

PLAN = dict(test_type="baseline", target_vus=5, duration="5s",
            thresholds={"p95_latency_ms": 50, "error_rate": 0.01}, selected_endpoints=["/products"])
METRICS = dict(p50_ms=10, p95_ms=20, p99_ms=21, average_ms=12, max_ms=22,
               rps=25, total_requests=125, failed_requests=0, error_rate=0, duration_s=5)


def side():
    return {"target": "http://127.0.0.1:8080", "plan": deepcopy(PLAN), "metrics": deepcopy(METRICS),
            "proof": dict(engine="real-k6", binary_sha256="binary", measurement_policy="v1",
                          request_policy="allow_private", methods={"/products": "GET"}, script_sha256="script"),
            "findings": []}


def request():
    return ComparisonRequest(baseline_run_id=uuid4().hex, candidate_run_id=uuid4().hex,
                             candidate_condition={"demo_mode": "db_latency"})


@pytest.mark.parametrize("change,expected", [
    ({}, "NO_MATERIAL_REGRESSION"),
    ({"p95_ms": 40}, "LATENCY_REGRESSION"),
    ({"rps": 20}, "THROUGHPUT_REGRESSION"),
    ({"error_rate": .3}, "ERROR_RATE_REGRESSION"),
    ({"p95_ms": 40, "rps": 10}, "MULTIPLE_REGRESSIONS"),
    ({"p95_ms": 10}, "IMPROVEMENT"),
    ({"rps": float("inf")}, "INSUFFICIENT_EVIDENCE"),
    ({"p95_ms": None}, "INSUFFICIENT_EVIDENCE"),
    ({"total_requests": 10}, "INSUFFICIENT_EVIDENCE"),
    ({"error_rate": 1.1}, "INSUFFICIENT_EVIDENCE"),
])
def test_classifications(change, expected):
    a, b = side(), side()
    b["metrics"].update(change)
    result = compare(request(), a, b)
    assert result.compatibility == "COMPATIBLE"
    assert result.classification == expected
    assert result.intentional_differences


@pytest.mark.parametrize("bucket,field,value", [
    (None, "target", "http://127.0.0.1:9999"),
    ("plan", "selected_endpoints", ["/checkout"]),
    ("proof", "methods", {"/products": "POST"}),
    ("plan", "endpoint_weights", {"/products": 2}),
    ("plan", "target_vus", 9),
    ("plan", "duration", "6s"),
    ("plan", "objective_type", "boundary_search"),
    ("plan", "ramp_duration", "2s"),
    ("plan", "thresholds", {"error_rate": 0.02}),
    ("proof", "binary_sha256", "another-binary"),
    ("proof", "measurement_policy", "microseconds"),
    ("proof", "request_policy", "external-pinned-https-paced-v2:changed-binding"),
    ("proof", "script_sha256", "different-request-body"),
])
def test_incompatible_workload(bucket, field, value):
    a, b = side(), side()
    (b[bucket] if bucket else b)[field] = value
    result = compare(request(), a, b)
    assert result.classification == "INCOMPATIBLE"
    assert result.findings and result.metrics["p95_ms"].absolute is None


def test_deltas_and_endpoint_evidence():
    change = delta("error_rate", "fraction", .02, .05)
    assert (change.absolute, change.relative_percent, change.percentage_points) == (.03, 150, 3)
    zero = delta("error_rate", "fraction", 0, .3)
    assert zero.relative_percent is None and zero.percentage_points == 30
    assert delta("p95_ms", "ms", 8.4, 12.1).absolute == 3.7
    assert delta("p95_ms", "ms", float("nan"), 1).baseline is None
    a, b = side(), side()
    a["metrics"]["per_endpoint"] = [dict(METRICS, endpoint="/products", method="GET")]
    b["metrics"]["per_endpoint"] = [dict(METRICS, endpoint="/products", method="GET", p95_ms=30)]
    result = compare(request(), a, b)
    assert result.endpoints[0].metrics["p95_ms"].absolute == 10
    assert result.endpoints[0].metrics["p95_ms"].finding == "REGRESSION"


def test_missing_proof():
    b = side()
    b["proof"].pop("binary_sha256")
    result = compare(request(), side(), b)
    assert result.classification == "INSUFFICIENT_EVIDENCE"
    assert any("binary_sha256" in item for item in result.missing_evidence)


def make_run(db, folder, verdict=None, completed=True):
    plan = repository.save_plan(db, FixedLoadPlan(**PLAN))
    run = repository.create_run(db, plan.id, "http://127.0.0.1:8080", str(folder))
    if completed:
        if verdict:
            repository.save_result(db, run.id, MetricsSummary(**METRICS), verdict)
        repository.mark_run_completed(db, run.id)
    else:
        repository.mark_run_execution_error(db, run.id, "failed")
    return run.id


def test_api_validation_persistence_and_immutability(client, db_session, tmp_path):
    baseline = make_run(db_session, tmp_path / "a", ResultClassification.PASS)
    candidate = make_run(db_session, tmp_path / "b", ResultClassification.FAIL)
    url = "/api/v1/comparisons"
    body = dict(baseline_run_id=baseline, candidate_run_id=candidate)
    before = client.get(f"/api/v1/runs/{candidate}/result").json()
    response = client.post(url, json=body)
    assert response.status_code == 201
    data = response.json()
    assert data["classification"] == "INSUFFICIENT_EVIDENCE"
    assert any("results.json unavailable" in item for item in data["missing_evidence"])
    assert client.get(f"{url}/{data['comparison_id']}").json() == data
    assert client.get(f"/api/v1/runs/{candidate}/result").json() == before
    assert client.post(url, json={**body, "candidate_run_id": baseline}).status_code == 422
    assert client.post(url, json={**body, "candidate_run_id": uuid4().hex}).status_code == 404
    crashed = make_run(db_session, tmp_path / "c", completed=False)
    assert client.post(url, json={**body, "candidate_run_id": crashed}).status_code == 409
    empty = make_run(db_session, tmp_path / "d")
    missing = client.post(url, json={**body, "candidate_run_id": empty}).json()
    assert any("no stored result" in item for item in missing["missing_evidence"])
