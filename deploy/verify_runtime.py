#!/usr/bin/env python3
"""Exercise the containerized local product using public HTTP APIs only.

Run after `docker compose up --build --wait`. Every load target is the
authorized local demo at 127.0.0.1:8080. No provider credentials are used.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import math
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API = os.environ.get("PERF_API_URL", "http://127.0.0.1:5173/api/v1")
TOKEN = os.environ.get("PERF_OPERATOR_TOKEN", "")
TARGET = "http://127.0.0.1:8080"
ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "deploy" / "runtime-verification.json"


def request(method: str, url: str, body=None, token: str | None = TOKEN):
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=15) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else None, raw
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            data = json.loads(raw) if raw else None
        except ValueError:
            data = None
        return exc.code, data, raw
    except urllib.error.URLError as exc:
        raise RuntimeError(f"{method} {url} transport failed: {exc}") from exc


def require(condition: bool, message: str):
    if not condition:
        raise RuntimeError(message)


def wait_for_http(url: str, *, timeout: float = 45.0):
    deadline = time.monotonic() + timeout
    last_error = "no response"
    while time.monotonic() < deadline:
        try:
            status, _, _ = request("GET", url, token=None)
            if status == 200:
                return
            last_error = f"HTTP {status}"
        except RuntimeError as exc:
            last_error = str(exc)
        time.sleep(0.5)
    raise RuntimeError(f"published endpoint did not become ready: {url}: {last_error}")


def docker_compose(*args: str, check=True):
    result = subprocess.run(["docker", "compose", *args], cwd=ROOT, capture_output=True, text=True)
    if check and result.returncode:
        raise RuntimeError(f"docker compose {' '.join(args)} failed ({result.returncode}): {result.stderr[-2000:]}")
    return result


def poll_run(run_id: str, timeout=90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, data, _ = request("GET", f"{API}/runs/{run_id}")
        require(status == 200, f"run status retrieval failed: HTTP {status}")
        if data["status"] in {"COMPLETED", "EXECUTION_ERROR", "CANCELLED"}:
            return data
        time.sleep(0.25)
    raise RuntimeError(f"run {run_id} did not finish within {timeout}s")


def make_run(plan: dict, *, exercise_duplicate=False):
    payload = {"plan": plan, "target": {"base_url": TARGET}}
    status, approved, _ = request("POST", f"{API}/runs/approvals", payload)
    require(status == 201, f"server-side approval failed: HTTP {status}")
    approved_payload = {**payload, "approval_id": approved["approval_id"]}
    mismatch = {**approved_payload, "target": {"base_url": "http://example.com:8080"}}
    mismatch_status, _, _ = request("POST", f"{API}/runs", mismatch)
    require(mismatch_status in {409, 422}, "approval was not bound to its exact target")
    if exercise_duplicate:
        def submit(_):
            return request("POST", f"{API}/runs", approved_payload)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(submit, range(2)))
        require(all(item[0] == 201 for item in responses), "concurrent duplicate submission was rejected")
        ids = {item[1]["run_id"] for item in responses}
        require(len(ids) == 1, "duplicate clients created distinct execution identifiers")
        return next(iter(ids))
    status, created, _ = request("POST", f"{API}/runs", approved_payload)
    require(status == 201, f"approved run submission failed: HTTP {status}")
    replay_status, replay, _ = request("POST", f"{API}/runs", approved_payload)
    require(replay_status == 201 and replay["run_id"] == created["run_id"], "approval replay was not idempotent")
    return created["run_id"]


def run_experiment(plan: dict, mode: str, *, duplicate=False):
    encoded_mode = json.dumps(json.dumps({"mode": mode}))
    code = (
        "import urllib.request; d=" + encoded_mode + "; "
        "r=urllib.request.Request('http://127.0.0.1:8080/demo/mode', "
        "data=d.encode(),headers={'Content-Type':'application/json'},method='POST'); "
        "print(urllib.request.urlopen(r,timeout=5).status)"
    )
    selected = docker_compose("exec", "-T", "demo", "python", "-c", code)
    require(selected.stdout.strip().endswith("200"), f"failed to select controlled demo mode {mode}")
    run_id = make_run(plan, exercise_duplicate=duplicate)
    final = poll_run(run_id)
    require(final["status"] == "COMPLETED", f"real k6 run {run_id} failed: {final}")
    status, result, _ = request("GET", f"{API}/runs/{run_id}/result")
    require(status == 200 and result["metrics"]["total_requests"] > 0, "canonical run result is missing")
    status, raw, raw_bytes = request("GET", f"{API}/runs/{run_id}/artifacts/results.json")
    require(status == 200, "raw k6 summary artifact is unavailable")
    summary = json.loads(raw_bytes)
    raw_metrics = summary.get("metrics", {})
    canonical = result["metrics"]
    require(math.isclose(raw_metrics["http_req_duration"]["p(95)"], canonical["p95_ms"], rel_tol=1e-9, abs_tol=1e-9),
            "API p95 differs from raw k6 summary")
    require(raw_metrics["http_reqs"]["count"] == canonical["total_requests"],
            "API request count differs from raw k6 summary")
    return {"run_id": run_id, "result": result, "raw_sha256": hashlib.sha256(raw_bytes).hexdigest()}


def verify_docker_controls():
    controls = {}
    expected = {
        "demo": (10002, 512 * 1024 * 1024, 500_000_000, 96),
        "backend": (10001, 1536 * 1024 * 1024, 1_500_000_000, 128),
        "frontend": (101, 128 * 1024 * 1024, 250_000_000, 64),
    }
    for service in ("demo", "backend", "frontend"):
        cid = docker_compose("ps", "-q", service).stdout.strip()
        require(bool(cid), f"container is missing: {service}")
        inspected = subprocess.run(["docker", "inspect", cid], capture_output=True, text=True, check=True)
        data = json.loads(inspected.stdout)[0]
        host = data["HostConfig"]
        require(host.get("ReadonlyRootfs") is True, f"{service} root filesystem is writable")
        require("ALL" in (host.get("CapDrop") or []), f"{service} did not drop all Linux capabilities")
        require(host.get("SecurityOpt") and any("no-new-privileges" in value for value in host["SecurityOpt"]),
                f"{service} no-new-privileges is not set")
        user_id, memory, cpus, pids = expected[service]
        require(data["Config"].get("User", "").startswith(str(user_id) + ":"),
                f"{service} is not configured for its expected non-root UID")
        require((host.get("Memory"), host.get("NanoCpus"), host.get("PidsLimit")) == (memory, cpus, pids),
                f"{service} resource restrictions differ from the reviewed Compose limits")
        controls[service] = {"user": data["Config"].get("User"), "memory_bytes": host["Memory"],
                             "nano_cpus": host["NanoCpus"], "pids_limit": host["PidsLimit"],
                             "read_only_rootfs": True, "cap_drop": host["CapDrop"]}
    demo_id = docker_compose("ps", "-q", "demo").stdout.strip()
    inspect_demo = json.loads(subprocess.run(["docker", "inspect", demo_id], capture_output=True,
                                             text=True, check=True).stdout)[0]
    names = list(inspect_demo["NetworkSettings"]["Networks"])
    require(len(names) == 1, "execution namespace must only join one bridge")
    network = json.loads(subprocess.run(["docker", "network", "inspect", names[0]], capture_output=True,
                                        text=True, check=True).stdout)[0]
    require(network.get("Internal") is True, "execution bridge is not marked internal")
    cleanup = docker_compose("exec", "-T", "backend", "python", "-m", "scripts.verify_process_tree_cleanup")
    egress = docker_compose("exec", "-T", "backend", "python", "-c",
                            "import socket,sys; s=socket.socket(); s.settimeout(2); "
                            "rc=s.connect_ex(('1.1.1.1',443)); print('connect_ex',rc); "
                            "sys.exit(1 if rc == 0 else 0)")
    require(not (inspect_demo["HostConfig"].get("PortBindings") or {}),
            "demo/backend service ports must not be published directly")
    port_bindings = {"frontend": {}}
    front_id = docker_compose("ps", "-q", "frontend").stdout.strip()
    front = json.loads(subprocess.run(["docker", "inspect", front_id], capture_output=True, text=True, check=True).stdout)[0]
    declared_ports = front["HostConfig"].get("PortBindings") or {}
    require(set(declared_ports) == {"8080/tcp"} and
            declared_ports["8080/tcp"][0].get("HostIp") == "127.0.0.1",
            "the frontend must be the only published service and bind to IPv4 loopback")
    port_bindings["frontend"] = {key: (value or [{}])[0].get("HostIp") for key, value in front["NetworkSettings"]["Ports"].items()}
    require(port_bindings["frontend"].get("8080/tcp") == "127.0.0.1",
            "frontend ingress is not bound to IPv4 loopback")
    for port in (8000, 8080):
        probe = socket.socket()
        probe.settimeout(1)
        try:
            probe.connect(("127.0.0.1", port))
        except OSError:
            pass
        else:
            raise RuntimeError(f"backend/demo host port {port} is unexpectedly reachable")
        finally:
            probe.close()
    front_network_names = list(front["NetworkSettings"]["Networks"])
    front_networks = [json.loads(subprocess.run(["docker", "network", "inspect", name], capture_output=True,
                                                 text=True, check=True).stdout)[0]
                      for name in front_network_names]
    require(any(item.get("Internal") is True for item in front_networks) and
            any(item.get("Internal") is False for item in front_networks),
            "frontend must connect the private backplane to loopback ingress")
    return {"services": controls, "network_internal": True,
            "external_egress_denied": True, "process_group_cleanup": True,
            "host_port_bindings": port_bindings,
            "backend_demo_host_ports_unpublished": True,
            "front_end_only_ingress": True,
            "backend_demo_network_internal": True}


def restart_and_restore(run_ids: list[str], campaign_id: str, comparison_id: str, analysis_id: str):
    before = {}
    for run_id in run_ids:
        status, artifact, body = request("GET", f"{API}/runs/{run_id}/artifacts/results.json")
        require(status == 200, "artifact unavailable before restart")
        before[run_id] = hashlib.sha256(body).hexdigest()
    docker_compose("restart", "backend")
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            status, _, _ = request("GET", f"{API}/health", token=None)
            if status == 200:
                break
        except OSError:
            pass
        time.sleep(1)
    else:
        raise RuntimeError("backend health did not recover after container restart")
    for run_id in run_ids:
        status, _, body = request("GET", f"{API}/runs/{run_id}/artifacts/results.json")
        require(status == 200 and hashlib.sha256(body).hexdigest() == before[run_id],
                "artifact bytes changed or were unavailable after restart")
        status, result, _ = request("GET", f"{API}/runs/{run_id}/result")
        require(status == 200, "historical result was unavailable after restart")
    status, campaign, _ = request("GET", f"{API}/campaigns/{campaign_id}")
    require(status == 200, "campaign history was unavailable after restart")
    status, comparison, _ = request("GET", f"{API}/comparisons/{comparison_id}")
    require(status == 200, "comparison history was unavailable after restart")
    status, analysis, _ = request("GET", f"{API}/analyses/{analysis_id}")
    require(status == 200 and analysis["mode"] == "deterministic", "analysis history was unavailable after restart")
    status, _, _ = request("GET", f"{API}/runs?limit=100")
    require(status == 200, "run history listing was unavailable after restart")

    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    snapshot = f"/backups/runtime-{stamp}"
    docker_compose("stop", "backend")
    docker_compose("run", "--rm", "--no-deps", "--entrypoint", "python", "backend",
                   "scripts/local_snapshot.py", "backup", "/data/performance-evaluator.sqlite3", "/artifacts", snapshot)
    restored = docker_compose("run", "--rm", "--no-deps", "--entrypoint", "python", "backend",
                              "-m", "scripts.verify_snapshot_restore", snapshot)
    docker_compose("start", "backend")
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            status, _, _ = request("GET", f"{API}/health", token=None)
            if status == 200:
                break
        except OSError:
            pass
        time.sleep(1)
    else:
        raise RuntimeError("backend health did not recover after offline backup/restore verification")
    return {"artifact_hashes_before_restart": before, "backup_path": snapshot,
            "restore_check": json.loads(restored.stdout.strip().splitlines()[-1])}


def verify_resource_admission(plan: dict):
    longer = {**plan, "target_vus": 1, "duration": "10s"}
    submitted = []
    for _ in range(4):
        payload = {"plan": longer, "target": {"base_url": TARGET}}
        status, approval, _ = request("POST", f"{API}/runs/approvals", payload)
        require(status == 201, f"resource-admission approval failed: HTTP {status}")
        status, run, _ = request("POST", f"{API}/runs", {**payload, "approval_id": approval["approval_id"]})
        require(status == 201, f"admitted run submission failed: HTTP {status}")
        submitted.append(run["run_id"])
    payload = {"plan": longer, "target": {"base_url": TARGET}}
    status, approval, _ = request("POST", f"{API}/runs/approvals", payload)
    require(status == 201, "fifth workload should be approvable before queue admission")
    status, _, _ = request("POST", f"{API}/runs", {**payload, "approval_id": approval["approval_id"]})
    require(status == 429, f"execution admission did not reject a fifth pending run (HTTP {status})")
    statuses = []
    for run_id in submitted:
        state = poll_run(run_id, timeout=90)
        statuses.append({"run_id": run_id, "status": state["status"]})
        require(state["status"] == "COMPLETED", f"admitted run failed: {state}")
    return {"rejected_fifth_run_http": status, "admitted_runs": statuses}


def verify_interrupted_run_recovery(plan: dict):
    workload = {**plan, "target_vus": 1, "duration": "10s"}
    run_id = make_run(workload)
    deadline = time.monotonic() + 15
    running = False
    while time.monotonic() < deadline:
        status, body, _ = request("GET", f"{API}/runs/{run_id}")
        require(status == 200, "interrupted-run status query failed")
        if body["status"] == "RUNNING":
            running = True
            break
        time.sleep(0.1)
    require(running, "long verification workload did not enter RUNNING state")
    docker_compose("kill", "--signal", "SIGKILL", "backend")
    docker_compose("start", "backend")
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            status, _, _ = request("GET", f"{API}/health", token=None)
            if status == 200:
                break
        except OSError:
            pass
        time.sleep(1)
    else:
        raise RuntimeError("backend failed to recover after its process was interrupted")
    final = poll_run(run_id)
    require(final["status"] == "EXECUTION_ERROR", "interrupted work was resumed or not marked as an execution error")
    return {"run_id": run_id, "recovered_status": final["status"], "automatic_resume": False}


def mark_stage(label):
    Path(__file__).with_name("measurement-stage.txt").write_text(label, encoding="utf-8")


def verify_storage_admission(plan):
    status, before, _ = request("GET", f"{API}/runs/artifact-storage")
    require(status == 200, "storage usage endpoint is unavailable")
    payload = {"plan": plan, "target": {"base_url": TARGET}}
    status, approval, _ = request("POST", f"{API}/runs/approvals", payload)
    require(status == 201, "storage fixture could not obtain approval")
    fill = ("from pathlib import Path; "
            "p=Path('/artifacts/.verification-quota-fixture'); "
            f"f=p.open('xb'); f.truncate({before['max_bytes']}); f.close()")
    docker_compose("exec", "-T", "backend", "python", "-c", fill)
    try:
        status, denied, _ = request("POST", f"{API}/runs", {
            **payload, "approval_id": approval["approval_id"],
        })
        require(status == 507 and denied["detail"]["code"] == "ARTIFACT_STORAGE_UNAVAILABLE",
                "quota exhaustion did not reject execution")
    finally:
        docker_compose("exec", "-T", "backend", "python", "-c",
                       "from pathlib import Path; Path('/artifacts/.verification-quota-fixture').unlink()")
    status, after, _ = request("GET", f"{API}/runs/artifact-storage")
    require(status == 200 and before["used_bytes"] == after["used_bytes"],
            "quota verification changed retained experiment evidence")
    return {"status": "PASS", "exhausted_status": 507, "usage_bytes_after_cleanup": after["used_bytes"]}


def finish_additional_campaign(config):
    status, item, _ = request("POST", f"{API}/campaigns", config)
    require(status == 201, "repeat campaign creation failed")
    url = f"{API}/campaigns/{item['id']}"
    status, _, _ = request("POST", url + "/approve", {"digest": item["digest"]})
    require(status == 200, "repeat campaign approval failed")
    status, _, _ = request("POST", url + "/start")
    require(status == 202, "repeat campaign start failed")
    for _ in range(100):
        status, item, _ = request("GET", url)
        require(status == 200, "repeat campaign retrieval failed")
        if item["state"] != "RUNNING":
            require(item["state"] == "COMPLETED" and len(item["candidates"]) == 2,
                    "repeat campaign lacked both measured probes")
            return item["id"]
        time.sleep(0.25)
    raise RuntimeError("Repeat campaign did not finish")


def main() -> int:
    if len(TOKEN) != 43:
        raise RuntimeError("Set PERF_OPERATOR_TOKEN to the one-time token printed by configure_operator.py")
    records = {"checks": {}, "runs": []}
    wait_for_http(f"{API}/health")
    status, _, _ = request("GET", f"{API}/health", token=None)
    require(status == 200, f"backend health failed: HTTP {status}")
    status, _, _ = request("GET", f"{API}/runs", token=None)
    require(status == 401, "anonymous API access was not rejected")
    records["checks"]["authentication"] = "PASS"

    intent = {"objective": "Conservative local deployment verification", "test_type": "baseline",
              "load_profile": {"concurrent_users": 2}, "duration": "10s",
              "target_scope": {"endpoints": ["/products"]},
              "success_criteria": {"p95_latency_ms": 100, "error_rate": 0.01}}
    status, compilation, _ = request("POST", f"{API}/intents/compile", intent)
    require(status == 200 and compilation["status"] == "READY", "structured plan compilation failed")
    plan = compilation["test_plan"]
    records["checks"]["deterministic_compilation"] = "PASS"

    mark_stage("fixed-load")
    healthy = run_experiment(plan, "normal", duplicate=True)
    require(healthy["result"]["threshold_status"] == "PASS", "healthy fixture did not meet the approved thresholds")
    degraded = run_experiment(plan, "db_latency")
    require(degraded["result"]["threshold_status"] == "FAIL", "degraded fixture did not violate the approved threshold")
    records["runs"].extend([healthy, degraded])
    records["checks"].update({"server_approval": "PASS", "exact_binding_and_replay": "PASS",
                              "cross_client_duplicate": "PASS", "real_k6": "PASS",
                              "raw_artifact_provenance": "PASS"})

    status, comparison, _ = request("POST", f"{API}/comparisons", {
        "baseline_run_id": healthy["run_id"], "candidate_run_id": degraded["run_id"],
        "baseline_condition": {"demo_mode": "normal"}, "candidate_condition": {"demo_mode": "db_latency"}})
    require(status == 201 and comparison["classification"] in {"LATENCY_REGRESSION", "MULTIPLE_REGRESSIONS"},
            "deterministic comparison did not identify the controlled latency change: "
            f"HTTP {status}, compatibility={comparison.get('compatibility')}, "
            f"classification={comparison.get('classification')}, "
            f"missing_evidence={comparison.get('missing_evidence')}, "
            f"findings={comparison.get('findings')}")
    status, analysis, _ = request("POST", f"{API}/comparisons/{comparison['comparison_id']}/analyze", {"mode": "deterministic"})
    require(status == 200 and analysis["mode"] == "deterministic", "deterministic evidence-backed analysis failed")
    records["comparison_id"] = comparison["comparison_id"]
    records["analysis_id"] = analysis["id"]
    records["checks"].update({"regression_comparison": "PASS", "evidence_analysis": "PASS"})

    status, _, _ = request("POST", f"{API}/runs/approvals", {"plan": plan, "target": {"base_url": "http://example.com:8080"}})
    require(status == 422, "unauthorized public target was not rejected")
    records["checks"]["unauthorized_target_rejection"] = "PASS"

    records["checks"]["resource_admission"] = verify_resource_admission(plan)
    records["checks"]["artifact_quota"] = verify_storage_admission(plan)
    mark_stage("adaptive-campaign")

    campaign_config = {"target": TARGET, "min_vus": 1, "max_vus": 2, "tolerance": 1,
                       "max_experiments": 2, "time_budget_s": 30,
                       "plan": {"objective_type": "fixed_load", "test_type": "baseline", "target_vus": 1,
                                "duration": "3s", "selected_endpoints": ["/products"],
                                "thresholds": {"p95_latency_ms": 1000, "error_rate": 0.01}}}
    status, campaign, _ = request("POST", f"{API}/campaigns", campaign_config)
    require(status == 201, f"adaptive campaign creation failed: HTTP {status}")
    status, _, _ = request("POST", f"{API}/campaigns/{campaign['id']}/approve", {"digest": campaign["digest"]})
    require(status == 200, "campaign approval failed")
    status, _, _ = request("POST", f"{API}/campaigns/{campaign['id']}/start")
    require(status == 202, "approved adaptive campaign did not start")
    deadline = time.monotonic() + 75
    while time.monotonic() < deadline:
        status, campaign, _ = request("GET", f"{API}/campaigns/{campaign['id']}")
        require(status == 200, "adaptive campaign retrieval failed")
        if campaign["state"] in {"COMPLETED", "CANCELLED", "EXECUTION_ERROR", "INCONCLUSIVE", "INTERRUPTED"}:
            break
        time.sleep(0.5)
    require(campaign["state"] == "COMPLETED" and len(campaign["candidates"]) > 0,
            f"adaptive campaign did not complete with measured candidates: {campaign['state']}")
    records["campaign_id"] = campaign["id"]
    records["checks"]["adaptive_campaign"] = "PASS"

    cancellation_config = {**campaign_config, "plan": {**campaign_config["plan"], "duration": "10s"}}
    status, cancellation, _ = request("POST", f"{API}/campaigns", cancellation_config)
    require(status == 201, "cancellation campaign could not be prepared")
    status, _, _ = request("POST", f"{API}/campaigns/{cancellation['id']}/approve",
                           {"digest": cancellation["digest"]})
    require(status == 200, "cancellation campaign approval failed")
    status, _, _ = request("POST", f"{API}/campaigns/{cancellation['id']}/start")
    require(status == 202, "cancellation campaign did not start")
    deadline = time.monotonic() + 15
    active_run = False
    while time.monotonic() < deadline:
        status, cancellation, _ = request("GET", f"{API}/campaigns/{cancellation['id']}")
        require(status == 200, "cancellation campaign retrieval failed")
        active_run = any(candidate["execution_status"] == "RUNNING"
                         for candidate in cancellation["candidates"])
        if active_run:
            break
        time.sleep(0.1)
    require(active_run, "cancellation campaign did not reach an active k6 candidate")
    status, cancellation, _ = request("POST", f"{API}/campaigns/{cancellation['id']}/cancel")
    require(status == 200 and cancellation["cancel_requested"], "active campaign cancellation was not recorded")
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        status, cancellation, _ = request("GET", f"{API}/campaigns/{cancellation['id']}")
        require(status == 200, "cancelled campaign retrieval failed")
        if cancellation["state"] in {"CANCELLED", "EXECUTION_ERROR", "INTERRUPTED"}:
            break
        time.sleep(0.25)
    require(cancellation["state"] == "CANCELLED", "active campaign did not finish as cancelled")
    records["cancelled_campaign_id"] = cancellation["id"]
    records["checks"]["cancellation"] = "PASS"

    mark_stage("extended-fixed-load")
    extended = run_experiment({**plan, "duration": "15s"}, "normal")
    require(extended["result"]["threshold_status"] == "PASS", "extended controlled workload failed")
    mark_stage("adaptive-campaign")
    repeated = finish_additional_campaign(campaign_config)
    mark_stage("fixed-load")
    repeat_fixed = run_experiment({**plan, "duration": "5s"}, "normal")
    require(repeat_fixed["result"]["threshold_status"] == "PASS", "repeated fixed workload failed")
    records["operational_stability"] = {
        "extended_fixed": extended, "repeat_fixed": repeat_fixed, "repeat_campaign_id": repeated,
        "sequence_is_continuous_soak": False,
    }

    mark_stage("recovery")
    controls = verify_docker_controls()
    records["checks"]["subprocess_tree_cleanup"] = "PASS"
    records["checks"]["container_resource_and_network_controls"] = controls
    records["checks"]["interrupted_execution_recovery"] = verify_interrupted_run_recovery(plan)
    records["checks"]["restart_persistence_backup_restore"] = restart_and_restore(
        [healthy["run_id"], degraded["run_id"]], campaign["id"],
        comparison["comparison_id"], analysis["id"])
    records["completed_at_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
    ARTIFACT.write_text(json.dumps(records, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(records, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"runtime verification failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
