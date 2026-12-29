// Gate one different GET per temporary target. No request path, header or
// response is rewritten. Hold back target notifications only in this tab so
// the row removal must come from the three actual service denials.
import { api, button, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'
import { signal } from './plan_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

const names = ['alpha', 'beta', 'gamma', 'delta']
const access = names.map(() => readerAccess())
const index = api + 'targets'
async function run(page, writes, activate) {
  await page.addInitScript(() => {
    const state = (window.catalogGate = {
      enabled: false,
      hold: false,
      held: [],
      done: [],
      ready: [],
      extra: 0,
    })
    const transport = window.fetch.bind(window)
    window.WebSocket = new Proxy(window.WebSocket, {
      construct(W, args) {
        const ws = new W(...args)
        ws.addEventListener('message', (e) => {
          if (state.hold && JSON.parse(e.data).type === 'targets.changed') {
            state.extra++
            e.stopImmediatePropagation()
          }
        })
        return ws
      },
    })
    window.fetch = async (path, options) => {
      if (!state.enabled) return transport(path, options)
      const url = new URL(path, location.href).href
      const k = state.hooks.findIndex((x) => url.startsWith(x))
      if (k < 0) {
        if (state.hold && url === state.index) await state.untilVisible
        const res = await transport(path, options)
        if (state.readyPaths.includes(url) && res.ok) state.ready.push(url)
        return res
      }
      // Alpha is the selected, highest-priority catalog. A refresh already
      // in progress can still issue beta history or gamma pending after the
      // gates are enabled. Finish those reads before holding the next refresh.
      if (!state.held.length && k > 0) return transport(path, options)
      if (!state.held.length) state.ready.length = 0
      state.held.push(k)
      await state.whenRevoked
      const res = await transport(path, options)
      state.done.push([k, res.status, !!options.signal.aborted])
      return res
    }
  })
  const start = page.waitForResponse(index)
  const replies = []
  page.on('response', (r) => replies.push(r))
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const items = (await (await start).json()).items
  const scopes = names.map((name) => items.find((t) => t.label === name))
  const roots = scopes.map((t) => index + '/' + encodeURIComponent(t.id))
  const row = (i, cold = false) =>
    page
      .locator('.thread-entry')
      .filter({ has: page.getByText(names[i] + (cold ? ' history' : ' current'), { exact: true }) })
  await row(3, true).waitFor()
  const raw = await row(0).getAttribute('data-thread-id')
  const prior = await row(0, true).getAttribute('data-thread-id')
  const red = row(2).locator('.red-dot.big')
  await red.waitFor()
  for (let i = 0; i < 4; i++) {
    if (
      (await row(i).getAttribute('data-thread-id')) !== raw ||
      (await row(i, true).getAttribute('data-thread-id')) !== prior
    )
      throw Error()
    access[i].select(roots[i], raw)
  }
  const draft = page.getByLabel('会话消息输入', { exact: true })
  const open = async (i) => {
    await activate(row(i).locator('.thread-row'))
    await page
      .locator('.chat .transcript')
      .getByText(names[i] + ' paired message', { exact: true })
      .waitFor()
    await draft.waitFor()
    await page.waitForFunction((t) => history.state?.codexRcOpenSession?.target === t, scopes[i].id)
  }
  await open(3)
  await draft.fill('surviving draft')
  if (narrow) await activate(button(page, '返回会话列表'))
  await open(0)
  await draft.fill('old draft')
  const saved = () => page.evaluate(() => history.state?.codexRcOpenSession?.target ?? null)
  const before = await saved()
  const hooks = [roots[0] + '/active-threads', roots[1] + '/threads?', roots[2] + '/pending']
  const readyPaths = [
    roots[0] + '/pending',
    roots[1] + '/pending',
    roots[1] + '/active-threads',
    roots[2] + '/active-threads',
  ]
  check(
    'FE4.denied.initial',
    items.length === 4 &&
      new Set(roots).size === 4 &&
      raw !== prior &&
      before === scopes[0].id &&
      (await draft.inputValue()) === 'old draft' &&
      (await red.count()) === 1 &&
      hooks.every((x) => replies.some((r) => r.ok() && r.url().startsWith(x))),
    '四台临时设备登录可读，共用两组原始编号，当前选择与另一设备分别有未发草稿，第三台有合成提问红点',
  )
  const pos = replies.length
  await page.evaluate(
    (v) => {
      const state = window.catalogGate
      Object.assign(state, v)
      state.whenRevoked = new Promise((r) => (state.release = r))
      state.untilVisible = new Promise((r) => (state.resume = r))
      state.enabled = true
    },
    { index, hooks, readyPaths },
  )
  await page.waitForFunction(
    () => {
      const s = window.catalogGate
      if (new Set(s.held).size === 3 && s.readyPaths.every((x) => s.ready.includes(x))) return (s.hold = true)
      return false
    },
    undefined,
    { timeout: 18000 },
  )
  await signal('revoke')
  await page.evaluate(() => window.catalogGate.release())
  await page.waitForFunction(() => window.catalogGate.done.length >= 3)
  for (let i = 0; i < 3; i++) {
    await row(i).waitFor({ state: 'detached' })
    await row(i, true).waitFor({ state: 'detached' })
  }
  const done = await page.evaluate(() => window.catalogGate.done)
  const denied = async (i) => {
    const blocked = replies
      .slice(pos)
      .filter((r) => r.url().startsWith(hooks[i]) && [403, 404].includes(r.status()))
    return (
      blocked.length === 1 &&
      blocked[0].request().method() === 'GET' &&
      blocked[0].request().headers()['x-rc-device'] === deviceId &&
      done.some(([k, status, aborted]) => k === i && status === blocked[0].status() && !aborted) &&
      !(await row(i).count()) &&
      !(await row(i, true).count()) &&
      (await row(3).count()) === 1 &&
      (await row(3, true).count()) === 1
    )
  }
  check(
    'W08-033',
    (await denied(0)) && !(await draft.count()) && !(await saved()),
    'H052 实际拒绝后撤下第一台两行、当前输入与页面定位，保留第四台同号会话',
  )
  check(
    'W08-034',
    (await denied(1)) &&
      readyPaths.slice(1, 3).every((path) => replies.slice(pos).some((r) => r.url() === path && r.ok())),
    '第二台的待办和活跃查询先独立成功，H080 实际拒绝后撤下该设备目录，另一同号设备仍在',
  )
  check(
    'W08-035',
    (await denied(2)) && !(await red.count()) && !(await page.locator('.thread-entry .red-dot.big').count()),
    '第三台活跃查询已成功，H070 实际拒绝后撤下该设备目录和原提问红点。未答复提问',
  )
  await page.evaluate(() => {
    const s = window.catalogGate
    s.hold = s.enabled = false
    s.resume()
  })
  await open(3)
  await page.waitForFunction(
    () => document.querySelector('[aria-label="会话消息输入"]')?.value === 'surviving draft',
  )
  check(
    'FE4.denied.survivor',
    (await saved()) === scopes[3].id &&
      (await draft.inputValue()) === 'surviving draft' &&
      !writes.some((u) => u.endsWith('/messages')),
    '实际打开第四台同号会话，恢复该设备原草稿与定位，无消息写入',
  )
}
await pair(() => fixture(narrow, run, (q) => access.some((a) => a.permit(q))))
