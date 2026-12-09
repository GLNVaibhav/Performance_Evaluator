import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai_egress import UPSTREAM, create_app
from app.services.provider_configuration import is_provider_endpoint


TOKEN = "t" * 43
KEY = "sk-or-v1-test-provider-key"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
BODY = {"model": "test/free", "messages": [{"role": "user", "content": "hello"}], "max_tokens": 256}


def test_relay_rejects_without_sending():
    def unexpected(_):
        pytest.fail("rejected traffic must not reach a provider")

    client = TestClient(create_app(TOKEN, lambda: KEY, "test/free", transport=httpx.MockTransport(unexpected)))
    url = "/v1/chat/completions"
    assert client.post(url, json=BODY).status_code == 401
    unconfigured = TestClient(create_app(TOKEN, lambda: "", "test/free", transport=httpx.MockTransport(unexpected)))
    assert unconfigured.post(url, headers=AUTH, json=BODY).status_code == 503
    assert client.post("/v1/models", headers=AUTH, json=BODY).status_code == 404
    assert client.post(url, headers=AUTH, json={**BODY, "model": "paid"}).status_code == 400
    assert client.post(url, headers=AUTH, json={**BODY, "stream": True}).status_code == 400
    media = [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "https://example.invalid"}}]}]
    assert client.post(url, headers=AUTH, json={**BODY, "messages": media}).status_code == 400
    assert client.post(url, headers=AUTH, json={**BODY, "max_tokens": 1_000_000}).status_code == 400
    assert client.post(url, headers=AUTH, content=b"x" * (256 * 1024 + 1)).status_code == 413


@pytest.mark.parametrize(("status", "body", "expected"), [
    (200, b"{}", 200),
    (200, KEY.encode(), 502),
    (200, b"x" * (64 * 1024 + 1), 502),
    (302, KEY.encode(), 502),
    (402, KEY.encode(), 402),
    (429, KEY.encode(), 429),
], ids=["ok", "secret", "oversize", "redirect", "credits", "rate-limit"])
def test_relay_only_uses_fixed_provider_and_sanitizes_errors(status, body, expected):
    def upstream(request):
        assert str(request.url) == UPSTREAM
        assert request.headers["Authorization"] == f"Bearer {KEY}"
        return httpx.Response(status, stream=httpx.ByteStream(body), headers={"Location": "https://invalid.example"})

    app = create_app(TOKEN, lambda: KEY, "test/free", transport=httpx.MockTransport(upstream))
    response = TestClient(app).post("/v1/chat/completions", headers=AUTH, json=BODY)
    assert response.status_code == expected
    assert KEY not in response.text
    assert "location" not in response.headers


def test_private_http_provider_is_exact_and_opt_in(monkeypatch):
    monkeypatch.delenv("LLM_RELAY_ENABLED", raising=False)
    assert not is_provider_endpoint("http://ai-egress:8091/v1")
    monkeypatch.setenv("LLM_RELAY_ENABLED", "1")
    assert is_provider_endpoint("http://ai-egress:8091/v1")
    assert not is_provider_endpoint("http://ai-egress:8091/v1/extra")
    assert not is_provider_endpoint("http://other:8091/v1")
