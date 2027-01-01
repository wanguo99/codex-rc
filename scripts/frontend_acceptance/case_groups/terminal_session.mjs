import { check } from './check.mjs'
const button = (panel, name) => panel.getByRole('button', { name, exact: true })
const pressed = (panel, n) => button(panel, '终端 ' + n).getAttribute('aria-pressed')
const controls = (ctx) => ctx.messages.filter((m) => m.type !== 'resize').map((m) => m.type)
const offline = async (panel) =>
  (await button(panel, '粘贴').isDisabled()) && (await panel.locator('.notice').isVisible())
const report = (panel, text) => panel.locator('.notice').filter({ hasText: text }).isVisible()
async function settle(ctx, count, tick) {
  const deadline = AbortSignal.timeout(3000)
  while (ctx.closed.length < count && !deadline.aborted) await tick(ctx.p)
}

export async function notice(code, panel, binary) {
  const assigned = {
    credentials: ['W23-102', '没有可用的 SSH 登录凭据，请在连接管理中核对。'],
    capacity: ['W23-103', '终端连接数或请求频率已达上限。'],
    host: ['W23-105', 'SSH 主机公钥不匹配。'],
    platform: ['W23-107', '此平台暂不支持终端。'],
    idle: ['W23-109', '长时间无输入，终端已断开。'],
    connection: ['W23-110', '无法建立 SSH 交互连接，请核对网络和 Shell 权限。'],
    frame: ['W23-111', '终端数据格式不正确。'],
    probe: ['W23-112', '无法核对已有终端，请稍后重新打开。'],
    unknown: ['W23-114', '终端结束结果待核对，请重新打开查看。'],
  }[code]
  if (!assigned) return
  const [id, detail] = assigned
  check(
    id,
    [
      await report(panel, detail),
      await offline(panel),
      await button(panel, '关闭').isEnabled(),
      binary.length,
    ],
    [true, true, true, 0],
  )
}

export async function fallback(terminal, slot, managed, ready, send, instance, tick) {
  await terminal(
    async (ctx) => {
      await ctx.header.click()
      await ctx.panel.getByText(/终端数据格式不正确/).waitFor()
      await settle(ctx, 1, tick)
      check(
        'W23-101',
        [controls(ctx), ctx.closed.length, await offline(ctx.panel), ctx.binary.length],
        [['open', 'close'], 1, true, 0],
      )
    },
    {},
    (ws, f) => {
      if (f.type === 'open') ws.send('{')
    },
  )

  // A previously ended slot cannot be selected, and unsupported persistence
  // cannot silently become a temporary terminal.
  await terminal(
    async (ctx) => {
      const { panel, header, openFrames, binary } = ctx
      await header.click()
      const temporary = button(panel, '新建临时终端')
      await temporary.waitFor()
      const frame = openFrames()[0]
      check(
        'W23-042',
        [openFrames().length, frame.slot, frame.instance === instance(2), binary.length],
        [1, 2, true, 0],
      )
      check(
        'W23-108',
        [
          await report(panel, '未找到 tmux'),
          await temporary.isEnabled(),
          await offline(panel),
          openFrames().length,
        ],
        [true, true, true, 1],
      )
      await temporary.click()
      await panel
        .getByText(/设备不支持断线保持/)
        .first()
        .waitFor()
      const next = openFrames().at(-1)
      check(
        'W23-117',
        [
          openFrames().length,
          next.slot,
          next.instance,
          await button(panel, '刷新终端状态').count(),
          binary.length,
        ],
        [2, 2, undefined, 0, 0],
      )
    },
    {},
    (ws, f) => {
      if (f.type !== 'open') return
      if (f.instance) send(ws, { type: 'error', code: 'unsupported' })
      else ready(ws, { persistent: false })
    },
    (ctx) => {
      ctx.a.terminalSlots = [slot(1, 'ended'), slot(2)]
    },
  )

  // The first available slot need not be slot one. Attach slot one only
  // after it becomes visible in the refreshed inventory and is selected.
  await terminal(
    async (ctx) => {
      const { header, panel, openFrames, binary, last } = ctx
      await header.click()
      await panel.locator('summary').filter({ hasText: '终端 2' }).waitFor()
      check(
        'W23-087',
        [
          await panel
            .locator('summary')
            .evaluate((el) => /终端 2 · 前台空闲 · .*\d\d:\d\d/.test(el.textContent)),
          await pressed(panel, 2),
          openFrames().length,
        ],
        [true, 'true', 1],
      )
      send(last(), { type: 'inventory', slots: [slot(1), slot(2, 'idle', 1700000000010)] })
      const join = button(panel, '终端 1')
      await join.waitFor()
      await join.click()
      await panel.getByRole('button', { name: '终端 1', pressed: true, exact: true }).waitFor()
      const f = openFrames().at(-1)
      check(
        'W23-048',
        [openFrames().length, f.slot, f.instance === instance(1), binary.length],
        [2, 1, true, 0],
      )
    },
    {},
    (ws, f) => {
      if (f.type === 'open')
        managed(ws, f.slot, f.slot === 2 ? [slot(2)] : [slot(1), slot(2)], { resumed: true })
    },
    (ctx) => {
      ctx.a.terminalSlots = [slot(2)]
    },
  )
}
export async function directory({ panel, openFrames, binary }) {
  check(
    'W23-104',
    [
      await report(panel, '未收到有效的终端起始目录确认。'),
      await button(panel, '使用账号默认目录').isEnabled(),
      await offline(panel),
      openFrames().map((f) => f.defaultDirectory),
      binary.length,
    ],
    [true, true, true, [false], 0],
  )
}
export async function confirmed({ panel, openFrames, binary }) {
  check(
    'W23-121',
    [
      openFrames().map((f) => [f.targetId, f.threadId, f.defaultDirectory]),
      await panel.getByText('起始目录 账号默认目录').isVisible(),
      binary.length,
    ],
    [
      [
        ['east', 'shared', false],
        ['east', 'shared', true],
      ],
      true,
      0,
    ],
  )
}
export async function windows({ panel, binary }) {
  check(
    'W23-068',
    [
      await panel
        .getByText(/Windows 终端使用 UTF-8/)
        .first()
        .isVisible(),
      await panel.locator('.xterm-rows').filter({ hasText: '不支持断线保持' }).isVisible(),
      binary.length,
    ],
    [true, true, 0],
  )
}
export async function capacity(ctx, i, tick) {
  await settle(ctx, i + 1, tick)
  const id = ['W23-071', 'W23-072'][i]
  check(
    id,
    [
      ctx.closed.length,
      await offline(ctx.panel),
      await report(ctx.panel, '终端连接数或请求频率已达上限。'),
      ctx.binary.length,
    ],
    [i + 1, true, true, 0],
  )
}

