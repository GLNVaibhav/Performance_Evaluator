"""Real k6 subprocess execution. shell=False, argv arrays only (section 13).

Canonical MVP artifact contract (frozen, performance_engine_interface.md):
  k6 run --summary-trend-stats="min,med,avg,max,p(50),p(75),p(90),p(95),p(99)"
         --summary-export=<artifact_directory>/results.json
         <artifact_directory>/script.js

NDJSON (`--out json=`) is explicitly NOT part of the MVP contract -- not
requested here, per section 4.

`p(75)`/`p(90)` added Session 5 -- purely additive to an already-computed
k6 trend metric (k6 does not compute a *new* statistic; it just also
prints two more percentiles of data it already has), verified empirically
against the pinned k6 v2.2.0 binary to appear correctly in
`--summary-export` output alongside the pre-existing percentiles. Never
invented/estimated in Python -- if a `results.json` predates this change
(no `p(75)`/`p(90)` key), `metrics_parser.py` leaves those fields absent
rather than backfilling a guess.
"""
from __future__ import annotations

import os
import signal
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic, sleep
from typing import Callable, Dict, Optional

_LOG_LIMIT = 1024 * 1024
_SUMMARY_LIMIT = 8 * 1024 * 1024

_SUMMARY_TREND_STATS = "min,med,avg,max,p(50),p(75),p(90),p(95),p(99)"


@dataclass
class K6RunOutcome:
    exit_code: int
    results_path: Path
    results_exists: bool
    stdout_path: Path
    stderr_path: Path
    started_at: datetime
    finished_at: datetime
    error_message: str | None  # set only on a genuine execution failure


def _stop_process(process: subprocess.Popen) -> None:
    if os.name == "posix":
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    elif process.poll() is None:
        process.kill()
    process.wait()


def _run_isolated(cmd, directory, env, timeout, stdout_path, stderr_path, results_path, cancelled=None):
    deadline = monotonic() + timeout
    error = None
    with stdout_path.open("wb") as out, stderr_path.open("wb") as err:
        with subprocess.Popen(
            cmd, cwd=directory, env=env, shell=False,
            stdin=subprocess.DEVNULL, stdout=out, stderr=err,
            start_new_session=os.name == "posix",
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        ) as process:
            try:
                while process.poll() is None:
                    if cancelled is not None and cancelled():
                        error = "k6 execution cancelled"
                        break
                    if monotonic() >= deadline:
                        error = f"k6 execution timed out after {timeout}s"
                        break
                    if _over_artifact_budget(stdout_path, stderr_path, results_path):
                        error = "k6 exceeded its artifact size budget"
                        break
                    sleep(0.05)
            finally:
                if process.poll() is None:
                    _stop_process(process)
            code = process.returncode
    if _over_artifact_budget(stdout_path, stderr_path, results_path):
        error = "k6 exceeded its artifact size budget"
    secret = (env or {}).get("PERF_EVAL_AUTH_HEADER_VALUE")
    logs = []
    for path in (stdout_path, stderr_path):
        with path.open("rb") as log:
            captured = log.read(_LOG_LIMIT).decode("utf-8", errors="replace")
        logs.append(captured.replace(secret, "[REDACTED]") if secret else captured)
    return code, logs[0], logs[1], error


def _over_artifact_budget(stdout_path: Path, stderr_path: Path, results_path: Path) -> bool:
    for path, limit in ((stdout_path, _LOG_LIMIT), (stderr_path, _LOG_LIMIT),
                        (results_path, _SUMMARY_LIMIT)):
        try:
            if path.stat().st_size > limit:
                return True
        except FileNotFoundError:
            continue
    return False


