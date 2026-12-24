import { defineConfig } from '@playwright/test';

export default defineConfig({
  webServer: process.env.PERF_MOCK_UI === '1' ? {
    command: 'npm run preview -- --host 127.0.0.1 --port 5173 --strictPort',
    url: 'http://127.0.0.1:5173',
  } : undefined,
  testDir: './tests', workers: 1, timeout: 60000,
  expect: { timeout: 12000 },
  reporter: [['list'], ['json', { outputFile: 'test-results/results.json' }]],
  use: { baseURL: process.env.PERF_BROWSER_APP_URL ?? 'http://127.0.0.1:5173', browserName: 'chromium', viewport: { width: 1440, height: 1000 }, screenshot: 'only-on-failure' },
});
