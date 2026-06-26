# E2E (Playwright) — opt-in 骨架

单元测试(vitest) 在 CI 默认跑；E2E 需要真实全栈，故为 opt-in，不在默认 CI。

## 跑法

```bash
# 1) 起全栈（任选一种，见根 README）
docker compose --profile app up -d --build      # 或本地 uvicorn + npm run dev

# 2) 装 Playwright（仅首次）
cd frontend
npm i -D @playwright/test
npx playwright install chromium

# 3) 跑 E2E（默认 baseURL=http://localhost:3000，可用 E2E_BASE_URL 覆盖）
npm run test:e2e
```

`smoke.spec.ts` 仅验证应用加载渲染。可在此扩展：登录(admin/admin123) →
单笔稽核 → 监管驾驶舱「运行全流程」→ 实时预警流出现事件。
