"""Measure the isolated Compose verification on an owned, disposable stack."""

import json
import os
import platform
import subprocess
import sys
import threading
import time
from pathlib import Path

from verify_runtime import ROOT, docker_compose


def docker_json(*args):
    result = subprocess.check_output(["docker", *args], cwd=ROOT, text=True, timeout=12)
    return [json.loads(row) for row in result.splitlines()]


def volume_sizes():
    code = (
        "import json,pathlib;"
        "print(json.dumps({d:sum(p.stat().st_size for p in pathlib.Path(d).rglob('*') "
        "if p.is_file() and not p.is_symlink()) for d in ('/data','/artifacts')}))"
    )
    return json.loads(docker_compose("exec", "-T", "backend", "python", "-c", code).stdout)


def sample(stage, started):
    ids = docker_compose("ps", "-q").stdout.split()
    data = {"stage": stage, "elapsed_s": round(time.monotonic() - started, 3)}
    data["containers"] = docker_json("stats", "--no-stream", "--format", "{{json .}}", *ids) if ids else []
    backend = docker_compose("ps", "-q", "backend").stdout.strip()
    if backend:
        result = subprocess.run(["docker", "top", backend, "-eo", "comm,rss,pcpu"],
                                cwd=ROOT, text=True, capture_output=True, timeout=12)
        rows = (line.split() for line in result.stdout.splitlines()[1:])
        data["k6_processes"] = [{"rss_kib": int(rss), "ps_cpu_percent": float(cpu)}
                                for command, rss, cpu in rows if command == "k6"]
    return data


def main():
    started = time.monotonic()
    report = {"environment": {"os": platform.platform(), "cpu_count": os.cpu_count(),
                              "runner": os.getenv("RUNNER_ENVIRONMENT", "local")},
              "interval_after_sample_s": 2, "samples": [], "sampling_errors": []}
    if Path("/proc/meminfo").exists():
        report["environment"]["host_memory"] = Path("/proc/meminfo").read_text().splitlines()[0]
    output = Path(__file__).with_name("resource-benchmarks.json")
    stop = threading.Event()
    collector = None
    try:
        docker_compose("up", "--detach", "--wait", "--wait-timeout", "180")
        report["startup_s"] = round(time.monotonic() - started, 3)
        for _ in range(3):
            report["samples"].append(sample("idle", started))
            time.sleep(2)
        report["volume_bytes_before"] = volume_sizes()
        report["images"] = docker_json("image", "inspect", "--format",
                                       '{"id":{{json .Id}},"size_bytes":{{.Size}},"tags":{{json .RepoTags}}}',
                                       *[f"performance-evaluator-{service}:local"
                                         for service in ("backend", "frontend", "demo")])

        def collect():
            while not stop.is_set():
                try:
                    marker = Path(__file__).with_name("measurement-stage.txt")
                    stage = marker.read_text().strip() if marker.exists() else "verification"
                    report["samples"].append(sample(stage, started))
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                    report["sampling_errors"].append(type(exc).__name__)
                stop.wait(2)

        collector = threading.Thread(target=collect)
        collector.start()
        result = subprocess.run([sys.executable, "deploy/verify_runtime.py"], cwd=ROOT)
        report["verification_exit_code"] = result.returncode
        report["volume_bytes_after"] = volume_sizes()
        return result.returncode
    finally:
        stop.set()
        if collector:
            collector.join()
        shutdown = time.monotonic()
        report["shutdown_exit_code"] = docker_compose("stop", check=False).returncode
        report["shutdown_s"] = round(time.monotonic() - shutdown, 3)
        output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
