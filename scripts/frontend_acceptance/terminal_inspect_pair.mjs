import assert from 'node:assert/strict'
import { api, button, check } from './registry_fixture.mjs'
import { attach, confirmed, exact, probe, signal, until } from './terminal_probe.mjs'
import { allSessionActions } from '../../frontend/tests/session-inspection.mjs'

async function run(ctx) {
  if (!ctx.enabled) return
  const { page, panel, activate } = ctx
  const live = await attach(ctx)
  await until(() => live.status[0]?.rows?.[0]?.state === 'idle')
  await activate(button(panel, '收起终端'))
  await panel.waitFor({ state: 'hidden' })
  const dialog = (name) => page.getByRole('dialog', { name, exact: true })
  const menu = dialog('会话管理')
  const report = menu.locator('.terminal-summary')
  const warning = exact(page, '终端状态未知，已保留上次记录。')
  async function show() {
    if (!(await menu.isVisible())) await activate(button(page, '当前会话更多操作'))
    await report.filter({ hasText: '终端 ×1 · 前台空闲' }).waitFor()
    assert.ok(await report.isEnabled())
  }
  await show()
  const original = await report.getAttribute('aria-label')
  await page.evaluate(() => {
    const prior = WebSocket.prototype.close
    window.lastInspection = 0
    WebSocket.prototype.close = function (...args) {
      if (this === window.fixtureSocket) window.lastInspection++
      return prior.apply(this, args)
    }
  })
  async function request(name) {
    const n = ctx.streams.length
    await signal(name)
    await page.evaluate(() => {
      window.lastInspection = 0
    })
    const start = Date.now()
    await activate(report)
    await signal('started')
    await until(() => ctx.streams[n]?.sent.join() === 'inspect')
    const s = ctx.streams[n]
    assert.ok(
      s.scope &&
        !s.slot &&
        !s.frames &&
        !s.closed &&
        (await report.isDisabled()) &&
        (await report.getAttribute('aria-busy')) === 'true',
    )
    return { s, n, start }
  }
  async function complete({ s, n }, response) {
    if (!response) await until(() => s.closed)
    await signal('done')
    await until(() => s.closed)
    const once = await page.evaluate(() => window.lastInspection === 1)
    return (
      once &&
      s.received.join() === (response ? 'error' : '') &&
      (!response || s.error === 'probe') &&
      s.sent.join() === 'inspect' &&
      !s.frames &&
      !live.closed &&
      live.sent.join() === 'open' &&
      !live.frames &&
      ctx.streams.length === n + 1 &&
      (await confirmed(ctx))
    )
  }
  if (process.env.FE9_OBSERVATION === 'late') {
    for (const phase of ['active', 'ended']) {
      const active = phase === 'active'
      const path = api + 'targets/' + encodeURIComponent(ctx.target) + '/threads?'
      const catalog = page.waitForResponse(
        async (r) => {
          if (!r.url().startsWith(path) || !r.ok()) return false
          const body = await r.json()
          const has = (x) =>
            Array.isArray(x)
              ? x.some(has)
              : !!x &&
                typeof x === 'object' &&
                ((x.id === ctx.thread &&
                  x.terminalSlots?.some(
                    (row) =>
                      row.instance === live.actual &&
                      row.state === phase &&
                      row.confirmedAt > live.status[0].rows[0].confirmedAt,
                  )) ||
                  Object.values(x).some(has))
          return has(body)
        },
        { timeout: 31000 },
      )
      catalog.catch(() => {})
      const pending = await request(phase)
      await catalog
      if (active) await until(async () => /终端 ×1 · 运行中/.test(await report.getAttribute('aria-label')))
      else await report.waitFor({ state: 'detached' })
      const updated =
        !pending.s.closed &&
        (!active || ((await report.isDisabled()) && (await report.getAttribute('aria-busy')) === 'true'))
      const completed = await complete(pending, true)
      await page.waitForTimeout(160)
      const current = active
        ? (await report.isEnabled()) && /终端 ×1 · 运行中/.test(await report.getAttribute('aria-label'))
        : !(await report.count())
      check(
        active ? 'W23-375' : 'W23-376',
        updated && completed && current && !(await warning.count()),
        '先由独立模拟观察者写入隔离目录，真实会话页收到更新，' +
          (active ? '忙碌摘要先反映运行中' : '最后一个槽位已结束，摘要移除') +
          '。随后释放 Python 旧检查错误，未覆盖新结果或提示过时失败',
      )
    }
    return
  }
  for (const [id, name] of [
    [372, 'close'],
    [373, 'plan'],
    [374, 'rename'],
  ]) {
    const actions = await allSessionActions(menu)
    const pending = await request(name)
    if (name === 'close') await activate(button(menu, '关闭会话管理'))
    else if (name === 'plan') {
      await activate(button(actions, '工作计划'))
      await button(page, '关闭工作计划').waitFor()
    } else {
      await activate(button(actions, '重命名'))
      await dialog('重命名会话').waitFor()
    }
    await menu.waitFor({ state: 'hidden' })
    const released = await complete(pending, false)
    if (name === 'plan') await activate(button(page, '关闭工作计划'))
    if (name === 'rename') await page.keyboard.press('Escape')
    await show()
    check(
      'W23-' + id,
      released && (await report.getAttribute('aria-label')) === original && !(await warning.count()),
      '合成链路暂缓 Python 只读结果，' +
        { close: '关闭菜单', plan: '进入工作计划', rename: '进入重命名但不提交' }[name] +
        ' 即撤销检查。原交互连接仍在，回到菜单保留上次确认，无失败提示和自动重试',
    )
  }
  const pending = await request('timeout')
  await warning.waitFor({ timeout: 21000 })
  const elapsed = Date.now() - pending.start
  const released = await complete(pending, false)
  const unknown = await report.getAttribute('aria-label')
  check(
    'W23-329',
    elapsed >= 15900 &&
      elapsed < 21000 &&
      released &&
      (await report.isEnabled()) &&
      /终端 ×1 · 状态未知/.test(unknown),
    '仅在 ASGI 传输出口暂缓检查结果和关闭，客户端约 16 秒原生关闭独立套接字，当前菜单仍有效，提示核对失败，原交互通道保持',
  )
  check(
    'W23-033',
    unknown === original.replace('前台空闲', '状态未知') &&
      (await report.getAttribute('aria-busy')) === 'false' &&
      (await warning.isVisible()),
    '独立核对超时后数量和上次确认时间不变，摘要转未知，核对按钮恢复可用',
  )
}
await probe(run)
