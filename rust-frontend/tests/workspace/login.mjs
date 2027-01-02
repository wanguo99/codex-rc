import assert from 'node:assert/strict'

// Fresh synthetic account: enforce mandatory password change before private reads.
export async function loginWorkspace(
  { page, origin, reads, api },
  { previousBuild = false, expectedRows = 3, initialTitle = '项目 A' } = {},
) {
  await page.goto(origin)
  await page.getByLabel('用户名', { exact: true }).fill('fixture')
  await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
  const sessionOnly = page.getByRole('radio', { name: '仅本次浏览器会话' })
  const legacy = previousBuild && (await sessionOnly.count()) > 0
  if (legacy) await sessionOnly.check()
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await page.getByRole('heading', { name: '设置新密码', exact: true }).waitFor()
  assert.ok(!reads.some((path) => path === api + '/threads' || path === api + '/targets'))
  await page.getByLabel('当前密码', { exact: true }).fill('synthetic-fixture')
  await page.getByLabel('新密码', { exact: true }).fill('synthetic-replacement')
  await page.getByLabel('确认新密码', { exact: true }).fill('synthetic-replacement')
  if (legacy) await sessionOnly.check()
  else assert.equal(await page.getByRole('radio').count(), 0)
  await page.getByRole('button', { name: '修改密码', exact: true }).click()
  await page.locator('.thread-row').filter({ hasText: initialTitle }).waitFor()
  assert.equal(await page.locator('.workspace > aside.sessions').count(), 1)
  assert.equal(await page.locator('.workspace > main.chat > .chat-header').count(), 1)
  // Targets can publish their rows at different times during initial preference reads.
  const rows = page.locator('.thread-row .avatar-status')
  await rows.nth(expectedRows - 1).waitFor({ state: 'attached' })
  assert.equal(await rows.count(), expectedRows)
}