export async function add({ panel, p, openFrames, binary }, n) {
  const f = openFrames().at(-1)
  check(
    'W23-052',
    [
      openFrames().length,
      f.slot,
      f.instance,
      await pressed(panel, n),
      await p.locator('.ssh-terminal').count(),
      binary.length,
    ],
    [n, n, undefined, 'true', n, 0],
  )
}
export async function switchPane(ctx, n) {
  const id = ['W23-044', 'W23-045', 'W23-046', 'W23-047'][n - 1]
  const { panel, openFrames, binary } = ctx
  await panel.locator('.xterm-helper-textarea:focus').waitFor({ state: 'attached' })
  check(
    id,
    [
      await pressed(panel, n),
      await panel.locator('button[aria-pressed=true]').count(),
      openFrames().length,
      ctx.closed.length,
      binary.length,
    ],
    ['true', 1, 4, 0, 0],
  )
}
export async function sibling({ panel, openFrames, binary }, n, instance) {
  if (n === 1) return
  const id = { 2: 'W23-049', 3: 'W23-050', 4: 'W23-051' }[n]
  const frame = openFrames().at(-1)
  check(
    id,
    [await pressed(panel, n), frame.slot, frame.instance === instance, openFrames().length, binary.length],
    ['true', n, true, n, 0],
  )
}

export async function status({ panel, openFrames, binary }) {
  check(
    'W23-095',
    [
      await panel
        .locator('summary')
        .filter({ hasText: /终端 1 · 运行中/ })
        .isVisible(),
      await pressed(panel, 1),
      await button(panel, '刷新终端状态').isEnabled(),
      openFrames().length,
      binary.length,
    ],
    [true, 'true', true, 1, 0],
  )
}
export async function ended({ panel, openFrames, binary }) {
  check(
    'W23-096',
    [
      await offline(panel),
      await button(panel, '新建终端 1').isEnabled(),
      await button(panel, '接回终端').count(),
      openFrames().length,
      binary.length,
    ],
    [true, true, 0, 2, 0],
  )
}
export async function replace(ctx, slot, send, managed, instance, tick) {
  const { panel, openFrames, last, binary } = ctx
  check(
    'W23-118',
    [
      openFrames().length,
      openFrames().at(-1).slot,
      openFrames().at(-1).instance,
      await button(panel, '粘贴').isEnabled(),
      binary.length,
    ],
    [3, 1, undefined, true, 0],
  )
  const newer = { ...slot(1, 'idle', 1700000000030), instance: instance(3) }
  send(last(), { type: 'inventory', slots: [newer] })
  const replacement = button(panel, '接入新实例 1')
  await replacement.waitFor()
  const before = [await offline(panel), openFrames().length, await button(panel, '接回终端').count()]
  await replacement.click()
  const deadline = AbortSignal.timeout(3000)
  while (openFrames().length < 4 && !deadline.aborted) await tick(ctx.p)
  managed(last(), 1, [newer], { resumed: true })
  await panel.getByRole('button', { name: '粘贴', exact: true, disabled: false }).waitFor()
  check(
    'W23-097',
    [before, openFrames().length, openFrames().at(-1).instance === newer.instance, binary.length],
    [[true, 3, 0], 4, true, 0],
  )
}

export async function end(ctx, instance) {
  const { panel, binary, messages } = ctx
  check(
    'W23-128',
    [
      messages.filter((m) => m.type === 'end').map((m) => m.instance === instance),
      await button(panel, '断开终端').isDisabled(),
      await button(panel, '系统键盘').isDisabled(),
      binary.length,
    ],
    [[true], true, true, 0],
  )
}
export async function legacy(ctx, kind, prompts) {
  if (kind !== '无标记') return
  check(
    'W23-127',
    [prompts.length, controls(ctx), await ctx.panel.count(), ctx.binary.length],
    [0, ['open', 'close'], 0, 0],
  )
}
export async function unknown({ panel, messages, binary }, instance) {
  check(
    'W23-130',
    [
      messages.filter((m) => m.type === 'end').map((m) => m.instance === instance),
      await report(panel, '终端结束结果待核对'),
      await button(panel, '接回终端').isVisible(),
      await offline(panel),
      binary.length,
    ],
    [[true], true, true, true, 0],
  )
}
