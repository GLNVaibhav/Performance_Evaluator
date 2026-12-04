import { expect, type APIRequestContext, type Page } from "@playwright/test";
import { test } from "./operator-fixture";
import fs from "node:fs";
import path from "node:path";

const api = "http://127.0.0.1:8000/api/v1";
const demo = "http://127.0.0.1:8080";
const fixture = "http://127.0.0.1:8082";
const root = path.resolve(process.env.PHASE3C_EVIDENCE ?? "test-results/phase3c-evidence");
const base = {target: demo, min_vus:1, max_vus:4, tolerance:1, max_experiments:6, time_budget_s:45};
const plan = {objective_type:"fixed_load",test_type:"baseline",target_vus:1,duration:"3s",
  selected_endpoints:["/products"],thresholds:{p95_latency_ms:1000,error_rate:0.01}};

async function create(request: APIRequestContext, config = base, workload = plan) {
  const response = await request.post(api+"/campaigns",{data:{...config,plan:workload}});
  expect(response.status()).toBe(201);
  const c = await response.json();
  expect(c.candidates).toEqual([]);
  const url = api+"/campaigns/"+c.id;
  expect((await request.post(url+"/start")).status()).toBe(409);
  expect((await request.post(url+"/approve",{data:{digest:c.digest}})).ok()).toBeTruthy();
  return url;
}

async function waitFor(request: APIRequestContext, url: string) {
  await expect.poll(async () => (await (await request.get(url)).json()).state,{timeout:85000}).not.toBe("RUNNING");
  return (await request.get(url)).json();
}

async function save(request: APIRequestContext, name: string, campaign: any, page?: Page) {
  const directory = path.join(root,name);
  fs.mkdirSync(directory,{recursive:true});
  fs.writeFileSync(path.join(directory,"campaign.json"),JSON.stringify(campaign,null,2));
  if (page) await page.screenshot({path:path.join(directory,"browser.png"),fullPage:true});
  for (const candidate of campaign.candidates) {
    const parent = path.join(directory,candidate.run_id);
    fs.mkdirSync(parent,{recursive:true});
    const status = await (await request.get(api+"/runs/"+candidate.run_id)).json();
    expect(status.status).toBe(candidate.execution_status);
    fs.writeFileSync(path.join(parent,"status.json"),JSON.stringify(status,null,2));
    if (candidate.verdict) {
      const res = await request.get(api+"/runs/"+candidate.run_id+"/result");
      expect(res.ok()).toBeTruthy();
      const result = await res.json();
      expect(result.threshold_status).toBe(candidate.verdict);
      expect(result.metrics.p95_ms).toBe(candidate.p95_ms);
      const dir = path.dirname(result.artifacts.results_json_path);
      const raw = JSON.parse(fs.readFileSync(path.join(dir,"results.json"),"utf8"));
      const stat = raw.metrics.http_req_duration.values ?? raw.metrics.http_req_duration;
      expect(stat["p(95)"]).toBe(result.metrics.p95_ms);
      for (const filename of ["script.js","results.json","comparison-evidence.json","campaign-k6-config.json"]) {
        fs.copyFileSync(path.join(dir,filename),path.join(parent,filename));
      }
      delete result.artifacts;
      fs.writeFileSync(path.join(parent,"result.json"),JSON.stringify(result,null,2));
    }
  }
}

