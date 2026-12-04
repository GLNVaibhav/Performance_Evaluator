import { test, expect, type APIRequestContext, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const demo = "http://127.0.0.1:8080";
const api = "http://127.0.0.1:8000/api/v1";
const output = path.resolve(process.env.PHASE3A_EVIDENCE ?? "test-results/phase3a-evidence");

async function measure(request: APIRequestContext, mode: string, endpoint: string, p95: number, folder: string) {
  expect((await request.post(demo + "/demo/mode", {data:{mode}})).ok()).toBeTruthy();
  const plan = {objective_type:"fixed_load",test_type:"baseline",target_vus:5,duration:"5s",
    selected_endpoints:[endpoint],thresholds:{p95_latency_ms:p95,error_rate:0.01}};
  const create = await request.post(api + "/runs", {data:{plan,target:{base_url:demo}}});
  expect(create.status()).toBe(201);
  const {run_id:id} = await create.json();
  await expect.poll(async () => (await (await request.get(api + "/runs/" + id)).json()).status,
    {timeout:20000}).toBe("COMPLETED");
  const res = await request.get(api + "/runs/" + id + "/result");
  expect(res.ok()).toBeTruthy();
  const result = await res.json();
  const dir = path.join(output, folder);
  fs.mkdirSync(dir,{recursive:true});
  const raw = fs.readFileSync(result.artifacts.results_json_path);
  const summary = JSON.parse(raw.toString()).metrics;
  const trend = summary.http_req_duration.values ?? summary.http_req_duration;
  expect(result.metrics.p95_ms).toBe(trend["p(95)"]);
  fs.writeFileSync(path.join(dir,"results.json"),raw);
  for (const name of ["comparison-evidence.json", "script.js"]) {
    fs.copyFileSync(path.join(path.dirname(result.artifacts.results_json_path), name), path.join(dir,name));
  }
  const snapshot = structuredClone(result);
  delete snapshot.artifacts;
  fs.writeFileSync(path.join(dir,"run.json"),JSON.stringify({mode,plan,result:snapshot},null,2));
  return id as string;
}

async function render(page: Page, baseline: string, candidate: string, candidateMode = "normal") {
  await page.goto("/#/comparisons");
  // Runs were created by the fixture since the last visit to this hash route.
  await page.reload();
  await page.getByLabel("baseline run", {exact:true}).selectOption(baseline);
  await page.getByLabel("candidate run", {exact:true}).selectOption(candidate);
  await page.locator("[name=baseline-mode]").selectOption("normal");
  await page.locator("[name=candidate-mode]").selectOption(candidateMode);
  const response = page.waitForResponse(r => r.url() === api + "/comparisons" && r.request().method() === "POST");
  await page.getByRole("button",{name:"Compare runs"}).click();
  const posted = await response;
  expect(posted.status()).toBe(201);
  const result = await posted.json();
  await expect(page.getByRole("status")).toHaveText(result.classification.replaceAll("_"," "));
  await expect(page.getByRole("row", {name:/p95 latency/}).first()).toBeVisible();
  await page.reload();
  await expect(page.getByRole("status")).toHaveText(result.classification.replaceAll("_"," "));
  return result;
}

test("four controlled real-k6 comparisons, browser evidence, and incompatible presentation", async ({page, request}) => {
  test.setTimeout(115000);
  fs.mkdirSync(output,{recursive:true});
  try {
    const baseline = await measure(request,"normal","/products",50,"products-normal");
    const checkout = await measure(request,"normal","/checkout",300,"checkout-normal");
    for (const [mode, root, endpoint, limit] of [
      ["normal",baseline,"/products",50],
      ["db_latency",baseline,"/products",50],
      ["checkout_bottleneck",checkout,"/checkout",300],
      ["error_injection",baseline,"/products",50],
    ] as const) {
      const candidate = await measure(request,mode,endpoint,limit,mode + "-candidate");
      const result = await render(page,root,candidate,mode);
      expect(result.compatibility).toBe("COMPATIBLE");
      expect(result.baseline_run_id).toBe(root);
      expect(result.candidate_run_id).toBe(candidate);
      expect(result.metrics.p95_ms.absolute).toBeCloseTo(result.metrics.p95_ms.candidate - result.metrics.p95_ms.baseline,8);
      expect(result.endpoints.find((e: {endpoint:string}) => e.endpoint === endpoint)).toBeTruthy();
      if (mode === "db_latency" || mode === "checkout_bottleneck") {
        expect(result.metrics.p95_ms.candidate).toBeGreaterThan(result.metrics.p95_ms.baseline);
      }
      if (mode === "error_injection") {
        expect(result.metrics.error_rate.percentage_points).toBeGreaterThan(0);
        expect(result.metrics.error_rate.relative_percent).toBeNull();
        await expect(page.getByText("Undefined (zero baseline)").first()).toBeVisible();
      }
      fs.writeFileSync(path.join(output,mode + "-comparison.json"),JSON.stringify(result,null,2));
      await page.screenshot({path:path.join(output,mode + "-comparison.png"),fullPage:true});
    }
    const different = await render(page,baseline,checkout);
    expect(different.classification).toBe("INCOMPATIBLE");
    await expect(page.getByText("Baseline and candidate differ in selected_endpoints.")).toBeVisible();
    await expect(page.getByText("Unavailable",{exact:true}).first()).toBeVisible();
  } finally {
    expect((await request.post(demo + "/demo/mode",{data:{mode:"normal"}})).ok()).toBeTruthy();
  }
});

test("missing evidence and backend-authoritative classification in isolated UI", async ({page}) => {
  await page.route("**/api/v1/runs?limit=100", route => route.fulfill({json:[]}));
  await page.route("**/api/v1/comparisons/saved", route => route.fulfill({json:{
    classification:"INSUFFICIENT_EVIDENCE", compatibility:"INSUFFICIENT_EVIDENCE",
    comparison_id:"saved",baseline_run_id:"old-a",candidate_run_id:"old-b",policy_version:"native-regression-v1",
    findings:[{field:"provenance",message:"Execution provenance unavailable."}],
    missing_evidence:["Historical measurement unavailable"],limitations:[],intentional_differences:[],
    metrics:{p95_ms:{unit:"ms",baseline:null,candidate:15,absolute:null,relative_percent:null,percentage_points:null,finding:"UNAVAILABLE"}},
    endpoints:[],http_status_share:{}
  }}));
  await page.goto("/#/comparisons?id=saved");
  await expect(page.getByRole("status")).toHaveText("INSUFFICIENT EVIDENCE");
  await expect(page.getByText("Historical measurement unavailable")).toBeVisible();
  await expect(page.getByRole("row",{name:/p95 latency/})).toContainText("Unavailable");
});
