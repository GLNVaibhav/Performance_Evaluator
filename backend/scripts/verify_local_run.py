"""Explicitly approved, local-only 5 VU / 5 second measurement verification.

Run from backend/ while the backend (8000) and demo (8080) are running.
This checks actual HTTP, raw k6 output and an independent SQLite connection.
It neither substitutes an engine nor generates synthetic performance data.
"""
import argparse
import json
import math
import os
import sqlite3
import time
import urllib.request
from pathlib import Path


def request(url, body=None):
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json"}
    if url.startswith("http://127.0.0.1:8000/api/v1/"):
        headers["Authorization"] = "Bearer " + os.environ["PERF_OPERATOR_TOKEN"]
    req = urllib.request.Request(url, data=data, headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=15) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approve", action="store_true", required=True)
    parser.add_argument("--database", type=Path, default=Path("app.db"))
    parser.add_argument("--evidence-dir", type=Path, required=True)
    args = parser.parse_args()
    api = "http://127.0.0.1:8000/api/v1"
    target = "http://127.0.0.1:8080"
    assert request(api + "/health")["status"] == "ok"
    assert "/products" in request(target + "/openapi.json")["paths"]
    request(target + "/demo/mode", {"mode": "normal"})
    submission = {
        "plan": {
            "objective_type": "fixed_load", "test_type": "baseline",
            "target_vus": 5, "duration": "5s", "selected_endpoints": ["/products"],
            "thresholds": {"p95_latency_ms": 2000, "error_rate": 0.01},
            "assumptions": [],
        },
        "target": {"base_url": target},
    }
    approval = request(api + "/runs/approvals", submission)
    created = request(api + "/runs", {**submission, "approval_id": approval["approval_id"]})
    run_id = created["run_id"]
    print(f"Submitted local run {run_id}", flush=True)
    deadline = time.monotonic() + 90
    while True:
        status = request(api + "/runs/" + run_id)
        if status["status"] in ("COMPLETED", "EXECUTION_ERROR", "CANCELLED"):
            break
        if time.monotonic() > deadline:
            raise TimeoutError(f"Run {run_id} did not finish; inspect backend before retrying")
        time.sleep(0.25)
    assert status["status"] == "COMPLETED", status
    result = request(api + "/runs/" + run_id + "/result")
    artifact = Path(result["artifacts"]["results_json_path"])
    raw = json.loads(artifact.read_text())
    metrics = result["metrics"]

    def stats(name):
        value = raw["metrics"][name]
        return value.get("values", value)

    latency, counts, failures = [stats(k) for k in ("http_req_duration", "http_reqs", "http_req_failed")]
    # Gauge samples are evidence separate from the requested TestPlan.
    # This specifically catches accidentally ramping fixed_load from zero.
    assert stats("vus")["min"] == stats("vus")["max"] == 5, stats("vus")
    expected = {field: latency[key] for field, key in {
        "p50_ms": "p(50)", "p95_ms": "p(95)", "p99_ms": "p(99)",
        "average_ms": "avg", "max_ms": "max", "p75_ms": "p(75)", "p90_ms": "p(90)",
    }.items()}
    expected.update(total_requests=counts["count"], rps=counts["rate"],
                    error_rate=failures.get("value", failures.get("rate")),
                    failed_requests=failures["passes"])
    assert expected["total_requests"] > 0
    for field, value in expected.items():
        assert math.isclose(metrics[field], value, rel_tol=1e-12, abs_tol=1e-12), field
    verdict = "PASS" if metrics["p95_ms"] <= 2000 and metrics["error_rate"] <= 0.01 else "FAIL"
    assert result["threshold_status"] == verdict == "PASS"
    with sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM test_results WHERE run_id = ?", (run_id,)).fetchone()
        assert row is not None
        for field in expected:
            assert row[field] == metrics[field], field
        assert row["threshold_status"] == verdict
        assert db.execute("SELECT state FROM test_runs WHERE id = ?", (run_id,)).fetchone()[0] == "COMPLETED"

    args.evidence_dir.mkdir(parents=True, exist_ok=True)
    for name, data in {"submission.json": submission, "status.json": status,
                       "result.json": result, "results.json": raw}.items():
        (args.evidence_dir / name).write_text(json.dumps(data, indent=2), encoding="utf-8")
    for name in ("script.js", "stdout.log", "stderr.log"):
        (args.evidence_dir / name).write_bytes((artifact.parent / name).read_bytes())
    print(json.dumps({"run_id": run_id, "status": status["status"], "verdict": verdict,
                      "raw_api_database_consistent": True, "metrics": expected}, indent=2))


if __name__ == "__main__":
    main()
