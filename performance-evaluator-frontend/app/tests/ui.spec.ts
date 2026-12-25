// Isolated browser behavior tests. All execution responses here are mocks;
// real.spec.ts is the independent actual k6 proof.
import { expect, type Page } from "@playwright/test";
import { test } from "./operator-fixture";
import fs from 'node:fs';
const fixture = JSON.parse(fs.readFileSync('../../docs/evidence/phase1-run/result.json', 'utf8'));
const input = { objective: 'baseline', test_type: 'baseline', load_profile: {concurrent_users:5}, duration:'5s', target_scope:{endpoints:['/products']}, success_criteria:{p95_latency_ms:1000,error_rate:0.01}, clarifications_needed:[] };
const plan = fixture.plan;
async function mocks(page: Page) {
  await page.route('**/api/v1/**', async route => {
    const url = route.request().url();
    let body: unknown = {};
    if (url.endsWith('/known-endpoints')) body = {endpoints:['/products']};
    if (url.endsWith('/interpret')) body = {status:'COMPLETE',intent:input};
    if (url.endsWith('/compile')) body = {status:'READY',intent:input,test_plan:plan,clarifications_needed:[]};
    if (url.endsWith('/discover')) body = {reachable:true,endpoints:['/products']};
    if (url.endsWith('/runs/approvals')) body = {approval_id:'a'.repeat(32),expires_at:9999999999};
    if (url.endsWith('/runs')) body = {run_id:'ui-test',status:'QUEUED'};
    if (url.endsWith('/runs/ui-test')) body = {run_id:'ui-test',status:'RUNNING',created_at:'2026-12-03T00:00:00Z'};
    if (url.endsWith('/result')) body = fixture;
    await route.fulfill({json:body});
  });
}
test('interpret compile approval and repeated-click guard (mocked)', async ({page}) => {
  await mocks(page); let submissions=0;
  page.on('request', r=>{if(r.url().endsWith('/runs') && r.method()==='POST') submissions++;});
  await page.goto('/'); await page.locator('textarea').first().fill('baseline');
  await page.getByRole('button',{name:'Initialize evaluation'}).click();
  await expect(page.getByText('Human approval required',{exact:true})).toBeVisible();
  expect(submissions).toBe(0);
  await page.getByRole('button',{name:'Approve & execute'}).evaluate((b: HTMLButtonElement)=>{b.click();b.click();});
  await expect(page).toHaveURL(/ui-test/); expect(submissions).toBe(1);
});
for (const reason of ['Execution timeout', 'results.json missing', 'results.json malformed', 'k6 exited with code 1']) {
  test(`execution error has no fabricated result: ${reason} (mocked)`, async ({page})=>{
    await mocks(page);
    await page.route('**/runs/ui-test', r=>r.fulfill({json:{run_id:'ui-test',status:'EXECUTION_ERROR',error_message:reason}}));
    await page.goto('/#/history/ui-test');
    await expect(page.getByRole('alert')).toContainText(reason);
    await expect(page.getByText('Performance evaluation complete')).toHaveCount(0);
  });
}
test('malformed result surfaces error rather than rendering measurements (mocked)',async ({page})=>{
  await mocks(page);
  await page.route('**/runs/ui-test', r=>r.fulfill({json:{run_id:'ui-test',status:'COMPLETED'}}));
  await page.route('**/runs/ui-test/result',r=>r.fulfill({json:{threshold_status:'PASS',metrics:{p95_ms:'fake'}}}));
  await page.goto('/#/history/ui-test');
  await expect(page.getByRole('alert')).toContainText('Malformed API response');
  await expect(page.getByText('Performance evaluation complete')).toHaveCount(0);
});
test('backend unavailable surfaces retry state (mocked)',async ({page})=>{
  await mocks(page); await page.route('**/runs/ui-test',r=>r.abort());
  await page.goto('/#/history/ui-test');
  await expect(page.getByRole('alert')).toContainText('Retrying; no result is assumed');
});
test('queued then running then completed FAIL uses backend verdict (mocked)',async ({page})=>{
  await mocks(page); let state='QUEUED';
  await page.route('**/runs/ui-test',r=>r.fulfill({json:{run_id:'ui-test',status:state}}));
  await page.route('**/runs/ui-test/result',r=>r.fulfill({json:{...fixture,threshold_status:'FAIL'}}));
  await page.goto('/#/history/ui-test');
  await expect(page.getByRole('status')).toHaveText('QUEUED'); state='RUNNING';
  await expect(page.getByRole('status')).toHaveText('RUNNING'); state='COMPLETED';
  await expect(page.getByText('FAIL — Threshold breach',{exact:true})).toBeVisible();
  await expect(page.getByRole('alert')).toHaveCount(0);
});
test('invalid interpreted output cannot advance to approval (mocked)',async ({page})=>{
  await mocks(page); await page.route('**/interpret',r=>r.fulfill({json:{unexpected:true}}));
  await page.goto('/'); await page.locator('textarea').first().fill('baseline');
  await page.getByRole('button',{name:'Initialize evaluation'}).click();
  await expect(page.getByText(/Malformed API response/)).toBeVisible();
  await expect(page.getByRole('button',{name:'Approve & execute'})).toHaveCount(0);
});
test('history request failure is visible (mocked)',async ({page})=>{
  await mocks(page); await page.route('**/runs?limit=50',r=>r.abort());
  await page.goto('/#/history'); await expect(page.getByRole('alert')).toBeVisible();
});

