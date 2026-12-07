"""Analysis of persisted measurements, without execution or target access."""
import hashlib
import json
import re
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
from uuid import uuid4

from pydantic import ValidationError

from app.schemas.comparison import Comparison
from app.schemas.intelligence import AnalysisSnapshot, Evidence, Insight, Proposal, Registry
from app.schemas.test_result import TestResult
from app.services.ai_analyzer import ProviderFailure
from app.services.k6_engine.comparison_evidence import MANIFEST
from app.services.regression import FAMILIES, PLAN_FIELDS, PROOF_FIELDS, UNITS, measurement

METRICS = {**UNITS, "p75_ms": "ms", "p90_ms": "ms", "duration_s": "s"}
DEMO_PATHS = {"/products", "/products/{id}", "/checkout", "/cart", "/login"}
METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}


def endpoint_label(method, path, index):
    return f"{method} {path}" if method in METHODS and path in DEMO_PATHS else f"Endpoint {index}"


class EvidenceBuilder:
    def __init__(self, context, subject, *, insufficient=False):
        self.registry = Registry(context=context, subject_id=subject, entries=[], limitations=[
            "A single measured experiment or pair cannot establish statistical significance or production capacity.",
            "Infrastructure telemetry is unavailable. Evidence validation does not establish root cause.",
        ], insufficient=insufficient)

    def add(self, path, metric, value, unit, kind, *, source=None, endpoint=None, signed=False):
        if value is None:
            return
        if signed:
            if not isinstance(value, (int, float)) or not isfinite(value):
                return
        elif isinstance(value, (int, float)) and measurement(value, unit) is None:
            return
        source = source or self.registry.subject_id
        direction = None
        if signed:
            direction = "increase" if value > 0 else "decrease" if value < 0 else "unchanged"
        identity = json.dumps([self.registry.version, self.registry.subject_id, source, path,
                               value, unit, kind, endpoint], ensure_ascii=True, allow_nan=False)
        evidence = Evidence(id=hashlib.sha256(identity.encode()).hexdigest(), source_id=source,
                            path=path, metric=metric, value=value, unit=unit, kind=kind,
                            endpoint=endpoint, direction=direction)
        self.registry.entries.append(evidence)

    def metrics(self, prefix, values, endpoint=None):
        for metric, unit in METRICS.items():
            value = measurement(values.get(metric), unit)
            self.add(f"{prefix}.{metric}", metric, value, unit, "measured", endpoint=endpoint)


def run_registry(run_id: str, result: TestResult, plan, artifact_dir: Path) -> Registry:
    b = EvidenceBuilder("run", run_id)
    values = result.metrics.model_dump()
    b.add("state", "execution_status", "COMPLETED", "state", "derived")
    b.add("threshold_status", "threshold_verdict", result.threshold_status.value, "verdict", "derived")
    b.metrics("metrics", values)
    if any(measurement(values.get(name), unit) is None for name, unit in UNITS.items()):
        b.registry.limitations.append("Some canonical aggregate measurements are unavailable or invalid.")
    b.registry.insufficient = not any(
        entry.kind == "measured" and entry.metric != "duration_s" for entry in b.registry.entries
    )
    for index, row in enumerate(result.metrics.per_endpoint, 1):
        b.metrics(f"endpoints.{index}", row.model_dump(), endpoint_label(row.method, row.endpoint, index))
    if not result.metrics.per_endpoint:
        b.registry.limitations.append("No endpoint-attributed measurements were recorded.")
    for code, count in sorted(result.metrics.status_codes.items()):
        if re.fullmatch(r"[1-5][0-9]{2}", code):
            b.add(f"status.{code}", f"http_{code}_responses", count, "requests", "measured")
    if plan:
        b.add("plan.target_vus", "configured_vus", plan.target_vus, "VUs", "configured")
        b.add("plan.objective_type", "objective_type", plan.objective_type.value, "objective", "configured")
        for field in ("duration", "ramp_duration", "hold_duration"):
            value = getattr(plan, field, None)
            if value and re.fullmatch(r"[0-9]+(?:ms|s|m|h)", value):
                b.add(f"plan.{field}", f"configured_{field}", value, "duration", "configured")
        b.add("plan.thresholds.p95_latency_ms", "p95_limit", plan.thresholds.p95_latency_ms, "ms", "configured")
        b.add("plan.thresholds.error_rate", "error_rate_limit", plan.thresholds.error_rate, "fraction", "configured")
    else:
        b.registry.limitations.append("The original workload plan is unavailable.")
    for index, violation in enumerate(result.threshold_violations):
        unit = "ms" if violation.metric == "p95_latency_ms" else UNITS.get(violation.metric)
        if unit is None:
            continue
        scope = next((endpoint_label(row.method, row.endpoint, i)
                      for i, row in enumerate(result.metrics.per_endpoint, 1)
                      if row.endpoint == violation.scope), None)
        if scope is None and violation.scope != "overall":
            continue
        b.add(f"violations.{index}.observed", f"{violation.metric}_threshold_breach",
              violation.observed, unit, "derived", endpoint=scope)
        b.add(f"violations.{index}.limit", f"{violation.metric}_violated_limit",
              violation.threshold, unit, "configured", endpoint=scope)
    if (artifact_dir / "results.json").is_file():
        b.add("artifacts.results", "raw_summary_reference", "results.json", "artifact", "provenance")
    else:
        b.registry.limitations.append("The raw summary is unavailable. Evidence uses the persisted result.")
    try:
        manifest = json.loads((artifact_dir / MANIFEST).read_text(encoding="utf-8"))
        if manifest.get("version") == 1 and manifest.get("engine") == "real-k6":
            b.add("execution.engine", "engine", "real-k6", "engine", "provenance")
            for key in ("binary_sha256", "summary_sha256", "script_sha256"):
                value = manifest.get(key)
                if isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value):
                    b.add(f"execution.{key}", key, value, "sha256", "provenance")
    except (OSError, ValueError, AttributeError):
        b.registry.limitations.append("Detailed execution provenance was not recorded.")
    return b.registry


