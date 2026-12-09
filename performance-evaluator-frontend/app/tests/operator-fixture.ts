import { test as base, expect } from "@playwright/test";

const appOrigin = process.env.PERF_BROWSER_APP_URL ?? "http://127.0.0.1:5173";
const apiPrefix = "http://127.0.0.1:8000/api/v1/";

export const test = base.extend({
  request: async ({ request }, use) => {
    const token = process.env.PERF_BROWSER_TEST_TOKEN;
    const authorized = new Proxy(request, {
      get(target, key, receiver) {
        if (key !== "get" && key !== "post") return Reflect.get(target, key, receiver);
        return (url: string, options?: Parameters<typeof request.get>[1]) =>
          target[key](url, url.startsWith(apiPrefix) && token ? {
            ...options, headers: { ...options?.headers, Authorization: "Bearer " + token },
          } : options);
      },
    });
    await use(authorized);
  },
  page: async ({ page }, use, testInfo) => {
    const token = process.env.PERF_BROWSER_TEST_TOKEN;
    const mocked = testInfo.title.includes("(mocked)");
    if (!mocked && !token) throw new Error("Set PERF_BROWSER_TEST_TOKEN for actual-service tests");
    if (mocked) {
      await page.addInitScript(({ origin }) => {
        if (location.origin === origin) sessionStorage.setItem("perf-evaluator.operator-token", "mock-only");
      }, { origin: appOrigin });
    } else {
      await page.goto("/");
      await page.getByLabel("Local operator token").fill(token!);
      await page.getByRole("button", { name: "Sign in", exact: true }).click();
      await expect(page.getByRole("button", { name: "Sign out", exact: true })).toBeVisible();
    }
    await use(page);
  },
});
