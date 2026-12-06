"""Measured evidence and timeout regressions for the reconstruction gate."""
import json
import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from app.services.k6_engine.k6_runner import run_k6
from app.services.k6_engine.metrics_parser import MetricsParseError, parse_results
from app.services.k6_engine.script_renderer import EndpointTagInfo


def summary():
    return json.loads((Path(__file__).parent / "fixtures/real_fail_results.json").read_text())


def parse(tmp_path, data, tags=None):
    path = tmp_path / "results.json"
    path.write_text(json.dumps(data))
    return parse_results(path, 5.0, tags)


def test_recorded_failure_count_takes_precedence_over_rounded_rate(tmp_path):
    data = summary()
    # A rate serialized with reduced precision must not replace the count.
    data["metrics"]["http_req_failed"]["value"] = 0.30
    assert parse(tmp_path, data).failed_requests == 35


@pytest.mark.parametrize("metric,key,value", [
    ("http_req_duration", "p(95)", float("nan")),
    ("http_req_duration", "avg", float("inf")),
    ("http_req_duration", "max", -1),
    ("http_reqs", "count", 0),
    ("http_reqs", "count", 1.5),
    ("http_req_failed", "value", 1.1),
    ("http_req_failed", "passes", -1),
    ("http_req_duration", "p(95)", None),
])
def test_unusable_required_measurements_are_execution_errors(tmp_path, metric, key, value):
    data = summary()
    data["metrics"][metric][key] = value
    with pytest.raises(MetricsParseError):
        parse(tmp_path, data)


def test_non_object_summary_is_execution_error(tmp_path):
    with pytest.raises(MetricsParseError):
        parse(tmp_path, [])


@pytest.mark.parametrize("missing", ["rate", "error_rate"])
def test_missing_endpoint_evidence_is_omitted_not_estimated(tmp_path, missing):
    data = summary()
    metrics = data["metrics"]
    for name in ("http_req_duration", "http_reqs", "http_req_failed"):
        metrics[name + "{endpoint:endpoint_0}"] = dict(metrics[name])
    if missing == "rate":
        metrics["http_reqs{endpoint:endpoint_0}"].pop("rate")
    else:
        metrics["http_req_failed{endpoint:endpoint_0}"] = {}
    result = parse(tmp_path, data, [EndpointTagInfo("endpoint_0", "/products", "GET")])
    assert result.per_endpoint == []
    assert result.total_requests == 115


def test_timeout_retains_byte_diagnostics_without_throwing(tmp_path):
    error = subprocess.TimeoutExpired("k6", 1, output=b"partial output", stderr=b"partial error")
    with patch("subprocess.run", side_effect=error):
        result = run_k6(tmp_path / "script.js", tmp_path, "k6", 1)
    assert result.exit_code != 0
    assert "timed out" in result.error_message
    assert result.stdout_path.read_text() == "partial output"
    assert "partial error" in result.stderr_path.read_text()


@pytest.mark.skipif(not shutil.which(os.environ.get("K6_BINARY", "k6")), reason="k6 unavailable")
def test_real_k6_timeout_produces_execution_failure(tmp_path):
    script = tmp_path / "script.js"
    script.write_text("import { sleep } from 'k6'; export default function () { sleep(10); }")
    result = run_k6(script, tmp_path, os.environ.get("K6_BINARY", "k6"), 1)
    assert result.exit_code != 0
    assert "timed out" in result.error_message
    assert result.stdout_path.exists() and result.stderr_path.exists()
