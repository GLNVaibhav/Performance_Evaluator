"""Compare stored canonical measurements. This service never runs a workload."""
from datetime import datetime, timezone
from decimal import Decimal
from math import isfinite
from uuid import uuid4

from app.schemas.comparison import Comparison, ComparisonRequest, Delta, EndpointComparison, Finding

POLICY = "native-regression-v1"
LATENCY = ("p50_ms", "p95_ms", "p99_ms", "average_ms", "max_ms")
UNITS = {**dict.fromkeys(LATENCY, "ms"), "rps": "req/s", "total_requests": "requests",
         "failed_requests": "requests", "error_rate": "fraction"}
PLAN_FIELDS = ("objective_type", "test_type", "selected_endpoints", "endpoint_weights",
               "target_vus", "duration", "ramp_duration", "hold_duration", "thresholds", "payload_strategy")
PROOF_FIELDS = ("engine", "binary_sha256", "measurement_policy", "request_policy", "methods", "script_sha256")
FAMILIES = {"p95_ms": "LATENCY_REGRESSION", "rps": "THROUGHPUT_REGRESSION",
            "error_rate": "ERROR_RATE_REGRESSION"}


def measurement(value, unit):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not isfinite(value) or value < 0 or (unit == "fraction" and value > 1):
        return None
    if unit == "requests" and int(value) != value:
        return None
    return value


def delta(name, unit, baseline, candidate, comparable=True):
    baseline = measurement(baseline, unit)
    candidate = measurement(candidate, unit)
    if baseline is None or candidate is None or not comparable:
        return Delta(unit=unit, baseline=baseline, candidate=candidate, absolute=None,
                     relative_percent=None, finding="UNAVAILABLE")
    b, c = Decimal(str(baseline)), Decimal(str(candidate))
    difference = c - b
    relative = difference / b * 100 if b else None
    points = difference * 100 if unit == "fraction" else None
    finding = "INFORMATIONAL"
    adverse = None
    if name in FAMILIES:
        finding = "WITHIN_POLICY"
        if name == "p95_ms" and relative is not None and abs(relative) >= 10 and abs(difference) >= 5:
            adverse = difference > 0
        elif name == "rps" and relative is not None and abs(relative) >= 10 and abs(difference) >= 1:
            adverse = difference < 0
        elif name == "error_rate" and abs(points) >= 1:
            adverse = difference > 0
    if adverse is not None:
        finding = "REGRESSION" if adverse else "IMPROVEMENT"
    numeric_relative = float(relative) if relative is not None else None
    if numeric_relative is not None and not isfinite(numeric_relative):
        numeric_relative = None
    return Delta(unit=unit, baseline=baseline, candidate=candidate, absolute=float(difference),
                 relative_percent=numeric_relative, percentage_points=float(points) if points is not None else None,
                 finding=finding)


