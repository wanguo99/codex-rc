import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const chunk = '**/assets/SessionBatchPanel-*.js'
test('batch panel: leaving during a delayed load clears selection without applying an operation', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const gate = Promise.withResolvers()
    let loads = 0
    await page.route(chunk, async (route) => {
      loads++
      await gate.promise
      await route.continue()
    })
    try {
      await loginWorkspace(ctx)
      const start = page.getByRole('button', { name: '批量管理', exact: true })
      const checkbox = ctx.sessionRow('项目 A').getByRole('checkbox')
      assert.equal(loads, 0)
      const request = page.waitForRequest(chunk)
      await start.click()
      await request
      await page.getByText('正在打开批量管理…', { exact: true }).waitFor()
      await checkbox.check()
      const panel = page.getByLabel('批量操作', { exact: true })
      assert.equal(await panel.count(), 0)
      await page.getByRole('button', { name: '关闭批量管理' }).click()
      const loaded = page.waitForResponse(chunk)
      gate.resolve()
      await (await loaded).finished()
      await page.evaluate(() => new Promise(requestAnimationFrame))
      assert.equal(await checkbox.count(), 0)
      assert.equal(await panel.count(), 0)
      await start.click()
      await panel.waitFor()
      assert.equal(await checkbox.isChecked(), false)
      assert.equal(loads, 1)
      assert.deepEqual(ctx.preferenceWrites, [])
      assert.deepEqual(ctx.lifecycleWrites, [])
    } finally {
      gate.resolve()
    }
  }))

test('batch panel: when unavailable it exits batch mode and never submits the phone selection', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      await page.route(chunk, (route) => route.abort())
      await loginWorkspace(ctx)
      const start = page.getByRole('button', { name: '批量管理', exact: true })
      await start.tap()
      await page.getByText('会话操作加载失败，请刷新页面后重试。', { exact: true }).waitFor()
      assert.equal(await start.getAttribute('aria-pressed'), 'false')
      assert.equal(await page.locator('.batch-row-check').count(), 0)
      assert.equal(await page.getByLabel('批量操作', { exact: true }).count(), 0)
      await page.unroute(chunk)
      await page.reload()
      await start.tap()
      await page.getByLabel('批量操作', { exact: true }).waitFor()
      assert.deepEqual(ctx.preferenceWrites, [])
      assert.deepEqual(ctx.lifecycleWrites, [])
    },
    { viewport: { width: 390, height: 820 }, hasTouch: true },
  ))

test('batch preflight: restoring the search text cannot restore a cleared archive selection', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, created, row, versions, publish } = ctx
    await loginWorkspace(ctx)
    const title = '合成待归档'
    created.push({ target: 'west', thread: row('batch-search', title) })
    versions.west.revision++
    publish()
    const button = (name) => page.getByRole('button', { name, exact: true })
    await ctx.sessionRow(title).waitFor()
    await button('搜索会话').click()
    const search = page.getByRole('textbox', { name: '搜索会话', exact: true })
    await button('批量管理').click()
    const action = page.getByLabel('批量操作', { exact: true })
    await action.selectOption('archive')
    const select = page.getByLabel('选择会话 ' + title, { exact: true })
    await select.check()
    const held = Promise.withResolvers()
    const batches = []
    await page.route('**/targets/west/batch', (route) => {
      batches.push(route.request().postDataJSON().items.length)
      return route.abort()
    })
    await page.route('**/targets/west/pending', async (route) => {
      await held.promise
      await route.fallback()
    })
    try {
      const permission = page.waitForRequest('**/targets/west/pending')
      await button('确认归档 1 项').click()
      await permission
      assert.ok(await action.isDisabled())
      await search.fill('项目 A')
      await search.press('Enter')
      await button('确认归档 0 项').waitFor()
      await search.fill('')
      await search.press('Enter')
      await select.waitFor()
      assert.equal(await select.isChecked(), false)
    } finally {
      held.resolve()
    }
    await page.locator('select[aria-label="批量操作"]:enabled').waitFor()
    assert.deepEqual(batches, [])
    assert.equal(await select.isChecked(), false)
    assert.deepEqual(ctx.lifecycleWrites, [])
  }))
