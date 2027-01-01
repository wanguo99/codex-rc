import assert from 'node:assert/strict'
import test from 'node:test'
import { component } from '../fixtures/component.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const phone = { viewport: { width: 390, height: 790 }, hasTouch: true }
const quota = {
  available: true,
  updatedAt: 1500,
  items: [
    { id: 'test', label: '合成窗口', windows: [{ kind: 'primary', durationMinutes: 60, usedPercent: 36 }] },
  ],
}
const deadline = 12000
async function select(ctx) {
  const { page, sessionRow } = ctx
  page.setDefaultTimeout(9000)
  ctx.updateAttention(false, undefined, false)
  const reads = [],
    scripts = []
  page.on('request', (request) => {
    const { pathname } = new URL(request.url())
    if (/\/targets\/[^/]+\/(limits|account)(\/|$)/.test(pathname)) reads.push([request.method(), pathname])
    if (/\/assets\/QuotaDetailsDialog-[^/]+\.js$/.test(pathname)) scripts.push(request.method())
  })
  await loginWorkspace(ctx)
  await sessionRow('项目 A').click()
  const input = page.getByLabel('会话消息输入')
  const open = page.locator('.session-status-bar .quota-control')
  await open.waitFor()
  return { reads, scripts, input, open, dialog: page.getByRole('dialog', { name: '账户额度', exact: true }) }
}
const initial = [['GET', '/api/v2/targets/east/limits']]

test('W20-122/123 an inside-to-backdrop touch drag and a canceled pointer keep quota open, a full backdrop tap closes it', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const { reads, scripts, input, open, dialog } = await select(ctx)
    const text = '未提交的消息'
    await input.fill(text)
    await input.blur()
    assert.deepEqual([reads, scripts], [initial, []])
    await open.tap()
    await dialog.waitFor()
    const progress = dialog.getByRole('progressbar')
    assert.deepEqual(await progress.evaluateAll((nodes) => nodes.map((el) => el.value)), [75, 60])
    const scrim = page.locator('.modal-scrim').filter({ has: dialog })
    const touch = { pointerType: 'touch', isPrimary: true, button: 0, bubbles: true, pointerId: 71 }
    await dialog.dispatchEvent('pointerdown', touch)
    await scrim.dispatchEvent('pointerup', touch)
    await scrim.dispatchEvent('click', { detail: 1 })
    assert.ok(await dialog.isVisible())
    assert.equal(await progress.count(), 2)
    await scrim.dispatchEvent('pointerdown', touch)
    await scrim.dispatchEvent('pointercancel', touch)
    await scrim.dispatchEvent('pointerup', touch)
    await scrim.dispatchEvent('click', { detail: 1 })
    assert.ok(await dialog.isVisible())
    await scrim.tap({ position: { x: 4, y: 4 } })
    await dialog.waitFor({ state: 'detached' })
    assert.equal(await input.inputValue(), text)
    assert.equal(await dialog.count(), 0)
    assert.ok(await open.evaluate((el) => document.activeElement === el))
    await open.tap()
    await dialog.getByRole('button', { name: '关闭额度详情' }).tap()
    await dialog.waitFor({ state: 'detached' })
    assert.deepEqual([reads, scripts, ctx.commandWrites, ctx.settingsWrites], [initial, ['GET'], [], []])
  }, phone))
test('W20-126/127/128 exhausted, unverifiable and recovered controls stay distinct, manual input does not replay', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls } = ctx
    controls.controlStatusOverride = { status: 'systemError', quotaRecovery: 'waiting' }
    await page.addInitScript(() => {
      const install = window.setInterval.bind(window)
      window.setInterval = (fn, ms, ...args) => {
        if (ms === 10000) window.pollQuota = fn
        return install(fn, ms, ...args)
      }
    })
    const { reads, scripts, input } = await select(ctx)
    await input.fill('请保留草稿')
    const waiting = '当前额度已用完，发送新消息可能仍会失败。'
    const unknown = '暂时无法核对额度。'
    const ready = '额度已恢复，发送新消息可继续此会话。'
    const states = [waiting, unknown, ready].map((text) =>
      page.locator('.composer').getByText(text, { exact: true }),
    )
    const shown = () => Promise.all(states.map((el) => el.count()))
    await states[0].waitFor()
    assert.deepEqual(await shown(), [1, 0, 0])
    assert.deepEqual(ctx.commandWrites, [])
    const poll = async (status) => {
      controls.controlStatusOverride = { status: 'systemError', quotaRecovery: status }
      const next = page.waitForResponse('**/targets/east/threads/shared/control')
      await page.evaluate(() => window.pollQuota())
      await next
    }
    await poll('unavailable')
    await states[1].waitFor()
    assert.deepEqual(await shown(), [0, 1, 0])
    assert.equal(await input.inputValue(), '请保留草稿')
    assert.deepEqual(ctx.commandWrites, [])
    await poll('ready')
    await states[2].waitFor()
    assert.deepEqual(await shown(), [0, 0, 1])
    assert.equal(await input.inputValue(), '请保留草稿')
    assert.deepEqual([reads, scripts, ctx.commandWrites, ctx.settingsWrites], [initial, [], [], []])
  }))
