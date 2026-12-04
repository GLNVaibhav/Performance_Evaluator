"""Runtime check for POSIX process-group timeout cleanup used by k6 jobs."""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

from app.services.k6_engine.k6_runner import _run_isolated


def process_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A dead orphan may briefly remain as a zombie until container init reaps it.
    stat = Path(f"/proc/{pid}/stat")
    try:
        return stat.read_text(encoding="utf-8").split()[2] != "Z"
    except OSError:
        return True


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="perfeval-process-tree-") as temporary:
        directory = Path(temporary)
        child_code = (
            "import subprocess,sys,time; "
            "p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(120)']); "
            "print(p.pid,flush=True); time.sleep(120)"
        )
        status, stdout, _, error = _run_isolated(
            [sys.executable, "-c", child_code], directory,
            {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "/tmp")}, 1.0,
            directory / "stdout.log", directory / "stderr.log", directory / "results.json",
        )
        if status == 0 or error != "k6 execution timed out after 1.0s":
            raise RuntimeError(f"timeout did not terminate the execution group (status={status}, error={error})")
        pid = int(stdout.strip().splitlines()[-1])
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and process_exists(pid):
            time.sleep(0.05)
        if process_exists(pid):
            raise RuntimeError(f"child process {pid} survived its isolated execution group")
    print("process-group timeout cleanup: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
