from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from threading import Event
from time import monotonic, time

import pytest
from fastapi import BackgroundTasks, HTTPException
from pydantic import ValidationError

from app.api import routes_campaigns as routes
from app.schemas.campaign import ApprovalRequest, CampaignConfig
from app.services import campaign_service as service, execution_admission as admission, run_service, workload_limits
from app.services.campaign_policy import decide
from app.services.k6_engine.k6_runner import run_k6
from app.storage import repository
from app.storage.db import SessionLocal
from app.storage.models import CampaignRecord, CandidateRecord

DATA = {"target":"http://127.0.0.1:8080","min_vus":1,"max_vus":8,"max_experiments":6,
        "tolerance":1,"time_budget_s":45,"plan":{"objective_type":"fixed_load","test_type":"baseline",
        "target_vus":2,"duration":"3s","selected_endpoints":["/products"],
        "thresholds":{"p95_latency_ms":150,"error_rate":.01}}}


@pytest.mark.parametrize("path,value",[
    (("min_vus",),9), (("max_vus",),21), (("plan","target_vus"),9),
    (("plan","duration"),"0s"), (("plan","duration"),"11s"),
    (("plan","objective_type"),"boundary_search"), (("plan","test_type"),"stress"),
    (("plan","selected_endpoints"),["/checkout"]), (("target",),"https://example.org"),
    (("tolerance",),0),(("tolerance",),10),(("max_experiments",),0),
    (("max_experiments",),9),(("time_budget_s",),8),(("time_budget_s",),121),
])
def test_config_rejects_invalid_values(path,value):
    config=deepcopy(DATA)
    target=config if len(path)==1 else config[path[0]]
    target[path[-1]]=value
    with pytest.raises(ValidationError):
        CampaignConfig.model_validate(config)


@pytest.mark.parametrize("observations,expected,why",[
    ([],2,None), ([(2,"PASS")],4,None), ([(7,"PASS")],8,None),
    ([(5,"FAIL")],2,None), ([(2,"FAIL")],1,None),
    ([(2,"PASS"),(5,"FAIL")],4,None),
    ([(2,"PASS"),(3,"FAIL")],None,"CONVERGED"),
    ([(8,"PASS")],None,"ALL_PASS_CEILING"), ([(1,"FAIL")],None,"ALL_FAIL_FLOOR"),
    ([(2,"PASS"),(4,None)],None,"EXECUTION_FAILURE"),
    ([(5,"PASS"),(4,"FAIL")],None,"INCONSISTENT_EVIDENCE"),
    ([(4,"PASS"),(4,"FAIL")],None,"INCONSISTENT_EVIDENCE"),
])
def test_policy(observations,expected,why):
    decision=decide(CampaignConfig.model_validate(DATA),observations)
    assert (decision.next_vus,decision.reason)==(expected,why)
    if why=="EXECUTION_FAILURE":
        assert decision.highest_pass==2 and decision.lowest_fail is None


def test_budget_deterministic():
    config=CampaignConfig.model_validate({**DATA,"max_experiments":1})
    assert decide(config,[(2,"PASS")]).reason=="EXPERIMENT_BUDGET"


def store(db,state="AWAITING_APPROVAL",deadline=None,owner=None):
    config=CampaignConfig.model_validate(DATA)
    c=CampaignRecord(id=repository.new_id(),config_json=config.model_dump_json(),digest=service.binding(config),
                     state=state,created_at=time(),owner=owner,deadline_at=deadline)
    if state in {"APPROVED","RUNNING"}:
        c.approved_digest=c.digest
    db.add(c); db.commit()
    return c


def test_api_freeze_approval_and_history(client,db_session):
    c=store(db_session)
    url=f"/api/v1/campaigns/{c.id}"
    assert client.post(url+"/start").json()["detail"]["code"]=="CAMPAIGN_UNAPPROVED"
    assert client.post(url+"/approve",json={"digest":"0"*64}).status_code==409
    assert client.post(url+"/approve",json={"digest":c.digest}).status_code==200
    assert client.get(url).json()["approved_digest"]==c.digest
    assert any(row["id"]==c.id for row in client.get("/api/v1/campaigns").json()["campaigns"])
    c.config_json=CampaignConfig.model_validate({**DATA,"time_budget_s":55}).model_dump_json()
    db_session.commit()
    assert client.post(url+"/start").json()["detail"]["code"]=="APPROVAL_INVALIDATED"
    assert client.post(url+"/cancel").json()["state"]=="CANCELLED"
    assert client.post(url+"/cancel").json()["state"]=="CANCELLED"
    assert client.post(url+"/start").status_code==409


