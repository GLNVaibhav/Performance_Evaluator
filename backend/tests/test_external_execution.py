"""Approved k6 runs through the real gateway and a test-owned HTTPS server."""

import asyncio
import json
import os
import shutil
import socket
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient
from starlette.concurrency import run_in_threadpool
import uvicorn

from app import external_gateway
from app.schemas.test_plan import FixedLoadPlan
from app.services.external_egress import EgressPolicyError, PinnedTarget, load_pins
from app.services import external_execution
from app.services.k6_engine import engine
from app.services.k6_engine.comparison_evidence import digest


ORIGIN = "https://tls-fixture.example"
FIXTURE_PIN = "93.184.216.34"
KEY = "a" * 43


def pins(address=FIXTURE_PIN, origin=ORIGIN, expires_at=None):
    return json.dumps({origin: {"address": address, "paths": ["/", "/health", "/ready", "/redirect"],
                                "expires_at": expires_at if expires_at is not None else int(time.time()) + 3600}})


def test_expired_administrator_pin_rejects_new_gateway_requests(monkeypatch):
    from app.services import external_egress

    now = int(time.time())
    monkeypatch.setenv("PERF_EXTERNAL_PINS", pins(expires_at=now + 60))
    monkeypatch.setenv("PERF_EXTERNAL_EGRESS_KEY", KEY)
    identifier = next(iter(load_pins()))
    monkeypatch.setattr(external_egress, "time", lambda: now + 61)
    with pytest.raises(EgressPolicyError):
        load_pins()

    def no_fetch(*args):
        pytest.fail("Expired policy reached outbound transport")

    monkeypatch.setattr(external_gateway, "fetch", no_fetch)
    with TestClient(external_gateway.app) as client:
        assert client.get(f"/targets/{identifier}/health",
                          headers={"X-Perf-External-Key": KEY}).status_code == 599


def test_expired_pin_does_not_disable_other_origins(monkeypatch):
    from app.services import external_egress

    monkeypatch.setattr(external_egress, "time", lambda: 100)
    policy = json.loads(pins(expires_at=100))
    active = "https://active.example"
    policy.update(json.loads(pins(origin=active, expires_at=101)))
    monkeypatch.setenv("PERF_EXTERNAL_PINS", json.dumps(policy))
    assert [pin.origin for pin in load_pins().values()] == [active]


def test_expiry_during_tls_closes_connection_without_get(monkeypatch):
    from unittest.mock import Mock

    clock = Mock(return_value=100)
    connection = Mock()
    connection.connect.side_effect = lambda: setattr(clock, "return_value", 101)
    monkeypatch.setattr(external_gateway, "time", clock)
    monkeypatch.setattr(external_gateway, "PinnedConnection", lambda target: connection)
    target = PinnedTarget(ORIGIN, FIXTURE_PIN, frozenset({"/health"}), 101)
    with pytest.raises(EgressPolicyError, match="expired"):
        external_gateway.fetch(target, "/health")
    connection.request.assert_not_called()
    connection.close.assert_called_once()


def test_pin_expiring_during_gateway_pacing_cannot_dial(monkeypatch):
    now = int(time.time())
    target = PinnedTarget(ORIGIN, FIXTURE_PIN, frozenset({"/health"}), now + 1)
    monkeypatch.setattr(external_gateway, "time", lambda: now + 1)
    monkeypatch.setattr(external_gateway, "dial", lambda _: pytest.fail("Expired pin reached dial"))
    with pytest.raises(EgressPolicyError, match="expired"):
        external_gateway.fetch(target, "/health")


