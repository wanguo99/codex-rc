// The first, second and third deliveries are controlled only after a real
// same-scope GET succeeds. Never reclassify the simulated denials as service errors.
import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'
import { api, button, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

const { select, permit } = readerAccess()
function control({ base, path, thread, target, device }) {
  const fetch = window.fetch.bind(window)
  const state = (window.scopedReads = [])
  const hold = Promise.withResolvers()
  window.resumeCatalog = hold.resolve
  window.fetch = async (input, options) => {
    const url = new URL(input, location.href).href
    if (state.length >= 3 && (url.startsWith(base + '/threads?') || url === base + '/active-threads'))
      await hold.promise
    if (!url.startsWith(path)) return fetch(input, options)
    const read = { start: performance.now() }
    const index = state.push(read)
    const response = await fetch(input, options)
    const body = await response.clone().json()
    read.ok =
      response.ok &&
      options.method === 'GET' &&
      new Headers(options.headers).get('x-rc-device') === device &&
      body.epoch &&
      body.targetId === target &&
      body.threadId === thread &&
      body.turns.some((t) => t.id === 'selected') &&
      !new URL(url).searchParams.has('cursor')
    read.epoch = body.epoch
    read.done = performance.now()
    if (!read.ok) return response
    if (index === 1) throw new TypeError('Synthetic interruption after successful read')
    if (index === 2)
      return Response.json(
        { detail: 'Synthetic capacity limit' },
        { status: 429, headers: { 'Retry-After': '1' } },
      )
    if (index === 3) return Response.json({ detail: 'Synthetic scope change' }, { status: 403 })
    return response
  }
}
async function run(page, writes, activate) {
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await targets).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = (name) =>
    page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + name, { exact: true }) })
  const history = row('history')
  const thread = await history.getAttribute('data-thread-id')
  const path = select(base, thread) + '/transcript?'
  const requests = []
  page.on('request', (r) => {
    if (r.url().startsWith(path)) requests.push(r.url())
  })
  const panel = page.locator('.chat .transcript')
  const retry = button(panel, '重试读取')
  const error = panel.locator('.history-error')
  await page.evaluate(control, { base, path, thread, target: target.id, device: deviceId })
  try {
    await activate(history.locator('.thread-row'))
    await error.filter({ hasText: '正在恢复历史消息' }).waitFor()
    assert.equal(requests.length, 1)
    await error.filter({ hasText: '历史读取繁忙' }).waitFor()
    await wait(1550)
    const reads = () => page.evaluate(() => window.scopedReads)
    const [first, second] = await reads()
    check(
      'W22-163',
      requests.length === 2 &&
        requests[0] === requests[1] &&
        first.ok &&
        second.ok &&
        first.epoch === second.epoch &&
        second.start - first.done >= 1190 &&
        (await retry.isEnabled()),
      '历史会话 H108 两次真实成功，首次仅本页交付中断，先显示恢复，约 1.2 秒后只补一次；补读交付 429 仍停在手动重试，没有叠加通用重试',
    )
    await activate(retry)
    await history.waitFor({ state: 'detached' })
    await page.getByText('会话授权已变化，正在重新核对目录。', { exact: true }).waitFor({ state: 'attached' })
    const last = await reads()
    check(
      'W12-094',
      requests.length === 3 &&
        requests[2] === requests[0] &&
        last.length === 3 &&
        last[2].ok &&
        last[2].epoch === first.epoch &&
        (await row('current').count()) === 1 &&
        !(await page.getByRole('heading', { name: 'alpha history', exact: true }).count()) &&
        !(await page.getByText('Marker selected', { exact: true }).count()) &&
        !writes.some((url) => url.endsWith('/messages') || url.endsWith('/responses')),
      '显式重试原范围 H108 实读成功后仅本页交付 403，暂缓目录复查，原行和选择立即撤下，保留同一目标的其他行，未提交消息或回答',
    )
  } finally {
    await page.evaluate(() => window.resumeCatalog())
  }
}
await pair(() => fixture(narrow, run, permit))
