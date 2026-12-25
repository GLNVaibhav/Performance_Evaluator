"""Independently configured, fixed-destination HTTPS GET policy."""

import hashlib
import ipaddress
import json
import os
import re
from dataclasses import dataclass
from time import time

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.external_targets import ExactPath, ExternalTargetDraft, is_exact_path

GATEWAY_ERROR_STATUS = 599
GATEWAY_PACING_S = 1.0
GATEWAY_MEASUREMENT_POLICY = "external-pinned-https-paced-v4"
ISOLATED_ORIGIN = "https://tls-fixture.example"
ISOLATED_ADDRESS = "93.184.222.34"
ISOLATED_POLICY = "external-isolated-https-v2"
ISOLATED_REQUESTS_PER_SECOND = 10
ISOLATED_PACING_S = 0.2


class GatewayWorkload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    pin: str = Field(pattern=r"^[0-9a-f]{64}$")
    approval_binding: str = Field(pattern=r"^[0-9a-f]{64}$")
    paths: list[ExactPath] = Field(min_length=1, max_length=16)
    duration_s: int = Field(ge=1, le=15)
    slots: int = Field(default=2, ge=1, le=2)
    starts_per_second: int = Field(default=10, ge=1, le=10)


class GatewayAccounting(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    dispatched: int = Field(ge=0, le=150)
    upstream_responses: int = Field(ge=0, le=150)
    transport_failures: int = Field(ge=0, le=150)
    pending: int = Field(ge=0, le=2)
    rejected: int = Field(ge=0)


class IsolatedPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    address: str
    max_duration_s: int = Field(default=5, ge=1, le=15)
    starts_per_second: int = Field(default=ISOLATED_REQUESTS_PER_SECOND, ge=1, le=10)


def isolated_policy(target: "PinnedTarget") -> IsolatedPolicy | None:
    if os.getenv("PERF_EXTERNAL_ISOLATED_PROFILE") != "1" or not target.origin.endswith(".example"):
        return None
    try:
        profiles = json.loads(os.getenv("PERF_EXTERNAL_ISOLATED_POLICIES") or
                              json.dumps({ISOLATED_ORIGIN: {"address": ISOLATED_ADDRESS}}))
        if not isinstance(profiles, dict) or len(profiles) > 16:
            return None
        policy = IsolatedPolicy.model_validate(profiles.get(target.origin))
        return policy if policy.address == target.address else None
    except (ValueError, TypeError, RecursionError):
        return None


class EgressPolicyError(ValueError):
    pass


@dataclass(frozen=True)
class PinnedTarget:
    origin: str
    address: str
    paths: frozenset[str]
    expires_at: int

    @property
    def identifier(self) -> str:
        policy = json.dumps([self.origin, self.address, sorted(self.paths), self.expires_at], separators=(",", ":"))
        return hashlib.sha256(policy.encode("ascii")).hexdigest()


def load_pins() -> dict[str, PinnedTarget]:
    """Only administrator configuration can grant outbound access."""
    try:
        raw = json.loads(os.getenv("PERF_EXTERNAL_PINS", "{}"))
        if not isinstance(raw, dict) or len(raw) > 16:
            raise ValueError
        pins = {}
        for origin, entry in raw.items():
            host = ExternalTargetDraft.normalize_origin(origin)
            address = ipaddress.IPv4Address(entry["address"])
            paths = entry["paths"]
            expires_at = entry["expires_at"]
            if (host != origin or not address.is_global or address.is_multicast or address.is_reserved
                    or not isinstance(paths, list) or not 1 <= len(paths) <= 16
                    or not all(isinstance(path, str) and is_exact_path(path) for path in paths)
                    or type(expires_at) is not int or expires_at <= 0):
                raise ValueError
            if expires_at <= time():
                continue
            target = PinnedTarget(host, str(address), frozenset(paths), expires_at)
            pins[target.identifier] = target
        if raw and not pins:
            raise ValueError
        return pins
    except (ValueError, TypeError, KeyError, RecursionError):
        raise EgressPolicyError("External destination policy is invalid") from None


def gateway_key() -> str:
    key = os.getenv("PERF_EXTERNAL_EGRESS_KEY", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", key):
        raise EgressPolicyError("External gateway credentials are not configured")
    return key


def gateway_origin() -> str:
    origin = os.getenv("PERF_EXTERNAL_GATEWAY_URL", "")
    if origin not in {"http://external-egress:8090", "http://127.0.0.1:8090"}:
        raise EgressPolicyError("External gateway is not configured")
    return origin
