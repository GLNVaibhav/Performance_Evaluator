"""RealK6PerformanceEngine: implements app.services.performance_engine.PerformanceEngine.

This is the ONLY class the backend ever touches (via engine_provider.py).
Everything else in this package is a private implementation detail.

execute() never raises for a legitimate performance failure -- that is
expressed as EngineExecutionOutcome(summary_exists=True, threshold_status=FAIL).
It raises (or returns summary_exists=False) only for genuine execution
failure: unreachable target/spec, unresolvable endpoint, unsupported
payload schema, k6 not found, subprocess crash, timeout, or an unusable
results.json. See performance_engine_interface.md.
"""
from __future__ import annotations

import logging
import json
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app.core.config import K6_BINARY, K6_EXECUTION_TIMEOUT_S
from app.schemas.auth import AuthConfig, AuthType
from app.schemas.test_plan import TargetConfig, TestPlan
from app.schemas.test_result import EngineExecutionOutcome
from app.services.artifact_storage import MAX_SCRIPT_BYTES
from app.services.execution_admission import enrolled_run, probe_bounds
from app.services.external_egress import (
    EgressPolicyError, GATEWAY_ERROR_STATUS, GATEWAY_MEASUREMENT_POLICY, GATEWAY_PACING_S,
    ISOLATED_PACING_S, ISOLATED_POLICY, GatewayAccounting, GatewayWorkload, gateway_key, gateway_origin,
)
from app.services.external_execution import active_external, external_duration
from app.services.auth_headers import build_auth_env, build_auth_headers
from app.services.k6_engine.comparison_evidence import record_evidence
from app.services.k6_engine.endpoint_resolver import ResolutionError
from app.services.k6_engine.k6_runner import run_k6
from app.services.k6_engine.metrics_parser import MetricsParseError, parse_results
from app.services.k6_engine.openapi_loader import EndpointSpec, NormalizedOpenAPI, OpenAPILoadError, load_campaign_openapi, load_normalized
from app.services.k6_engine.payload_generator import UnsupportedSchemaError
from app.services.k6_engine.script_renderer import build_endpoint_tags, render_script
from app.services.k6_engine.threshold_evaluator import evaluate_threshold, localize_failures
from app.services.secret_redaction import redact_secrets
from app.services.target_auth_secrets import auth_secret_values
from app.services.run_approval import plan_binding

# Every failure mode above this line that means "the plan could not even
# be turned into a runnable script" collapses to one execution-failure
# outcome -- the caller (run_service) doesn't need to distinguish *why*
# script preparation failed, only that it did, before any k6 process ran.
_PRE_EXECUTION_ERRORS = (OpenAPILoadError, ResolutionError, UnsupportedSchemaError, EgressPolicyError)