@pytest.mark.parametrize("expires_at", [None, "9999999999", True, 0])
def test_administrator_pin_requires_future_integer_expiry(monkeypatch, expires_at):
    policy = json.loads(pins())
    if expires_at is None:
        del policy[ORIGIN]["expires_at"]
    else:
        policy[ORIGIN]["expires_at"] = expires_at
    monkeypatch.setenv("PERF_EXTERNAL_PINS", json.dumps(policy))
    with pytest.raises(EgressPolicyError):
        load_pins()


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.0.0.1", "169.254.169.254", "100.100.100.200",
    "224.0.0.1", "192.0.2.1", "::ffff:127.0.0.1", "localhost",
])
def test_administrator_pin_rejects_non_public_destinations(monkeypatch, address):
    monkeypatch.setenv("PERF_EXTERNAL_PINS", pins(address))
    with pytest.raises(EgressPolicyError):
        load_pins()


@pytest.mark.parametrize("peer_matches", [True, False])
def test_pin_checks_the_numeric_peer_without_dns(monkeypatch, peer_matches):
    calls = []

    class FakeSocket:
        def settimeout(self, timeout):
            pass

        def connect(self, peer):
            calls.append(peer)

        def getpeername(self):
            return (FIXTURE_PIN if peer_matches else "127.0.0.1", 443)

        def close(self):
            calls.append("closed")

    def no_dns(*args, **kwargs):
        pytest.fail("Pinned dial attempted name resolution")

    monkeypatch.setattr(socket, "getaddrinfo", no_dns)
    monkeypatch.setattr(socket, "socket", lambda family, kind: FakeSocket())
    if peer_matches:
        external_gateway.dial(FIXTURE_PIN)
        assert calls == [(FIXTURE_PIN, 443)]
    else:
        with pytest.raises(OSError, match="Connected peer does not match"):
            external_gateway.dial(FIXTURE_PIN)
        assert calls == [(FIXTURE_PIN, 443), "closed"]


def test_gateway_refuses_unauthorized_routes_before_dial(monkeypatch):
    monkeypatch.setenv("PERF_EXTERNAL_PINS", pins())
    monkeypatch.setenv("PERF_EXTERNAL_EGRESS_KEY", KEY)
    identifier = next(iter(load_pins()))

    def no_fetch(*args):
        pytest.fail("Rejected request reached outbound transport")

    monkeypatch.setattr(external_gateway, "fetch", no_fetch)
    with TestClient(external_gateway.app) as client:
        base = f"/targets/{identifier}"
        assert client.get(base + "/health").status_code == 599
        headers = {"X-Perf-External-Key": KEY}
        for path in ("/hidden", "/health?x=2", "/%68ealth"):
            assert client.get(base + path, headers=headers).status_code == 599
        assert client.post(base + "/health", headers=headers).status_code == 405


class GatewayRequest:
    def __init__(self, identifier, *, key=KEY):
        self.headers = {"x-perf-external-key": key}
        self.scope = {"raw_path": f"/targets/{identifier}/health".encode(), "query_string": b""}
        self.disconnected = False
        self.checked = asyncio.Event()

    async def is_disconnected(self):
        self.checked.set()
        return self.disconnected


def test_gateway_paces_without_queueing_concurrent_requests(admin_policy, monkeypatch):
    start_times = []

    def upstream(*args):
        start_times.append(time.monotonic())
        return external_gateway.UpstreamResponse(503, b"controlled upstream error", 2.0, 10.0)

    async def run():
        identifier = next(iter(load_pins()))
        first = GatewayRequest(identifier)
        assert (await external_gateway.proxy(identifier, "health", first)).status_code == 503
        waiting = GatewayRequest(identifier)
        owner = asyncio.create_task(external_gateway.proxy(identifier, "health", waiting))
        await asyncio.wait_for(waiting.checked.wait(), 1)
        unauthorized = GatewayRequest(identifier, key="incorrect")
        assert (await external_gateway.proxy(identifier, "health", unauthorized)).status_code == 599
        busy = await external_gateway.proxy(identifier, "health", first)
        assert busy.status_code == 599
        assert busy.headers["X-Perf-Gateway-Outcome"] == "busy"
        assert len(start_times) == 1
        paced = await asyncio.wait_for(owner, 1)
        assert paced.status_code == 503
        timings = dict(item.split(";dur=") for item in paced.headers["Server-Timing"].split(", "))
        assert float(timings["gateway_pacing"]) > 0
        assert float(timings["upstream_connect_tls"]) == 2.0
        assert float(timings["upstream_response"]) == 10.0

    monkeypatch.setattr(external_gateway, "GATEWAY_PACING_S", 0.15)
    monkeypatch.setattr(external_gateway, "fetch", upstream)
    asyncio.run(run())
    assert start_times[1] - start_times[0] >= 0.14