def test_isolated_campaign_freezes_target_and_administrator_policy(client, monkeypatch):
    origin = "https://campaign-authority.example"
    address = "93.184.222.35"
    monkeypatch.setenv("PERF_EXTERNAL_ISOLATED_PROFILE", "1")
    monkeypatch.setenv("PERF_EXTERNAL_GATEWAY_URL", "http://127.0.0.1:8090")
    monkeypatch.setenv("PERF_EXTERNAL_EGRESS_KEY", "a" * 43)
    monkeypatch.setenv("PERF_EXTERNAL_PINS", json.dumps({origin: {
        "address": address, "paths": ["/probe"], "expires_at": int(time()) + 3600,
    }}))
    monkeypatch.setenv("PERF_EXTERNAL_ISOLATED_POLICIES", json.dumps({origin: {
        "address": address, "starts_per_second": 8,
    }}))
    created = client.post("/api/v1/targets/external", json={
        "name": "Approval fixture", "origin": origin, "authorization_attested": True,
        "authorization_reference": "isolated test", "get_paths": ["/probe"],
    })
    assert created.status_code == 201
    plan = {**DATA["plan"], "target_vus": 1, "selected_endpoints": ["/probe"]}
    payload = {**DATA, "target": origin, "max_vus": 2, "max_experiments": 2, "plan": plan}
    created_campaign = client.post("/api/v1/campaigns", json=payload)
    assert created_campaign.status_code == 201, created_campaign.text
    campaign = created_campaign.json()
    limits = campaign["external_authority"]
    assert limits["target_id"] == created.json()["id"]
    assert limits["per_probe_requests"] == 24 and limits["aggregate_requests"] == 48
    path = f"/api/v1/campaigns/{campaign['id']}"
    assert client.post(path + "/approve", json={"digest": campaign["digest"]}).status_code == 200
    monkeypatch.setenv("PERF_EXTERNAL_ISOLATED_POLICIES", json.dumps({origin: {
        "address": address, "starts_per_second": 9,
    }}))
    assert client.post(path + "/start").json()["detail"]["code"] == "APPROVAL_INVALIDATED"
    assert client.get(path).json()["candidates"] == []


def test_concurrent_start_has_one_worker(db_session):
    c=store(db_session,"APPROVED")
    cid=c.id
    def launch():
        with SessionLocal() as db:
            tasks=BackgroundTasks()
            try:
                routes.start(cid,tasks,db)
                return len(tasks.tasks)
            except HTTPException as exc:
                assert exc.status_code==409
                return 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _:launch(),range(2)))==[0,1]
    with SessionLocal() as db:
        active=db.get(CampaignRecord,cid)
        service.finish(db,cid,active.owner,"INTERRUPTED","TEST_CLEANUP")


def test_budget_and_stale_owner(db_session,monkeypatch):
    c=store(db_session,"RUNNING",time(),"owner")
    service.orchestrate(c.id,"stale-owner")
    db_session.refresh(c)
    assert c.state=="RUNNING"
    service.orchestrate(c.id,"owner")
    db_session.refresh(c)
    assert c.reason=="TIME_BUDGET"
    assert not service.candidates(db_session,c.id)


def test_interruption_preserves_evidence(db_session,monkeypatch):
    monkeypatch.setattr(admission,"fenced_until",0.0)
    campaign=store(db_session,"RUNNING",time()+20,"owner")
    plan=repository.save_plan(db_session,CampaignConfig.model_validate(DATA).plan)
    run=repository.create_run(db_session,plan.id,DATA["target"],"ignored")
    db_session.add(CandidateRecord(run_id=run.id,campaign_id=campaign.id,vus=2,sequence=1))
    db_session.commit()
    service.interrupt_on_startup()
    db_session.refresh(campaign)
    db_session.refresh(run)
    assert campaign.state=="INTERRUPTED" and campaign.owner is None
    assert run.state=="EXECUTION_ERROR" and admission.quarantined()
    assert service.candidates(db_session,campaign.id)[0].verdict is None
    campaign.deadline_at=time()-1
    db_session.commit()


def test_shared_admission_blocks_other_campaign(db_session,monkeypatch):
    c=store(db_session,"RUNNING",time()+30,"owner")
    observed=[]
    with admission.gate, ThreadPoolExecutor(max_workers=1) as executor:
        executor.submit(service.orchestrate,c.id,"owner").result()
    db_session.refresh(c)
    assert c.reason=="ADMISSION_BUSY"
    assert service.candidates(db_session,c.id)==observed


def test_completed_without_canonical_result_is_excluded(db_session):
    c=store(db_session)
    plan=repository.save_plan(db_session,CampaignConfig.model_validate(DATA).plan)
    run=repository.create_run(db_session,plan.id,DATA["target"],"missing")
    repository.mark_run_completed(db_session,run.id)
    row=CandidateRecord(campaign_id=c.id,run_id=run.id,vus=2,sequence=1)
    assert service.evidence(db_session,row)==(None,"RESULT_UNAVAILABLE")


def test_campaign_ceiling_cannot_exceed_global_limit(monkeypatch):
    monkeypatch.setattr(workload_limits, "MAX_VUS", 4)
    with pytest.raises(ValidationError, match="exceeds MAX_VUS"):
        CampaignConfig.model_validate(DATA)


def test_runner_wont_start_if_deadline_has_elapsed(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("k6 started after its deadline")
    monkeypatch.setattr("app.services.k6_engine.k6_runner.subprocess.run", unexpected)
    result = run_k6(tmp_path / "script.js", tmp_path, "k6", 5, isolated_campaign=True,
                    campaign_deadline=monotonic() - 1, minimum_remaining_s=3)
    assert result.exit_code == -1
    assert "budget exhausted" in result.error_message


def test_individual_run_uses_same_gate(monkeypatch):
    entered = Event()
    submitted = Event()
    monkeypatch.setattr(run_service, "_execute_run", lambda *_: entered.set())
    def individual():
        submitted.set()
        run_service.execute_run("run-test", None)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with admission.gate:
            task = pool.submit(individual)
            assert submitted.wait(2)
            assert not entered.wait(.05)
        task.result(timeout=2)
    assert entered.is_set()
