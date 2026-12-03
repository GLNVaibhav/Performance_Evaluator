"""k6 results.json -> MetricsSummary. No percentile math here -- k6 already
computed everything; this module only extracts and relabels (section 5).

Handles both known --summary-export layouts defensively (flat stats
directly on the metric object, vs. nested under a 'values' key) since the
layout has varied across k6 versions -- see performance_engine_interface.md.

Missing required metrics is an execution failure, not a metric silently
returned as zero (section 15, section 5).

--- p75/p90 (Session 5, additive) -----------------------------------------

Optional, unlike p50/p95/p99: a `results.json` produced before
k6_runner.py's `_SUMMARY_TREND_STATS` included them (an old artifact, or a
future engine that renders it differently) simply lacks the `p(75)`/`p(90)`
keys -- absence means "not collected for this run", left as `None`, NEVER
backfilled from a guess or interpolated from the percentiles that ARE
present (section 15's "never a metric silently returned as [invented]"
applies just as much to a missing optional stat as a missing required
one).

--- HTTP status-code evidence (Session 5, additive) ------------------------

See app/services/k6_engine/script_renderer.py's module docstring for the
full mechanism (a dynamically-named `check()` per observed status, e.g.
`http_status_200`) and why it was chosen: k6's `--summary-export` has no
native per-status breakdown, and `root_group.checks` is the smallest
existing structure that already reports unconditionally. `_extract_status_codes()`
below reads ONLY keys matching `^http_status_(\\d+)$` -- never confused
with the pre-existing, unrelated check names ("status is not zero
(request completed)", "checkout: got a response") this script has always
emitted. Absent (old `results.json`, or a script that predates this
amendment) -> `{}`, never fabricated.

--- Per-endpoint breakdown (additive amendment) --------------------------

`endpoint_tags` (optional, from script_renderer.build_endpoint_tags()) maps
each selected endpoint to the k6 tag alias script_renderer used for it
(`endpoint_0`, `endpoint_1`, ...). When given, this module also looks up
the tagged submetrics k6 computes because script_renderer emitted
tautological per-alias threshold expressions (verified empirically against
the pinned k6 v2.2.0 binary -- see performance_engine_interface.md).

Per-endpoint parsing is intentionally lenient where aggregate parsing is
strict: an endpoint with no requests recorded (e.g. a very short run
combined with a very small configured weight) is silently OMITTED from
`per_endpoint` rather than raising -- real evidence for that endpoint
simply doesn't exist in this run, so it isn't fabricated, but that must
never fail the whole run when the aggregate result is otherwise fine (the
existing execution-failure-vs-performance-failure distinction is about the
AGGREGATE result and is completely unaffected by per-endpoint enrichment).
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Dict, List, Optional

from app.schemas.test_result import EndpointMetrics, MetricsSummary
from app.services.k6_engine.script_renderer import EndpointTagInfo


class MetricsParseError(RuntimeError):
    """results.json is missing, malformed, or missing a metric required by
    MetricsSummary. Always an execution failure -- never converted to a
    performance FAIL (section 6, Case C)."""


def _metric_stats(metrics: dict, name: str) -> dict:
    entry = metrics.get(name)
    if not isinstance(entry, dict):
        return {}
    values = entry.get("values")
    return values if isinstance(values, dict) else entry


def _optional_stat(stats: dict, *keys: str):
    for key in keys:
        if key in stats:
            return stats[key]
    return None


_HTTP_STATUS_CHECK_RE = re.compile(r"^http_status_(\d+)$")


def _extract_status_codes(data: dict) -> Dict[str, int]:
    """Reads app/services/k6_engine/script_renderer.py's dynamically-named
    `http_status_<code>` checks out of `root_group.checks`. Only status
    codes ACTUALLY OBSERVED appear -- never a hardcoded/guessed list, and
    never present at all for a results.json that predates this mechanism
    (returns `{}`, not an error: this is enrichment, not a required
    metric -- see module docstring)."""
    checks = data.get("root_group", {}).get("checks", {})
    if not isinstance(checks, dict):
        return {}

    status_codes: Dict[str, int] = {}
    for name, check_data in checks.items():
        match = _HTTP_STATUS_CHECK_RE.match(name)
        if not match or not isinstance(check_data, dict):
            continue
        passes = check_data.get("passes")
        if isinstance(passes, int) and passes > 0:
            status_codes[match.group(1)] = passes
    return status_codes


def _parse_one_endpoint(metrics: dict, duration_s: float, tag: EndpointTagInfo) -> Optional[EndpointMetrics]:
    """Returns None (never raises) if this endpoint has no usable evidence
    in this run's results.json -- see module docstring."""
    selector = f"{{endpoint:{tag.alias}}}"
    duration_stats = _metric_stats(metrics, f"http_req_duration{selector}")
    reqs_stats = _metric_stats(metrics, f"http_reqs{selector}")
    failed_stats = _metric_stats(metrics, f"http_req_failed{selector}")

    total_requests = _optional_stat(reqs_stats, "count")
    if not total_requests:
        return None
    total_requests = int(total_requests)

    p50 = _optional_stat(duration_stats, "p(50)", "med")
    p95 = _optional_stat(duration_stats, "p(95)")
    p99 = _optional_stat(duration_stats, "p(99)")
    average = _optional_stat(duration_stats, "avg")
    maximum = _optional_stat(duration_stats, "max")
    if None in (p50, p95, p99, average, maximum):
        return None

    rps = _optional_stat(reqs_stats, "rate")
    error_rate = _optional_stat(failed_stats, "value", "rate")
    # Missing evidence is unavailable, never zero or a rate derived from
    # subprocess wall time (which includes startup/shutdown overhead).
    if rps is None or error_rate is None:
        return None
    values = [float(v) for v in (p50, p95, p99, average, maximum, rps, error_rate)]
    if any(not math.isfinite(v) or v < 0 for v in values) or float(error_rate) > 1:
        return None
    error_rate = float(error_rate)

    # k6's Rate-metric JSON export names these from the rate CONDITION's
    # point of view, not from an HTTP-success point of view: "passes" is
    # the count of samples where http_req_failed was true (the request
    # actually failed); "fails" is the count where it was false (the
    # request succeeded). Verified empirically against a real k6 v2.2.0
    # run with zero real failures, where {"passes": 0, "fails": <total
    # requests>, "value": 0} was observed -- "fails" equaling the full
    # request count only makes sense under this reading. Using "fails"
    # here would report every successful request as a failure.
    passes = _optional_stat(failed_stats, "passes")
    failed_requests = int(passes) if passes is not None else round(error_rate * total_requests)

    return EndpointMetrics(
        endpoint=tag.endpoint,
        method=tag.method,
        total_requests=total_requests,
        p50_ms=float(p50),
        p95_ms=float(p95),
        p99_ms=float(p99),
        average_ms=float(average),
        max_ms=float(maximum),
        rps=float(rps),
        failed_requests=failed_requests,
        error_rate=error_rate,
    )


