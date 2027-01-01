// Independent W23-014/015 check. Preserve the FE9 readback, pane and slot
// checks while verifying both automatic menu retirement and manual closing.
import assert from 'node:assert/strict'
import { api, button, check, origin } from './registry_fixture.mjs'
import { attach, confirmed, probe, signal, until } from './terminal_probe.mjs'

async function prepare(page) {
  await page.addInitScript(() => {
    window.WebSocket = new Proxy(WebSocket, {
      construct(Base, args) {
        const ws = Reflect.construct(Base, args)
        if (args[0] === 'wss://' + location.host + '/api/v2/events') {
          let latest
          ws.addEventListener('message', (e) => {
            if (typeof e.data === 'string') {
              const f = JSON.parse(e.data)
              if (f.type === 'targets.changed') latest = f
            }
          })
          window.projectVersion = (target, epoch, account) => {
            const view = latest?.targets?.[target]
            if (!view || view.epoch !== epoch || ws.readyState !== WebSocket.OPEN) return false
            const next = { ...view, revision: view.revision + 1 }
            if (account) next.preferencesRevision = (view.preferencesRevision ?? 0) + 1
            ws.dispatchEvent(
              new MessageEvent('message', {
                data: JSON.stringify({ ...latest, targets: { ...latest.targets, [target]: next } }),
              }),
            )
            return true
          }
        }
        return ws
      },
    })
  })
}
async function run(ctx) {
  assert.ok(ctx.enabled && ['account', 'config'].includes(process.env.FE9_BINDING))
  const { target, thread, epoch, page, panel, activate } = ctx
  const account = process.env.FE9_BINDING === 'account'
  const list = api + 'targets'
  const base = list + '/' + encodeURIComponent(target)
  const prefs = base + '/preferences'
  const active = base + '/active-threads'
  const path = base + '/threads?'
  const project = (acc) => page.evaluate((args) => window.projectVersion(...args), [target, epoch, acc])
  const dialog = page.getByRole('dialog', { name: '会话管理', exact: true })
  const report = dialog.locator('.terminal-summary')
  const first = await attach(ctx)
  await until(() => first.status[0]?.state === 'idle')
  await activate(button(panel, '收起终端'))
  await panel.waitFor({ state: 'hidden' })
  const actual = page.waitForResponse(
    async (r) => {
      if (!r.url().startsWith(path) || !r.ok()) return false
      return (await r.json()).threads?.some(
        (row) => row.id === thread && row.terminalSlots?.some((s) => s.instance === first.actual),
      )
    },
    { timeout: 26000 },
  )
  actual.catch(() => {})
  assert.ok(await project(false))
  await actual
  await activate(button(page, '当前会话更多操作'))
  await report.filter({ hasText: '终端 ×1 · 前台空闲' }).waitFor()
  const originalMenu = await dialog.elementHandle()
  let changed = 0,
    activeReads = 0,
    omitted = 0,
    invalid = false
  // The real service normally retires a changed identity. Keep the epoch
  // stable here to exercise the independent browser-side binding guard.
  // H052 can be published before H080. Both must describe the new
  // binding. The Python host still serves its actual old account.
  const directory = (url) => url.href === active || url.href.startsWith(path)
  const allowed = (url) => url.origin === origin && (url.href === (account ? prefs : list) || directory(url))
  await page.route(allowed, async (route) => {
    const req = route.request(),
      url = new URL(req.url())
    if (!allowed(url) || req.method() !== 'GET') {
      invalid = true
      return route.abort()
    }
    const response = await route.fetch({ maxRedirects: 0 })
    if (!response.ok()) {
      invalid = true
      return route.abort()
    }
    const data = await response.json()
    if (directory(url)) {
      if (data.targetId !== target || data.epoch !== epoch) invalid = true
      if (url.href === active) activeReads++
      for (const row of data.threads ?? []) {
        if (
          url.href !== active &&
          row.id === thread &&
          row.terminalSlots?.some((s) => s.instance === first.actual)
        )
          omitted++
        delete row.terminalSlots
      }
    } else if (account) {
      if (data.targetId !== target || data.epoch !== epoch || !data.scope) invalid = true
      data.scope = (data.scope === 'c'.repeat(64) ? 'd' : 'c').repeat(64)
      data.revision++
      changed++
    } else {
      const row = data.items.find((v) => v.id === target)
      if (
        (row?.connectionEpoch !== undefined && row.connectionEpoch !== epoch) ||
        !Number.isInteger(row?.configRevision)
      )
        invalid = true
      row.configRevision++
      changed++
    }
    await route.fulfill({ response, json: data })
  })
  let stale, next
  try {
    assert.ok(await project(account))
    await until(() => first.closed && changed > 0 && omitted > 0, 29000)
    await until(async () => !(await page.locator('.ssh-terminal').count()) && !(await report.count()))
    stale = first.sent.join() === 'open,close' && !first.frames && ctx.streams.length === 1
    // Invalidate the open menu together with its old row, or keep it open
    // without the old report. Always recheck the freshly opened menu too.
    const retired = await originalMenu.evaluate((el) => !el.isConnected)
    if (!retired) await activate(button(dialog, '关闭会话管理'))
    const menu = page.getByRole('dialog', { name: '会话管理', exact: true, includeHidden: true })
    await menu.waitFor({ state: 'detached' })
    assert.ok(await originalMenu.evaluate((el) => !el.isConnected))
    await activate(button(page, '当前会话更多操作'))
    await dialog.waitFor()
    check(
      'FE13.binding.menu',
      stale &&
        !invalid &&
        activeReads > 0 &&
        !(await report.count()) &&
        !(await page.locator('.ssh-terminal').count()) &&
        ctx.streams.length === 1,
      (retired ? '绑定变化时自动退出' : '已清空原摘要后手动关闭') +
        '，旧菜单已卸载。重开管理无旧槽位、旧面板或额外连接',
    )
    await activate(button(dialog, '关闭会话管理'))
    await menu.waitFor({ state: 'detached' })
    await signal('fresh')
    next = await attach(ctx)
    await until(() => next.status.length)
  } finally {
    // Finish pending route.fetch handlers before a failed check closes the page.
    await page.unrouteAll({ behavior: 'wait' })
  }
  check(
    account ? 'W23-015' : 'W23-014',
    !invalid &&
      stale &&
      next.scope &&
      next.slot === 0 &&
      !next.instance &&
      !next.resumed &&
      next.actual !== first.actual &&
      ctx.streams.length === 2 &&
      (await confirmed(ctx)),
    '仅在浏览器控制同代次的' +
      (account ? '偏好账号范围' : '目标配置版本') +
      '变更，活跃与历史目录均去除槽位。原始目录已见旧实例，旧窗口和本地标签移除，手动重开未用旧实例，模拟端确认不同实例。单目标，不代表真实账号切换',
  )
}
await probe(run, prepare)
