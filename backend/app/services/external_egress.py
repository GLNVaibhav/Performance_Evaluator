"""Independently configured, fixed-destination HTTPS GET policy."""

import hashlib
import ipaddress
import json
import os
import re
from dataclasses import dataclass

from app.schemas.external_targets import ExternalTargetDraft, is_exact_path

GATEWAY_ERROR_STATUS = 599
GATEWAY_PACING_S = 1.0
GATEWAY_MEASUREMENT_POLICY = "external-pinned-https-paced-v4"


class EgressPolicyError(ValueError):
    pass


@dataclass(frozen=True)
class PinnedTarget:
    origin: str
    address: str
    paths: frozenset[str]

    @property
    def identifier(self) -> str:
        policy = json.dumps([self.origin, self.address, sorted(self.paths)], separators=(",", ":"))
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
            if (host != origin or not address.is_global or address.is_multicast or address.is_reserved
                    or not isinstance(paths, list) or not 1 <= len(paths) <= 16
                    or not all(isinstance(path, str) and is_exact_path(path) for path in paths)):
                raise ValueError
            target = PinnedTarget(host, str(address), frozenset(paths))
            pins[target.identifier] = target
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
