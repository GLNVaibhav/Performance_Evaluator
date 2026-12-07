"""Private Compose sidecar that forwards bounded GETs to administrator pins."""

import hmac
import http.client
import socket
import ssl
import threading
from time import monotonic

from fastapi import FastAPI, Request, Response

from app.services.external_egress import GATEWAY_ERROR_STATUS, EgressPolicyError, PinnedTarget, gateway_key, load_pins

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


def fetch(target: PinnedTarget, path: str) -> tuple[int, bytes]:
    conn = PinnedConnection(target)
    # Read timeout protects idle peers. A fixed wall deadline also stops
    # peers that keep a response open by trickling small chunks.
    conn.connect()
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
        return response.status, body
    finally:
        timer.cancel()
        conn.close()


@app.get("/targets/{identifier}/{path:path}")
def proxy(identifier: str, path: str, request: Request) -> Response:
    global _last_request
    try:
        key = gateway_key().encode("ascii")
        supplied = request.headers.get("x-perf-external-key", "").encode("utf-8")
        if not hmac.compare_digest(supplied, key):
            return Response(status_code=GATEWAY_ERROR_STATUS)
        target = load_pins().get(identifier)
        exact_path = "/" + path
        expected = f"/targets/{identifier}{exact_path}".encode("utf-8")
        if (target is None or exact_path not in target.paths or request.scope.get("query_string")
                or request.scope.get("raw_path") != expected):
            return Response(status_code=GATEWAY_ERROR_STATUS)
        if not _lock.acquire(blocking=False):
            return Response(status_code=GATEWAY_ERROR_STATUS)
        try:
            now = monotonic()
            if now - _last_request < 0.95:
                return Response(status_code=GATEWAY_ERROR_STATUS)
            _last_request = now
            status, body = fetch(target, exact_path)
        finally:
            _lock.release()
    except (EgressPolicyError, ssl.SSLError, OSError, http.client.HTTPException, ValueError):
        return Response(status_code=GATEWAY_ERROR_STATUS)
    # Strip all upstream headers. In particular Location, cookies, and
    # authentication headers cannot affect k6 or be forwarded elsewhere.
    return Response(body, status_code=status, media_type="application/octet-stream")
