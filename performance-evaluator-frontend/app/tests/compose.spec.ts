import { expect } from "@playwright/test";
import { test } from "./operator-fixture";
import { mkdirSync, writeFileSync } from "node:fs";

test("isolated Compose demo from discovery to saved evidence", async ({ page, baseURL }) => {
  expect(baseURL).toBe("http://127.0.0.1:5173");
  const dir = "test-results/compose";
  mkdirSync(dir, { recursive: true });
  const capture = async (name: string) => {
    await page.screenshot({ path: dir + "/" + name + ".png", fullPage: true,
      style: "main {overflow: visible !important} #root > div {height: auto !important; min-height: 100vh}" });
  };
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  await button("Discover demo endpoints").click();
  await button("/products").click();
  await expect(page.locator("textarea").first()).toHaveValue(/on \/products/);
  await capture("01-studio");
  await page.setViewportSize({ width: 390, height: 844 });
  await capture("02-phone");
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.getByText("Manual structured intent (no AI)", { exact: true }).click();
  await capture("03-manual");
  await button("Compile structured intent").click();
  await expect(button("Approve & execute")).toBeVisible();
  await expect(page.getByLabel("Target API base URL")).toHaveValue("http://127.0.0.1:8080");
  await button("View raw TestPlan").click();
  expect(JSON.parse(await page.locator("pre").innerText())).toMatchObject({
    test_type: "baseline", selected_endpoints: ["/products"], target_vus: 5, duration: "5s",
  });
  await capture("04-review");
  const resultResponse = page.waitForResponse(r => r.url().endsWith("/result"));
  await button("Approve & execute").click();
  await expect(page).toHaveURL(/#\/history\/[a-f0-9]{32}$/);
  const id = page.url().split("/").at(-1)!;
  await expect(page.getByRole("status")).toHaveText(/QUEUED|RUNNING/);
  await capture("05-execution");
  const result = await (await resultResponse).json();
  expect(result.run_id).toBe(id);
  expect(result.metrics.total_requests).toBeGreaterThan(0);
  expect(result.threshold_status).toBe("PASS");
  await expect(page.getByText("PASS", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("P95 latency", { exact: true }).first().locator(".."))
    .toContainText(result.metrics.p95_ms.toFixed(1));
  await capture("06-results");
  await button("Generate deterministic analysis").click();
  const evidence = page.getByText("Inspect evidence", { exact: true }).first();
  await evidence.click();
  const analysisId = await page.getByText(/^Analysis ID /).locator("code").innerText();
  await capture("07-evidence");
  await page.getByRole("link", { name: "Back to run history" }).click();
  const record = page.getByRole("link", { name: id.slice(0, 16) + "…" });
  await expect(record).toBeVisible();
  await capture("08-history");
  const saved = page.waitForResponse(r => r.url().endsWith("/result"));
  await record.click();
  expect(await (await saved).json()).toEqual(result);
  await page.getByLabel("Saved analysis ID").fill(analysisId);
  await button("Load saved analysis").click();
  await expect(evidence).toBeVisible();
  await page.getByText("Compare this baseline").click();
  await expect(page.getByLabel("baseline run", { exact: true })).toHaveValue(id);
  await capture("09-comparison");
  const summary = { run_id: id, analysis_id: analysisId, verdict: result.threshold_status, metrics: result.metrics };
  writeFileSync(dir + "/measured.json", JSON.stringify(summary, null, 2));
  console.log(JSON.stringify(summary));
});
