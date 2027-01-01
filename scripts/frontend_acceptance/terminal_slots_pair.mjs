import assert from 'node:assert/strict'
import { button, check, narrow } from './registry_fixture.mjs'
import { attach, confirmed, probe, signal, until } from './terminal_probe.mjs'
const alternate = process.env.FE9_EXISTING === '1'
async function display(ctx, n) {
  if (!narrow) return
  const menu = button(ctx.panel, '终端 ' + n + ' 管理')
  if ((await menu.getAttribute('aria-expanded')) !== 'true') await ctx.activate(menu)
}
const selected = (panel, n) =>
  button(panel, '终端 ' + n)
    .getAttribute('aria-pressed')
    .then((v) => v === 'true')
const layout = (panel, expected) =>
  panel
    .locator('.tools button[aria-pressed]')
    .evaluateAll(
      (buttons, wanted) =>
        buttons.map((b) => Number(b.textContent)).join() === wanted.join() &&
        buttons.filter((b) => b.ariaPressed === 'true').length === 1,
      expected,
    )
async function first(ctx, s, n) {
  const { panel, activate } = ctx
  const key = (name) => button(panel, name)
  await display(ctx, n)
  const summary = panel.locator('.inventory summary')
  await summary.filter({ hasText: '前台空闲' }).waitFor()
  check(
    'W23-087',
    s.actual &&
      s.readySlot === n &&
      s.status[0]?.rows?.length === 1 &&
      new RegExp('终端 ' + n + ' · 前台空闲 · [0-9]{2}:[0-9]{2}').test(await summary.textContent()),
    '原生就绪及首个有效槽位观测后，持久摘要显示实际槽位、状态与当日时分',
  )
  await signal('others')
  await activate(key('刷新终端状态'))
  await until(() => s.rows?.length === (alternate ? 4 : 3))
  const sequence = alternate ? [1, 2, 3, 4] : [1, 2, 4]
  await until(() => layout(panel, sequence))
  const state = s.rows.every(
    (row, i) =>
      row.slot === sequence[i] &&
      row.state === (row.slot === 4 ? 'active' : 'idle') &&
      row.confirmedAt > 0 &&
      row.instance === String(row.slot).repeat(32),
  )
  check(
    narrow ? 'W23-349' : 'W23-095',
    state && s.sent.join() === 'open,inspect' && ctx.streams.length === 1 && (await selected(panel, n)),
    '模拟其他页面出现新槽位，主动核对在原连接发送一次 inspect，返回有效清单后更新切换栏，当前槽不变',
  )
  check(
    'W23-041',
    (await layout(panel, sequence)) &&
      (await selected(panel, n)) &&
      (await key('添加终端').count()) === Number(!alternate),
    '本页面板与其余可接回槽位按序合并，仅当前项标为按下。全满时没有加号',
  )
  await activate(summary)
  const rows = panel.locator('.inventory-rows > div')
  await rows.first().waitFor()
  check(
    narrow ? 'W23-347' : 'W23-088',
    (await rows.evaluateAll(
      (nodes, wanted) =>
        nodes.length === wanted.length &&
        nodes.every(
          (el, i) =>
            el.textContent.includes('终端 ' + wanted[i]) &&
            el.textContent.includes(wanted[i] === 4 ? '运行中' : '前台空闲') &&
            el.textContent.includes('上次确认'),
        ),
      sequence,
    )) && s.sent.length === 2,
    '点开持久清单，各槽前台状态和确认时间完整，未额外请求',
  )
  await activate(summary)
  check(
    narrow ? 'W23-348' : 'W23-089',
    !(await rows.first().isVisible()) && (await summary.isVisible()) && s.sent.length === 2,
    '再次点击收起槽位详情，摘要保留且未另开连接',
  )
}
async function mount(ctx, n, add) {
  const { panel, activate, streams } = ctx
  const count = streams.length
  await activate(button(panel, add ? '添加终端' : '终端 ' + n))
  await until(() => streams.length === count + 1 && streams[count]?.received.includes('ready'))
  const s = streams[count]
  await display(ctx, n)
  await until(() => selected(panel, n))
  const valid =
    s.scope &&
    s.slot === n &&
    s.size &&
    s.readySlot === n &&
    s.sent.join() === 'open' &&
    s.persistent &&
    s.defaultDirectory === false &&
    (await layout(panel, [1, 2, 3, 4])) &&
    !(await button(panel, '添加终端').count()) &&
    streams.every((item) => !item.closed && !item.frames)
  if (add)
    check(
      narrow ? 'W23-338' : 'W23-052',
      valid && !s.instance && !!s.actual && !s.resumed,
      '仅 1、2、4 被占用时主动添加，服务收到第 3 槽且无旧实例。满四槽后加号移除，其他面板仍连接',
    )
  else
    check(
      'W23-' + String((narrow ? 342 : 47) + n).padStart(3, '0'),
      valid &&
        s.resumed &&
        s.instance === String(n).repeat(32) &&
        s.actual === s.instance &&
        (await panel.getByText('已接回持久终端', { exact: true }).isVisible()),
      '明确选择本页尚未挂载的第 ' + n + ' 槽，既有实例与请求、就绪全部匹配，只增加一个通道',
    )
  return s
}
async function switchPanes(ctx, list) {
  const { panel, activate, page } = ctx
  const key = (name) => button(panel, name)
  await page.evaluate(() => {
    navigator.clipboard.readText = async () => {
      window.fixtureState.reads++
      return new Promise((resolve) => {
        window.deliver = () => {
          delete window.deliver
          resolve('☆')
        }
      })
    }
  })
  await activate(key('粘贴'))
  await page.waitForFunction(() => !!window.deliver)
  for (const n of [1, 2, 3, 4]) {
    await activate(key('终端 ' + n))
    if (n === 1) await page.evaluate(() => window.deliver())
    const focus = async () =>
      panel.evaluate(
        (el, mobile) =>
          mobile
            ? document.activeElement === el && !!el.querySelector('.terminal-keyboard.read')
            : document.activeElement === el.querySelector('.xterm-helper-textarea'),
        narrow,
      )
    await until(focus)
    const clean =
      (await confirmed(ctx)) &&
      (await focus()) &&
      (!narrow || !(await panel.locator('.terminal-options').count()))
    await display(ctx, n)
    const s = list.get(n)
    check(
      'W23-' + String((narrow ? 338 : 43) + n).padStart(3, '0'),
      clean &&
        (await selected(panel, n)) &&
        ctx.streams.length === 4 &&
        s.readySlot === n &&
        !s.closed &&
        !s.frames,
      '切换到已打开的第 ' + n + ' 槽，原通道保持，焦点回到当前终端，未建立新连接或激活原生输入',
    )
  }
  check(
    'W23-054',
    ctx.streams.every((s) => !s.closed && !s.frames) &&
      (await page.evaluate(() => window.fixtureState.reads === 1)) &&
      (await confirmed(ctx)),
    '切走时尚未完成的模拟粘贴在返回后仍不发送。这里仅验证粘贴取消及输入焦点',
  )
}
async function terminate(ctx, stream) {
  const { page, panel, activate, streams } = ctx
  let consent = 0
  page.once('dialog', async (dialog) => {
    if (dialog.type() === 'confirm' && dialog.message().includes('结束终端 4 及其窗格内任务')) {
      consent++
      await dialog.accept()
    } else await dialog.dismiss()
  })
  await activate(button(panel, '断开终端'))
  await until(() => stream.sent.includes('end'))
  const pending =
    consent === 1 &&
    (await button(panel, '断开终端').isDisabled()) &&
    (await button(panel, '粘贴').isDisabled()) &&
    !(await button(panel, '终端 4 管理').count()) &&
    !stream.received.includes('ended')
  await signal('end')
  await until(() => stream.closed)
  const protectedPeers =
    streams.length === 4 &&
    streams.slice(0, 3).every((s) => !s.closed && !s.frames && !s.sent.includes('end')) &&
    stream.sent.filter((type) => type === 'end').length === 1 &&
    ctx.events === 1
  if (alternate) {
    await panel.locator('.notice').filter({ hasText: '终端结束结果待核对，请重新打开查看。' }).waitFor()
    check(
      'W23-114',
      pending &&
        protectedPeers &&
        stream.error === 'unknown' &&
        !stream.received.includes('ended') &&
        (await button(panel, '粘贴').isDisabled()) &&
        (await button(panel, '关闭').isVisible()),
      '模拟指定实例结束返回未知，面板仅提示人工核对，不误报已结束或重放，其他三槽未受影响',
    )
    return
  }
  await panel.waitFor({ state: 'detached' })
  check(
    narrow ? 'W23-404' : 'W23-058',
    pending &&
      protectedPeers &&
      stream.received.includes('ended') &&
      (await page.locator('.ssh-terminal').count()) === 3,
    '确认只结束模拟第 4 槽。回执前禁止重复断开和输入，收到 ended 后移除该面板，保留其余三个连接',
  )
  await activate(button(page, '当前会话更多操作'))
  const summary = page.locator('.terminal-summary')
  await summary.filter({ hasText: '终端 ×3 · 前台空闲' }).waitFor()
  check(
    'W23-057',
    (await summary.count()) === 1 && protectedPeers && (await confirmed(ctx)),
    '只统计未结束的三个槽，运行中实例结束后，原会话菜单回到前台空闲',
  )
}
await probe(async (ctx) => {
  if (!ctx.enabled) return
  const marker = () => ctx.page.evaluate(() => history.state?.terminalPage)
  const start = await attach(ctx)
  const history = await marker()
  const selectedSlot = alternate ? 2 : 1
  assert.ok(start.slot === 0 && start.resumed && start.readySlot === selectedSlot)
  await first(ctx, start, selectedSlot)
  const list = new Map([[selectedSlot, start]])
  let same = true
  for (const n of alternate ? [1, 3, 4] : [3, 2, 4]) {
    const s = await mount(ctx, n, !alternate && n === 3)
    list.set(n, s)
    same &&= history === (await marker())
  }
  if (narrow)
    check(
      'W23-040',
      same && !!history && ctx.streams.length === 4 && ctx.streams.every((s) => s.scope),
      '紧凑页面仅保留一个历史标记。四个交互面板各自握手的随机 pageId 在模拟接收端逐一验重',
    )
  check(
    'W23-063',
    ctx.streams.length === 4 &&
      ctx.streams.every((s) => s.scope && s.size && s.defaultDirectory === false && s.readySlot > 0),
    '每次握手的设备、面板号、目标、代次、原会话、尺寸与目录选项均在浏览器及隔离服务核对',
  )
  await switchPanes(ctx, list)
  await terminate(ctx, list.get(4))
})
