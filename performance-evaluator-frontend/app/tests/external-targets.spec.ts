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
  if (isolated) await page.getByLabel("Maximum duration (seconds)").fill("12");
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
    await page.getByLabel("Duration (seconds)", { exact: true }).fill("3");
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
  await expect(gateway).toContainText(isolated ? "external-isolated-https-v2" : "external-pinned-https-paced-v4");
  await expect(gateway).toContainText("Upstream TCP/TLS p95");
  await expect(gateway).not.toContainText("Unavailable", { ignoreCase: false });
  await page.reload();
  await expect(page.getByRole("status")).toHaveText("COMPLETED");
  await expect(gateway).toBeVisible();
});

test("isolated HTTPS stress and soak complete from the browser", async ({ page }) => {
  test.skip(process.env.PERF_BROWSER_TWO_SLOTS !== "1", "Requires an isolated Compose gateway profile");
  test.setTimeout(90_000);
  for (const objective of ["stress", "soak"]) {
    await page.getByRole("link", { name: "External Targets" }).click();
    await page.getByLabel("Registered target").selectOption({ label: "Controlled TLS staging (https://tls-fixture.example)" });
    await page.getByLabel("Testing objective").selectOption(objective);
    await page.getByLabel(objective === "stress" ? "Hold (seconds)" : "Duration (seconds)", { exact: true })
      .fill(objective === "stress" ? "2" : "12");
    await page.getByRole("button", { name: `Preview ${objective}` }).click();
    await expect(page.locator("pre")).toContainText(`"test_type": "${objective}"`);
    await page.getByRole("button", { name: "Approve exact workload" }).click();
    await page.getByRole("button", { name: "Execute approved workload" }).click();
    await expect(page.getByRole("status")).toHaveText("COMPLETED", { timeout: 30_000 });
    await expect(page.getByRole("region", {name: "External gateway measurements"})).toBeVisible();
  }
});

test("isolated HTTPS adaptive campaign observes a bracket from the browser", async ({ page }) => {
  test.skip(process.env.PERF_BROWSER_TWO_SLOTS !== "1", "Requires an isolated HTTPS capacity fixture");
  await page.goto("/#/campaigns");
  await page.getByLabel("Controlled target").selectOption("https://tls-fixture.example");
  await page.getByLabel("p95 threshold (ms)").fill("1000");
  await page.getByRole("button", { name: "Validate campaign" }).click();
  await expect(page.getByText("AWAITING APPROVAL", {exact: true})).toBeVisible();
  await expect(page.locator("pre")).toContainText('"aggregate_requests": 60');
  await page.getByRole("button", { name: "Approve campaign" }).click();
  await page.getByRole("button", { name: "Start approved campaign" }).click();
  await expect(page.getByRole("status")).toHaveText("COMPLETED · CONVERGED", { timeout: 30_000 });
  await expect(page.getByText("Observed bracket 1 to 2 configured VUs")).toBeVisible();
  await page.reload();
  await expect(page.getByText("Observed bracket 1 to 2 configured VUs")).toBeVisible();
});

test("isolated HTTPS running campaign cancellation prevents another probe", async ({ page }) => {
  test.skip(process.env.PERF_BROWSER_TWO_SLOTS !== "1", "Requires an isolated HTTPS gateway");
  await page.goto("/#/campaigns");
  await page.getByLabel("Controlled target").selectOption("https://tls-fixture.example");
  await page.getByLabel("Probe duration (seconds)").fill("5");
  await page.getByRole("button", { name: "Validate campaign" }).click();
  await page.getByRole("button", { name: "Approve campaign" }).click();
  await page.getByRole("button", { name: "Start approved campaign" }).click();
  const attempts = page.getByRole("table").locator("tbody tr");
  await expect(attempts.first()).toContainText("RUNNING");
  await page.getByRole("button", { name: "Cancel campaign" }).click();
  await expect(page.getByRole("status")).toHaveText("CANCELLED · USER CANCELLED", { timeout: 20_000 });
  await expect(attempts).toHaveCount(1);
  await expect(attempts.first()).toContainText("k6 execution cancelled");
  await page.reload();
  await expect(page.getByRole("status")).toHaveText("CANCELLED · USER CANCELLED");
  await expect(attempts).toHaveCount(1);
});

test("editing an external mission clears the approved preview (mocked)", async ({ page }) => {
  const target = {
    id: "a".repeat(32), name: "Fixture", origin: "https://fixture.example",
    get_paths: ["/health"], executable_paths: ["/health"], enabled: true,
    execution_enabled: true, max_baseline_vus: 1, max_duration_s: 5,
  };
  await page.route("**/api/v1/**", route => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/interpret-preview")) return route.fulfill({ json: {
      interpretation: { status: "COMPLETE" },
      preview: { origin: target.origin, execution_enabled: true,
        compilation: { status: "READY", test_plan: { selected_endpoints: ["/health"], duration: "5s" } } },
    } });
    if (path.endsWith("/runs/approvals")) return route.fulfill({ json: {
      approval_id: "b".repeat(32), expires_at: Date.now() / 1000 + 300,
    } });
    return route.fulfill({ json: { targets: [target] } });
  });
  await page.goto("/");
  await page.getByRole("link", { name: "External Targets" }).click();
  await page.getByLabel("Registered target").selectOption(target.id);
  const mission = page.getByLabel("External mission (optional)");
  await mission.fill("Run a five-second baseline on /health");
  await page.getByText("Interpret and preview", { exact: true }).click();
  await page.getByText("Approve exact workload", { exact: true }).click();
  const execute = page.getByRole("button", { name: "Execute approved workload" });
  await expect(execute).toBeEnabled();
  await mission.fill("Change duration to three seconds");
  await expect(execute).toHaveCount(0);
  await expect(page.locator("pre")).toHaveCount(0);
  await expect(page.getByText("COMPLETE", { exact: true })).toHaveCount(0);
});