test('W20-056/057/059/063 a timed out read that ignores its signal cannot lock or overwrite a later quota', async (t) => {
  const page = await component(t)
  const trace = await page.evaluate(async (data) => {
    const { useUsage } = await import('/src/features/usage/index.ts')
    const requests = [],
      timeouts = []
    let now = 0
    Date.now = () => now
    AbortSignal.timeout = (ms) => {
      const controller = new AbortController()
      timeouts.push({ ms, controller })
      return controller.signal
    }
    const scope = { target: 'east', epoch: 'one' }
    const store = useUsage((_, signal) => new Promise((resolve) => requests.push({ resolve, signal })))
    const summary = () => [store.value(scope).limits?.updatedAt, store.value(scope).stale]
    const first = store.pull(scope)
    requests[0].resolve(data)
    await first
    now = 30000
    const slow = store.pull(scope)
    now += 12000
    timeouts[1].controller.abort()
    const expired = summary()
    const aborted = requests[1].signal.aborted
    now = 59999
    void store.pull(scope)
    const before = requests.length
    now++
    const next = store.pull(scope)
    const after = requests.length
    requests[2]?.resolve({ ...data, updatedAt: 1502 })
    await next
    requests[1].resolve({ ...data, updatedAt: 1501 })
    await slow
    return { aborted, expired, before, after, final: summary(), times: timeouts.map((t) => t.ms) }
  }, quota)
  assert.equal(trace.aborted, true)
  assert.deepEqual(trace.expired, [1500, true])
  assert.equal(trace.before, 2)
  assert.equal(trace.after, 3)
  assert.deepEqual(trace.final, [1502, false])
  assert.deepEqual(trace.times, [deadline, deadline, deadline])
})
test('W20-060/062/064/065/113/241 a marked service placeholder clears stale values and differs from an unknown account quota', async (t) => {
  const page = await component(t)
  let answer
  const calls = []
  await page.route('**/api/**', (route) => {
    const req = route.request(),
      url = new URL(req.url())
    const kind = url.pathname.split('/').pop()
    calls.push([req.method(), url.pathname + url.search])
    if (kind === 'pending')
      return route.fulfill({
        json: { targetId: 'east', epoch: 'one', items: [], revision: 1, complete: true },
      })
    return route.fulfill(answer)
  })
  await page.evaluate(async () => {
    const { createApp, h } = window.Vue
    const { ApiV2Adapter } = await import('/src/adapters/v2/workspace.ts')
    const { bindSessionDevice } = await import('/src/adapters/http/client.ts')
    const { useUsage, loadQuotaDetails } = await import('/src/features/usage/index.ts')
    const { default: Details } = await loadQuotaDetails()
    bindSessionDevice('fixture')
    const api = new ApiV2Adapter()
    const usage = useUsage((scope, signal) => api.readLimits(scope, signal))
    const scope = { target: 'east', epoch: 'one' }
    let now = 30000
    Date.now = () => now
    window.step = async () => {
      now += 30000
      await usage.pull(scope)
      await window.Vue.nextTick()
    }
    createApp({
      render() {
        const { limits, stale, unsupported } = usage.value(scope)
        return h(Details, { limits, stale, unsupported })
      },
    }).mount('#app')
  })
  const dialog = page.getByRole('dialog', { name: '账户额度' })
  const progress = dialog.getByRole('progressbar')
  const step = async (json) => {
    answer = json
    await page.evaluate(() => window.step())
  }
  await step({ json: quota })
  assert.equal(await progress.evaluate((el) => el.value), 64)
  await step({ json: { available: false, items: [], updatedAt: 0 } })
  assert.equal(await progress.evaluate((el) => el.value), 64)
  assert.ok(await dialog.getByText('暂时无法更新，显示上次有效额度。', { exact: true }).isVisible())
  await step({
    json: { ...quota, items: [{ ...quota.items[0], windows: [{ kind: 'primary', usedPercent: null }] }] },
  })
  assert.equal(await progress.evaluate((el) => el.value), 64)
  assert.ok(await dialog.getByText('暂时无法更新，显示上次有效额度。', { exact: true }).isVisible())
  await step({ headers: { 'X-RC-Stub': 'true' }, json: { available: false, items: [], updatedAt: 0 } })
  assert.equal(await progress.count(), 0)
  assert.ok(await dialog.getByText('当前服务暂不提供账户额度。', { exact: true }).isVisible())
  assert.equal(await dialog.getByText(/更新于/).count(), 0)
  await step({ json: { available: false, items: [], updatedAt: 0 } })
  assert.ok(await dialog.getByText('账户额度不可用（并非无限额度）。', { exact: true }).isVisible())
  assert.equal(await dialog.getByText('当前服务暂不提供账户额度。', { exact: true }).count(), 0)
  for (const status of [403, 401]) {
    await step({ json: quota })
    assert.equal(await progress.evaluate((el) => el.value), 64)
    await step({ status, json: { detail: 'denied' } })
    assert.equal(await progress.count(), 0)
    assert.equal(await dialog.getByText(/更新于|上次有效/).count(), 0)
  }
  assert.deepEqual(
    calls,
    [
      'limits',
      'pending',
      'limits',
      'pending',
      'limits',
      'pending',
      'limits',
      'limits',
      'pending',
      'limits',
      'pending',
      'limits',
      'limits',
      'pending',
      'limits',
    ].map((suffix) => ['GET', '/api/v2/targets/east/' + suffix]),
  )
})

