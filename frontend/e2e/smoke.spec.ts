import { expect, test } from '@playwright/test'

// 冒烟：应用能加载并渲染。更完整的流程(登录→稽核→监管驾驶舱)在此扩展。
test('应用加载并渲染标题', async ({ page }) => {
  await page.goto('/')
  await expect(page).toHaveTitle(/医审星云|医保/)
  await expect(page.locator('#root')).toBeVisible()
})
