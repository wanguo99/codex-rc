import assert from 'node:assert/strict'
import { test } from 'node:test'
import { component } from '../../fixtures/component.mjs'

const button = (page, name) => page.getByRole('button', { name, exact: true })
const pending = 'b'.repeat(32)
const screen = { width: 375, height: 570 }

async function planTools(t, thread, receipt) {
  const page = await component(t, screen, { hasTouch: true })
  await page.evaluate(
    async ({ thread, pending, receipt }) => {
      const { createApp, h, reactive } = window.Vue
      const { default: Settings } = await import('/src/features/planTools/index.ts')
      const { planToolsKey } = await import('/src/ports/planTools.ts')
      const props = reactive({
        label: '测试环境',
        disabled: false,
        scope: { target: 'east', epoch: 'one' },
        thread: thread
          ? { id: 'test', status: 'idle', flags: [], attached: true, goalRevision: 1 }
          : undefined,
      })
      const writes = []
      const reads = []
      const tool = {
        enabled: true,
        effective: true,
        writable: true,
        reason: null,
        revision: 'e'.repeat(64),
        pendingOperationId: receipt ? pending : null,
      }
      const status = { state: 'unavailable', revision: null, enabled: true }
      window.review = { tool, status, reads, writes, props }
      const app = createApp({ render: () => h(Settings, { ...props }) })
      app.provide(planToolsKey, {
        settings: async () => ({
          read: async (scope) => {
            reads.push(['settings', scope.target, scope.epoch])
            if (window.review.deny) throw new Error('模拟读取失败')
            return { ...tool }
          },
          check: async (scope, id, signal, manual) => {
            if (manual) writes.push('manual')
            reads.push(['check', scope.target, scope.epoch, id, manual])
            return { id, action: 'plan_tool', state: 'unknown' }
          },
          change: async () => writes.push('account'),
        }),
        release: async () => ({
          inspect: async (scope) => {
            reads.push(['inspect', scope.target, scope.epoch, scope.threadId])
            return { ...status }
          },
          release: async (scope, expected, onId) => {
            writes.push([scope.target, scope.epoch, scope.threadId, expected])
            onId(pending)
            return { id: pending, action: 'plan_release', state: 'rejected' }
          },
          check: async () => writes.push('receipt'),
        }),
      })
      app.mount('#app')
    },
    { thread, pending, receipt },
  )
  return page
}

async function reviewSettings(t, thread) {
  const page = await planTools(t, thread, true)
  const summary = page.locator('summary')
  const inspect = button(page, '核对结果')
  const confirm = button(page, '已核对配置')
  await summary.tap()
  await inspect.waitFor()
  const result = []
  for (const event of ['click', 'tap', 'Enter', 'Space']) {
    const enabled = result.length % 2 ? false : null
    await page.evaluate(
      (enabled) => Object.assign(review.tool, { enabled, effective: enabled ?? true }),
      enabled,
    )
    await inspect.click()
    await confirm.waitFor()
    const readout = await page.locator('.tool-content p').last().innerText()
    const flip = () =>
      event === 'click' ? summary.click() : event === 'tap' ? summary.tap() : summary.press(event)
    await flip()
    await inspect.waitFor({ state: 'hidden' })
    const closed = await page.locator('.plan-tool').evaluate((e) => !e.open)
    await flip()
    await inspect.waitFor()
    result.push({
      event,
      closed,
      readout,
      receipt: await page.locator('.tool-content code').innerText(),
      stale: await confirm.count(),
      writes: await page.evaluate(() => review.writes.slice()),
    })
  }
  return { result, reads: await page.evaluate(() => review.reads) }
}
const expected = ['click', 'tap', 'Enter', 'Space'].map((event, i) => ({
  event,
  closed: true,
  readout: '当前账号配置' + (i % 2 ? '已关闭' : '未单独设置') + '。核对后可再次修改。',
  receipt: pending,
  stale: 0,
  writes: [],
}))
const get = ['settings', 'east', 'one']
const reads = [get, ...expected.flatMap(() => [['check', 'east', 'one', pending, false], get])]

