import { expect } from "@playwright/test";
import { test } from "./operator-fixture";

test("external catalog registers an approved staging description and previews offline", async ({ page }) => {
  await page.getByRole("link", { name: "External Targets" }).click();
  await page.getByLabel("Target name").fill("Catalog staging");
  await page.getByLabel("HTTPS origin").fill("https://catalog-staging.example");
  await page.getByLabel("Authorization reference").fill("Local staging acceptance");
  await page.getByLabel("Allowed GET paths").fill("/health\n/ready");
  await page.getByLabel("I have authorization").check();
  await page.getByRole("button", { name: "Register target" }).click();
  const target = page.getByRole("region", { name: "Selected target" });
  await expect(target).toContainText("https://catalog-staging.example");
  await page.getByLabel("OpenAPI 3 JSON").fill(JSON.stringify({
    openapi: "3.1.0", paths: { "/health": { get: {} }, "/other": { get: {} } },
  }));
  await page.getByRole("button", { name: "Inspect specification" }).click();
  await expect(target).toContainText("outside enrolled scope");
  await page.getByLabel("External mission (optional)").fill("Try a one-user, five-second baseline on /health");
  await page.getByRole("button", { name: "Interpret and preview" }).click();
  await expect(target).toContainText("INTERPRETATION_FAILURE");
  await target.getByRole("checkbox", { name: "/ready", exact: true }).check();
  await page.getByLabel("Weight for /health").fill("3");
  await page.getByRole("button", { name: "Preview one-VU baseline" }).click();
  await expect(target.locator("pre")).toContainText('"duration": "5s"');
  await expect(target.locator("pre")).toContainText('"/health": 3');
  await expect(target.locator("pre")).toContainText('"/ready": 1');
  await page.getByRole("button", { name: "Disable target" }).click();
  await expect(page.getByRole("button", { name: "Preview one-VU baseline" })).toBeDisabled();
  await expect(page.getByText("External execution is unavailable.", { exact: false })).toBeVisible();
});

test("external gateway fixture approves and executes a measured baseline from the browser", async ({ page }) => {
  test.skip(process.env.PERF_BROWSER_EXTERNAL_FIXTURE !== "1", "Requires the dedicated Compose HTTPS fixture");
  const isolated = process.env.PERF_BROWSER_TWO_SLOTS === "1";
  await page.getByRole("link", { name: "External Targets" }).click();
  await page.getByLabel("Target name").fill("Controlled TLS staging");
  await page.getByLabel("HTTPS origin").fill("https://tls-fixture.example");
  await page.getByLabel("Authorization reference").fill("Isolated HTTPS fixture");
  await page.getByLabel("Allowed GET paths").fill("/health\n/ready\n/redirect");
  await page.getByLabel("I have authorization").check();
  await page.getByRole("button", { name: "Register target" }).click();
  await expect(page.getByText("Gateway-authorized GET paths:", { exact: false })).toBeVisible();
  await page.getByLabel("Gateway-authorized path for one live GET").selectOption("/redirect");
  await page.getByRole("button", { name: "Send one discovery GET" }).click();
  await expect(page.getByRole("status")).toHaveText(/GET \/redirect returned HTTP 302/);
  await page.getByRole("checkbox", { name: "/ready", exact: true }).check();
  await page.getByLabel("Weight for /health").fill("3");
  if (isolated) {
    await page.getByLabel("Configured virtual users").selectOption("2");
    await page.getByLabel("Duration (seconds)").fill("3");
  }
  await page.getByRole("button", { name: isolated ? "Preview baseline" : "Preview one-VU baseline" }).click();
  await expect(page.locator("pre")).toContainText('"/health": 3');
  await expect(page.getByRole("button", { name: "Execute approved workload" })).toBeDisabled();
  await page.getByRole("button", { name: "Approve exact workload" }).click();
  await page.getByRole("button", { name: "Execute approved workload" }).click();
  await expect(page).toHaveURL(/\/history\/[a-f0-9]{32}$/);
  await expect(page.getByRole("status")).toHaveText("COMPLETED");
  await expect(page.getByText("PASS", { exact: true }).first()).toBeVisible();
  const gateway = page.getByRole("region", { name: "External gateway measurements" });
  await expect(gateway).toContainText(isolated ? "external-isolated-https-v1" : "external-pinned-https-paced-v4");
  await expect(gateway).toContainText("Upstream TCP/TLS p95");
  await expect(gateway).not.toContainText("Unavailable", { ignoreCase: false });
  await page.reload();
  await expect(page.getByRole("status")).toHaveText("COMPLETED");
  await expect(gateway).toBeVisible();
});
