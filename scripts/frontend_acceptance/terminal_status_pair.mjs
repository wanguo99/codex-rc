import { button, check, narrow } from './registry_fixture.mjs'
import { attach, confirmed, exact, input, manage, probe, signal, until } from './terminal_probe.mjs'

async function feedback(ctx, stream) {
  const { panel, page, activate } = ctx
  await activate(button(panel, '收起终端'))
  await panel.waitFor({ state: 'hidden' })
  await activate(button(page, '当前会话更多操作'))
  const dialog = page.getByRole('dialog', { name: '会话管理', exact: true })
  const report = dialog.locator('.terminal-summary')
  await report.filter({ hasText: '终端 ×1 · 运行中' }).waitFor()
  const active = /上次确认/.test(await report.getAttribute('aria-label'))
  await signal('idle')
  await until(() => stream.status.at(-1)?.state === 'idle')
  await report.filter({ hasText: '终端 ×1 · 前台空闲' }).waitFor()
  await activate(button(dialog, '关闭会话管理'))
  await activate(ctx.header)
  await panel.waitFor()
  await manage(ctx, true)
  check(
    'W23-056',
    active && ctx.streams.length === 1 && !stream.closed && stream.sent.join() === 'open' && !stream.frames,
    '一个持久槽位的活动状态同步到当前菜单，窗口收起期间收到空闲状态。原通道重新显示且没有回放输入',
  )
}

async function timeout(ctx, stream) {
  const { page, panel, activate } = ctx
  const summary = panel.locator('.inventory summary')
  const row = panel.locator('.inventory-rows > div')
  const before = await row.textContent()
  const refresh = button(panel, '刷新终端状态')
  await page.evaluate(() => {
    // Lose one actual inventory reply before the application receives it.
    const s = window.fixtureSocket
    const receive = s.onmessage
    if (typeof receive !== 'function') throw Error('No message listener')
    s.onmessage = function omit(e) {
      if (typeof e.data === 'string' && JSON.parse(e.data).type === 'inventory') {
        s.onmessage = receive
        window.fixtureState.lost = true
        return
      }
      receive.call(s, e)
    }
  })
  const start = Date.now()
  await activate(refresh)
  await until(() => stream.received.includes('inventory'))
  const waiting = await refresh.isDisabled()
  await summary.filter({ hasText: '状态未知，已保留上次记录。' }).waitFor({ timeout: 22000 })
  const expired = Date.now() - start >= 15900 && (await refresh.isEnabled())
  const retained =
    (await row.textContent()) === before && (await page.evaluate(() => window.fixtureState.lost))
  await activate(refresh)
  await until(() => stream.received.filter((v) => v === 'inventory').length === 2)
  await summary.filter({ hasText: '终端 1 · 状态未知' }).waitFor()
  check(
    'W23-094',
    waiting &&
      expired &&
      retained &&
      stream.sent.join() === 'open,inspect,inspect' &&
      stream.rows?.length === 1 &&
      stream.rows[0].instance === stream.actual &&
      (await refresh.isEnabled()),
    '浏览器丢弃第一次真实核对响应。等待完整 16 秒后保留槽位，第二次明确核对在原通道成功',
  )
}

async function expiry(ctx, stream) {
  const { activate, page, panel } = ctx
  await manage(ctx, false)
  if (narrow && (await button(panel, '命令键盘').isVisible())) await activate(button(panel, '命令键盘'))
  if (!narrow) await panel.locator('.xterm-helper-textarea').focus()
  await signal('warning')
  const warning = exact(panel, '一分钟后将因无输入断开')
  await warning.waitFor()
  const notified = stream.received.includes('idle') && !stream.frames && !stream.closed
  const once = await input(ctx, stream, 'k', () =>
    narrow ? activate(button(panel, 'k')) : page.keyboard.press('k'),
  )
  await until(() => confirmed(ctx))
  await warning.waitFor({ state: 'detached' })
  const cleared = !stream.closed && stream.bytes === 1
  await signal('expired')
  await until(() => stream.closed)
  await panel.locator('.notice').filter({ hasText: '长时间无输入，终端已断开。' }).waitFor()
  check(
    'W23-078',
    notified &&
      once &&
      cleared &&
      stream.error === 'idle' &&
      (await button(panel, '接回终端').isVisible()) &&
      stream.frames === 1 &&
      ctx.events === 1,
    '只推进服务端模拟空闲时钟 29 分钟收到一次告警。明确输入一字节后清除，再推进 30 分钟收到断开，未复用或结束持久实例',
  )
  check(
    'W23-109',
    stream.error === 'idle' &&
      stream.closed &&
      (await exact(panel, '已断开').isVisible()) &&
      (await button(panel, '粘贴').isDisabled()) &&
      ctx.streams.length === 1,
    '无输入到期后，已断开提示和禁用输入同步，没有自动重开',
  )
  if (narrow)
    check(
      'W23-395',
      (await button(panel, '断开终端').isEnabled()) &&
        (await button(panel, '刷新终端状态').isVisible()) &&
        (await exact(panel, '起始目录 ~').isVisible()) &&
        (await summaryShown(panel)),
      '紧凑面板出现错误后自动显示管理、目录和原槽位。标题可断开，原实例可核对',
    )
}
async function summaryShown(panel) {
  return panel.locator('.inventory summary').filter({ hasText: '终端 1' }).isVisible()
}

