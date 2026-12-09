"""OpenAI-compatible transport for typed performance claim proposals."""
import json
from contextlib import nullcontext
from enum import StrEnum
from time import monotonic

import httpx
from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictStr, ValidationError

from app.core.config import (
    LLM_ANALYSIS_MAX_TOKENS, LLM_ANALYSIS_TIMEOUT_S, LLM_API_KEY, LLM_BASE_URL, LLM_MODEL,
)
from app.schemas.intelligence import Registry
from app.services.provider_configuration import is_openrouter_endpoint, is_provider_endpoint

MAX_RESPONSE_BYTES = 64 * 1024
SYSTEM_PROMPT = (
    'Select one to six useful observations about the measured performance. Prefer request count, '
    'p95 latency, error rate, throughput, and the verdict where present. '
    'Respond with only a JSON object of the form {"claims":[{"ref":"e1","value":14}]}. '
    'Use the actual refs from the evidence. Copy each value exactly, keeping its type and precision. '
    'Do not calculate new values or include text, causes, diagnoses, or actions.'
)


class AnalysisFailureCode(StrEnum):
    MISSING_CONFIGURATION = "missing_configuration"
    INVALID_CONFIGURATION = "invalid_configuration"
    AUTHENTICATION = "provider_authentication_rejected"
    FORBIDDEN = "provider_access_rejected"
    CREDITS = "provider_insufficient_credits"
    RATE_LIMITED = "provider_rate_limited"
    UNAVAILABLE = "provider_unavailable"
    REQUEST_REJECTED = "provider_request_rejected"
    CONNECTION_TIMEOUT = "provider_connection_timeout"
    RESPONSE_TIMEOUT = "provider_response_timeout"
    UNSUPPORTED_FORMAT = "provider_unsupported_response_format"
    TOKEN_EXHAUSTION = "provider_token_exhaustion"
    EMPTY = "provider_empty_response"
    MALFORMED = "malformed_response"
    ENCODING = "provider_unsupported_response_encoding"
    OVERSIZED = "oversized_response"
    SCHEMA = "schema_validation_failure"
    EVIDENCE = "evidence_validation_rejection"


REJECTED_RESPONSES = {
    AnalysisFailureCode.EMPTY, AnalysisFailureCode.MALFORMED, AnalysisFailureCode.ENCODING,
    AnalysisFailureCode.OVERSIZED, AnalysisFailureCode.SCHEMA, AnalysisFailureCode.EVIDENCE,
}


class ProviderFailure(Exception):
    """Carries only a fixed diagnostic code."""

    def __init__(self, code: AnalysisFailureCode):
        self.code = AnalysisFailureCode(code)
        super().__init__(self.code.value)


class _Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    ref: str
    value: StrictFloat | StrictStr


class _SelectionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    claims: list[_Selection] = Field(min_length=1, max_length=6)


def _provider_failure(status: int, error: object = None) -> ProviderFailure:
    codes = {
        401: AnalysisFailureCode.AUTHENTICATION,
        402: AnalysisFailureCode.CREDITS,
        403: AnalysisFailureCode.FORBIDDEN,
        408: AnalysisFailureCode.RESPONSE_TIMEOUT,
        429: AnalysisFailureCode.RATE_LIMITED,
    }
    if status in codes:
        return ProviderFailure(codes[status])
    if status in (400, 404, 422) and isinstance(error, dict):
        # Inspect only the error category hints. Never return or log provider text.
        message = error.get("message")
        hint = message.lower() if isinstance(message, str) else ""
        if (any(field in hint for field in ("response_format", "json_object", "json mode"))
                and any(term in hint for term in ("not support", "unsupported", "not available"))):
            return ProviderFailure(AnalysisFailureCode.UNSUPPORTED_FORMAT)
    if 400 <= status < 500:
        return ProviderFailure(AnalysisFailureCode.REQUEST_REJECTED)
    return ProviderFailure(AnalysisFailureCode.UNAVAILABLE)


def _error_status(error: object) -> int:
    code = error.get("code") if isinstance(error, dict) else None
    return code if type(code) is int and 400 <= code <= 599 else 500


def _parse_response(body: bytearray) -> _SelectionResponse:
    if not body.strip():
        raise ProviderFailure(AnalysisFailureCode.EMPTY)
    try:
        envelope = json.loads(body)
        if "error" in envelope:
            error = envelope["error"]
            raise _provider_failure(_error_status(error), error)
        choice = envelope["choices"][0]
        if "error" in choice:
            error = choice["error"]
            raise _provider_failure(_error_status(error), error)
        if choice.get("finish_reason") == "length":
            raise ProviderFailure(AnalysisFailureCode.TOKEN_EXHAUSTION)
        if choice.get("finish_reason") in ("error", "content_filter", "tool_calls"):
            raise ProviderFailure(AnalysisFailureCode.REQUEST_REJECTED)
        content = choice["message"].get("content")
    except (AttributeError, KeyError, IndexError, TypeError, ValueError, RecursionError):
        raise ProviderFailure(AnalysisFailureCode.MALFORMED) from None
    if content is None or isinstance(content, str) and not content.strip():
        raise ProviderFailure(AnalysisFailureCode.EMPTY)
    if not isinstance(content, str):
        raise ProviderFailure(AnalysisFailureCode.MALFORMED)
    content = content.strip()
    fence = chr(96) * 3
    if content.startswith(fence + "json") and content.endswith(fence):
        content = content[7:-3].strip()
    try:
        parsed = json.loads(content)
    except (ValueError, RecursionError):
        raise ProviderFailure(AnalysisFailureCode.MALFORMED) from None
    try:
        return _SelectionResponse.model_validate(parsed)
    except ValidationError:
        raise ProviderFailure(AnalysisFailureCode.SCHEMA) from None


