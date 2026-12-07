import hashlib
import secrets
import time

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import run_service
from app.storage.db import SessionLocal
from app.storage.models import RunApprovalRecord


@pytest.fixture()
def operator_client(monkeypatch):
    token = secrets.token_urlsafe(32)
    monkeypatch.setenv("PERF_OPERATOR_TOKEN_SHA256", hashlib.sha256(token.encode()).hexdigest())
    monkeypatch.setenv("PERF_OPERATOR_TOKEN_EXPIRES_AT", str(int(time.time()) + 60))
    with TestClient(app, base_url="http://127.0.0.1") as client:
        yield client, {"Authorization": f"Bearer {token}"}


def workload():
    return {
        "plan": {
            "objective_type": "fixed_load", "test_type": "baseline", "target_vus": 1,
            "duration": "2s", "selected_endpoints": ["/products"],
            "thresholds": {"p95_latency_ms": 1000, "error_rate": 0.01},
        },
        "target": {"base_url": "http://127.0.0.1:8080"},
    }


@pytest.mark.parametrize("path", [
    "/runs", "/campaigns", "/intents/workload-limits", "/intents/provider-configuration", "/targets/external",
    "/comparisons/00000000000000000000000000000000",
    "/analyses/00000000000000000000000000000000",
])
def test_protected_reads_reject_anonymous(operator_client, path):
    client, _ = operator_client
    assert client.get("/api/v1" + path).status_code == 401


def test_unauthenticated_and_expired_writes(operator_client, monkeypatch):
    client, headers = operator_client
    for path in ("/runs", "/runs/approvals", "/campaigns", "/targets/discover"):
        assert client.post("/api/v1" + path, json=workload()).status_code == 401
    response = client.get("/api/v1/runs", headers={"Authorization": "Bearer invalid"})
    assert response.status_code == 401
    monkeypatch.setenv("PERF_OPERATOR_TOKEN_EXPIRES_AT", "1")
    assert client.get("/api/v1/runs", headers=headers).status_code == 401


@pytest.mark.parametrize("origin", [
    "http://127.0.0.1:8089", "http://localhost:8080", "http://[::1]:8080",
    "http://192.0.2.1:8080", "https://127.0.0.1:8080", "http://127.0.0.1:8080/private",
])
def test_unenrolled_targets_never_reach_discovery(operator_client, monkeypatch, origin):
    from app.api import routes_targets

    def unexpectedly_fetched(*args, **kwargs):
        pytest.fail("Unauthorized target reached discovery")

    monkeypatch.setattr(routes_targets, "load_normalized", unexpectedly_fetched)
    client, headers = operator_client
    body = workload()
    body["target"]["base_url"] = origin
    assert client.post("/api/v1/runs/approvals", headers=headers, json=body).status_code == 422
    result = client.post("/api/v1/targets/discover", headers=headers, json=body["target"])
    assert result.json()["reachable"] is False


def test_one_approval_one_run_across_clients(operator_client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    client, headers = operator_client
    calls = []
    monkeypatch.setattr(run_service, "execute_run", lambda run_id, _: calls.append(run_id))
    monkeypatch.setattr(run_service, "validate_target_compatibility", lambda *_, **__: None)
    body = workload()
    assert client.post("/api/v1/runs", headers=headers, json=body).status_code == 409
    assert client.post("/api/v1/runs", headers=headers, json={
        **body, "approval_id": "0" * 32,
    }).status_code == 404

    approved = client.post("/api/v1/runs/approvals", headers=headers, json=body)
    assert approved.status_code == 201
    body.update(approval_id=approved.json()["approval_id"])
    changed = {**body, "plan": {**body["plan"], "target_vus": 2}}
    assert client.post("/api/v1/runs", headers=headers, json=changed).status_code == 409
    second = TestClient(app, base_url="http://127.0.0.1")
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(transport.post, "/api/v1/runs", headers=headers, json=body)
                   for transport in (client, second)]
        responses = [future.result() for future in futures]
    second.close()
    assert all(response.status_code == 201 for response in responses)
    assert [response.json()["run_id"] for response in responses] == calls * 2
    assert len(calls) == 1
    with SessionLocal() as db:
        approval = db.get(RunApprovalRecord, body["approval_id"])
        assert approval.approved_by == "local-operator"
        assert approval.run_id == calls[0]
    # The fake executor left the one run queued. Repeated cancellation is safe.
    endpoint = f"/api/v1/runs/{calls[0]}/cancel"
    assert client.post(endpoint).status_code == 401
    for _ in range(2):
        response = client.post(endpoint, headers=headers)
        assert response.status_code == 200
        assert response.json()["status"] == "CANCELLED"


