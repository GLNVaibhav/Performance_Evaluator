"""Approved k6 runs through the real gateway and a test-owned HTTPS server."""

import json
import os
import shutil
import socket
import ssl
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
import uvicorn

from app import external_gateway
from app.services.external_egress import EgressPolicyError, load_pins
from app.services.k6_engine import engine
from app.services.k6_engine.comparison_evidence import digest


ORIGIN = "https://tls-fixture.example"
FIXTURE_PIN = "93.184.216.34"
KEY = "a" * 43


def pins(address=FIXTURE_PIN):
    return json.dumps({ORIGIN: {"address": address, "paths": ["/", "/health", "/redirect"]}})


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.0.0.1", "169.254.169.254", "100.100.100.200",
    "224.0.0.1", "192.0.2.1", "::ffff:127.0.0.1", "localhost",
])
def test_administrator_pin_rejects_non_public_destinations(monkeypatch, address):
    monkeypatch.setenv("PERF_EXTERNAL_PINS", pins(address))
    with pytest.raises(EgressPolicyError):
        load_pins()


def test_pin_dials_the_numeric_peer_without_dns(monkeypatch):
    calls = []

    class FakeSocket:
        def settimeout(self, timeout):
            pass

        def connect(self, peer):
            calls.append(peer)

        def getpeername(self):
            return (FIXTURE_PIN, 443)

    def no_dns(*args, **kwargs):
        pytest.fail("Pinned dial attempted name resolution")

    monkeypatch.setattr(socket, "getaddrinfo", no_dns)
    monkeypatch.setattr(socket, "socket", lambda family, kind: FakeSocket())
    external_gateway.dial(FIXTURE_PIN)
    assert calls == [(FIXTURE_PIN, 443)]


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


@pytest.fixture
def https_target(tmp_path, monkeypatch):
    openssl = os.getenv("PERF_TEST_OPENSSL") or shutil.which("openssl")
    if openssl is None:
        pytest.skip("OpenSSL is needed to create an ephemeral fixture certificate")
    cert = tmp_path / "tls.crt"
    key = tmp_path / "tls.key"
    subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=tls-fixture.example", "-addext", "subjectAltName=DNS:tls-fixture.example",
                    "-keyout", str(key), "-out", str(cert)],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=15)
    seen = []

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("X-Perf-External-Key"), self.headers.get("Host")))
            self.send_response(302 if self.path == "/redirect" else 200)
            if self.path == "/redirect":
                self.send_header("Location", "https://outside.example/never")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_):
            pass

    upstream = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    upstream.socket = tls.wrap_socket(upstream.socket, server_side=True)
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
        yield seen
    finally:
        upstream.shutdown()
        upstream.server_close()
        worker.join(timeout=5)


@pytest.fixture
def admin_policy(monkeypatch):
    monkeypatch.setenv("PERF_EXTERNAL_PINS", pins())
    monkeypatch.setenv("PERF_EXTERNAL_EGRESS_KEY", KEY)
    monkeypatch.setenv("PERF_EXTERNAL_GATEWAY_URL", "http://127.0.0.1:8090")
    monkeypatch.setattr(external_gateway, "_last_request", float("-inf"))


def test_real_approved_k6_baseline_is_persisted_through_gateway(client, admin_policy, https_target, monkeypatch):
    k6 = shutil.which(os.getenv("K6_BINARY", "k6"))
    if k6 is None:
        pytest.skip("Set K6_BINARY to run the real external gateway fixture")
    monkeypatch.setattr(engine, "K6_BINARY", k6)
    with socket.socket() as port:
        port.bind(("127.0.0.1", 8090))
    server = uvicorn.Server(uvicorn.Config(external_gateway.app, host="127.0.0.1", port=8090,
                                           log_level="warning", lifespan="off"))
    gateway = threading.Thread(target=server.run, daemon=True)
    gateway.start()
    try:
        import time
        for _ in range(40):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started
        response = client.post("/api/v1/targets/external", json={
            "name": "TLS fixture", "origin": ORIGIN, "authorization_attested": True,
            "authorization_reference": "Local integration fixture", "get_paths": ["/health", "/redirect"],
        })
        assert response.status_code == 201
        row = response.json()
        assert row["execution_enabled"]
        base = f"/api/v1/targets/external/{row['id']}"
        preview = client.post(base + "/preview", json={
            "test_type": "baseline", "load_profile": {"concurrent_users": 1},
            "duration": "3s", "target_scope": {"endpoints": ["/health"]},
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
        assert all(item == ("/health", None, "tls-fixture.example") for item in https_target)
        artifacts = Path(result["artifacts"]["results_json_path"])
        evidence = json.loads(artifacts.with_name("comparison-evidence.json").read_text(encoding="utf-8"))
        assert evidence["summary_sha256"] == digest(artifacts)
        assert evidence["request_policy"].startswith("external-pinned-https-v1:")
        assert client.post("/api/v1/runs", json={**workload, "approval_id": approval}).json()["run_id"] == run_id
        monkeypatch.setattr(external_gateway, "_last_request", float("-inf"))
        check = client.post(base + "/check", json={"path": "/redirect"})
        assert check.json() == {"path": "/redirect", "observed_status": 302, "endpoints": []}
        assert https_target[-1][0] == "/redirect"
        assert len(https_target) == result["metrics"]["total_requests"] + 1
        assert client.post(base + "/check", json={"path": "/never"}).status_code == 422
    finally:
        server.should_exit = True
        gateway.join(timeout=10)
