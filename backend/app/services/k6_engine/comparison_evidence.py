"""Record evidence from the actual workload for later read-only comparisons."""
import hashlib
import json
import os
import shutil
from pathlib import Path

from app.core.config import TARGET_SSRF_POLICY

MANIFEST = "comparison-evidence.json"


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def record_evidence(directory, binary, target, endpoint_tags, *, request_policy=TARGET_SSRF_POLICY,
                    ignore_ambient_k6_overrides=False):
    # Auth values are intentionally ephemeral. An authenticated request cannot
    # be proven equivalent by comparing its generated script.
    executable = shutil.which(binary)
    overrides = sorted(
        key for key in os.environ
        if key.startswith("K6_") and key not in {"K6_BINARY", "K6_EXECUTION_TIMEOUT_S"}
    )
    manifest = {
        "version": 1,
        "engine": "real-k6",
        "binary_sha256": digest(Path(executable)) if executable else None,
        "measurement_policy": "k6-summary-ms-requests-per-second-fraction-v1",
        "request_policy": request_policy,
        "methods": {tag.endpoint: tag.method for tag in endpoint_tags},
        "script_sha256": digest(directory / "script.js"),
        "summary_sha256": digest(directory / "results.json"),
        "request_config_verified": not (
            (target.auth and target.auth.type.value != "none") or target.openapi_url
            or (overrides and not ignore_ambient_k6_overrides)
        ),
    }
    accounting = directory / "gateway-accounting.json"
    if accounting.is_file():
        manifest["gateway_accounting_sha256"] = digest(accounting)
    (directory / MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
