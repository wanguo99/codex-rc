// Exercise initial reads explicitly. A target may vanish between requests.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'
const button = (scope, name) => scope.getByRole('button', { name, exact: true })

test('W18-665/666/667 isolate the pending index from a target still being prepared', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, controls, windowWrites, sessionRow, updateAttention } = ctx
      page.setDefaultTimeout(5000)
      const origin = Date.UTC(2026, 0, 1)
      await page.clock.install({ time: origin })
      await page.clock.pauseAt(origin + 2000)
      controls.omitWestPage = true
      updateAttention(true, undefined, false)
      await page.addInitScript(() =>
        localStorage.setItem('codex-rc.appearance.v1', JSON.stringify({ autoInteractionPopup: false })),
      )
      const gate = Promise.withResolvers()
      const preparing = page.getByText(/west · 正在加载会话/)
      const region = page.getByRole('region', { name: '待处理交互列表' })
      const row = sessionRow('项目 B')
      const preferences = '**/targets/west/preferences'
      const index = '**/targets/west/pending'
      await page.route(preferences, async (route) => {
        await gate.promise
        return route.fallback()
      })
      try {
        const [result, request] = await Promise.all([
          page.waitForResponse(index),
          page.waitForRequest(preferences),
          loginWorkspace(ctx, { expectedRows: 2 }),
        ])
        assert.equal(request.method(), 'GET')
        const payload = await result.json()
        assert.deepEqual([payload.complete, payload.items[0]?.threadId], [true, 'shared'])
        await page.clock.runFor(249)
        await preparing.waitFor()
        assert.equal(await region.count(), 0)
        assert.equal(await row.count(), 0)
        assert.equal(await sessionRow('项目 A').count(), 1)
        assert.deepEqual(windowWrites, [])
        await page.clock.runFor(1)
        await preparing.waitFor({ state: 'detached' })
        await region.getByRole('button').waitFor()
        await page.clock.resume()
      } finally {
        gate.resolve()
      }
      await preparing.waitFor({ state: 'detached' })
      const item = region.getByRole('button')
      await item.waitFor()
      assert.equal(await item.count(), 1)
      assert.equal(await row.count(), 0)
      assert.ok(await page.getByRole('button', { name: /^加载更多会话/ }).count())
      const label = (await item.innerText()).replace(/\s/g, '')
      assert.ok(label.includes('项目B·west·1条待处理') && !label.endsWith('（待核对）'))
      controls.incompletePending = true
      const [check] = await Promise.all([
        page.waitForResponse(index),
        Promise.resolve().then(() => updateAttention(false)),
      ])
      assert.equal((await check.json()).complete, false)
      await item.filter({ hasText: '待核对' }).waitFor()
      assert.equal((await item.innerText()).replace(/\s/g, ''), label + '（待核对）')
      assert.deepEqual(windowWrites, [])
    },
    { holdVersions: () => true },
  ))

test('W10-011/014 loss of the only candidate clears selection with a pending request in flight', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, versions, targets, publish, commandWrites, lifecycleWrites } = ctx
    page.setDefaultTimeout(5000)
    targets.splice(1)
    delete versions.west
    // Never fabricate an epoch from the removed entry. Return a denial if
    // a new pending read starts after the directory has lost this target.
    await loginWorkspace(ctx, { expectedRows: 2 })
    const gate = Promise.withResolvers()
    const pending = '**/targets/east/pending'
    let reads = 0
    await page.route(pending, async (route) => {
      reads++
      await gate.promise
      return route.fulfill({ status: 403, json: { detail: 'Synthetic target removed' } })
    })
    const empty = page.getByText('暂无可用连接。', { exact: true })
    const field = page.getByLabel('新建会话连接')
    try {
      await button(page, '新建会话').click()
      assert.equal(await field.inputValue(), 'east')
      const refresh = page.waitForRequest(pending)
      versions.east.revision++
      publish()
      await refresh
      targets.splice(0)
      delete versions.east
      publish()
      gate.resolve()
      await empty.waitFor()
      assert.ok(await button(page, '创建会话').isDisabled())
    } finally {
      gate.resolve()
    }
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
    assert.ok(reads > 0)
    assert.ok(await empty.isVisible())
    assert.equal(await field.locator('option[value=east]').count(), 0)
    assert.ok(await button(page, '创建会话').isDisabled())
    assert.deepEqual([lifecycleWrites, commandWrites], [[], []])
  }))