def test_rejects_second_worker(operator_client):
    with pytest.raises(RuntimeError, match="Another worker owns"):
        with TestClient(app, base_url="http://127.0.0.1"):
            pass


def test_quota_rejection_preserves_approval_for_retry(operator_client, monkeypatch):
    from app.services import artifact_storage

    client, headers = operator_client
    body = workload()
    approval = client.post("/api/v1/runs/approvals", headers=headers, json=body)
    assert approval.status_code == 201
    approval_id = approval.json()["approval_id"]
    monkeypatch.setattr(artifact_storage, "MAX_BYTES", 0)
    response = client.post("/api/v1/runs", headers=headers, json={**body, "approval_id": approval_id})
    assert response.status_code == 507
    assert response.json()["detail"]["code"] == "ARTIFACT_STORAGE_UNAVAILABLE"
    with SessionLocal() as db:
        assert db.get(RunApprovalRecord, approval_id).run_id is None
    assert client.get("/api/v1/runs/artifact-storage").status_code == 401
    assert client.get("/api/v1/runs/artifact-storage", headers=headers).json()["max_bytes"] == 0


def test_concurrent_fresh_approvals_reserve_one_remaining_slot(operator_client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    from app.services import artifact_storage

    client, headers = operator_client
    body = workload()
    used = artifact_storage.storage_usage()["used_bytes"]
    monkeypatch.setattr(artifact_storage, "MAX_BYTES", used + artifact_storage.RUN_RESERVATION_BYTES)
    monkeypatch.setattr(run_service, "execute_run", lambda *_: None)
    monkeypatch.setattr(run_service, "validate_target_compatibility", lambda *_, **__: None)
    approvals = [client.post("/api/v1/runs/approvals", headers=headers, json=body).json()["approval_id"]
                 for _ in range(2)]

    # Only the parent client runs lifespan; independent transports share its worker.
    def submit(approval_id):
        transport = TestClient(app, base_url="http://127.0.0.1")
        try:
            return transport.post("/api/v1/runs", headers=headers, json={**body, "approval_id": approval_id})
        finally:
            transport.close()

    with ThreadPoolExecutor(max_workers=2) as workers:
        responses = list(workers.map(submit, approvals))
    assert sorted(response.status_code for response in responses) == [201, 507]
    run_id = next(response.json()["run_id"] for response in responses if response.status_code == 201)
    assert client.post(f"/api/v1/runs/{run_id}/cancel", headers=headers).status_code == 200


def test_artifact_authentication_and_allowlist(operator_client, monkeypatch, tmp_path):
    from app.api import routes_runs
    from app.storage import repository

    client, headers = operator_client
    monkeypatch.setattr(routes_runs, "ARTIFACTS_DIR", tmp_path)
    with SessionLocal() as db:
        plan = run_service.resolve_plan(routes_runs.RunCreateRequest.model_validate(workload()))
        stored = repository.save_plan(db, plan)
        run = repository.create_run(db, stored.id, "http://127.0.0.1:8080", str(tmp_path))
    directory = tmp_path / run.id
    directory.mkdir()
    (directory / "results.json").write_bytes(b"{}")
    (directory / "operator.txt").write_text("fixture", encoding="utf-8")
    endpoint = f"/api/v1/runs/{run.id}/artifacts/"
    assert client.get(endpoint + "results.json").status_code == 401
    assert client.get(endpoint + "operator.txt", headers=headers).status_code == 404
    response = client.get(endpoint + "results.json", headers=headers)
    assert response.content == b"{}"
    assert response.headers["Content-Disposition"] == 'attachment; filename="results.json"'
    with (directory / "results.json").open("wb") as artifact:
        artifact.truncate(8 * 1024 * 1024 + 1)
    assert client.get(endpoint + "results.json", headers=headers).status_code == 413
