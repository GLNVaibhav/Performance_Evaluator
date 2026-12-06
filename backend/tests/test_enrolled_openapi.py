from contextlib import contextmanager

import pytest

from app.services.k6_engine import openapi_loader as loader


@pytest.mark.parametrize("encoding, outcome", [
    ("identity", "exceeded its byte or time budget"),
    ("gzip", "Compressed OpenAPI response"),
])
def test_streaming_document_limit(monkeypatch, encoding, outcome):
    class Response:
        status_code = 200
        headers = {"Content-Encoding": encoding}

        def iter_raw(self):
            yield b"1234"
            yield b"5678"
            pytest.fail("Oversized stream should be closed without reading remaining data")

    @contextmanager
    def stream(method, url, **options):
        assert method == "GET"
        assert url == "http://127.0.0.1:8080/openapi.json"
        assert options["trust_env"] is False
        assert options["follow_redirects"] is False
        yield Response()

    monkeypatch.setattr(loader.httpx, "stream", stream)
    monkeypatch.setattr(loader, "MAX_OPENAPI_DOC_BYTES", 6)
    with pytest.raises(loader.OpenAPILoadError, match=outcome):
        loader.load_normalized("http://127.0.0.1:8080", local_only=True)