test('malformed optional statistics cannot crash the application (mocked)',async ({page})=>{
  await mocks(page);
  await page.route('**/runs/ui-test',r=>r.fulfill({json:{run_id:'ui-test',status:'COMPLETED'}}));
  await page.route('**/runs/ui-test/result',r=>r.fulfill({json:{...fixture,statistics:{latency:{p50_ms:'invalid'}}}}));
  await page.goto('/#/history/ui-test');
  await expect(page.getByRole('alert')).toContainText('incompatible API evidence');
  await expect(page.getByText('Performance evaluation complete')).toHaveCount(0);
});

test('editing a discovered workload removes the previous approval gate (mocked)', async ({page}) => {
  await mocks(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await page.getByRole('button', { name: 'Discover demo endpoints' }).click();
  await page.getByRole('button', { name: '/products', exact: true }).click();
  await expect(page.locator('textarea').first()).toHaveValue(/on \/products/);
  await page.getByRole('button', { name: 'Initialize evaluation' }).click();
  await page.getByRole('button', { name: 'Edit structured intent' }).click();
  await expect(page.getByRole('button', { name: 'Approve & execute' })).toHaveCount(0);
  expect(JSON.parse(await page.getByLabel('Structured intent JSON').inputValue())).toEqual(input);
  await page.getByRole('button', { name: 'Compile structured intent' }).click();
  await expect(page.getByRole('button', { name: 'Approve & execute' })).toBeVisible();
});

test('manual submission waits for target checks before showing execution (mocked)', async ({page}) => {
  await mocks(page);
  let release!: () => void;
  const hold = new Promise<void>(resolve => { release = resolve; });
  await page.route('**/targets/discover', async route => {
    await hold;
    await route.fulfill({json:{reachable:false,error:"Demo unavailable"}});
  });
  await page.goto('/');
  await page.getByText('Manual structured intent (no AI)', {exact:true}).click();
  await page.getByRole('button', {name:'Compile structured intent'}).click();
  await page.getByRole('button', {name:'Approve & execute'}).click();
  await expect(page.getByRole('status')).toContainText('Checking target');
  await expect(page.getByText('AI interpretation', {exact:true})).toHaveCount(0);
  await expect(page.getByText('Live traffic mix')).toHaveCount(0);
  release();
  await expect(page.getByRole('alert')).toContainText('Demo unavailable');
});
