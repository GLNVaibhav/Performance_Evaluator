import { expect, type Page } from "@playwright/test";
import { test } from "./operator-fixture";
import fs from 'node:fs';
import path from 'node:path';

const api = 'http://127.0.0.1:8000/api/v1';
const demo = 'http://127.0.0.1:8080';
const evidence = path.resolve(process.env.PHASE4_BROWSER_EVIDENCE ?? 'test-results/scenarios');
export const intent = (endpoint = '/products', latency = 1000) => ({
  objective: 'Controlled local fixed-load check', test_type: 'baseline',
  load_profile: { concurrent_users: 5 }, duration: '5s',
  target_scope: { endpoints: [endpoint] }, success_criteria: { p95_latency_ms: latency, error_rate: 0.01 },
});
async function compile(page: Page, input: unknown) {
  await page.goto('/');
  await page.getByText('Manual structured intent (no AI)', { exact: true }).click();
  await page.getByLabel('Structured intent JSON').fill(JSON.stringify(input));
  await page.getByRole('button', { name: 'Compile structured intent' }).click();
}

test.afterEach(async ({ request }) => {
  await request.post(`${demo}/demo/mode`, { data: { mode: 'normal' } });
});

for (const scenario of [
  { name: 'normal', endpoint: '/products', latency: 1000, verdict: 'PASS' },
  { name: 'db_latency', endpoint: '/products', latency: 50, verdict: 'FAIL' },
  { name: 'checkout_bottleneck', endpoint: '/checkout', latency: 50, verdict: 'FAIL' },
  { name: 'error_injection', endpoint: '/products', latency: 1000, verdict: 'FAIL' },
]) {
  test(`real k6 browser scenario: ${scenario.name}`, async ({ page, request }) => {
    await request.post(`${demo}/demo/mode`, { data: { mode: scenario.name } });
    const before = await (await request.get(`${api}/runs?limit=100`)).json();
    let submissions = 0;
    page.on('request', r => { if (r.method() === 'POST' && r.url() === `${api}/runs`) submissions++; });
    const input = intent(scenario.endpoint, scenario.latency);
    await compile(page, input);
    await expect(page.getByText('Human approval required', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'View raw TestPlan' }).click();
    const plan = JSON.parse(await page.locator('pre').innerText());
    expect(plan.target_vus).toBe(5); expect(plan.duration).toBe('5s');
    expect(plan.selected_endpoints).toEqual([scenario.endpoint]);
    expect(submissions).toBe(0);
    expect(await (await request.get(`${api}/runs?limit=100`)).json()).toHaveLength(before.length);
    await page.getByLabel('Target API base URL').fill(demo);
    await page.getByRole('button', { name: 'Approve & execute' }).click();
    await expect(page).toHaveURL(/#\/history\/[a-f0-9]+/);
    const id = page.url().split('/').at(-1)!;
    // Refresh while the actual k6 run is active: status resumes via its URL.
    if (scenario.name === 'normal') {
      await expect(page.getByRole('status')).toHaveText(/QUEUED|RUNNING/);
      await page.reload();
    }
    await expect(page.getByText('Performance evaluation complete', { exact: true })).toBeVisible();
    await expect(page.getByRole('status')).toHaveText('COMPLETED');
    expect(submissions).toBe(1);
    const result = await (await request.get(`${api}/runs/${id}/result`)).json();
    expect(result.threshold_status).toBe(scenario.verdict);
    const raw = JSON.parse(fs.readFileSync(result.artifacts.results_json_path, 'utf8'));
    const values = (key: string) => raw.metrics[key].values ?? raw.metrics[key];
    const latency = values('http_req_duration'), count = values('http_reqs'), errors = values('http_req_failed');
    for (const [key, rawKey] of Object.entries({p50_ms:'p(50)',p95_ms:'p(95)',p99_ms:'p(99)',average_ms:'avg',max_ms:'max'})) expect(result.metrics[key]).toBe(latency[rawKey]);
    expect(result.metrics.total_requests).toBe(count.count);
    expect(result.metrics.rps).toBe(count.rate);
    expect(result.metrics.error_rate).toBe(errors.rate ?? errors.value);
    expect(result.metrics.failed_requests).toBe(errors.passes);
    expect(result.metrics.per_endpoint.length).toBeGreaterThan(0);
    if (scenario.name === 'error_injection') expect(result.metrics.error_rate).toBeGreaterThan(0.01);
    if (scenario.name.includes('latency') || scenario.name.includes('bottleneck')) expect(result.metrics.p95_ms).toBeGreaterThan(50);
    await expect(page.getByText('Average throughput', { exact: true })).toBeVisible();
    await expect(page.getByText('Failed requests', { exact: true })).toBeVisible();
    await expect(page.getByText(/Configured workload: 5 VUs for 5s/)).toBeVisible();
    for (const key of ['p50_ms','p95_ms','p99_ms','average_ms','max_ms']) {
      const label = key.replace('_ms','').replace('average','avg');
      await expect(page.getByText(label,{exact:true}).locator('..')).toContainText(`${result.metrics[key].toFixed(1)}ms`);
    }
    for (const [label, formatted] of Object.entries({
      'Total requests':result.metrics.total_requests.toLocaleString('en-US'),
      'Failed requests':result.metrics.failed_requests.toLocaleString('en-US'),
      'Error rate':(result.metrics.error_rate*100).toFixed(2),
      'Average throughput':result.metrics.rps.toFixed(1),
    })) await expect(page.getByText(label,{exact:true}).first().locator('..')).toContainText(formatted);
    await page.getByRole('button', { name: 'View raw TestResult' }).click();
    expect(JSON.parse(await page.locator('pre').innerText())).toEqual(result);
    const dir = path.join(evidence, scenario.name); fs.mkdirSync(dir, { recursive: true });
    fs.writeFileSync(path.join(dir, 'evidence.json'), JSON.stringify({ run_id:id, input, plan, result, status: await (await request.get(`${api}/runs/${id}`)).json() }, null, 2));
    fs.copyFileSync(result.artifacts.results_json_path, path.join(dir, 'results.json'));
    fs.copyFileSync(result.artifacts.script_path, path.join(dir, 'script.js'));
    await page.locator('main').evaluate(e => e.scrollTop = 0);
    await page.screenshot({ path: path.join(dir, 'browser.png'), fullPage: true });
    await page.getByRole('link', { name: 'Back to run history' }).click();
    await page.getByText(`${id.slice(0,16)}…`, { exact: true }).click();
    await expect(page.getByText('Performance evaluation complete', { exact: true })).toBeVisible();
    await page.reload();
    await expect(page.getByText('Performance evaluation complete', { exact: true })).toBeVisible();
  });
}

test('unavailable target is rejected before run submission', async ({ page }) => {
  let submitted = false;
  page.on('request', r => { if (r.method() === 'POST' && r.url() === `${api}/runs`) submitted = true; });
  await compile(page, intent());
  await page.getByLabel('Target API base URL').fill('http://127.0.0.1:1');
  await page.getByRole('button', { name: 'Approve & execute' }).click();
  await expect(page.getByText(/Submission failed:/)).toBeVisible();
  expect(submitted).toBe(false);
});

test('missing AI credentials are reported honestly', async ({ page }) => {
  await page.goto('/');
  await page.locator('textarea').first().fill('Run a baseline on /products with 5 users for 5s and p95 under 1000ms.');
  await page.getByRole('button', { name: 'Initialize evaluation' }).click();
  await expect(page.getByText('Human approval required', {exact:true})).toHaveCount(0);
  await expect(page.getByText('LLM_API_KEY is not configured; live interpretation is unavailable.', {exact:true})).toBeVisible();
});

for (const [name, change] of [
  ['excessive VUs', {load_profile:{concurrent_users:100000000}}],
  ['excessive duration', {duration:'9999s'}],
  ['invalid workload', {duration:'nonsense'}],
] as const) {
  test(`real compiler rejects ${name}`, async ({page}) => {
    await compile(page, {...intent(), ...change});
    await expect(page.getByText(/Intent rejected|exceeds|duration|validation/i).first()).toBeVisible();
    await expect(page.getByRole('button',{name:'Approve & execute'})).toHaveCount(0);
  });
}
test('real discovery rejects an unknown endpoint before submission',async ({page})=>{
  await compile(page,intent('/not-a-real-endpoint'));
  await page.getByRole('button',{name:'Approve & execute'}).click();
  await expect(page.getByText(/Selected endpoint is not present/)).toBeVisible();
});