def comparison_registry(c: Comparison) -> Registry:
    usable = c.compatibility == "COMPATIBLE" and c.classification != "INSUFFICIENT_EVIDENCE"
    b = EvidenceBuilder("comparison", c.comparison_id, insufficient=not usable)
    b.add("classification", "regression_classification", c.classification, "verdict", "derived")
    b.add("compatibility", "compatibility", c.compatibility, "state", "derived")
    b.add("policy_version", "comparison_policy", c.policy_version, "version", "provenance")
    if c.missing_evidence:
        b.registry.limitations.append("The comparison records missing evidence. Inspect its compatibility findings.")
    if not usable:
        b.registry.limitations.append("A defensible regression conclusion is unavailable for this pair.")
    for item in c.findings:
        known = {*PLAN_FIELDS, *PROOF_FIELDS, "target identity", "request configuration",
                 "measurement policy", "provenance", "result", "plan", "results.json", "script.js"}
        field = item.field if item.field in known else "unavailable detail"
        b.add(f"compatibility.{len(b.registry.entries)}", "compatibility_finding",
              f"{field}: {item.kind}", "state", "derived")
    for side, sha in (("baseline", c.baseline_summary_sha256), ("candidate", c.candidate_summary_sha256)):
        if sha and re.fullmatch(r"[a-f0-9]{64}", sha):
            b.add(f"{side}.summary_sha256", "raw_summary_sha256", sha, "sha256", "provenance")
    for side, condition in (("baseline", c.baseline_condition), ("candidate", c.candidate_condition)):
        if condition.demo_mode:
            b.add(f"{side}.demo_mode", "operator_demo_mode", condition.demo_mode, "condition", "configured")

    def add_rows(prefix, rows, endpoint=None):
        for metric, row in rows.items():
            if metric not in UNITS:
                continue
            for side, source in (("baseline", c.baseline_run_id), ("candidate", c.candidate_run_id)):
                b.add(f"{prefix}.{metric}.{side}", metric, getattr(row, side), UNITS[metric],
                      "measured", source=source, endpoint=endpoint)
            if not usable:
                continue
            for attr, unit in (("absolute", UNITS[metric]), ("relative_percent", "%"), ("percentage_points", "pp")):
                b.add(f"{prefix}.{metric}.{attr}", metric, getattr(row, attr), unit, "derived",
                      endpoint=endpoint, signed=True)
            if row.finding == "REGRESSION":
                b.add(f"{prefix}.{metric}.finding", f"{metric}_policy_finding", row.finding, "state",
                      "derived", endpoint=endpoint)

    add_rows("metrics", c.metrics)
    for i, row in enumerate(c.endpoints, 1):
        add_rows(f"endpoints.{i}", row.metrics, endpoint_label(row.method, row.endpoint, i))
    return b.registry


def opaque_entries(registry: Registry) -> Registry:
    # Provider-facing view excludes local paths and arbitrary metadata.
    endpoints = sorted({e.endpoint for e in registry.entries if e.endpoint})
    aliases = {endpoint: f"endpoint_{i}" for i, endpoint in enumerate(endpoints, 1)}
    return registry.model_copy(update={"entries": [
        e.model_copy(update={"endpoint": aliases.get(e.endpoint)})
        for e in registry.entries if e.kind != "provenance"
    ][:256]})


