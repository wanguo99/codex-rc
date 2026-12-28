import assert from 'node:assert/strict'
import { test } from 'node:test'
import { component } from '../fixtures/component.mjs'

const button = (page, name) => page.getByRole('button', { name, exact: true })

async function settings(t, { denyFirst = false, provider = true } = {}) {
  const page = await component(t)
  const reads = []
  const writes = []
  const gate = Promise.withResolvers()
  t.after(() => gate.resolve())
  await page.route('**/api/v2/targets/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    if (request.method() !== 'GET') {
      writes.push([url.pathname, request.method(), request.postDataJSON()])
      return route.fulfill({ status: 409, json: { detail: '旧环境' } })
    }
    reads.push(url.pathname + url.search)
    if (denyFirst) {
      if (reads.length === 1) return route.fulfill({ status: 409, json: { detail: '旧环境' } })
      await gate.promise
    }
    return route.fulfill({
      json: {
        targetId: 'east',
        epoch: 'one',
        enabled: true,
        effective: true,
        reason: null,
        writable: true,
        revision: 'e'.repeat(64),
      },
    })
  })
  await page.evaluate(async (provider) => {
    const { bindSessionDevice, bindMutationReadiness } = await import('/src/adapters/http/client.ts')
    bindSessionDevice('test-plan')
    bindMutationReadiness(() => true)
    const { createApp, h, reactive } = window.Vue
    const { default: Controls } = await import('/src/features/planTools/index.ts')
    const props = (window.plan = reactive({
      scope: { target: 'east', epoch: 'one' },
      label: '合成环境',
      disabled: false,
    }))
    const app = (window.toolsApp = createApp({ render: () => h(Controls, { ...props }) }))
    if (provider)
      app.provide(
        (await import('/src/ports/planTools.ts')).planToolsKey,
        (await import('/src/adapters/v2/planTools.ts')).planToolsPort,
      )
    app.mount('#app')
  }, provider)
  return { page, reads, writes, gate, summary: page.locator('summary') }
}

test('W19-360/369/403 double retry loads exactly one settings snapshot', async (t) => {
  const { page, reads, writes, gate, summary } = await settings(t, { denyFirst: true })
  await summary.click()
  await button(page, '重试读取设置').evaluate((control) => {
    control.click()
    control.click()
  })
  await page.getByText('正在核对配置…', { exact: true }).waitFor()
  gate.resolve()
  await button(page, '关闭计划工具').waitFor()
  assert.deepEqual(reads, Array(2).fill('/api/v2/targets/east/plan-tool?epoch=one'))
  assert.deepEqual(writes, [])
})

test('W19-382/416/428 confirmation cannot follow the connection to another target or epoch', async (t) => {
  const { page, reads, writes, summary } = await settings(t)
  await summary.click()
  await button(page, '关闭计划工具').click()
  await button(page, '确认关闭').evaluate(async (control) => {
    plan.scope = { target: 'west', epoch: 'two' }
    await window.Vue.nextTick()
    control.click()
    await window.Vue.nextTick()
  })
  assert.equal(await button(page, '确认关闭').count(), 0)
  assert.equal(await page.getByText('合成环境 · 系统账号').count(), 0)
  assert.deepEqual(writes, [])
  assert.deepEqual(reads, ['/api/v2/targets/east/plan-tool?epoch=one'])
})

test('W19-360/394 missing settings port offers no controls or requests', async (t) => {
  const { page, reads, writes, summary } = await settings(t, { provider: false })
  assert.equal(await summary.count(), 0)
  assert.deepEqual([reads, writes], [[], []])
})

// A receipt review has two distinct boundaries: read the current configuration,
// then fetch the operation once more before submitting an explicit acknowledgement.
for (const change of ['permission', 'disclosure', 'releasing', 'beforeConfirmation', 'scope', 'none']) {
  test(
    'W19-386/387/391/393/425/427 only a current review may acknowledge the pending operation: ' + change,
    async (t) => {
      const { page, summary, gate, writes } = await settings(t)
      const id = 'c'.repeat(32)
      const path = '/api/v2/targets/east/operations/' + id
      const second = Promise.withResolvers()
      const lookups = []
      let pendingOperationId = id
      await page.route('**/targets/east/plan-tool?*', (route) =>
        route.fulfill({
          json: {
            targetId: 'east',
            epoch: 'one',
            enabled: true,
            effective: true,
            reason: null,
            writable: true,
            revision: 'e'.repeat(64),
            pendingOperationId,
          },
        }),
      )
      const receipt = {
        targetId: 'east',
        threadId: null,
        operationId: id,
        action: 'plan_tool',
        state: 'unknown',
        reviewed: false,
        updatedAt: 1,
      }
      await page.route('**/targets/east/operations/**', async (route) => {
        const request = route.request()
        if (request.method() === 'GET') {
          lookups.push(new URL(request.url()).pathname)
          if (lookups.length === 2) {
            second.resolve()
            await gate.promise
          }
          return route.fulfill({ json: receipt })
        }
        writes.push([new URL(request.url()).pathname, request.method(), request.postDataJSON()])
        pendingOperationId = null
        return route.fulfill({ json: { ...receipt, reviewed: true } })
      })
      page.on('dialog', (dialog) => dialog.accept())
      await summary.click()
      const lookup = button(page, '核对结果')
      const approve = button(page, '已核对配置')
      await lookup.click()
      await approve.waitFor()
      const toggle = (key) =>
        page.evaluate(async (key) => {
          window.plan[key] = true
          await window.Vue.nextTick()
          window.plan[key] = false
          await window.Vue.nextTick()
        }, key)
      if (change === 'beforeConfirmation') {
        await page.evaluate(() => (window.plan.disabled = true))
        assert.equal(await approve.isDisabled(), true)
        await page.evaluate(() => (window.plan.disabled = false))
        assert.equal(await approve.isEnabled(), true)
        assert.equal(await lookup.isEnabled(), true)
        assert.deepEqual(writes, [])
        assert.deepEqual(lookups, [path])
        return
      }
      await approve.click()
      await second.promise
      if (change === 'disclosure') {
        await summary.click()
        await page.waitForFunction(() => !document.querySelector('details').open)
        await summary.click()
        await page.waitForFunction(() => document.querySelector('details').open)
      } else if (change === 'scope') {
        await page.evaluate(async () => {
          window.plan.scope.epoch = 'next'
          await window.Vue.nextTick()
          window.plan.scope.epoch = 'one'
          await window.Vue.nextTick()
        })
      } else if (change !== 'none') await toggle(change === 'permission' ? 'disabled' : 'releasing')
      gate.resolve()
      await page.getByText(/正在核对结果|正在核对配置/).waitFor({ state: 'hidden' })
      await page.locator('.plan-tool button:visible').first().waitFor()
      assert.deepEqual(lookups, [path, path])
      if (change !== 'none') {
        assert.deepEqual(writes, [])
        assert.equal(await approve.count(), 0)
        await lookup.click()
        await approve.click()
      }
      await button(page, '关闭计划工具').waitFor()
      assert.deepEqual(writes, [[path + '/review', 'POST', {}]])
      assert.deepEqual(lookups, Array(change === 'none' ? 2 : 4).fill(path))
    },
  )
}
