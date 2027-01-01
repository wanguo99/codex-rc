import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

async function openRunning(ctx) {
  ctx.page.setDefaultTimeout(8000)
  ctx.updateAttention(false, undefined, false)
  Object.assign(ctx.a, { status: 'active', activeTurnId: 'original' })
  await loginWorkspace(ctx)
  await ctx.sessionRow('项目 A').locator('.thread-row').click()
  const stop = ctx.page.locator('.composer-stop:enabled')
  await stop.waitFor()
  return stop
}

test('W17-192: Escape ignores a hidden chat that still reserves layout space', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, commandWrites } = ctx
    await openRunning(ctx)
    const dialog = page.getByRole('dialog', { name: '停止当前任务？' })
    const chat = page.locator('.chat')
    await chat.evaluate((el) => {
      document.activeElement.blur()
      el.style.visibility = 'hidden'
    })
    assert.equal(await chat.evaluate((el) => el.getClientRects().length > 0), true)
    await page.keyboard.press('Escape')
    await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(resolve)))
    assert.equal(await dialog.count(), 0)
    await chat.evaluate((el) => el.style.removeProperty('visibility'))
    await page.keyboard.press('Escape')
    await dialog.waitFor()
    assert.deepEqual(commandWrites, [])
  }))

for (const width of [390, 1280])
  test('W17-206–211: H093 stub is a single pre-dispatch refusal, keeping the turn active at ' + width, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        const stop = await openRunning(ctx)
        const requests = []
        const checks = []
        page.on('request', (req) => {
          if (/\/operations\/[^/?]+/.test(req.url())) checks.push(req.url())
        })
        await page.route('**/targets/east/threads/shared/interrupt', (route) => {
          requests.push(route.request().postDataJSON())
          return route.fulfill({
            status: 422,
            headers: { 'X-RC-Stub': 'true' },
            json: {
              detail: 'Rust 试用版暂未实现此功能，未执行操作。',
              code: 'NOT_IMPLEMENTED',
              phase: 'before_dispatch',
              nextAction: 'correct',
              requestId: crypto.randomUUID(),
            },
          })
        })
        if (width === 390) await stop.tap()
        else await stop.click()
        const dialog = page.getByRole('dialog', { name: '停止当前任务？' })
        await dialog.locator('button:focus').filter({ hasText: '取消' }).waitFor()
        const confirm = dialog.getByRole('button', { name: '确认停止' })
        if (width === 390) await confirm.tap()
        else await confirm.press('Enter')
        await dialog.waitFor({ state: 'detached' })
        await page.getByText(/Rust 试用版暂未实现此功能/).waitFor()
        await stop.waitFor()
        assert.equal(requests.length, 1)
        assert.equal(requests[0].expectedTurnId, 'original')
        assert.equal(requests[0].connectionEpoch, 'east-epoch')
        assert.ok(requests[0].operationId)
        assert.deepEqual(checks, [])
        assert.equal(await page.getByRole('button', { name: '核对上次操作' }).count(), 0)
      },
      { viewport: { width, height: 820 }, hasTouch: width === 390, holdVersions: () => true },
    ),
  )