def validate_claims(raw: object, registry: Registry) -> list[str]:
    proposal = Proposal.model_validate(raw)
    by_id = {entry.id: entry for entry in opaque_entries(registry).entries}
    selected = []
    for claim in proposal.claims:
        entry = by_id.get(claim.evidence_id)
        if entry is None:
            raise ValueError("unknown_reference")
        for key in ("source_id", "metric", "value", "unit", "kind", "endpoint", "direction"):
            if getattr(claim, key) != getattr(entry, key):
                raise ValueError("claim_evidence_mismatch")
        if entry.id not in selected:
            selected.append(entry.id)
    return selected


def observed(e: Evidence) -> Insight:
    name = e.metric.replace("_", " ")
    scope = f" for {e.endpoint}" if e.endpoint else ""
    value = format(e.value, ".8g") if isinstance(e.value, float) else e.value
    if e.unit == "fraction" and isinstance(e.value, float):
        value, unit = format(e.value * 100, ".8g"), "%"
    else:
        unit = e.unit if isinstance(e.value, float) else ""
    direction = f" {e.direction}" if e.direction else ""
    return Insight(category="OBSERVED", text=f"{name}{scope}{direction}: {value} {unit}".strip() + ".",
                   evidence_ids=[e.id])


def snapshot(registry: Registry, mode: str, analyzer) -> AnalysisSnapshot:
    selected = []
    reason = None
    validation = "not_requested"
    source = "deterministic"
    if mode == "provider" and not registry.insufficient:
        try:
            selected = validate_claims(analyzer.analyze(opaque_entries(registry)), registry)
            validation, source = "accepted", "validated_provider"
        except ProviderFailure as exc:
            reason = str(exc)
            if reason not in {"missing_configuration", "invalid_configuration", "provider_timeout",
                              "malformed_response", "oversized_response", "provider_unavailable",
                              "provider_authentication_rejected", "provider_rate_limited"}:
                reason = "provider_unavailable"
            validation = "rejected" if reason in {"malformed_response", "oversized_response"} else "unavailable"
        except (ValidationError, ValueError, TypeError):
            reason, validation = "claims_rejected", "rejected"
        except Exception:
            reason, validation = "provider_unavailable", "unavailable"
    elif mode == "provider":
        reason, validation = "insufficient_evidence", "unavailable"

    entries = registry.entries
    verdict = next(e for e in entries if e.metric in {"threshold_verdict", "regression_classification"})
    relevant = [verdict]
    if registry.context == "run":
        relevant += [e for e in entries if e.path.startswith("violations.") or (
            e.endpoint is None and e.metric in {*FAMILIES, "total_requests"} and e.kind == "measured"
        )]
        relevant += [e for e in entries if e.endpoint and e.kind == "measured"
                     and e.metric in {"p95_ms", "error_rate"}][:16]
    else:
        relevant += [e for e in entries if e.metric in {"compatibility", "compatibility_finding"}
                     or e.metric.endswith("_policy_finding") or (
            e.endpoint is None and e.metric in FAMILIES and e.path.endswith(
                ".percentage_points" if e.metric == "error_rate" else ".absolute"
            )
        )]
    by_id = {e.id:e for e in entries}
    refs = list(dict.fromkeys([*(e.id for e in relevant), *selected]))
    findings = [observed(by_id[id_]) for id_ in refs]
    aggregate_regressions = {e.metric for e in relevant if e.endpoint is None and e.value == "REGRESSION"}
    if {"p95_ms_policy_finding", "rps_policy_finding"} <= aggregate_regressions:
        findings.append(Insight(category="INFERRED",
            text="Higher latency may contribute to lower throughput in the tested workload. The pair does not establish a cause.",
            evidence_ids=[e.id for e in relevant if e.metric in aggregate_regressions and e.endpoint is None]))
    findings.extend([
        Insight(category="UNKNOWN", text="The available evidence cannot establish an infrastructure root cause or production capacity.", evidence_ids=[verdict.id]),
        Insight(category="RECOMMENDATION", text="Review endpoint traces, resource utilization and application telemetry before attributing a cause.", evidence_ids=[verdict.id]),
    ])
    summary = "Authoritative threshold verdict" if registry.context == "run" else "Authoritative regression classification"
    return AnalysisSnapshot(
        id=uuid4().hex, created_at=datetime.now(timezone.utc), registry=registry, mode=source,
        status="insufficient_evidence" if registry.insufficient else "accepted",
        validation_status=validation, fallback_reason=reason,
        provider="openai-compatible" if mode == "provider" else None,
        validation_findings=[reason] if reason else [],
        summary=f"{summary}: {verdict.value}.", findings=findings,
    )