class AIResultAnalyzer:
    def __init__(self, *, api_key=None, model=None, base_url=None, timeout_s=None, max_tokens=None, http_client=None):
        self._api_key = LLM_API_KEY if api_key is None else api_key
        self._model = LLM_MODEL if model is None else model
        self._base_url = (LLM_BASE_URL if base_url is None else base_url).rstrip("/")
        self._timeout = min(90, max(0.1, LLM_ANALYSIS_TIMEOUT_S if timeout_s is None else timeout_s))
        self._max_tokens = min(16384, max(256, LLM_ANALYSIS_MAX_TOKENS if max_tokens is None else max_tokens))
        self._client = http_client

    def analyze(self, registry: Registry) -> object:
        if not self._api_key.strip():
            raise ProviderFailure(AnalysisFailureCode.MISSING_CONFIGURATION)
        if not self._model.strip() or not is_provider_endpoint(self._base_url):
            raise ProviderFailure(AnalysisFailureCode.INVALID_CONFIGURATION)

        # Only request-local references and evidence descriptors leave the application.
        evidence = [entry for entry in registry.entries if entry.kind != "provenance"][:256]
        by_ref = {f"e{index}": entry for index, entry in enumerate(evidence, 1)}
        rows = [
            {"ref": ref, **entry.model_dump(exclude={"id", "source_id", "path"}, exclude_none=True)}
            for ref, entry in by_ref.items()
        ]
        if registry.context == "comparison":
            for row, entry in zip(rows, evidence, strict=True):
                measure = entry.path.rsplit(".", 1)[-1]
                if measure in {"baseline", "candidate", "absolute", "relative_percent", "percentage_points"}:
                    row["comparison_measure"] = measure
        payload = {
            "model": self._model, "temperature": 0, "max_tokens": self._max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(rows, allow_nan=False, separators=(",", ":"))},
            ],
        }
        if is_openrouter_endpoint(self._base_url):
            payload["reasoning"] = {"exclude": True}

        proposal = _parse_response(self._request(payload))
        claims = []
        for selection in proposal.claims:
            entry = by_ref.get(selection.ref)
            if entry is None or entry.value != selection.value:
                raise ProviderFailure(AnalysisFailureCode.EVIDENCE)
            claim = entry.model_dump(exclude={"path", "id"})
            claims.append({**claim, "evidence_id": entry.id, "category": "OBSERVED"})
        return {"claims": claims}

    def _request(self, payload) -> bytearray:
        context = nullcontext(self._client) if self._client is not None else httpx.Client(trust_env=False)
        deadline = monotonic() + self._timeout
        timeout = httpx.Timeout(self._timeout, connect=min(self._timeout, 10))
        try:
            with context as client, client.stream(
                "POST", self._base_url + "/chat/completions",
                headers={"Authorization": f"Bearer {self._api_key}", "Accept-Encoding": "identity"},
                json=payload, timeout=timeout, follow_redirects=False,
            ) as response:
                status = response.status_code
                if not response.is_success and status not in (400, 404, 422):
                    raise _provider_failure(status)
                encoded = response.headers.get("Content-Encoding", "identity").lower() != "identity"
                if encoded:
                    if not response.is_success:
                        raise _provider_failure(status)
                    raise ProviderFailure(AnalysisFailureCode.ENCODING)
                body = bytearray()
                for chunk in response.iter_bytes():
                    if monotonic() > deadline:
                        raise ProviderFailure(AnalysisFailureCode.RESPONSE_TIMEOUT)
                    if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                        if not response.is_success:
                            raise _provider_failure(status)
                        raise ProviderFailure(AnalysisFailureCode.OVERSIZED)
                    body.extend(chunk)
                if monotonic() > deadline:
                    raise ProviderFailure(AnalysisFailureCode.RESPONSE_TIMEOUT)
                if not response.is_success:
                    try:
                        error = json.loads(body).get("error")
                    except (AttributeError, ValueError, RecursionError):
                        error = None
                    raise _provider_failure(status, error)
                return body
        except httpx.ConnectTimeout:
            raise ProviderFailure(AnalysisFailureCode.CONNECTION_TIMEOUT) from None
        except httpx.TimeoutException:
            raise ProviderFailure(AnalysisFailureCode.RESPONSE_TIMEOUT) from None
        except httpx.HTTPError:
            raise ProviderFailure(AnalysisFailureCode.UNAVAILABLE) from None
