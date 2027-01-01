import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const chunk = '**/assets/WorkspaceDialog-*.js'
const button = (scope, name) => scope.getByRole('button', { name, exact: true })

for (const touch of [false, true]) {
  test(`W10-003 ${touch ? 'touch' : 'desktop'} only ready catalogs appear after the creation dialog loads`, (t) =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, targets, writes, lifecycleWrites, commandWrites } = ctx
        page.setDefaultTimeout(5000)
        ctx.updateAttention(false, undefined, false)
        const west = targets.find((target) => target.id === 'west')
        assert.equal(west.connectionState, 'online')
        assert.equal(west.manageable, true)
        const denied = []
        for (const path of ['active-threads', 'threads?*']) {
          await page.route('**/targets/west/' + path, (route) => {
            const request = route.request()
            denied.push([request.method(), new URL(request.url()).pathname.split('/').at(-1)])
            return route.fulfill({ status: 409, json: { detail: 'fixture' } })
          })
        }
        await loginWorkspace(ctx, { expectedRows: 2 })
        await page.getByText('west · 会话暂不可用', { exact: true }).waitFor()
        assert.deepEqual(denied, [
          ['GET', 'active-threads'],
          ['GET', 'threads'],
        ])
        const initialWrites = [...writes]
        const checkWrites = () => {
          assert.deepEqual(writes, initialWrites)
          assert.deepEqual(lifecycleWrites, [])
          assert.deepEqual(commandWrites, [])
        }
        const start = button(page, '新建会话')
        const loading = page.getByRole('dialog', { name: '正在加载会话操作', exact: true })
        const dialog = page.getByRole('dialog', { name: '新建会话', exact: true })
        const select = dialog.getByLabel('新建会话连接', { exact: true })
        const values = () => select.locator('option').evaluateAll((nodes) => nodes.map((node) => node.value))
        const release = Promise.withResolvers()
        let loads = 0
        await page.route(chunk, async (route) => {
          loads++
          await release.promise
          await route.continue()
        })
        let arrival
        try {
          // This is the real script request. The loading dialog must never expose a partial target list.
          await Promise.all([page.waitForRequest(chunk), touch ? start.tap() : start.click()])
          await loading.waitFor()
          assert.equal(loads, 1)
          assert.ok(await button(loading, '取消').isEnabled())
          assert.equal(await dialog.count(), 0)
          assert.equal(await select.count(), 0)
          assert.equal(await button(page, '创建会话').count(), 0)
          assert.deepEqual(await values(), [])
          checkWrites()
          arrival = page.waitForResponse(chunk)
        } finally {
          release.resolve()
        }
        assert.ok((await arrival).ok())
        await select.waitFor()
        assert.equal(await loading.count(), 0)
        assert.equal(loads, 1)
        const options = await values()
        assert.deepEqual(options, ['', 'east'])
        assert.equal(await select.inputValue(), 'east')
        assert.ok(await select.isEnabled())
        assert.ok(await button(dialog, '工作目录').isEnabled())
        assert.ok(await button(dialog, '创建会话').isDisabled())
        checkWrites()
        t.diagnostic(JSON.stringify({ denied, loads, options, writes: writes.length - initialWrites.length }))
      },
      {
        viewport: touch ? { width: 390, height: 820 } : { width: 1280, height: 800 },
        hasTouch: touch,
        holdVersions: () => true,
      },
    ))
}

test('INT-036 creation uses the same validated model identifiers and labels', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, lifecycleWrites } = ctx
    page.setDefaultTimeout(5000)
    await loginWorkspace(ctx)
    await page.route('**/targets/*/models?*', (r) =>
      r.fulfill({
        json: {
          available: true,
          items: [{}, { model: '' }, { model: ' ' }, { model: 'valid', displayName: '  ' }],
        },
      }),
    )
    await button(page, '新建会话').click()
    await page.getByLabel('新建会话连接').selectOption('west')
    const model = page.getByLabel('初始模型', { exact: true })
    await model.waitFor()
    assert.deepEqual(await model.locator('option').allTextContents(), ['沿用设备默认', 'valid'])
    assert.deepEqual(lifecycleWrites, [])
  }))