def compare(request: ComparisonRequest, baseline, candidate) -> Comparison:
    findings = [*baseline["findings"], *candidate["findings"]]

    def check(field, a, b):
        if a != b:
            findings.append(Finding(field=field, kind="mismatch", message=f"Baseline and candidate differ in {field}."))

    check("target identity", baseline["target"], candidate["target"])
    if baseline["plan"] and candidate["plan"]:
        for key in PLAN_FIELDS:
            check(key, baseline["plan"].get(key), candidate["plan"].get(key))
    if baseline["proof"] and candidate["proof"]:
        for key in PROOF_FIELDS:
            a, b = (side["proof"].get(key) for side in (baseline, candidate))
            if a is None or b is None:
                findings.append(Finding(field=key, kind="missing", message=f"Required provenance missing: {key}."))
            else:
                check(key, a, b)

    compatibility = "COMPATIBLE"
    if any(f.kind == "mismatch" for f in findings):
        compatibility = "INCOMPATIBLE"
    elif findings:
        compatibility = "INSUFFICIENT_EVIDENCE"
    comparable = compatibility == "COMPATIBLE"
    bm, cm = baseline["metrics"], candidate["metrics"]
    metrics = {key: delta(key, unit, bm.get(key), cm.get(key), comparable) for key, unit in UNITS.items()}
    missing = [key for key, row in metrics.items() if row.baseline is None or row.candidate is None]
    missing.extend(f.message for f in findings if f.kind == "missing")
    minimum = all(
        (measurement(side.get("total_requests"), "requests") or 0) >= 20
        and (measurement(side.get("p95_ms"), "ms") or 0) > 0
        and (measurement(side.get("rps"), "req/s") or 0) > 0
        and measurement(side.get("error_rate"), "fraction") is not None
        for side in (bm, cm)
    )
    if comparable and not minimum:
        missing.append("Policy requires at least 20 requests, positive p95 and throughput, and a valid error rate on both sides.")
        for key in FAMILIES:
            metrics[key].finding = "UNAVAILABLE"
    classification = compatibility
    if comparable:
        regressions = [label for key, label in FAMILIES.items() if metrics[key].finding == "REGRESSION"]
        classification = (
            "INSUFFICIENT_EVIDENCE" if not minimum else
            "MULTIPLE_REGRESSIONS" if len(regressions) > 1 else
            regressions[0] if regressions else
            "IMPROVEMENT" if any(metrics[key].finding == "IMPROVEMENT" for key in FAMILIES) else
            "NO_MATERIAL_REGRESSION"
        )

    def endpoint_rows(m):
        return {(r["endpoint"], r["method"]): r for r in m.get("per_endpoint", [])}

    be, ce = endpoint_rows(bm), endpoint_rows(cm)
    endpoints = []
    expected = {
        (path, method) for side in (baseline, candidate)
        for path, method in side["proof"].get("methods", {}).items()
    }
    for endpoint, method in sorted(be.keys() | ce.keys() | expected):
        b, c = be.get((endpoint, method), {}), ce.get((endpoint, method), {})
        sufficient = all((measurement(row.get("total_requests"), "requests") or 0) >= 20 for row in (b, c))
        if not sufficient:
            missing.append(f"{method} {endpoint}: missing endpoint evidence or fewer than 20 requests on a side.")
        rows = {key: delta(key, unit, b.get(key), c.get(key), comparable) for key, unit in UNITS.items()}
        if not sufficient and comparable:
            for key in FAMILIES:
                if rows[key].finding != "UNAVAILABLE":
                    rows[key].finding = "INFORMATIONAL"
        endpoints.append(EndpointComparison(endpoint=endpoint, method=method, metrics=rows))

    # Compare shares only when the stored status counters cover every request.
    # An absent code means zero only within a verified complete distribution.
    bs, cs = bm.get("status_codes") or {}, cm.get("status_codes") or {}
    complete_status = all(
        statuses and all(measurement(n, "requests") is not None for n in statuses.values())
        and sum(statuses.values()) == m.get("total_requests") and sum(statuses.values()) > 0
        for statuses, m in ((bs, bm), (cs, cm))
    )
    shares = {}
    if complete_status:
        shares = {code: delta("status", "fraction", bs.get(code, 0) / bm["total_requests"],
                              cs.get(code, 0) / cm["total_requests"], comparable)
                  for code in sorted(bs.keys() | cs.keys())}
    else:
        missing.append("Complete HTTP status distributions unavailable on one or both runs.")

    differences = [
        f"{key}: {a or 'unspecified'} → {b or 'unspecified'}"
        for key, a in request.baseline_condition.model_dump().items()
        if a != (b := getattr(request.candidate_condition, key))
    ]
    return Comparison(
        **request.model_dump(), comparison_id=uuid4().hex, created_at=datetime.now(timezone.utc),
        compatibility=compatibility, findings=findings, classification=classification,
        policy_version=POLICY, metrics=metrics, endpoints=endpoints, http_status_share=shares,
        missing_evidence=missing, intentional_differences=differences,
        limitations=[
            "Single run per condition. Materiality is an engineering policy, not statistical significance.",
            "Closed-loop throughput and latency changes may be coupled. Findings do not establish root cause.",
            "Condition labels are supplied by the operator and do not verify deployed application identity.",
            "The contract does not capture host resource contention or OS/network differences.",
        ],
        baseline_summary_sha256=baseline["proof"].get("summary_sha256"),
        candidate_summary_sha256=candidate["proof"].get("summary_sha256"),
    )