test("browser campaign validates, approves, refines and restores history from real k6", async ({page,request}) => {
  test.setTimeout(100000);
  await page.goto("/#/campaigns");
  await page.getByLabel("Controlled target").selectOption(fixture);
  await page.getByRole("button",{name:"Validate campaign"}).click();
  await expect(page.getByRole("status")).toHaveText("AWAITING APPROVAL");
  const id = new URLSearchParams(page.url().split("?")[1]).get("id")!;
  const url = api+"/campaigns/"+id;
  expect((await request.post(url+"/start")).status()).toBe(409);
  await page.getByRole("button",{name:"Approve campaign"}).click();
  await expect(page.getByRole("status")).toHaveText("APPROVED");
  await page.getByRole("button",{name:"Start approved campaign"}).click();
  await expect(page.getByRole("status")).toHaveText("RUNNING");
  await page.reload();
  await expect(page.getByRole("status")).toHaveText("RUNNING");
  const outcome = await waitFor(request,url);
  expect(outcome.reason).toBe("CONVERGED");
  expect(outcome.lowest_fail - outcome.highest_pass).toBe(1);
  expect(outcome.candidates.length).toBeGreaterThanOrEqual(3);
  expect(outcome.candidates[0].vus).toBe(1);
  expect(new Set(outcome.candidates.map((p:any)=>p.vus)).size).toBe(outcome.candidates.length);
  await expect(page.getByRole("status")).toHaveText("COMPLETED · CONVERGED");
  await expect(page.getByRole("img",{name:/Measured p95 points/})).toBeVisible();
  await expect(page.getByText(/Observed bracket/)).toBeVisible();
  await save(request,"refinement",outcome,page);
  await page.getByRole("navigation",{name:"Campaign history"}).getByRole("link",{name:new RegExp(id.slice(0,8))}).click();
  await expect(page.getByRole("status")).toHaveText("COMPLETED · CONVERGED");
  await page.getByRole("table").getByRole("link").first().click();
  await expect(page.getByText("Performance evaluation complete")).toBeVisible();
});

for (const [name,config,workload,reason,sequence] of [
  ["ceiling",base,plan,"ALL_PASS_CEILING",[1,2,4]],
  ["floor",base,{...plan,target_vus:4,thresholds:{p95_latency_ms:1,error_rate:0}},"ALL_FAIL_FLOOR",[4,2,1]],
  ["experiment-budget",{...base,max_experiments:1},plan,"EXPERIMENT_BUDGET",[1]],
  ["time-budget",{...base,time_budget_s:10},plan,"TIME_BUDGET",[1]],
] as const) {
  test(`actual campaign ${name}`,async ({request}) => {
    const url = await create(request,config,workload);
    const starts = await Promise.all([request.post(url+"/start"),request.post(url+"/start")]);
    expect(starts.map(s=>s.status()).sort()).toEqual([202,409]);
    const outcome = await waitFor(request,url);
    expect(outcome.reason).toBe(reason);
    expect(outcome.candidates.map((p:any)=>p.vus)).toEqual(sequence);
    await save(request,name,outcome);
  });
}

test("browser cancellation prevents subsequent actual probes",async ({page,request}) => {
  const url = await create(request,{...base,max_vus:8}, {...plan,duration:"8s"});
  const id=url.split("/").at(-1)!;
  await page.goto(`/#/campaigns?id=${id}`);
  await page.getByRole("button",{name:"Start approved campaign"}).click();
  await expect.poll(async () => (await (await request.get(url)).json()).candidates[0]?.execution_status).toBe("RUNNING");
  // Leave time for the k6 process to begin its eight-second bounded workload.
  await page.waitForTimeout(1400);
  await page.getByRole("button",{name:"Cancel campaign"}).click();
  expect((await request.post(url+"/cancel")).status()).toBe(200);
  const outcome = await waitFor(request,url);
  expect(outcome.state).toBe("CANCELLED");
  expect(outcome.candidates).toHaveLength(1);
  expect(outcome.candidates[0].execution_status).toBe("COMPLETED");
  expect(outcome.candidates[0].verdict).toBe("PASS");
  await expect(page.getByRole("status")).toHaveText("CANCELLED · USER CANCELLED");
  await save(request,"cancellation",outcome,page);
});

test("actual stalled probe cannot move threshold bracket",async ({request}) => {
  const url=await create(request,{...base,target:fixture});
  await request.post(fixture+"/fixture/mode?mode=stall");
  try {
    expect((await request.post(url+"/start")).status()).toBe(202);
    const outcome=await waitFor(request,url);
    expect(outcome.state).toBe("EXECUTION_ERROR");
    expect(outcome.highest_pass).toBeNull();
    expect(outcome.lowest_fail).toBeNull();
    expect(outcome.candidates).toHaveLength(1);
    expect(outcome.candidates[0].execution_status).toBe("EXECUTION_ERROR");
    expect(outcome.candidates[0].verdict).toBeNull();
    expect((await request.get(api+"/runs/"+outcome.candidates[0].run_id+"/result")).status()).toBe(422);
    await save(request,"execution-failure",outcome);
  } finally {
    await request.post(fixture+"/fixture/mode?mode=contention");
  }
});
