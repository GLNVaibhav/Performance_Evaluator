import { expect } from "@playwright/test";
import { test } from "./operator-fixture";

test("external catalog registers an approved staging description and previews offline", async ({ page }) => {
  await page.getByRole("link", { name: "External Targets" }).click();
  await page.getByLabel("Target name").fill("Catalog staging");
  await page.getByLabel("HTTPS origin").fill("https://catalog-staging.example");
  await page.getByLabel("Authorization reference").fill("Local staging acceptance");
  await page.getByLabel("Allowed GET paths").fill("/health");
  await page.getByLabel("I have authorization").check();
  await page.getByRole("button", { name: "Register target" }).click();
  const target = page.getByRole("region", { name: "Selected target" });
  await expect(target).toContainText("https://catalog-staging.example");
  await page.getByLabel("OpenAPI 3 JSON").fill(JSON.stringify({
    openapi: "3.1.0", paths: { "/health": { get: {} }, "/other": { get: {} } },
  }));
  await page.getByRole("button", { name: "Inspect specification" }).click();
  await expect(target).toContainText("outside enrolled scope");
  await page.getByRole("button", { name: "Preview one-VU baseline" }).click();
  await expect(target.locator("pre")).toContainText('"duration": "5s"');
  await page.getByRole("button", { name: "Disable target" }).click();
  await expect(page.getByRole("button", { name: "Preview one-VU baseline" })).toBeDisabled();
  await expect(page.getByText("External execution is unavailable.", { exact: false })).toBeVisible();
});
