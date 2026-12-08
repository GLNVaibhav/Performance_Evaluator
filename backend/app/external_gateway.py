"""Private Compose sidecar that forwards bounded GETs to administrator pins."""

import asyncio
import hmac
import http.client
import socket
import ssl
import threading
from dataclasses import dataclass
from time import monotonic, perf_counter

from fastapi import FastAPI, Request, Response
from starlette.concurrency import run_in_threadpool

from app.services.external_egress import (
    EgressPolicyError, GATEWAY_ERROR_STATUS, GATEWAY_PACING_S, PinnedTarget, gateway_key, load_pins,
)

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
_lock = threading.Lock()
_last_request = float("-inf")
MAX_RESPONSE_BYTES = 1024 * 1024


def dial(address: str) -> socket.socket:
    raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    raw.settimeout(2)
    try:
        raw.connect((address, 443))
        if raw.getpeername()[0] != address:
            raise OSError("Connected peer does not match the approved pin")
        return raw
    except BaseException:
        raw.close()
        raise


class PinnedConnection(http.client.HTTPSConnection):
    def __init__(self, target: PinnedTarget):
        super().__init__(target.origin.removeprefix("https://"), 443, timeout=2)
        self.address = target.address

    def connect(self) -> None:
        # AF_INET + a canonical numeric IPv4 address means there is no
        # second DNS lookup. TLS still authenticates the approved hostname.
        raw = dial(self.address)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


@dataclass(frozen=True)
class UpstreamResponse:
    status: int
    body: bytes
    connect_tls_ms: float
    response_ms: float


def fetch(target: PinnedTarget, path: str) -> UpstreamResponse:
    conn = PinnedConnection(target)
    # Read timeout protects idle peers. A fixed wall deadline also stops
    # peers that keep a response open by trickling small chunks.
    started = perf_counter()
    conn.connect()
    connected = perf_counter()
    peer = conn.sock

    def expire() -> None:
        try:
            peer.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
    timer = threading.Timer(3, expire)
    timer.daemon = True
    timer.start()
    try:
        conn.request("GET", path, headers={"Accept-Encoding": "identity", "Connection": "close"})
        response = conn.getresponse()
        body = response.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES or response.status >= GATEWAY_ERROR_STATUS:
            raise ValueError("Upstream response exceeded gateway limits")
        return UpstreamResponse(
            response.status, body, (connected - started) * 1000, (perf_counter() - connected) * 1000,
        )
    finally:
        timer.cancel()
        conn.close()


@app.get("/targets/{identifier}/{path:path}")
async def proxy(identifier: str, path: str, request: Request) -> Response:
    global _last_request
    try:
        target, exact_path = authorize_get(identifier, path, request)
        if not _lock.acquire(blocking=False):
            return Response(status_code=GATEWAY_ERROR_STATUS, headers={"X-Perf-Gateway-Outcome": "busy"})
        worker = None
        try:
            deadline = _last_request + GATEWAY_PACING_S
            wait_started = perf_counter()
            paced = monotonic() < deadline
            while (remaining := deadline - monotonic()) > 0:
                if await request.is_disconnected():
                    return Response(status_code=GATEWAY_ERROR_STATUS)
                await asyncio.sleep(min(0.05, remaining))
            if await request.is_disconnected():
                return Response(status_code=GATEWAY_ERROR_STATUS)
            _last_request = monotonic()
            pacing_ms = (perf_counter() - wait_started) * 1000 if paced else 0.0
            # A cancelled handler cannot release the forwarding slot while
            # its bounded socket operation is still in progress.
            worker = asyncio.create_task(run_in_threadpool(fetch, target, exact_path))
            worker.add_done_callback(release_slot)
            upstream = await asyncio.shield(worker)
        finally:
            if worker is None:
                _lock.release()
    except (EgressPolicyError, ssl.SSLError, OSError, http.client.HTTPException, ValueError):
        return Response(status_code=GATEWAY_ERROR_STATUS)
    return upstream_response(upstream, pacing_ms)


def authorize_get(identifier: str, path: str, request: Request) -> tuple[PinnedTarget, str]:
    key = gateway_key().encode("ascii")
    supplied = request.headers.get("x-perf-external-key", "").encode("utf-8")
    if not hmac.compare_digest(supplied, key):
        raise EgressPolicyError("Invalid gateway credential")
    target = load_pins().get(identifier)
    exact_path = "/" + path
    expected = f"/targets/{identifier}{exact_path}".encode("utf-8")
    if (target is None or exact_path not in target.paths or request.scope.get("query_string")
            or request.scope.get("raw_path") != expected):
        raise EgressPolicyError("Invalid gateway destination")
    return target, exact_path


def upstream_response(upstream: UpstreamResponse, pacing_ms: float) -> Response:
    # Strip all upstream headers. In particular Location, cookies, and
    # authentication headers cannot affect k6 or be forwarded elsewhere.
    # Export gateway-owned measurements only. Origin-supplied timing headers
    # are discarded along with every other upstream header.
    timing = (
        f"gateway_pacing;dur={pacing_ms:.3f}, "
        f"upstream_connect_tls;dur={upstream.connect_tls_ms:.3f}, "
        f"upstream_response;dur={upstream.response_ms:.3f}"
    )
    return Response(upstream.body, status_code=upstream.status, media_type="application/octet-stream",
                    headers={"Server-Timing": timing})


def release_slot(worker: asyncio.Task) -> None:
    _lock.release()
    if not worker.cancelled():
        worker.exception()
