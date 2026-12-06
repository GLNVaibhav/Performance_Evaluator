"""Application access for a single explicitly configured local operator."""

import hashlib
import hmac
import os
import re
import time
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

bearer = HTTPBearer(auto_error=False)


def require_operator(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    verifier = os.getenv("PERF_OPERATOR_TOKEN_SHA256", "")
    expiration = os.getenv("PERF_OPERATOR_TOKEN_EXPIRES_AT", "")
    if not re.fullmatch(r"[a-f0-9]{64}", verifier) or not re.fullmatch(r"[0-9]{1,12}", expiration):
        raise HTTPException(503, "Local operator access is not configured")
    if credentials and re.fullmatch(r"[A-Za-z0-9_-]{43}", credentials.credentials):
        presented = hashlib.sha256(credentials.credentials.encode("ascii")).hexdigest()
        if time.time() < int(expiration) and hmac.compare_digest(presented, verifier):
            return
    raise HTTPException(401, "Operator credentials are invalid or expired",
                        headers={"WWW-Authenticate": "Bearer"})
