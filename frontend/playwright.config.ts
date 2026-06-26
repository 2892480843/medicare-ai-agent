import { defineConfig, devices } from '@playwright/test'

// E2E 骨架（opt-in，不在默认 CI）。先起全栈再跑，见 e2e/README.md。
export default defineConfig({
  testDir: './e2e',
  timeout: 30_000,
  use: {
    baseURL: process.env.E2E_BASE_URL || 'http://localhost:3000',
    trace: 'on-first-retry',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
})