def test_disconnect_while_pacing_releases_slot_without_forwarding(admin_policy, monkeypatch):
    async def run():
        identifier = next(iter(load_pins()))
        first = GatewayRequest(identifier)
        monkeypatch.setattr(external_gateway, "_last_request", time.monotonic())
        waiting = asyncio.create_task(external_gateway.proxy(identifier, "health", first))
        await asyncio.wait_for(first.checked.wait(), 1)
        first.disconnected = True
        assert (await asyncio.wait_for(waiting, 1)).status_code == 599
        assert not external_gateway._lock.locked()

    def no_fetch(*args):
        pytest.fail("A disconnected request was forwarded")

    monkeypatch.setattr(external_gateway, "fetch", no_fetch)
    asyncio.run(run())


def test_cancelled_handler_holds_slot_until_upstream_finishes(admin_policy, monkeypatch):
    entered = threading.Event()
    release = threading.Event()

    def upstream(*args):
        entered.set()
        if not release.wait(timeout=2):
            raise TimeoutError
        return external_gateway.UpstreamResponse(200, b"", 0.0, 0.0)

    async def run():
        identifier = next(iter(load_pins()))
        request = GatewayRequest(identifier)
        active = asyncio.create_task(external_gateway.proxy(identifier, "health", request))
        assert await asyncio.to_thread(entered.wait, 1)
        active.cancel()
        with pytest.raises(asyncio.CancelledError):
            await active
        assert (await external_gateway.proxy(identifier, "health", request)).status_code == 599
        release.set()
        for _ in range(40):
            if not external_gateway._lock.locked():
                return
            await asyncio.sleep(0.025)
        pytest.fail("Gateway forwarding slot was not released")

    monkeypatch.setattr(external_gateway, "fetch", upstream)
    try:
        asyncio.run(run())
    finally:
        release.set()


def test_upstream_timeout_returns_gateway_error_and_releases_slot(admin_policy, monkeypatch):
    def upstream(*args):
        raise TimeoutError("private upstream detail")

    async def run():
        identifier = next(iter(load_pins()))
        response = await external_gateway.proxy(identifier, "health", GatewayRequest(identifier))
        assert response.status_code == 599
        assert response.body == b""
        assert not external_gateway._lock.locked()

    monkeypatch.setattr(external_gateway, "fetch", upstream)
    asyncio.run(run())


@pytest.fixture
def fixture_behavior():
    return {"delay": 0, "status": 200, "active": 0, "peak": 0, "observations": []}


@pytest.fixture
def fixture_origin(request):
    return getattr(request, "param", ORIGIN)


