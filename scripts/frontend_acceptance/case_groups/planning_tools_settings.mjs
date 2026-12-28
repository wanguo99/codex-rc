import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const presented = (p, regex) => p.getByText(regex).isVisible()
const off = (p) => button(p, '关闭计划工具')
const on = (p) => button(p, '开启计划工具')
const apply = (p) => button(p, '应用到原会话')
const isOpen = (p) => p.locator('.plan-tool').evaluate((e) => e.open)
const info = async (p) => /config\.toml.*其他客户端/.test(await p.locator('.plan-tool').innerText())
const path = '/api/v2/targets/east/plan-tool'
const identifier = (id) => /^(?:[a-f0-9]{32}|[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12})$/i.test(id)
function expectWrite(enabled) {
  return { enabled, connectionEpoch: 'once', expectedRevision: 'e'.repeat(64), confirmed: true }
}
export async function lazy(p, thread, fixture, summary) {
  const id = thread ? 'W19-360' : 'W19-394'
  check(
    id,
    [
      await summary.innerText(),
      await isOpen(p),
      await p.locator('.tool-content').isVisible(),
      fixture.reads,
      fixture.writes,
    ],
    ['计划工具设置', false, false, [], []],
  )
  fixture.urls = []
  p.on('request', (req) => {
    const url = new URL(req.url())
    if (url.pathname.endsWith('/plan-tool'))
      fixture.urls.push([req.method(), url.pathname, url.searchParams.get('epoch')])
  })
}
export async function arm(p, fixture) {
  fixture.reading = p.waitForResponse('**/plan-tool?*')
}
export async function opened(p, thread, fixture, key) {
  const ids = {
    click: ['W19-361', 'W19-395'],
    tap: ['W19-362', 'W19-396'],
    Enter: ['W19-363', 'W19-397'],
    Space: ['W19-364', 'W19-398'],
  }
  const id = ids[key][thread ? 0 : 1]
  await fixture.reading
  await off(p).waitFor()
  check(
    id,
    [
      await isOpen(p),
      await off(p).isEnabled(),
      await button(p, '确认关闭').count(),
      fixture.urls.at(-1),
      fixture.urls.length,
      fixture.writes,
    ],
    [true, true, 0, ['GET', path, 'once'], ['click', 'tap', 'Space', 'Enter'].indexOf(key) + 1, []],
  )
}
export async function asked(p, thread, fixture) {
  const id = thread ? 'W19-377' : 'W19-411',
    entry = 'W19-431'
  check(
    id,
    [
      await info(p),
      await button(p, '确认关闭').isEnabled(),
      await button(p, '取消').isEnabled(),
      fixture.writes,
    ],
    [true, true, true, []],
  )
  check(entry, [await apply(p).count(), fixture.reads.includes('release')], [0, false])
}
export async function fold(p, thread, fixture, key) {
  const ids = {
    click: ['W19-365', 'W19-399'],
    tap: ['W19-366', 'W19-400'],
    Enter: ['W19-367', 'W19-401'],
    Space: ['W19-368', 'W19-402'],
  }
  const id = ids[key][thread ? 0 : 1]
  await p.waitForFunction(() => !document.querySelector('.plan-tool .tool-actions'))
  check(
    id,
    [
      await isOpen(p),
      await button(p, '确认关闭').count(),
      await p.locator('.tool-content').isVisible(),
      fixture.writes,
    ],
    [false, 0, false, []],
  )
}
export async function cancelled(p, thread, fixture) {
  const id = thread ? 'W19-379' : 'W19-413'
  check(id, [await off(p).isEnabled(), await button(p, '确认关闭').count(), fixture.writes], [true, 0, []])
}
export async function blocked(p, thread, fixture) {
  const id = thread ? 'W19-382' : 'W19-416'
  check(id, [await off(p).isDisabled(), await button(p, '确认关闭').count(), fixture.writes], [true, 0, []])
}
export async function saved(p, thread, fixture) {
  const id = thread ? 'W19-381' : 'W19-415',
    status = thread ? 'W19-383' : 'W19-417',
    entry = 'W19-431'
  const { operationId, ...body } = fixture.writes[0]
  check(
    id,
    [
      identifier(operationId),
      body,
      fixture.writes.length,
      fixture.urls.filter(([method]) => method === 'PATCH'),
    ],
    [true, expectWrite(false), 1, [['PATCH', path, null]]],
  )
  check(
    status,
    [
      await presented(p, /账号配置已保存。已加载的会话仍沿用原设置。/),
      await on(p).isEnabled(),
      fixture.urls.at(-1),
    ],
    [true, true, ['GET', path, 'once']],
  )
  check(entry, [await apply(p).count(), fixture.reads.includes('release')], [Number(thread), false])
}
export async function enable(p, thread, fixture, summary) {
  const start = thread ? 'W19-376' : 'W19-410',
    cancel = thread ? 'W19-378' : 'W19-412',
    send = thread ? 'W19-380' : 'W19-414',
    lock = thread ? 'W19-382' : 'W19-416'
  await on(p).click()
  const yes = button(p, '确认开启')
  check(
    start,
    [await info(p), await yes.isEnabled(), await apply(p).count(), fixture.writes.length],
    [true, true, 0, 1],
  )
  await button(p, '取消').click()
  check(cancel, [await on(p).isEnabled(), await yes.count(), fixture.writes.length], [true, 0, 1])
  const hold = Promise.withResolvers()
  const requests = []
  const route = async (r) => {
    requests.push(r.request().method())
    await hold.promise
    await r.fallback()
  }
  await p.route('**/targets/east/plan-tool', route)
  try {
    await on(p).click()
    await yes.evaluate((e) => {
      e.click()
      e.click()
    })
    await p.getByText('正在保存…', { exact: true }).waitFor()
    check(lock, [await yes.count(), await on(p).count(), fixture.writes.length], [0, 0, 1])
  } finally {
    hold.resolve()
  }
  await off(p).waitFor()
  await p.unroute('**/targets/east/plan-tool', route)
  const { operationId, ...body } = fixture.writes[1]
  check(
    send,
    [
      identifier(operationId),
      operationId !== fixture.writes[0].operationId,
      body,
      requests,
      fixture.writes.length,
    ],
    [true, true, expectWrite(true), ['PATCH'], 2],
  )
  await summary.click()
  await p.locator('.tool-content').waitFor({ state: 'hidden' })
  const blocked = Promise.withResolvers()
  await p.route('**/targets/east/plan-tool?*', async (r) => {
    await blocked.promise
    await r.fallback()
  })
  await p.evaluate(() => {
    const original = window.fetch
    window.fetch = (url, options) => {
      if (String(url).includes('/plan-tool?')) {
        window.readSignal = options.signal
        window.fetch = original
      }
      return original.call(window, url, options)
    }
  })
  try {
    const req = p.waitForRequest('**/targets/east/plan-tool?*')
    await summary.click()
    const request = await req
    const actual = await p.evaluate(() => {
      const active = !window.readSignal.aborted
      window.mountedApp.unmount()
      return [active, window.readSignal.aborted]
    })
    check(
      lock,
      [request.method(), actual, await summary.count(), fixture.writes.length],
      ['GET', [true, true], 0, 2],
    )
  } finally {
    blocked.resolve()
  }
}
export async function invalid(p, thread, fixture) {
  if (thread) return
  const id = 'W19-403'
  check(
    id,
    [await on(p).count(), await off(p).count(), await button(p, '重试读取设置').isEnabled(), fixture.writes],
    [0, 0, true, []],
  )
}
export async function retry(panel, reads, patches) {
  const id = 'W19-403',
    stage = 'W19-410'
  check(id, [reads, await button(panel, '重试读取设置').count(), patches], [['e1', 'e1'], 0, []])
  check(
    stage,
    [
      await button(panel, '确认开启').isEnabled(),
      /config\.toml.*其他客户端/.test(await panel.innerText()),
      patches,
    ],
    [true, true, []],
  )
}
export async function inherited(p, thread, fixture) {
  const id = thread ? 'W19-370' : 'W19-404',
    absent = 'W19-431'
  check(
    id,
    [
      await presented(p, '演示目标 · 系统账号'),
      await presented(p, /update_plan 已开启（继承）/),
      await presented(p, /仅新建或卸载后恢复的会话读取新设置/),
      fixture.reads.at(-1),
    ],
    [true, true, true, 'tool'],
  )
  check(absent, [await apply(p).count(), fixture.reads.includes('release')], [0, false])
}
export async function readonly(p, thread, fixture, reason, explanation) {
  const id = {
    unsupported: ['W19-371', 'W19-405'],
    unverified: ['W19-372', 'W19-406'],
    profile: ['W19-373', 'W19-407'],
    overridden: ['W19-374', 'W19-408'],
    null: ['W19-375', 'W19-409'],
  }[reason][thread ? 0 : 1]
  check(
    id,
    [
      await presented(p, new RegExp(explanation)),
      await off(p).count(),
      await on(p).count(),
      await apply(p).count(),
      fixture.writes,
    ],
    [true, 0, 0, 0, []],
  )
}
export async function stale(p, thread, fixture) {
  const id = thread ? 'W19-384' : 'W19-418'
  check(
    id,
    [
      await presented(p, /配置已变化，请重新核对/),
      await off(p).isEnabled(),
      await p.getByText(/账号配置已保存/).count(),
      fixture.writes.length,
      fixture.reads,
    ],
    [true, true, 0, 1, ['tool', 'tool']],
  )
}
