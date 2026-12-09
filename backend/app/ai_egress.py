"""Private relay for OpenRouter chat completions. No target traffic goes through it."""
from __future__ import annotations

import hmac
import json
import os
from asyncio import Semaphore, timeout
from collections.abc import Callable
from pathlib import Path

import httpx
from fastapi import FastAPI, Request, Response

UPSTREAM = "https://openrouter.ai/api/v1/chat/completions"
MAX_BODY = 256 * 1024
MAX_RESPONSE = 64 * 1024
PROVIDER_ERRORS = {400, 401, 402, 403, 404, 408, 422, 429, 500, 502, 503, 504}


def _is_text_conversation(messages: object) -> bool:
    return (
        isinstance(messages, list)
        and 1 <= len(messages) <= 16
        and all(
            isinstance(message, dict)
            and message.keys() == {"role", "content"}
            and message["role"] in ("system", "user")
            and isinstance(message["content"], str)
            for message in messages
        )
    )


def create_app(proxy_token: str, read_key: Callable[[], str], model: str, *, transport=None) -> FastAPI:
    if len(proxy_token) < 43 or not proxy_token.isascii() or not model:
        raise ValueError("AI relay requires an internal token and model")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    slots = Semaphore(2)
    internal_auth = f"Bearer {proxy_token}".encode()

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.post("/v1/chat/completions")
    async def complete(request: Request):
        auth = request.headers.get("authorization", "").encode()
        if not hmac.compare_digest(auth, internal_auth):
            return Response(status_code=401)
        try:
            provider_key = read_key()
        except (OSError, UnicodeError):
            return Response(status_code=503)
        if not provider_key.startswith("sk-or-v1-") or not provider_key.isascii():
            return Response(status_code=503)
        if slots.locked():
            return Response(status_code=429)
        async with slots:
            try:
                async with timeout(5):
                    body = bytearray()
                    async for chunk in request.stream():
                        if len(body) + len(chunk) > MAX_BODY:
                            return Response(status_code=413)
                        body.extend(chunk)
                payload = json.loads(body)
            except (ValueError, RecursionError, TimeoutError):
                return Response(status_code=400)
            if (not isinstance(payload, dict) or payload.get("model") != model
                    or not {"messages", "model", "max_tokens"} <= payload.keys()
                    or not _is_text_conversation(payload["messages"])
                    or type(payload["max_tokens"]) is not int or not 1 <= payload["max_tokens"] <= 16384
                    or payload.keys() - {"model", "messages", "temperature", "max_tokens", "response_format", "reasoning"}):
                return Response(status_code=400)
            try:
                async with timeout(100), httpx.AsyncClient(
                    trust_env=False, follow_redirects=False, transport=transport,
                    timeout=httpx.Timeout(95, connect=8),
                ) as client, client.stream(
                    "POST", UPSTREAM, json=payload,
                    headers={"Authorization": f"Bearer {provider_key}", "Accept-Encoding": "identity"},
                ) as upstream:
                    if not upstream.is_success:
                        status = upstream.status_code
                        return Response(status_code=status if status in PROVIDER_ERRORS else 502)
                    if upstream.headers.get("content-encoding", "identity").lower() != "identity":
                        return Response(status_code=502)
                    data = bytearray()
                    async for chunk in upstream.aiter_raw():
                        if len(data) + len(chunk) > MAX_RESPONSE:
                            return Response(status_code=502)
                        data.extend(chunk)
                    if provider_key.encode() in data or proxy_token.encode() in data:
                        return Response(status_code=502)
                    return Response(bytes(data), media_type="application/json")
            except (httpx.TimeoutException, TimeoutError):
                return Response(status_code=504)
            except (httpx.HTTPError, ValueError, RecursionError):
                return Response(status_code=502)

    return app


def configured_app() -> FastAPI:
    return create_app(
        os.environ["LLM_RELAY_TOKEN"],
        lambda: Path(os.environ["OPENROUTER_KEY_FILE"]).read_text(encoding="utf-8").strip(),
        os.environ["LLM_MODEL"],
    )