test('W19-365/366/367/368/388/390 closing plan settings removes human confirmation eligibility for this receipt', async (t) => {
  const actual = await reviewSettings(t, true)
  assert.deepEqual(actual.result, expected)
  assert.deepEqual(actual.reads, reads)
})
test('W19-399/400/401/402/422/424 closing connection settings requires a new check even when the receipt remains', async (t) => {
  const actual = await reviewSettings(t, false)
  assert.deepEqual(actual.result, expected)
  assert.deepEqual(actual.reads, reads)
})

test('W19-441/454 unavailable or rejected release needs a fresh explicit inspection and never reports success', async (t) => {
  const page = await planTools(t, true, false)
  await page.locator('summary').tap()
  const apply = button(page, '应用到原会话')
  const confirm = button(page, '确认应用')
  await apply.click()
  await page.getByText('暂时无法核对会话，请稍后重试。', { exact: true }).waitFor()
  assert.equal(await confirm.count(), 0)
  assert.deepEqual(await page.evaluate(() => review.writes), [])
  await page.evaluate(() => Object.assign(review.status, { state: 'ready', revision: 'a'.repeat(64) }))
  await apply.click()
  await confirm.click()
  await page.getByText('未能暂停订阅，请重新核对会话。', { exact: true }).waitFor()
  assert.equal(await page.getByText(/已暂停本会话/).count(), 0)
  assert.equal(await confirm.count(), 0)
  assert.equal(await button(page, '核对结果').count(), 0)
  await page.evaluate(() => Object.assign(review.status, { state: 'unavailable', revision: null }))
  await apply.click()
  await page.getByText('暂时无法核对会话，请稍后重试。', { exact: true }).waitFor()
  assert.equal(await confirm.count(), 0)
  assert.deepEqual(await page.evaluate(() => review.writes), [['east', 'one', 'test', 'a'.repeat(64)]])
  assert.deepEqual(await page.evaluate(() => review.reads), [
    get,
    ...Array(3).fill(['inspect', 'east', 'one', 'test']),
  ])
})

test('W19-369 retry settings reads the original plan target once and restores release without writing', async (t) => {
  const page = await planTools(t, true, false)
  await page.evaluate(() => {
    review.deny = true
  })
  await page.locator('summary').tap()
  const retry = button(page, '重试读取设置')
  await retry.waitFor()
  assert.equal(await button(page, '应用到原会话').count(), 0)
  await page.evaluate(() => {
    review.deny = false
  })
  await retry.evaluate((n) => {
    n.click()
    n.click()
  })
  await button(page, '应用到原会话').waitFor()
  assert.deepEqual(await page.evaluate(() => [review.reads, review.writes]), [[get, get], []])
  assert.equal(await retry.count(), 0)
})

test('W19-399/400 opening twice in one task retires the previous manual check', async (t) => {
  const page = await planTools(t, false, true)
  const summary = page.locator('summary')
  const confirm = button(page, '已核对配置')
  await summary.click()
  const lookup = button(page, '核对结果')
  await lookup.click()
  await confirm.waitFor()
  await summary.evaluate(async (s) => {
    const done = new Promise((resolve) =>
      s.parentElement.addEventListener('toggle', () => resolve(), { once: true }),
    )
    s.click()
    s.click()
    await done
  })
  await lookup.waitFor()
  assert.equal(await confirm.count(), 0)
  assert.deepEqual(await page.evaluate(() => review.writes), [])
  assert.deepEqual(await page.evaluate(() => review.reads), [
    get,
    ['check', 'east', 'one', pending, false],
    get,
  ])
})

test('W19-369 opening a fresh panel never offers retry before its first read', async (t) => {
  const page = await planTools(t, true, false)
  const premature = await page.locator('summary').evaluate((s) => {
    s.click()
    return [...s.parentElement.querySelectorAll('button')].some(
      (b) => b.textContent.includes('重试读取设置') && b.getClientRects().length,
    )
  })
  assert.equal(premature, false)
  await button(page, '应用到原会话').waitFor()
  assert.deepEqual(await page.evaluate(() => [review.reads, review.writes]), [[get], []])
})
