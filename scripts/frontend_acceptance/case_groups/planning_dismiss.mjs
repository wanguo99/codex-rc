import { check } from './check.mjs'

const ready = (p) => p.getByRole('heading', { name: '本地方案', exact: true })
const plan = (p) => p.getByRole('dialog', { name: '工作计划', exact: true })
const button = (p, name) => p.getByRole('button', { name, exact: true })
const focused = (el) => el.evaluate((el) => el === document.activeElement)
const draft = '计划外的草稿'
const writes = (ctx) =>
  ['interactionWrites', 'commandWrites', 'lifecycleWrites', 'settingsWrites', 'goals'].map(
    (k) => ctx[k]?.length || 0,
  )
const hidden = async ({ page: p, input }) => [
  await p.locator('.plan-window,.session-menu-scrim,.session-layers').count(),
  await input.inputValue(),
]
const retained = async ({ page: p, input, details }) => [
  await ready(p).isVisible(),
  await input.inputValue(),
  details,
]
export async function launch(ctx, touch, name) {
  if (!touch || name !== '消息正文') return
  const id = 'W19-003',
    large = 'W19-040',
    shrink = 'W19-041',
    expand = 'W19-042'
  const p = ctx.page,
    view = plan(p),
    trigger = button(p.locator('.chat-header'), '工作计划')
  check(
    id,
    [await trigger.getAttribute('aria-expanded'), ctx.details, writes(ctx), await view.isVisible()],
    ['true', ['plan'], [0, 0, 0, 0, 0], true],
  )
  const big = await view.boundingBox(),
    layer = await p.locator('.plan-layer').boundingBox()
  const small = button(view, '缩小工作计划'),
    max = button(view, '放大工作计划')
  check(
    large,
    [Math.round(big.width - layer.width), Math.round(layer.height - big.height), await small.isVisible()],
    [0, 52, true],
  )
  await small.tap()
  const box = await view.boundingBox()
  check(
    shrink,
    [box.width < big.width, box.height < big.height, await max.isVisible(), await small.count()],
    [true, true, true, 0],
  )
  await max.tap()
  check(expand, [await view.boundingBox(), await small.isVisible(), await max.count()], [big, true, 0])
}
export async function spot(ctx, touch, name, target) {
  const map = touch
    ? {
        消息正文: 'W19-715',
        消息区留白: 'W19-716',
        标题: 'W19-717',
        头像: 'W19-718',
        运行状态: 'W19-719',
        设备: 'W19-720',
        计划状态行: 'W19-721',
        会话状态栏: 'W19-722',
      }
    : {
        消息正文: 'W19-701',
        消息区留白: 'W19-702',
        标题: 'W19-703',
        头像: 'W19-704',
        运行状态: 'W19-705',
        设备: 'W19-706',
        计划状态行: 'W19-707',
        会话状态栏: 'W19-708',
        输入区留白: 'W19-709',
        实时状态: 'W19-710',
        列表标题: 'W19-711',
        列表空白: 'W19-712',
        工具栏标志: 'W19-713',
        工具栏空白: 'W19-714',
      }
  const id = map[name],
    tab = 'W19-759',
    p = ctx.page
  check(
    id,
    [
      await target.evaluate(() => window.hitTarget),
      await hidden(ctx),
      await p.locator('.workspace.chat-fullscreen').count(),
      writes(ctx),
    ],
    [true, [0, draft], 0, [0, 0, 0, 0, 0]],
  )
  if (name === '消息区留白') {
    check(tab, [await target.getAttribute('tabindex'), await plan(p).count()], ['0', 0])
  }
}
export async function origin(ctx, touch, name) {
  if (name !== '查看计划') return
  const id = 'W19-007'
  check(
    id,
    [await retained(ctx), await ctx.page.locator('.session-menu-scrim').count(), writes(ctx)],
    [[true, draft, ['plan']], 0, [0, 0, 0, 0, 0]],
  )
}
export async function dismissed(ctx, touch, name, anchor) {
  const map = touch
    ? { 查看计划: 'W19-727', 常用操作: 'W19-728', 全部操作: 'W19-729', 任务目标: 'W19-730' }
    : { 查看计划: 'W19-723', 常用操作: 'W19-724', 全部操作: 'W19-725', 任务目标: 'W19-726' }
  const id = map[name]
  check(
    id,
    [await hidden(ctx), await focused(anchor), ctx.details, writes(ctx)],
    [[0, draft], name !== '查看计划', name === '任务目标' ? ['goal', 'plan'] : ['plan'], [0, 0, 0, 0, 0]],
  )
}
export async function kept(ctx, touch, action, el) {
  const map = touch
    ? { plan: 'W19-738', copy: 'W19-739', view: 'W19-740', input: 'W19-741' }
    : { plan: 'W19-733', copy: 'W19-734', view: 'W19-735', input: 'W19-736' }
  const id = map[action]
  check(
    id,
    [
      await retained(ctx),
      el ? await focused(el) : true,
      action === 'copy' ? await ctx.page.evaluate(() => window.copied) : null,
    ],
    [[true, draft, ['plan']], true, action === 'copy' ? '项目 A 最近消息' : null],
  )
}
export async function handle(ctx, el) {
  const id = 'W19-737',
    tab = 'W19-759'
  check(id, [await retained(ctx), await el.getAttribute('role')], [[true, draft, ['plan']], 'separator'])
  check(tab, [await el.getAttribute('tabindex'), await plan(ctx.page).isVisible()], ['0', true])
}
export async function selector(ctx, attr, value) {
  if (attr !== 'tabindex') return
  const id = 'W19-759'
  check(id, [value, await retained(ctx)], ['-1', [true, draft, ['plan']]])
}
export async function selection(ctx, touch, present) {
  const id = touch ? (present ? 'W19-745' : 'W19-746') : present ? 'W19-742' : 'W19-743'
  check(
    id,
    [await retained(ctx), await ctx.page.evaluate(() => getSelection().toString())],
    [[true, draft, ['plan']], present ? '项目 A 最近消息' : ''],
  )
}
const inert = async (ctx) => [
  await ctx.page.locator('.session-layers[inert] .plan-window').count(),
  await ctx.page.locator('.plan-window').isVisible(),
  ctx.details,
]
export async function modal(ctx, touch, blocked) {
  const id = touch ? 'W19-747' : 'W19-744',
    suspended = 'W19-017'
  check(
    id,
    [await inert(ctx), writes(ctx)],
    [
      [Number(blocked), !blocked, ['plan']],
      [0, 0, 0, 0, 0],
    ],
  )
  check(
    suspended,
    [
      await ctx.page.locator('.chat[inert]').count(),
      await ctx.page.getByRole('dialog', { name: '模型与权限设置' }).isVisible(),
      await plan(ctx.page).isVisible(),
    ],
    [Number(blocked), blocked, !blocked],
  )
}
export async function aside(ctx, blocked) {
  const id = 'W19-018'
  check(
    id,
    [await inert(ctx), await ctx.page.getByRole('dialog', { name: '系统设置' }).isVisible()],
    [[Number(blocked), !blocked, ['plan']], blocked],
  )
}
export async function focus(ctx, touch, chat, more) {
  const id = touch ? 'W19-732' : 'W19-731'
  check(id, [await hidden(ctx), await focused(chat), await focused(more)], [[0, draft], true, false])
}
export async function full(ctx, touch, full, box) {
  const id = touch ? 'W19-749' : 'W19-748'
  check(
    id,
    [await full.isVisible(), await ctx.chat.boundingBox(), await ctx.input.isVisible(), await hidden(ctx)],
    [true, box, false, [0, draft]],
  )
}
export async function approval(ctx, touch, el, priority) {
  const id = touch ? (priority ? 'W19-751' : 'W19-753') : priority ? 'W19-750' : 'W19-752'
  check(
    id,
    [
      await hidden(ctx),
      await el.isVisible(),
      ctx.interactionWrites,
      await ctx.page.locator('.workspace.chat-fullscreen').count(),
    ],
    [[0, draft], true, [], 0],
  )
}
export async function aborted(ctx, touch, request) {
  const id = touch ? 'W19-755' : 'W19-754'
  const reason = {
    chromium: 'net::ERR_ABORTED',
    firefox: 'NS_BINDING_ABORTED',
    webkit: 'Load request cancelled',
  }[ctx.page.context().browser().browserType().name()]
  check(
    id,
    [
      await hidden(ctx),
      new URL(request.url()).searchParams.get('section'),
      request.failure().errorText,
      ctx.details,
    ],
    [[0, draft], 'plan', reason, []],
  )
}
export async function again(ctx, touch) {
  const id = touch ? 'W19-755' : 'W19-754'
  check(
    id,
    [await retained(ctx), writes(ctx)],
    [
      [true, draft, ['plan']],
      [0, 0, 0, 0, 0],
    ],
  )
}
export async function history(ctx, view, reads) {
  const id = 'W19-016'
  check(
    id,
    [
      reads,
      await button(view, '刷新').isEnabled(),
      await view.getByRole('button', { name: /更新计划|生成计划|创建目标|讨论|开工|子智能体/ }).count(),
      ctx.lifecycleWrites,
      ctx.commandWrites,
    ],
    [['plan'], true, 0, [], []],
  )
}
export async function restored(ctx, touch, resume, reads) {
  const id = touch ? 'W19-768' : 'W19-767',
    p = ctx.page
  check(
    id,
    [
      await p.evaluate(() => window.blank),
      await resume.isVisible(),
      await p.locator('.session-layers').count(),
      reads,
      ctx.lifecycleWrites,
      ctx.commandWrites,
    ],
    [true, true, 0, ['plan'], [], []],
  )
}
