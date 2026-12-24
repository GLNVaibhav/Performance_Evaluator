"""Private Compose sidecar that forwards bounded GETs to administrator pins."""

import asyncio
import hmac
import http.client
import os
import secrets
import socket
import ssl
import threading
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, perf_counter, time

from fastapi import FastAPI, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from app.services.external_egress import (
    EgressPolicyError, GATEWAY_ERROR_STATUS, GATEWAY_PACING_S, GatewayWorkload, IsolatedPolicy, PinnedTarget,
    gateway_key, isolated_policy, load_pins,
)

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
_lock = threading.Lock()
_last_request = float("-inf")
MAX_RESPONSE_BYTES = 1024 * 1024


@dataclass
class WorkloadLease:
    request: GatewayWorkload
    token: str
    expires_at: float
    remaining: int
    policy: IsolatedPolicy
    in_flight: int = 0
    next_start: float = 0.0
    deadline_started: bool = False
    dispatched: int = 0
    responses: int = 0
    transport_failures: int = 0
    rejected: int = 0
    closing: bool = False


_workload: WorkloadLease | None = None
_dispatch = asyncio.Lock()


def isolated_network() -> bool:
    """Fail closed outside a Linux network namespace with no IPv4 default route."""
    try:
        rows = Path("/proc/net/route").read_text(encoding="ascii").splitlines()[1:]
        routes = [row.split() for row in rows if row.strip()]
        return bool(routes) and all(route[1] != "00000000" and route[2] == "00000000" for route in routes)
    except (OSError, UnicodeError, IndexError):
        return False


@app.get("/health")
async def health() -> Response:
    if os.getenv("PERF_EXTERNAL_ISOLATED_PROFILE") == "1" and not isolated_network():
        return Response(status_code=503)
    return Response(status_code=200)


def active_workload() -> WorkloadLease | None:
    global _workload
    if (_workload and not _workload.closing and not _workload.in_flight
            and monotonic() >= _workload.expires_at + 8):
        _workload = None
    return _workload


@app.post("/workload", status_code=201)
async def open_workload(workload: GatewayWorkload, request: Request) -> dict[str, str]:
    global _workload
    try:
        require_key(request, gateway_key())
        target = load_pins().get(workload.pin)
        profile = isolated_policy(target) if target else None
        if (profile is None or workload.duration_s > profile.max_duration_s
                or workload.starts_per_second != profile.starts_per_second or not isolated_network()
                or not set(workload.paths) <= target.paths):
            raise EgressPolicyError("Outside the isolated workload policy")
    except EgressPolicyError:
        raise HTTPException(403, "Workload gateway policy rejected the request") from None
    if active_workload() or _lock.locked():
        raise HTTPException(409, "An external request or workload is already active")
    token = secrets.token_urlsafe(32)
    _workload = WorkloadLease(workload, token, monotonic() + 5,
                              profile.starts_per_second * workload.duration_s, profile)
    return {"lease": token}


@app.delete("/workload")
async def close_workload(request: Request) -> dict[str, int]:
    global _workload
    try:
        require_key(request, gateway_key())
    except EgressPolicyError:
        raise HTTPException(403, "Workload gateway policy rejected the request") from None
    current = active_workload()
    if not current or not hmac.compare_digest(request.headers.get("x-perf-lease", "").encode(), current.token.encode()):
        raise HTTPException(404, "Workload lease unavailable")
    current.expires_at = monotonic()
    current.closing = True
    try:
        deadline = monotonic() + 8
        while current.in_flight and monotonic() < deadline:
            await asyncio.sleep(0.025)
        return {
            "dispatched": current.dispatched, "upstream_responses": current.responses,
            "transport_failures": current.transport_failures, "rejected": current.rejected,
            "pending": current.dispatched - current.responses - current.transport_failures,
        }
    finally:
        if not current.in_flight and _workload is current:
            _workload = None
        current.closing = False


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
    if time() >= target.expires_at:
        raise EgressPolicyError("Administrator pin policy has expired")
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
        if time() >= target.expires_at:
            raise EgressPolicyError("Administrator pin policy expired during TLS setup")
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
        current = active_workload()
        if current is not None:
            return await proxy_workload(current, identifier, path, request)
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


async def proxy_workload(current: WorkloadLease, identifier: str, path: str, request: Request) -> Response:
    target, exact_path = authorize_get(identifier, path, request, key=current.token)
    if (identifier != current.request.pin or exact_path not in current.request.paths
            or isolated_policy(target) != current.policy or not isolated_network()):
        raise EgressPolicyError("Outside the approved workload scope")
    if current.in_flight >= current.request.slots:
        current.rejected += 1
        return Response(status_code=GATEWAY_ERROR_STATUS, headers={"X-Perf-Gateway-Outcome": "busy"})
    current.in_flight += 1
    worker = None
    began = perf_counter()
    try:
        async with _dispatch:
            while (remaining := current.next_start - monotonic()) > 0:
                await asyncio.sleep(remaining)
            if (await request.is_disconnected() or monotonic() >= current.expires_at
                    or current.remaining == 0):
                current.rejected += 1
                raise EgressPolicyError("Workload request budget or deadline exhausted")
            started = monotonic()
            if not current.deadline_started:
                current.expires_at = started + current.request.duration_s
                current.deadline_started = True
            current.remaining -= 1
            current.dispatched += 1
            current.next_start = started + 1 / current.policy.starts_per_second
            pacing = (perf_counter() - began) * 1000
            worker = asyncio.create_task(run_in_threadpool(fetch, target, exact_path))
            worker.add_done_callback(lambda task: release_workload(current, task))
        return upstream_response(await asyncio.shield(worker), pacing)
    finally:
        if worker is None:
            current.in_flight -= 1


def release_workload(current: WorkloadLease, worker: asyncio.Task) -> None:
    current.in_flight -= 1
    if worker.cancelled() or worker.exception() is not None:
        current.transport_failures += 1
    else:
        current.responses += 1


def require_key(request: Request, key: str) -> None:
    supplied = request.headers.get("x-perf-external-key", "").encode("utf-8")
    if not hmac.compare_digest(supplied, key.encode("ascii")):
        raise EgressPolicyError("Invalid gateway credential")


def authorize_get(identifier: str, path: str, request: Request, *, key: str | None = None) -> tuple[PinnedTarget, str]:
    require_key(request, gateway_key() if key is None else key)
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