def run_k6(
    script_path: Path,
    artifact_directory: Path,
    k6_binary: str,
    timeout_s: float,
    env: Optional[Dict[str, str]] = None,
    *,
    isolated_campaign: bool = False,
    campaign_deadline: float | None = None,
    minimum_remaining_s: float = 0,
    cancelled: Callable[[], bool] | None = None,
) -> K6RunOutcome:
    """`env`, if given, is merged ON TOP OF the current process environment
    for the k6 subprocess only (never written to disk, never part of
    `cmd`/argv, so it never appears in `script.js`, `results.json`, or
    either log file). Used by app/services/k6_engine/engine.py to pass
    app/services/auth_headers.py::build_auth_env()'s (name, value) pair --
    the k6 script (script_renderer.py) reads it back via k6's own __ENV
    global at runtime. AI provider settings are excluded from the child
    environment. Campaigns inherit only the platform allowlist."""
    results_path = artifact_directory / "results.json"
    stdout_path = artifact_directory / "stdout.log"
    stderr_path = artifact_directory / "stderr.log"

    cmd = [
        k6_binary,
        "run",
        "--summary-trend-stats",
        _SUMMARY_TREND_STATS,
        "--summary-export",
        str(results_path),
        str(script_path),
    ]

    provider_in_parent = any(key.upper().startswith("LLM_") for key in os.environ)
    subprocess_env = None
    if env or provider_in_parent:
        subprocess_env = {
            key: value for key, value in {**os.environ, **(env or {})}.items()
            if not key.upper().startswith("LLM_")
        }
    if isolated_campaign:
        config = artifact_directory / "campaign-k6-config.json"
        config.write_text("{}", encoding="utf-8")
        cmd[2:2] = ["--config", str(config), "--no-usage-report"]
        platform_keys = {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "PATH"}
        subprocess_env = {key: value for key, value in os.environ.items()
                          if key.upper() in platform_keys}
        subprocess_env.update({
            key: value for key, value in (env or {}).items()
            if not key.upper().startswith("LLM_")
        })

    started_at = datetime.now(timezone.utc)
    error_message: str | None = None
    stdout, stderr = "", ""
    exit_code = -1

    try:
        if campaign_deadline is not None:
            remaining = campaign_deadline - monotonic()
            if remaining < minimum_remaining_s:
                raise OSError("Campaign budget exhausted before subprocess launch")
            timeout_s = min(timeout_s, remaining)
        if isolated_campaign:
            exit_code, stdout, stderr, error_message = _run_isolated(
                cmd, artifact_directory, subprocess_env, timeout_s, stdout_path, stderr_path, results_path,
                cancelled,
            )
        else:
            proc = subprocess.run(
                cmd,
                cwd=str(artifact_directory),
                capture_output=True,
                text=True,
                timeout=timeout_s,
                shell=False,
                env=subprocess_env,
            )
            exit_code = proc.returncode
            stdout, stderr = proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        # TimeoutExpired may carry bytes even with text=True.
        stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        stderr += f"\n[k6 execution timed out after {timeout_s}s]"
        error_message = f"k6 execution timed out after {timeout_s}s"
    except FileNotFoundError as exc:
        error_message = f"k6 binary not found ('{k6_binary}'): {exc}"
    except OSError as exc:
        error_message = f"failed to start k6 subprocess: {exc}"

    finished_at = datetime.now(timezone.utc)

    artifact_directory.mkdir(parents=True, exist_ok=True)
    stdout_path.write_text(stdout, encoding="utf-8")
    stderr_path.write_text(stderr, encoding="utf-8")

    results_exists = results_path.exists()

    # IMPORTANT: error_message is preserved regardless of results_exists.
    # A non-zero exit code is an execution failure EVEN IF k6 still wrote
    # a results.json (e.g. a script/runtime error partway through, or the
    # process being killed after partially flushing output) -- the caller
    # (engine.py) must never treat a present results.json as license to
    # ignore a failed process. Previously this field was unconditionally
    # cleared to None whenever results_exists was True, which silently
    # discarded the non-zero-exit signal. See BLOCKER 2 fix.
    if error_message is None and exit_code != 0:
        error_message = f"k6 exited with non-zero status {exit_code}"
    elif error_message is None and not results_exists:
        error_message = f"k6 exited {exit_code} with no results.json artifact"

    return K6RunOutcome(
        exit_code=exit_code,
        results_path=results_path,
        results_exists=results_exists,
        stdout_path=stdout_path,
        stderr_path=stderr_path,
        started_at=started_at,
        finished_at=finished_at,
        error_message=error_message,
    )