test('W20-052/113/241 a workspace with an open quota dialog retires its chip and provider data on an unsupported refresh', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls } = ctx
    controls.controlStatusOverride = { status: 'systemError', quotaRecovery: 'waiting' }
    await page.addInitScript(() => {
      const install = window.setInterval.bind(window)
      window.setInterval = (fn, ms, ...args) => {
        if (ms === 10000)
          window.refreshQuota = () => {
            const now = Date.now.bind(Date)
            Date.now = () => now() + 31000
            fn()
          }
        return install(fn, ms, ...args)
      }
    })
    const { reads, scripts, open, dialog } = await select(ctx)
    await open.click()
    await dialog.getByRole('progressbar').first().waitFor()
    assert.equal(await dialog.getByRole('progressbar').count(), 2)
    await page.route('**/targets/east/limits', (route) =>
      route.fulfill({
        headers: { 'X-RC-Stub': 'true' },
        json: { available: false, items: [], updatedAt: 0 },
      }),
    )
    await page.evaluate(() => window.refreshQuota())
    await dialog.getByText('当前服务暂不提供账户额度。', { exact: true }).waitFor()
    assert.equal(await dialog.getByRole('progressbar').count(), 0)
    assert.equal(await dialog.getByText(/合成额度|更新于|上次有效/).count(), 0)
    assert.equal(await open.count(), 0)
    assert.deepEqual(
      [reads, scripts, ctx.commandWrites, ctx.settingsWrites],
      [[...initial, ...initial], ['GET'], [], []],
    )
  }))

test('a verified account change retires the old quota even when the environment epoch survives', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, preferences, versions, publish } = ctx
    const { reads, open, dialog } = await select(ctx)
    await page.waitForFunction(() => history.state?.codexRcOpenSession?.account)
    await open.click()
    await dialog.getByRole('progressbar').first().waitFor()
    assert.equal(await open.getAttribute('title'), '额度 75% · 60%')
    await page.route('**/targets/east/limits', (route) => route.fulfill({ json: quota }))
    preferences.east.scope = 'c'.repeat(64)
    versions.east.preferencesRevision = 1
    publish()
    await page.waitForFunction(
      (account) => history.state?.codexRcOpenSession?.account === account,
      preferences.east.scope,
    )
    assert.equal(await dialog.getByText(/合成额度|更新于|上次有效/).count(), 0)
    assert.equal(await dialog.getByRole('progressbar').count(), 0)
    if (await open.count()) assert.equal(await open.getAttribute('title'), '额度 64%')
    assert.ok(
      reads.length <= 2 && reads.every(([method, path]) => method === 'GET' && path === initial[0][1]),
    )
    assert.deepEqual([ctx.commandWrites, ctx.settingsWrites], [[], []])
  }))

test('account invalidation aborts a late read, preserves other targets and accepts a fresh owner immediately', async (t) => {
  const page = await component(t)
  const result = await page.evaluate(async (data) => {
    const { useUsage } = await import('/src/features/usage/index.ts')
    const calls = []
    const usage = useUsage(
      (scope, signal) => new Promise((resolve) => calls.push({ scope, signal, resolve })),
    )
    const east = { target: 'east', epoch: 'one' }
    const west = { target: 'west', epoch: 'one' }
    const old = usage.pull(east)
    const other = usage.pull(west)
    usage.forget(east.target)
    const next = usage.pull(east)
    calls[1].resolve(data)
    calls[2].resolve({ ...data, updatedAt: 1502 })
    await Promise.all([other, next])
    calls[0].resolve({ ...data, updatedAt: 1501 })
    await old
    return {
      calls: calls.map(({ scope, signal }) => [scope.target, signal.aborted]),
      updated: [east, west].map((scope) => usage.value(scope).limits?.updatedAt),
    }
  }, quota)
  assert.deepEqual(result, {
    calls: [
      ['east', true],
      ['west', false],
      ['east', false],
    ],
    updated: [1502, 1500],
  })
})