def _parse_per_endpoint(
    metrics: dict, duration_s: float, endpoint_tags: Optional[List[EndpointTagInfo]]
) -> List[EndpointMetrics]:
    per_endpoint: List[EndpointMetrics] = []
    for tag in endpoint_tags or []:
        try:
            entry = _parse_one_endpoint(metrics, duration_s, tag)
        except Exception:
            # Best-effort enrichment: a malformed per-tag entry must never
            # fail the whole (otherwise valid) run -- see module docstring.
            entry = None
        if entry is not None:
            per_endpoint.append(entry)
    return per_endpoint


def parse_results(
    results_path: Path,
    duration_s: float,
    endpoint_tags: Optional[List[EndpointTagInfo]] = None,
) -> MetricsSummary:
    try:
        data = json.loads(results_path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise MetricsParseError(f"could not read/parse {results_path}: {exc}") from exc

    if not isinstance(data, dict):
        raise MetricsParseError("results.json must contain an object")
    metrics = data.get("metrics")
    if not isinstance(metrics, dict):
        raise MetricsParseError(f"{results_path} has no usable 'metrics' object")

    duration_stats = _metric_stats(metrics, "http_req_duration")
    reqs_stats = _metric_stats(metrics, "http_reqs")
    failed_stats = _metric_stats(metrics, "http_req_failed")

    def _require(stats: dict, *keys: str, metric_name: str) -> float:
        for key in keys:
            if key in stats:
                try:
                    value = float(stats[key])
                except (TypeError, ValueError) as exc:
                    raise MetricsParseError(f"invalid {metric_name}.{key}") from exc
                if isinstance(stats[key], bool) or not math.isfinite(value) or value < 0:
                    raise MetricsParseError(f"invalid {metric_name}.{key}")
                return value
        raise MetricsParseError(
            f"required metric missing: none of {keys} present under '{metric_name}' in {results_path}"
        )

    p50_ms = _require(duration_stats, "p(50)", "med", metric_name="http_req_duration")
    p95_ms = _require(duration_stats, "p(95)", metric_name="http_req_duration")
    p99_ms = _require(duration_stats, "p(99)", metric_name="http_req_duration")
    average_ms = _require(duration_stats, "avg", metric_name="http_req_duration")
    max_ms = _require(duration_stats, "max", metric_name="http_req_duration")

    # Optional (Session 5): absent entirely for a results.json predating
    # k6_runner.py's expanded --summary-trend-stats -- left None, never
    # backfilled/estimated from p50/p95/p99.
    p75_raw = _optional_stat(duration_stats, "p(75)")
    p90_raw = _optional_stat(duration_stats, "p(90)")
    p75_ms = _require(duration_stats, "p(75)", metric_name="http_req_duration") if p75_raw is not None else None
    p90_ms = _require(duration_stats, "p(90)", metric_name="http_req_duration") if p90_raw is not None else None

    request_count = _require(reqs_stats, "count", metric_name="http_reqs")
    if request_count <= 0 or not request_count.is_integer():
        raise MetricsParseError("http_reqs.count must be a positive integer")
    total_requests = int(request_count)
    rps = _require(reqs_stats, "rate", metric_name="http_reqs")

    error_rate = _require(failed_stats, "value", "rate", metric_name="http_req_failed")
    if error_rate > 1:
        raise MetricsParseError("http_req_failed rate must be between zero and one")
    if "passes" in failed_stats:
        # Rate 'passes' counts true samples: for http_req_failed these are
        # failures, not successes. Prefer the recorded count over rounding.
        failures = _require(failed_stats, "passes", metric_name="http_req_failed")
        if not failures.is_integer() or failures > total_requests:
            raise MetricsParseError("invalid http_req_failed.passes count")
        failed_requests = int(failures)
    else:
        # Compatibility with older summaries carrying only the rate:
        # explicitly derived count, Python round (ties to even).
        failed_requests = round(error_rate * total_requests)

    status_codes = _extract_status_codes(data)

    return MetricsSummary(
        p50_ms=p50_ms,
        p75_ms=p75_ms,
        p90_ms=p90_ms,
        p95_ms=p95_ms,
        p99_ms=p99_ms,
        average_ms=average_ms,
        max_ms=max_ms,
        rps=rps,
        total_requests=total_requests,
        failed_requests=failed_requests,
        error_rate=error_rate,
        duration_s=duration_s,
        status_codes=status_codes,
        per_endpoint=_parse_per_endpoint(metrics, duration_s, endpoint_tags),
    )