@pytest.fixture
def https_target(tmp_path, monkeypatch, fixture_behavior, fixture_origin):
    openssl = os.getenv("PERF_TEST_OPENSSL") or shutil.which("openssl")
    if openssl is None:
        pytest.skip("OpenSSL is needed to create an ephemeral fixture certificate")
    cert = tmp_path / "tls.crt"
    key = tmp_path / "tls.key"
    host = fixture_origin.removeprefix("https://")
    subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", f"/CN={host}", "-addext", f"subjectAltName=DNS:{host}",
                    "-keyout", str(key), "-out", str(cert)],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=15)
    seen = []
    measurement_lock = threading.Lock()

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            started = time.perf_counter()
            with measurement_lock:
                seen.append((self.path, self.headers.get("X-Perf-External-Key"), self.headers.get("Host")))
                fixture_behavior["active"] += 1
                active = fixture_behavior["active"]
                fixture_behavior["peak"] = max(fixture_behavior["peak"], active)
            saturated = active > fixture_behavior.get("capacity", float("inf"))
            status = 503 if saturated else 302 if self.path == "/redirect" else fixture_behavior["status"]
            try:
                if (barrier := fixture_behavior.get("arrival_barrier")) is not None:
                    barrier.wait(timeout=3)
                if fixture_behavior["delay"]:
                    time.sleep(fixture_behavior["delay"])
                self.send_response(status)
                if self.path == "/redirect":
                    self.send_header("Location", "https://outside.example/never")
                self.send_header("Server-Timing", "upstream_response;dur=99999.000")
                self.send_header("Content-Length", "0")
                self.end_headers()
                with measurement_lock:
                    fixture_behavior["observations"].append({
                        "arrived_s": started, "active": active, "processing_s": time.perf_counter() - started,
                        "status": status, "saturated": saturated,
                    })
            finally:
                with measurement_lock:
                    fixture_behavior["active"] -= 1

        def log_message(self, *_):
            pass

    upstream = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    upstream.socket = tls.wrap_socket(upstream.socket, server_side=True)
    fixture_behavior["loopback_port"] = upstream.server_port
    worker = threading.Thread(target=upstream.serve_forever, daemon=True)
    worker.start()

    def route_test_pin(address):
        assert address == FIXTURE_PIN
        return socket.create_connection(upstream.server_address, timeout=2)

    real_connection = external_gateway.PinnedConnection
    monkeypatch.setattr(external_gateway, "dial", route_test_pin)
    with pytest.raises(ssl.SSLCertVerificationError):
        external_gateway.fetch(next(iter(load_pins().values())), "/health")

    def trust_test_certificate(target):
        conn = real_connection(target)
        conn._context = ssl.create_default_context(cafile=str(cert))
        return conn

    monkeypatch.setattr(external_gateway, "PinnedConnection", trust_test_certificate)
    try:
        wrong_host = PinnedTarget("https://other-fixture.example", FIXTURE_PIN,
                                  frozenset({"/health"}), int(time.time()) + 3600)
        with pytest.raises(ssl.SSLCertVerificationError, match="[Hh]ostname mismatch"):
            external_gateway.fetch(wrong_host, "/health")
        assert not seen
        yield seen
    finally:
        upstream.shutdown()
        upstream.server_close()
        worker.join(timeout=5)


@pytest.fixture
def admin_policy(monkeypatch, fixture_origin):
    monkeypatch.setenv("PERF_EXTERNAL_PINS", pins(origin=fixture_origin))
    monkeypatch.setenv("PERF_EXTERNAL_EGRESS_KEY", KEY)
    monkeypatch.setenv("PERF_EXTERNAL_GATEWAY_URL", "http://127.0.0.1:8090")
    monkeypatch.setattr(external_gateway, "_last_request", float("-inf"))


