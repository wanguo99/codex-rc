import assert from 'node:assert/strict'
import { api, button, check } from './registry_fixture.mjs'
import { attach, confirmed, exact, probe, signal, until } from './terminal_probe.mjs'

async function stamp(page, ms) {
  return page.evaluate((n) => {
    const date = new Date(n)
    const pair = (v) => ('0' + v).slice(-2)
    return {
      day: date.toDateString() === new Date().toDateString(),
      month: date.getMonth() + 1 + '/' + date.getDate(),
      time: pair(date.getHours()) + ':' + pair(date.getMinutes()),
    }
  }, ms)
}
async function transition(ctx, phase, s) {
  const path = api + 'targets/' + encodeURIComponent(ctx.target) + '/threads?'
  const match = (x) =>
    Array.isArray(x)
      ? x.map(match).find(Boolean)
      : x && typeof x === 'object'
        ? x.id === ctx.thread && x.terminalSlots?.length === 4
          ? x.terminalSlots
          : Object.values(x).map(match).find(Boolean)
        : null
  const update = ctx.page.waitForResponse(
    async (r) => {
      if (!r.url().startsWith(path) || !r.ok()) return false
      const rows = match(await r.json())
      return (
        rows?.[0].instance === s.actual &&
        rows[0].confirmedAt > s.status[0].rows[0].confirmedAt &&
        rows.map((r) => r.state).join() ===
          (phase === 'mixed' ? 'active,active,unknown,ended' : 'idle,ended,unknown,ended')
      )
    },
    { timeout: 31000 },
  )
  update.catch(() => {})
  await signal(phase)
  return match(await (await update).json())
}
async function run(ctx) {
  const { page, panel, activate } = ctx
  const s = await attach(ctx)
  await until(() => s.status[0]?.rows?.[0]?.state === 'idle')
  await activate(button(panel, '收起终端'))
  await panel.waitFor({ state: 'hidden' })
  await activate(button(page, '当前会话更多操作'))
  const menu = page.getByRole('dialog', { name: '会话管理', exact: true }),
    report = menu.locator('.terminal-summary')
  const label = () => report.getAttribute('aria-label')
  const idle = '刷新终端状态，终端 ×1 · 前台空闲 · 上次确认 '
  const local = await stamp(page, s.status[0].rows[0].confirmedAt)
  await report.filter({ hasText: '前台空闲' }).waitFor()
  check(
    'W23-019',
    local.day && (await label()) === idle + local.time && ctx.streams.length === 1,
    '单槽清单来自首帧，就地核对当日的浏览器本地时分，没有额外检查',
  )
  check(
    'W23-023',
    s.status[0].rows.length === 1 &&
      (await report.isEnabled()) &&
      (await report.textContent()).trim() === (await label()).split('，')[1] &&
      s.sent.join() === 'open',
    '所有未结束槽均空闲，界面显示一个前台空闲，不以后台工作完成表述',
  )
  await activate(report)
  await signal('editing')
  await until(() => ctx.streams[1]?.sent.join() === 'inspect')
  const only = ctx.streams[1]
  assert.ok(only.scope && !only.frames && (await report.isDisabled()))
  await activate(button(menu, '编辑常用操作'))
  const back = button(menu, '取消')
  await back.waitFor()
  check(
    'W23-370',
    !(await report.count()) && !only.closed && ctx.streams.length === 2 && !s.closed && !s.frames,
    '摘要核对在途时编辑常用操作，摘要消失，原只读连接保留，未产生额外请求',
  )
  await signal('done')
  await until(() => only.closed && only.rows?.length === 1)
  const editing = (await back.isVisible()) && !(await report.count())
  await activate(back)
  await report.filter({ hasText: '运行中' }).waitFor()
  const newer = only.rows[0]
  check(
    'W23-371',
    editing &&
      newer.instance === s.actual &&
      newer.state === 'active' &&
      newer.confirmedAt > s.status[0].rows[0].confirmedAt &&
      (await report.isEnabled()) &&
      (await report.getAttribute('aria-busy')) === 'false' &&
      ctx.streams.length === 2,
    '原实例在编辑期间返回新的前台状态，取消编辑即展示运行中，可再次核对，未主动刷新',
  )
  await activate(report)
  await until(() => ctx.streams[2]?.closed)
  const refused = ctx.streams[2]
  await exact(page, '终端状态未知，已保留上次记录。').waitFor()
  assert.ok(
    refused.error === 'probe' &&
      refused.scope &&
      refused.sent.join() === 'inspect' &&
      (await label()).includes('状态未知'),
  )
  const mixed = await transition(ctx, 'mixed', s)
  const prior = await stamp(page, mixed[1].confirmedAt)
  const last = prior.month + ' ' + prior.time
  await report.filter({ hasText: '终端 ×3 · 运行中' }).waitFor()
  const after = await label()
  check(
    'W23-034',
    mixed[0].confirmedAt > newer.confirmedAt &&
      after.includes('终端 ×3 · 运行中') &&
      (await report.isEnabled()) &&
      ctx.streams.length === 3,
    '模拟前台读取被拒后，另一合成观察者更新隔离库。工作台新的授权目录撤掉未知覆盖，未自动检查',
  )
  check(
    'W23-020',
    !prior.day && after.endsWith('上次确认 ' + last) && ctx.streams.length === 3,
    '跨日确认时间按浏览器本地月、日和时分显示，无额外读取',
  )
  check(
    'W23-021',
    mixed[0].state === 'active' && mixed[2].state === 'unknown' && after.includes(' · 运行中 · '),
    '同时有活动和未知实例，前台运行中优先',
  )
  check(
    'W23-025',
    mixed[3].state === 'ended' &&
      mixed[2].confirmedAt < mixed[1].confirmedAt &&
      mixed[1].state === 'active' &&
      mixed[1].confirmedAt < mixed[0].confirmedAt &&
      after === '刷新终端状态，终端 ×3 · 运行中 · 上次确认 ' + last,
    '四槽只计三个未结束槽，忽略时间更早的未知与结束，取两个前台活动中较早的确认时间',
  )
  const updated = await transition(ctx, 'unknown', s)
  await report.filter({ hasText: '终端 ×2 · 状态未知' }).waitFor()
  const uncertain = await stamp(page, updated[2].confirmedAt)
  check(
    'W23-022',
    !uncertain.day &&
      (await label()) ===
        '刷新终端状态，终端 ×2 · 状态未知 · 上次确认 ' + uncertain.month + ' ' + uncertain.time &&
      ctx.streams.length === 3 &&
      !s.closed &&
      !s.frames &&
      s.sent.join() === 'open' &&
      (await confirmed(ctx)),
    '仅空闲与未知留存时，以未知槽的时间展示两个未结束槽，原终端始终无输入',
  )
}
await probe(run)
