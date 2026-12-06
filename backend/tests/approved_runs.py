"""HTTP integration test driver for the explicit approval exchange."""


def submit_approved_run(client, *, json):
    approval = client.post("/api/v1/runs/approvals", json=json)
    if approval.status_code != 201:
        return approval
    return client.post("/api/v1/runs", json={**json, "approval_id": approval.json()["approval_id"]})