def test_real_approved_k6_baseline_is_persisted_through_gateway(
    client, admin_policy, https_target, fixture_behavior, monkeypatch,
):
    k6 = shutil.which(os.getenv("K6_BINARY", "k6"))
    if k6 is None:
        pytest.skip("Set K6_BINARY to run the real external gateway fixture")
    monkeypatch.setattr(engine, "K6_BINARY", k6)
    monkeypatch.setenv("K6_OUT", "not-a-real-k6-output")
    with socket.socket() as port:
        port.bind(("127.0.0.1", 8090))
    server = uvicorn.Server(uvicorn.Config(external_gateway.app, host="127.0.0.1", port=8090,
                                           log_level="warning", lifespan="off"))
    gateway = threading.Thread(target=server.run, daemon=True)
    gateway.start()
    try:
        for _ in range(40):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started
        response = client.post("/api/v1/targets/external", json={
            "name": "TLS fixture", "origin": ORIGIN, "authorization_attested": True,
            "authorization_reference": "Local integration fixture", "get_paths": ["/health", "/ready", "/redirect"],
        })
        assert response.status_code == 201
        row = response.json()
        assert row["execution_enabled"]
        base = f"/api/v1/targets/external/{row['id']}"
        preview = client.post(base + "/preview", json={
            "test_type": "baseline", "load_profile": {"concurrent_users": 1},
            "duration": "3s", "success_criteria": {"p95_latency_ms": 250, "error_rate": 0.01},
            "target_scope": {
                "endpoints": ["/health", "/ready"], "endpoint_weights": {"/health": 3, "/ready": 1},
            },
        }).json()
        assert preview["execution_enabled"]
        workload = {"target": {"base_url": ORIGIN}, "plan": preview["compilation"]["test_plan"]}
        approval = client.post("/api/v1/runs/approvals", json=workload)
        assert approval.status_code == 201
        assert not https_target
        stale = approval.json()["approval_id"]
        assert client.post(base + "/state", json={"enabled": False}).status_code == 200
        assert client.post(base + "/state", json={"enabled": True}).status_code == 200
        assert client.post("/api/v1/runs", json={**workload, "approval_id": stale}).status_code == 409
        approval = client.post("/api/v1/runs/approvals", json=workload).json()["approval_id"]
        run = client.post("/api/v1/runs", json={**workload, "approval_id": approval})
        assert run.status_code == 201
        run_id = run.json()["run_id"]
        persisted = client.get(f"/api/v1/runs/{run_id}/result")
        assert persisted.status_code == 200, client.get(f"/api/v1/runs/{run_id}").json()
        result = persisted.json()
        assert result["target_base_url"] == ORIGIN
        assert 1 <= result["metrics"]["total_requests"] <= 4
        assert len(https_target) == result["metrics"]["total_requests"]
        assert result["metrics"]["status_codes"] == {"200": len(https_target)}
        assert all(path in {"/health", "/ready"} and credential is None and host == "tls-fixture.example"
                   for path, credential, host in https_target)
        assert result["plan"]["endpoint_weights"] == {"/health": 3, "/ready": 1}
        artifacts = Path(result["artifacts"]["results_json_path"])
        raw = json.loads(artifacts.read_text(encoding="utf-8"))
        per_phase = raw["metrics"]
        assert 0 <= per_phase["gateway_pacing_ms"]["max"] <= 1100
        assert 0 < per_phase["upstream_connect_tls_ms"]["max"] < 2000
        assert 0 <= per_phase["upstream_response_ms"]["max"] < 3000
        assert fixture_behavior["peak"] == 1
        evidence = json.loads(artifacts.with_name("comparison-evidence.json").read_text(encoding="utf-8"))
        assert evidence["summary_sha256"] == digest(artifacts)
        assert evidence["request_policy"].startswith("external-pinned-https-paced-v4:")
        assert evidence["request_config_verified"]
        assert result["gateway_measurements"] == {
            "policy": "external-pinned-https-paced-v4",
            "pacing_p95_ms": per_phase["gateway_pacing_ms"]["p(95)"],
            "connect_tls_p95_ms": per_phase["upstream_connect_tls_ms"]["p(95)"],
            "upstream_response_p95_ms": per_phase["upstream_response_ms"]["p(95)"],
        }
        assert client.post("/api/v1/runs", json={**workload, "approval_id": approval}).json()["run_id"] == run_id

        def repeat_and_compare(experiment):
            # k6's hard duration can end during a request. Allow that bounded
            # operation and its cooldown to finish before the next experiment.
            idle_deadline = time.monotonic() + 5
            while (external_gateway._lock.locked()
                   or time.monotonic() < external_gateway._last_request + external_gateway.GATEWAY_PACING_S):
                assert time.monotonic() < idle_deadline, "Gateway did not go idle between experiments"
                time.sleep(0.025)
            repeat_approval = client.post("/api/v1/runs/approvals", json=experiment).json()["approval_id"]
            repeat = client.post("/api/v1/runs", json={**experiment, "approval_id": repeat_approval})
            assert repeat.status_code == 201
            repeat_id = repeat.json()["run_id"]
            replay = client.get(f"/api/v1/runs/{repeat_id}/result")
            assert replay.status_code == 200, client.get(f"/api/v1/runs/{repeat_id}").json()
            comparison = client.post("/api/v1/comparisons", json={
                "baseline_run_id": run_id, "candidate_run_id": repeat_id,
            })
            assert comparison.status_code == 201
            return replay.json(), comparison.json()

        repeat, comparison = repeat_and_compare(workload)
        assert repeat["threshold_status"] == "PASS"
        assert comparison["compatibility"] == "COMPATIBLE", comparison["findings"]
        fixture_behavior.update(delay=0.4)
        degraded, comparison = repeat_and_compare(workload)
        assert degraded["threshold_status"] == "FAIL"
        assert degraded["metrics"]["p95_ms"] >= 400
        assert comparison["compatibility"] == "COMPATIBLE", comparison["findings"]
        fixture_behavior.update(delay=0, status=503)
        errors, comparison = repeat_and_compare(workload)
        assert errors["threshold_status"] == "FAIL"
        assert errors["metrics"]["error_rate"] == 1.0
        assert errors["metrics"]["status_codes"] == {"503": errors["metrics"]["total_requests"]}
        assert comparison["compatibility"] == "COMPATIBLE", comparison["findings"]
        fixture_behavior.update(status=200)
        _, comparison = repeat_and_compare({**workload, "plan": {**workload["plan"], "duration": "2s"}})
        assert comparison["compatibility"] == "INCOMPATIBLE", comparison["findings"]
        request_count = len(https_target)
        monkeypatch.setattr(external_gateway, "_last_request", float("-inf"))
        check = client.post(base + "/check", json={"path": "/redirect"})
        assert check.json() == {"path": "/redirect", "observed_status": 302, "endpoints": []}
        assert https_target[-1][0] == "/redirect"
        assert len(https_target) == request_count + 1
        assert client.post(base + "/check", json={"path": "/never"}).status_code == 422
        artifacts.write_bytes(artifacts.read_bytes() + b" ")
        tampered = client.get(f"/api/v1/runs/{run_id}/result").json()
        assert tampered["gateway_measurements"] is None
        assert tampered["metrics"] == result["metrics"]
    finally:
        server.should_exit = True
        gateway.join(timeout=10)


