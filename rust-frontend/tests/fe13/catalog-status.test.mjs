import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const button = (page, name) => page.getByRole('button', { name, exact: true })
const text = (parent, name) => parent.getByText(name, { exact: true })

async function searchFailure(ctx, status) {
  const { page, sessionRow, commandWrites, interactionWrites, lifecycleWrites } = ctx
  page.setDefaultTimeout(6500)
  const errors = []
  page.on('pageerror', (e) => errors.push(e.name))
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  const row = sessionRow('项目 A')
  await row.locator('.thread-row').click()
  await page.locator('.attach-button:enabled').waitFor()
  const bar = page.getByRole('group', { name: '会话状态栏' })
  const original = await bar.elementHandle()
  const model = button(bar, '模型与权限：fixture-model')
  await model.waitFor()
  assert.equal(await model.isEnabled(), true)
  assert.equal(await text(bar, '已连接').count(), 1)
  const observed = []
  await page.route('**/targets/east/threads?*', (route) => {
    const req = route.request()
    if (new URL(req.url()).searchParams.get('search') !== '项目') return route.fallback()
    observed.push(req.method())
    // Match the target-specific 503 from server/web.py. A generic 503
    // instead exercises the transport retry policy.
    const code = status === 503 ? 'TARGET_READ_UNAVAILABLE' : 'HTTP_403'
    return route.fulfill({ status, json: { code, detail: '目录未就绪' } })
  })
  await button(page, '搜索会话').click()
  const search = page.getByRole('textbox', { name: '搜索会话', exact: true })
  await search.fill('项目')
  // The search reset already hides the row. Wait for the failed catalog to
  // reach the DOM, not just the network response or a transient label.
  await text(page, 'east · 会话暂不可用').waitFor()
  assert.deepEqual(observed, ['GET'])
  assert.equal(await row.count(), 0)
  assert.equal(await page.locator('button.send:enabled').count(), 0)
  if (status === 403) {
    await bar.waitFor({ state: 'detached' })
    assert.equal(await original.evaluate((el) => el.isConnected), false)
  } else {
    assert.equal(await original.evaluate((el) => el.isConnected), true)
    const fold = button(bar, '展开会话状态')
    if (await fold.isVisible()) await fold.click()
    await text(bar, '连接不可用').waitFor()
    assert.equal(await text(bar, '已连接').count(), 0)
    assert.equal(await model.count(), 0)
    assert.equal(await button(bar, '模型与权限：模型未知').isDisabled(), true)
    assert.equal(await bar.locator('.permission-control:enabled,.quota-control').count(), 0)
    assert.equal(await bar.getByText(/^Git /).count(), 0)
    assert.equal(await page.locator('.attach-button:enabled').count(), 0)
    await search.fill('')
    await row.waitFor()
    await model.waitFor()
    assert.equal(await text(bar, '连接不可用').count(), 0)
    assert.equal(await text(bar, '已连接').count(), 1)
  }
  assert.deepEqual([commandWrites, interactionWrites, lifecycleWrites, errors], [[], [], [], []])
}

for (const status of [503, 403])
  test('W20-010 status after applying a failed search directory · ' + status, () =>
    withWorkspaceFixture((ctx) => searchFailure(ctx, status)),
  )