async function run(ctx) {
  const { panel, header, page, enabled } = ctx
  check(
    'W23-002',
    (await header.count()) === Number(enabled) &&
      ctx.events === 1 &&
      !ctx.streams.length &&
      !(await panel.count()),
    enabled
      ? '当前已加载的非归档会话在部署开启时显示默认标题按钮，未自动打开通道'
      : '部署关闭时同一已加载会话没有标题按钮和终端连接',
  )
  if (!enabled) return
  const stream = await attach(ctx)
  await manage(ctx, true)
  const summary = panel.locator('.inventory summary')
  const rows = panel.locator('.inventory-rows')
  await summary.filter({ hasText: '终端 1 · 前台空闲' }).waitFor()
  await until(() =>
    panel
      .locator('.xterm-rows')
      .evaluate((el) => el.textContent.replace(/\s/g, '').includes('目录不可访问，已使用账号默认目录~')),
  )
  check(
    'W23-069',
    stream.fallback && (await exact(panel, '起始目录 ~').isVisible()),
    '模拟 PTY 报告目录回退。原生 ready 带原因与实际回退目录，终端说明与工具栏一致',
  )
  await summary.focus()
  await page.keyboard.press('Enter')
  await rows.waitFor()
  const row = rows.locator(':scope > div')
  const known = stream.status[0]?.rows?.[0]
  check(
    'W23-090',
    known?.state === 'idle' &&
      known?.instance === stream.actual &&
      known?.confirmedAt > 0 &&
      (await row.count()) === 1 &&
      /前台空闲.*上次确认/.test(await row.textContent()) &&
      (await exact(rows, '仅显示前台活动。空闲不表示后台任务已完成。').isVisible()) &&
      stream.sent.join() === 'open' &&
      ctx.streams.length === 1,
    'Enter 展开唯一槽位、确认时间和前台活动说明，未额外检查',
  )
  await page.keyboard.press('Space')
  await rows.waitFor({ state: 'hidden' })
  check(
    'W23-091',
    !(await summary.evaluate((e) => e.parentElement.open)) &&
      stream.sent.join() === 'open' &&
      ctx.streams.length === 1,
    'Space 折叠槽位详情，未额外检查',
  )
  await signal('active')
  await summary.filter({ hasText: '终端 1 · 运行中' }).waitFor()
  const active = stream.status.at(-1)
  check(
    'W23-075',
    active.state === 'active' &&
      active.at > known.confirmedAt &&
      !active.rows &&
      stream.actual === known.instance,
    '同一实例收到活动状态和确认时间，更新为运行中',
  )
  await feedback(ctx, stream)
  await summary.filter({ hasText: '终端 1 · 前台空闲' }).waitFor()
  const idle = stream.status.at(-1)
  check(
    'W23-076',
    idle.state === 'idle' && idle.at > active.at && !idle.rows,
    '收起后同一实例收到空闲状态，重新打开显示前台空闲',
  )
  await signal('unknown')
  await summary.filter({ hasText: '终端 1 · 状态未知' }).waitFor()
  const unknown = stream.status.at(-1)
  check(
    'W23-077',
    unknown.state === 'unknown' && unknown.at === idle.at && !unknown.rows,
    '模拟前台观测不可用，状态改为未知且不推进最后确认时间',
  )
  await timeout(ctx, stream)
  await expiry(ctx, stream)
}
await probe(run)
