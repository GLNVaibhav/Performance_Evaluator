"""Canonical bindings for one-use, time-limited local operator approval."""

import hashlib
import hmac
import json
import os

from app.schemas.test_plan import TargetConfig, TestPlan


def plan_binding(plan: TestPlan, target: TargetConfig, *, external_binding: str | None = None) -> str:
    # Hash with a server-held key so low-entropy target credentials cannot
    # be tested offline using an exported approval record alone.
    payload = {
        "version": "local-run-approval-v1",
        "plan": plan.model_dump(mode="json"),
        "target": target.model_dump(mode="json"),
        "auth_fingerprint": credential_digest(target),
    }
    if external_binding is not None:
        payload["external_policy"] = external_binding
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hmac.new(_binding_key(), encoded, hashlib.sha256).hexdigest()


def _binding_key() -> bytes:
    return os.environ["PERF_OPERATOR_TOKEN_SHA256"].encode("ascii")


def credential_digest(target: TargetConfig) -> str:
    from app.services.auth_headers import build_auth_headers

    headers = build_auth_headers(target.auth)
    encoded = json.dumps(headers, sort_keys=True, separators=(",", ":")).encode()
    return hmac.new(_binding_key(), encoded, hashlib.sha256).hexdigest()
