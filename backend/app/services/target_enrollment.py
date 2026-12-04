"""Operator-enrolled browser API targets. Exact literal origins avoid DNS ambiguity."""

import os
import re
from urllib.parse import urlsplit

from app.schemas.auth import AuthType
from app.schemas.test_plan import TargetConfig
from app.services.target_url_safety import TargetURLSafetyError


def validate_enrolled_target(target: TargetConfig) -> None:
    allowed_ports = os.getenv("PERF_LOCAL_TARGET_PORTS", "8080").split(",")
    origin = target.base_url.rstrip("/")
    if not re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}", origin):
        raise TargetURLSafetyError("Target must be an enrolled literal IPv4 loopback origin")
    port = origin.rsplit(":", 1)[1]
    if int(port) > 65535 or port not in {entry.strip() for entry in allowed_ports}:
        raise TargetURLSafetyError("Target port is not enrolled")
    if target.auth and target.auth.type == AuthType.api_key_header:
        name = target.auth.header_name or ""
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) or name.lower() in {
            "host", "connection", "transfer-encoding", "content-length", "accept-encoding",
            "upgrade", "proxy-authorization", "proxy-connection", "trailer", "te",
        }:
            raise TargetURLSafetyError("Target authentication header is unsupported")
    if target.openapi_url:
        parsed = urlsplit(target.openapi_url)
        if (f"{parsed.scheme}://{parsed.netloc}" != origin
                or parsed.path != "/openapi.json" or parsed.query or parsed.fragment):
            raise TargetURLSafetyError("OpenAPI URL must be the enrolled target's /openapi.json")