def test_real_k6_loopback_capacity_fixture(tmp_path, admin_policy, https_target, fixture_behavior):
    k6 = shutil.which(os.getenv("K6_BINARY", "k6"))
    if k6 is None:
        pytest.skip("Set K6_BINARY to run the isolated capacity fixture")
    raw = tmp_path / "capacity-results.json"
    script = tmp_path / "capacity-fixture.js"
    fixture_behavior.update(capacity=1, arrival_barrier=threading.Barrier(2))
    # No configurable host, URL or load. The only destination is this
    # test-owned loopback HTTPS server with an ephemeral certificate.
    script.write_text(f"""
import http from 'k6/http';
import {{ check }} from 'k6';
export const options = {{
    insecureSkipTLSVerify: true,
    scenarios: {{ fixture: {{ executor: 'per-vu-iterations', vus: 2, iterations: 1, maxDuration: '6s' }} }}
}};
export default function () {{
    const response = http.get('https://127.0.0.1:{fixture_behavior["loopback_port"]}/health',
                              {{ redirects: 0, timeout: '4s' }});
    check(response, {{ ['status_' + response.status]: () => true }});
}}
""", encoding="utf-8")
    isolated_env = {key: value for key, value in os.environ.items()
                    if key.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH"}}
    subprocess.run([k6, "run", "--address", "127.0.0.1:0", "--summary-export", str(raw), str(script)],
                   env=isolated_env, capture_output=True, check=True, timeout=15)
    summary = json.loads(raw.read_text(encoding="utf-8"))
    observations = fixture_behavior["observations"]
    assert fixture_behavior["peak"] == 2
    assert fixture_behavior["active"] == 0
    assert len(https_target) == summary["metrics"]["http_reqs"]["count"] == 2
    assert summary["metrics"]["http_req_failed"]["value"] == 0.5
    assert sorted(item["status"] for item in observations) == [200, 503]
    assert sum(item["saturated"] for item in observations) == 1
    assert max(item["arrived_s"] for item in observations) <= min(
        item["arrived_s"] + item["processing_s"] for item in observations
    )
    (tmp_path / "fixture-observations.json").write_text(json.dumps({
        "peak_upstream_requests": fixture_behavior["peak"], "observations": observations,
    }, indent=2), encoding="utf-8")


@pytest.mark.parametrize("fixture_origin", ["https://capacity-fixture.example"], indirect=True)
def test_approved_k6_overlap_through_fixture_gateway(
    client, admin_policy, https_target, fixture_behavior, fixture_origin, monkeypatch, tmp_path,
):
    k6 = shutil.which(os.getenv("K6_BINARY", "k6"))
    if k6 is None:
        pytest.skip("Set K6_BINARY to run the isolated gateway fixture")
    monkeypatch.setattr(engine, "K6_BINARY", k6)
    fixture_behavior.update(capacity=1, arrival_barrier=threading.Barrier(2))
    pin = next(iter(load_pins().values()))
    assert pin.origin == fixture_origin and pin.address == FIXTURE_PIN
    plan = FixedLoadPlan(test_type="baseline", duration="1s", target_vus=2,
                         selected_endpoints=["/health"], thresholds={"p95_latency_ms": 1000, "error_rate": 0})

    # This exact test plan and private gateway exist only in pytest. The
    # production policy has no switch for raising the external limits.
    def validate_fixture(draft, approved, *, campaign=False):
        if campaign or draft.origin != fixture_origin or draft.get_paths != ["/health"] or approved != plan:
            raise EgressPolicyError("Plan is outside the isolated fixture policy")

    monkeypatch.setattr(external_execution, "validate_preview", validate_fixture)
    monkeypatch.setattr(engine, "GATEWAY_MEASUREMENT_POLICY", "isolated-capacity-fixture-v1")
    fixture_app = FastAPI()
    dispatch_lock = asyncio.Lock()
    starts = []
    active = in_flight = peak = 0
    interval = 0.1

    def release(worker):
        nonlocal active, in_flight
        active -= 1
        in_flight -= 1
        if not worker.cancelled():
            worker.exception()

    @fixture_app.get("/targets/{identifier}/{path:path}")
    async def forward(identifier: str, path: str, request: Request):
        nonlocal active, in_flight, peak
        try:
            target, exact_path = external_gateway.authorize_get(identifier, path, request)
        except EgressPolicyError:
            return Response(status_code=599)
        if target != pin or exact_path != "/health":
            return Response(status_code=599)
        if len(starts) >= 2:
            return Response(status_code=599, headers={"X-Perf-Gateway-Outcome": "budget"})
        if active >= 2:
            return Response(status_code=599, headers={"X-Perf-Gateway-Outcome": "busy"})
        active += 1
        worker = None
        accepted_at = time.perf_counter()
        try:
            async with dispatch_lock:
                if len(starts) == 2:
                    return Response(status_code=599)
                if starts:
                    while (remaining := starts[-1] + interval - time.perf_counter()) > 0:
                        await asyncio.sleep(remaining)
                    if time.perf_counter() - starts[0] >= 1:
                        return Response(status_code=599)
                if await request.is_disconnected():
                    return Response(status_code=599)
                dispatched_at = time.perf_counter()
                starts.append(dispatched_at)
                in_flight += 1
                peak = max(peak, in_flight)
                worker = asyncio.create_task(run_in_threadpool(external_gateway.fetch, target, exact_path))
                worker.add_done_callback(release)
            upstream = await asyncio.shield(worker)
            return external_gateway.upstream_response(upstream, (dispatched_at - accepted_at) * 1000)
        finally:
            if worker is None:
                active -= 1

    listener = socket.socket()
    listener.bind(("127.0.0.1", 8090))
    listener.listen()
    server = uvicorn.Server(uvicorn.Config(fixture_app, log_level="warning", lifespan="off"))
    gateway = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    gateway.start()
    try:
        for _ in range(40):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started
        assert client.post("/api/v1/targets/external", json={
            "name": "Concurrent TLS fixture", "origin": fixture_origin, "authorization_attested": True,
            "authorization_reference": "Local fixture only", "get_paths": ["/health"],
        }).status_code == 201
        request = {"target": {"base_url": fixture_origin}, "plan": plan.model_dump(mode="json")}
        approval = client.post("/api/v1/runs/approvals", json=request)
        assert approval.status_code == 201, approval.json()
        approval_id = approval.json()["approval_id"]
        assert not https_target
        changed = {**request, "plan": {**request["plan"], "duration": "2s"}}
        assert client.post("/api/v1/runs/approvals", json=changed).status_code == 422
        run = client.post("/api/v1/runs", json={**request, "approval_id": approval_id})
        assert run.status_code == 201, run.json()
        run_id = run.json()["run_id"]
        result = client.get(f"/api/v1/runs/{run_id}/result")
        assert result.status_code == 200, client.get(f"/api/v1/runs/{run_id}").json()
        data = result.json()
        assert data["metrics"]["total_requests"] == len(https_target) == 2
        assert data["metrics"]["status_codes"] == {"200": 1, "503": 1}
        assert data["threshold_status"] == "FAIL"
        replay = client.post("/api/v1/runs", json={**request, "approval_id": approval_id})
        assert replay.status_code == 201 and replay.json()["run_id"] == run_id
        assert all(credential is None and host == pin.origin.removeprefix("https://")
                   for _, credential, host in https_target)
        assert fixture_behavior["peak"] == peak == 2 and active == fixture_behavior["active"] == 0
        assert interval <= starts[1] - starts[0] < 1
        with httpx.Client(base_url="http://127.0.0.1:8090", trust_env=False) as gateway_client:
            base = f"/targets/{pin.identifier}"
            assert gateway_client.get(base + "/health").status_code == 599
            header = {"X-Perf-External-Key": KEY}
            assert gateway_client.get(base + "/ready", headers=header).status_code == 599
            assert gateway_client.get(base + "/health?x=1", headers=header).status_code == 599
            assert gateway_client.get("/targets/invalid/health", headers=header).status_code == 599
            excess = gateway_client.get(base + "/health", headers=header)
            assert excess.status_code == 599 and excess.headers["X-Perf-Gateway-Outcome"] == "budget"
        assert len(https_target) == 2
        raw = Path(data["artifacts"]["results_json_path"])
        proof = json.loads(raw.with_name("comparison-evidence.json").read_text(encoding="utf-8"))
        assert proof["summary_sha256"] == digest(raw)
        (tmp_path / "gateway-capacity-evidence.json").write_text(json.dumps({
            "run_id": run_id, "approved_vus": plan.target_vus, "approved_fixture_slots": 2,
            "gateway_peak": peak, "fixture_peak": fixture_behavior["peak"],
            "gateway_start_gap_s": starts[1] - starts[0], "gateway_budget_rejections": 1,
            "threshold_status": data["threshold_status"], "metrics": data["metrics"],
            "fixture_observations": fixture_behavior["observations"], "raw_sha256": proof["summary_sha256"],
        }, indent=2), encoding="utf-8")
    finally:
        server.should_exit = True
        gateway.join(timeout=10)
        listener.close()