class RealK6PerformanceEngine:
    def execute(
        self,
        plan: TestPlan,
        target: TargetConfig,
        artifact_directory: Path,
    ) -> EngineExecutionOutcome:
        started_at = datetime.now(timezone.utc)
        artifact_directory.mkdir(parents=True, exist_ok=True)

        bounds = probe_bounds.get()
        enrolled = enrolled_run.get()
        external = active_external.get()
        transport_target = target
        constrained = bounds or enrolled or external
        if constrained and shutil.disk_usage(artifact_directory).free < 64 * 1024 * 1024:
            return EngineExecutionOutcome(
                exit_code=-1, summary_exists=False, started_at=started_at,
                finished_at=datetime.now(timezone.utc), error_message="Insufficient artifact disk space",
            )
        try:
            if external:
                transport_target = TargetConfig(
                    base_url=f"{gateway_origin()}/targets/{external.pin.identifier}",
                    auth=AuthConfig(type=AuthType.api_key_header, header_name="X-Perf-External-Key", api_key=gateway_key()),
                )
                spec = NormalizedOpenAPI([
                    EndpointSpec(path=path, method="get", operation_id=None, request_schema=None)
                    for path in plan.selected_endpoints
                ], {})
            else:
                spec = load_campaign_openapi(target.base_url) if bounds else load_normalized(
                    target.base_url,
                    openapi_url=target.openapi_url,
                    headers=build_auth_headers(target.auth),
                    **({"local_only": True} if enrolled else {}),
                )
            endpoint_tags = build_endpoint_tags(plan, spec)
            if bounds:
                if {tag.endpoint: tag.method for tag in endpoint_tags} != bounds.methods:
                    raise ResolutionError("Resolved methods differ from approved campaign")
            if external:
                script = render_script(plan, transport_target, spec, follow_redirects=False,
                                       pacing_s=ISOLATED_PACING_S if external.isolated else GATEWAY_PACING_S,
                                       gateway_metrics=True,
                                       isolated_ramp_down=external.isolated)
            else:
                script = render_script(plan, target, spec, follow_redirects=False) if bounds or enrolled else render_script(plan, target, spec)
        except _PRE_EXECUTION_ERRORS as exc:
            finished_at = datetime.now(timezone.utc)
            # Defense in depth: `exc` originates from an OpenAPI fetch that
            # may have carried an auth header (build_auth_headers above).
            # httpx/JSON-decode exceptions don't echo header values in
            # practice, but this message is never trusted blindly -- see
            # app/services/secret_redaction.py's module docstring.
            message = redact_secrets(f"could not prepare k6 script: {exc}", auth_secret_values(target))
            return EngineExecutionOutcome(
                exit_code=-1,
                summary_exists=False,
                stdout_log_path=None,
                stderr_log_path=None,
                started_at=started_at,
                finished_at=finished_at,
                error_message=message,
            )

        script_path = artifact_directory / "script.js"
        script_bytes = script.encode("utf-8")
        if constrained and len(script_bytes) > MAX_SCRIPT_BYTES:
            return EngineExecutionOutcome(
                exit_code=-1, summary_exists=False, started_at=started_at,
                finished_at=datetime.now(timezone.utc), error_message="Rendered script exceeds artifact size budget",
            )
        script_path.write_bytes(script_bytes)

        wall_start = time.monotonic()
        timeout = K6_EXECUTION_TIMEOUT_S
        runner_options = {"isolated_campaign": True} if enrolled or external else {}
        if external:
            timeout = min(timeout, external_duration(plan) + 8)
        if bounds:
            pending_cancel = bounds.cancelled()
            remaining = bounds.deadline - time.monotonic()
            if pending_cancel or remaining < bounds.duration + 1:
                return EngineExecutionOutcome(
                    exit_code=-1, summary_exists=False, started_at=started_at,
                    finished_at=datetime.now(timezone.utc),
                    error_message="Campaign cancelled or budget exhausted before subprocess launch",
                )
            timeout = min(timeout, bounds.duration + (8 if external else 4), remaining)
            runner_options["isolated_campaign"] = True
            runner_options["campaign_deadline"] = bounds.deadline
            runner_options["minimum_remaining_s"] = bounds.duration + 1
            if external:
                runner_options["cancelled"] = bounds.cancelled
        env = build_auth_env(transport_target.auth)
        lease = None
        accounting = None
        lease_url = None
        service_headers = {}
        if external and external.isolated:
            lease_url = f"{gateway_origin()}/workload"
            service_headers = {"X-Perf-External-Key": gateway_key()}
            request = GatewayWorkload(
                pin=external.pin.identifier, paths=plan.selected_endpoints,
                duration_s=int(external_duration(plan)),
                slots=plan.target_vus,
                starts_per_second=external.policy.starts_per_second,
                approval_binding=plan_binding(plan, target, external_binding=external.binding),
            )
            try:
                response = httpx.post(lease_url, json=request.model_dump(), headers=service_headers,
                                      timeout=2, trust_env=False)
                response.raise_for_status()
                lease = response.json()["lease"]
                if not isinstance(lease, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", lease):
                    raise ValueError("Invalid workload lease")
                env = build_auth_env(AuthConfig(
                    type=AuthType.api_key_header, header_name="X-Perf-External-Key", api_key=lease,
                ))
            except (httpx.HTTPError, ValueError, TypeError, KeyError):
                return EngineExecutionOutcome(
                    exit_code=-1, summary_exists=False, started_at=started_at,
                    finished_at=datetime.now(timezone.utc), error_message="Isolated gateway admission denied",
                )
        try:
            outcome = run_k6(script_path=script_path, artifact_directory=artifact_directory,
                             k6_binary=K6_BINARY, timeout_s=timeout, env=env, **runner_options)
        finally:
            if lease is not None:
                try:
                    closure = httpx.delete(lease_url, headers={**service_headers, "X-Perf-Lease": lease},
                                          timeout=9, trust_env=False)
                    closure.raise_for_status()
                    accounting = GatewayAccounting.model_validate(closure.json())
                    (artifact_directory / "gateway-accounting.json").write_text(
                        json.dumps(accounting.model_dump()), encoding="utf-8",
                    )
                except (httpx.HTTPError, ValueError):
                    pass  # Gateway expiration still bounds the lease.
        duration_s = time.monotonic() - wall_start

        # BLOCKER 2 fix: exit_code != 0 is an execution failure regardless
        # of whether results.json exists. A present results.json does not
        # override a failed process -- see performance_engine_interface.md
        # and the frozen order of authority in the remediation brief:
        # timeout / non-zero exit / missing results / malformed results
        # ALL precede "parse metrics and evaluate thresholds".
        if outcome.exit_code != 0 or not outcome.results_exists:
            return EngineExecutionOutcome(
                exit_code=outcome.exit_code,
                summary_exists=False,
                stdout_log_path=str(outcome.stdout_path),
                stderr_log_path=str(outcome.stderr_path),
                started_at=outcome.started_at,
                finished_at=outcome.finished_at,
                error_message=outcome.error_message
                or f"k6 exited with non-zero status {outcome.exit_code}",
            )

        try:
            if constrained and outcome.results_path.stat().st_size > 8 * 1024 * 1024:
                raise MetricsParseError("k6 summary exceeds the 8 MiB measurement limit")
            metrics = parse_results(outcome.results_path, duration_s, endpoint_tags)
            if lease is not None:
                if accounting is None:
                    raise MetricsParseError("Isolated gateway accounting unavailable")
                if accounting.rejected:
                    raise MetricsParseError("Isolated gateway policy limited the workload")
                if accounting.transport_failures:
                    raise MetricsParseError("Isolated upstream transport failed")
                if (accounting.pending or accounting.dispatched != accounting.upstream_responses
                        or accounting.upstream_responses != metrics.total_requests):
                    raise MetricsParseError("Incomplete isolated gateway measurements")
            if external and (metrics.status_codes.get(str(GATEWAY_ERROR_STATUS)) or metrics.status_codes.get("0")):
                raise MetricsParseError("External gateway rejected a request or could not reach the approved target")
        except MetricsParseError as exc:
            return EngineExecutionOutcome(
                exit_code=outcome.exit_code,
                summary_exists=False,
                stdout_log_path=str(outcome.stdout_path),
                stderr_log_path=str(outcome.stderr_path),
                started_at=outcome.started_at,
                finished_at=outcome.finished_at,
                error_message=str(exc),
            )

        threshold_status = evaluate_threshold(metrics, plan)
        threshold_violations = localize_failures(metrics, plan)
        try:
            profile = ISOLATED_POLICY if external and external.isolated else GATEWAY_MEASUREMENT_POLICY
            policy = {"request_policy": f"{profile}:{external.binding}",
                      "ignore_ambient_k6_overrides": True} if external else {}
            record_evidence(artifact_directory, K6_BINARY, target, endpoint_tags, **policy)
        except OSError:
            # Measurement is still valid. Comparisons will report the missing evidence.
            logging.getLogger(__name__).warning("Could not record comparison evidence")

        return EngineExecutionOutcome(
            exit_code=outcome.exit_code,
            summary_exists=True,
            metrics=metrics,
            threshold_status=threshold_status,
            threshold_violations=threshold_violations,
            raw_output_path=None,  # NDJSON not part of the MVP contract (section 4)
            summary_path=str(outcome.results_path),
            stdout_log_path=str(outcome.stdout_path),
            stderr_log_path=str(outcome.stderr_path),
            started_at=outcome.started_at,
            finished_at=outcome.finished_at,
            error_message=None,
        )
