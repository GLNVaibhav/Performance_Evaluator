import json
import socket

import pytest


CATALOG = "/api/v1/targets/external"


def draft(**changes):
    return {
        "name": "Authorized staging site",
        "origin": "https://Staging.Example:443/",
        "authorization_reference": "staging acceptance ticket",
        "authorization_attested": True,
        "get_paths": ["/", "/health"],
        **changes,
    }


def intent(**changes):
    return {
        "test_type": "baseline", "load_profile": {"concurrent_users": 1},
        "duration": "5s", "target_scope": {"endpoints": ["/health"]}, **changes,
    }


@pytest.mark.parametrize("origin", [
    "http://staging.example", "https://127.0.0.1", "https://test.local",
    "https://staging.example/private", "https://a:b@staging.example",
    "https://staging.example?x", "https://staging.example:444", "https://staging.example.",
    "https://staging.example\\@127.0.0.1", "https://[::1]", "https://2130706433",
])
def test_rejects_ambiguous_or_out_of_scope_origins(client, origin):
    assert client.post(CATALOG, json=draft(origin=origin)).status_code == 422


@pytest.mark.parametrize("changes", [
    {"authorization_attested": False}, {"get_paths": ["//other.example"]},
    {"get_paths": ["/v1/../private"]}, {"get_paths": ["/%2e%2e"]},
    {"get_paths": ["/items/{id}"]}, {"get_paths": ["/?token=a"]},
    {"get_paths": ["/a", "/a"]}, {"max_duration_s": 6},
])
def test_requires_explicit_selection_and_bounded_policy(client, changes):
    assert client.post(CATALOG, json=draft(**changes)).status_code == 422


def test_catalog_inspection_and_preview_cannot_contact_or_approve_target(client, monkeypatch):
    def no_dns(*args, **kwargs):
        pytest.fail("Registration and inspection are offline")

    monkeypatch.setattr(socket, "getaddrinfo", no_dns)
    response = client.post(CATALOG, json=draft())
    assert response.status_code == 201
    row = response.json()
    assert row["origin"] == "https://staging.example"
    assert row["execution_enabled"] is False
    assert row in client.get(CATALOG).json()["targets"]
    assert client.post(CATALOG, json=draft(origin="https://staging.example")).status_code == 409
    base = f"{CATALOG}/{row['id']}"
    spec = {
        "openapi": "3.1.0",
        "servers": [{"url": "https://ignored.example"}],
        "paths": {
            "/health": {"get": {}},
            "/other": {"get": {}},
            "/mutation": {"post": {}},
            "/items/{id}": {"get": {}},
            "/indirect": {"$ref": "https://ignored.example/spec"},
        },
    }
    discovered = client.post(base + "/import-openapi", json={"document": json.dumps(spec)})
    assert discovered.status_code == 200
    assert discovered.json()["endpoints"] == [
        {"method": "GET", "path": "/health", "provenance": "specification_derived", "verified": False, "enrolled": True},
        {"method": "GET", "path": "/other", "provenance": "specification_derived", "verified": False, "enrolled": False},
    ]
    response = client.post(base + "/preview", json=intent())
    assert response.status_code == 200
    preview = response.json()
    assert preview["execution_enabled"] is False
    assert preview["compilation"]["status"] == "READY"
    assert client.post("/api/v1/runs/approvals", json={
        "plan": preview["compilation"]["test_plan"], "target": {"base_url": row["origin"]},
    }).status_code == 422
    assert client.post(base + "/preview", json=intent(duration="6s")).status_code == 422
    assert client.post(base + "/preview", json=intent(load_profile={"concurrent_users": 2})).status_code == 422
    assert client.post(base + "/preview", json=intent(target_scope={"endpoints": ["/other"]})).status_code == 422
    assert client.post(base + "/state", json={"enabled": False}).json()["enabled"] is False
    assert client.post(base + "/preview", json=intent()).status_code == 409
    assert client.post(base + "/import-openapi", json={"document": json.dumps(spec)}).status_code == 409
    assert client.post(base + "/state", json={"enabled": True}).json()["enabled"] is True


def test_external_mission_reuses_catalog_paths_and_preserves_weights(client, monkeypatch):
    from app.api import routes_external_targets
    from app.schemas.intent import UniversalPerformanceIntent
    from app.services.intent_interpreter import InterpretationResult, InterpretationStatus

    row = client.post(CATALOG, json=draft(origin="https://mission.example", get_paths=["/score", "/ready"])).json()
    compiled_intent = intent(target_scope={"endpoints": ["/score", "/ready"],
                                          "endpoint_weights": {"/score": 3, "/ready": 1}})

    class Interpreter:
        def interpret(self, text):
            assert text == "Compare the staging GET paths with one user"
            return InterpretationResult(status=InterpretationStatus.COMPLETE,
                                        intent=UniversalPerformanceIntent.model_validate(compiled_intent))

    def scoped(paths, max_duration_s):
        assert paths == ["/score", "/ready"]
        assert max_duration_s == 5
        return Interpreter()

    monkeypatch.setattr(routes_external_targets, "get_scoped_intent_interpreter", scoped)
    endpoint = f"{CATALOG}/{row['id']}/interpret-preview"
    response = client.post(endpoint, json={"mission": "Compare the staging GET paths with one user"})
    assert response.status_code == 200
    preview = response.json()["preview"]
    assert preview["origin"] == "https://mission.example"
    assert preview["execution_enabled"] is False
    assert preview["compilation"]["test_plan"]["endpoint_weights"] == {"/score": 3, "/ready": 1}
    compiled_intent["target_scope"] = {"endpoints": ["/off-policy"]}
    assert client.post(endpoint, json={"mission": "Compare the staging GET paths with one user"}).status_code == 422
