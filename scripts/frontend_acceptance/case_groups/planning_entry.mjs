import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const focused = (el) => el.evaluate((el) => el === document.activeElement)
const hidden = (p) => p.locator('.session-menu-scrim[inert][aria-hidden=true]')
export async function opened(p, mobile, group, name, section, panel, requests, writes) {
  if (section === 'children') return
  const ids = mobile
    ? { 常用操作: { goal: 'W19-014' }, 全部操作: { plan: 'W19-514', goal: 'W19-515' } }
    : { 常用操作: { plan: 'W19-010', goal: 'W19-011' }, 全部操作: { plan: 'W19-511', goal: 'W19-512' } }
  const id = ids[group][section],
    menu = 'W19-632',
    read = section === 'plan' ? 'W19-043' : 'W19-044'
  if (id) {
    check(
      id,
      [
        await panel.isVisible(),
        await panel.locator('.task-title h2').innerText(),
        requests,
        await hidden(p).count(),
        writes,
      ],
      [true, name, [section], 1, []],
    )
  }
  check(
    menu,
    [
      await hidden(p).count(),
      await hidden(p).isVisible(),
      await p.getByRole('dialog', { name: '会话管理' }).count(),
    ],
    [1, false, 0],
  )
  check(
    read,
    [
      await panel.locator('.task-title p').innerText(),
      requests,
      await button(panel, '刷新').isEnabled(),
      writes,
    ],
    ['项目 A', [section], true, []],
  )
}
export async function closed(p, section, trigger, writes) {
  if (section !== 'plan') return
  const id = 'W19-056'
  check(
    id,
    [
      await p.locator('.session-layers,.plan-window,.session-menu-scrim').count(),
      await focused(trigger),
      await p.locator('.chat-heading h2').innerText(),
      writes,
    ],
    [0, true, '项目 A', []],
  )
}
export async function dismissed(p, name, trigger, writes, lifecycle) {
  if (name !== '任务目标') return
  const id = 'W19-483'
  check(
    id,
    [
      await p.getByRole('dialog').count(),
      await focused(trigger),
      await p.getByLabel('目标内容').count(),
      writes,
      lifecycle,
    ],
    [0, true, 0, [], []],
  )
}
export async function history(p, use, disclosure, seen, commands, lifecycle) {
  const id = use === 'tap' ? 'W19-489' : 'W19-488'
  check(
    id,
    [
      await disclosure.locator('ol[aria-label=上次阶段] li p').innerText(),
      await disclosure
        .getByRole('button', { name: /更新计划|生成计划|创建目标|继续讨论|应用到原会话/ })
        .count(),
      await button(p, '恢复会话').isVisible(),
      seen,
      commands,
      lifecycle,
    ],
    ['合成历史阶段', 0, true, ['plan'], [], []],
  )
}
export async function modal(p, name, panel, sections) {
  if (name !== '任务目标') return
  const id = 'W19-060'
  check(
    id,
    [
      await panel.getAttribute('aria-modal'),
      await panel.evaluate((el) => el.contains(document.activeElement)),
      await p.locator('.chat[inert]').count(),
      sections,
    ],
    ['true', true, 1, ['goal']],
  )
}
export async function back(p, input, reads, menu, goal, plan, trigger, swipe) {
  const focus = 'W19-636',
    preview = 'W19-634',
    hiddenMenu = 'W19-635',
    goBack = 'W19-621',
    title = 'W19-619',
    dirty = 'W19-667'
  check(
    focus,
    [await focused(trigger), await input.inputValue(), reads],
    [true, '保留输入内容', ['plan', 'goal']],
  )
  const original = await menu.elementHandle()
  const entry = button(menu.getByRole('region', { name: '常用操作' }), '工作计划')
  await entry.tap()
  const create = plan.getByRole('button', { name: /^(创建或执行|创建目标)$/ })
  await create.waitFor()
  const body = plan.locator('.progress-body')
  await swipe(body, 60, 260, 0, 'hold')
  check(
    preview,
    [
      await hidden(p).isVisible(),
      await original.isVisible(),
      await menu.count(),
      await p.locator('[data-swipe=task]').count(),
    ],
    [true, true, 0, 1],
  )
  await body.dispatchEvent('touchcancel')
  const settled = () => p.locator('[data-swipe=task]').waitFor({ state: 'detached' })
  await settled()
  check(
    preview,
    [await original.isVisible(), await plan.isVisible(), reads],
    [false, true, ['plan', 'goal', 'plan']],
  )
  await create.tap()
  const text = goal.getByLabel('目标内容')
  await text.waitFor()
  await swipe(goal.locator('.progress-body'), 60, 200, 0, 'hold')
  check(
    hiddenMenu,
    [await p.locator('[data-swipe=task]').count(), await original.isVisible(), await hidden(p).count()],
    [1, false, 1],
  )
  await goal.locator('.progress-body').dispatchEvent('touchcancel')
  await settled()
  await text.fill('修改后的方案')
  await swipe(goal.locator('.progress-body'), 60, 190)
  await settled()
  check(
    dirty,
    [await goal.isVisible(), await text.inputValue(), reads],
    [true, '修改后的方案', ['plan', 'goal', 'plan', 'goal']],
  )
  await button(goal, '返回工作计划').tap()
  await create.waitFor()
  await swipe(body, 60, 220)
  await menu.waitFor()
  check(
    goBack,
    [
      await original.evaluate((el) => el === document.querySelector('.session-menu-dialog')),
      await focused(entry),
      await plan.count(),
      reads,
    ],
    [true, true, 0, ['plan', 'goal', 'plan', 'goal', 'plan']],
  )
  await button(menu, '关闭会话管理').tap()
  await button(p.locator('.chat-header'), '工作计划').tap()
  await create.waitFor()
  await swipe(body, 60, 220)
  await plan.waitFor({ state: 'detached' })
  check(
    title,
    [await menu.count(), await input.inputValue(), reads],
    [0, '保留输入内容', ['plan', 'goal', 'plan', 'goal', 'plan', 'plan']],
  )
}
export async function child(panel, reads, text) {
  const id = 'W19-049'
  check(
    id,
    [
      await text.isVisible(),
      await panel.locator('article strong').allTextContents(),
      await panel.getByText(/历史分页未推进/).count(),
      reads,
    ],
    [
      true,
      ['用户', '协作者'],
      0,
      [
        ['child', null],
        ['child', null],
        ['child', 'recent'],
        ['child', null],
      ],
    ],
  )
}
export async function closeChild(p, panel) {
  const id = 'W19-059'
  const input = p.getByLabel('会话消息输入', { exact: true })
  const prior = await input.inputValue()
  await panel.getByRole('button', { name: /协作者/ }).click()
  await button(panel, '返回子智能体').waitFor()
  await button(panel, '关闭子智能体').click()
  await panel.waitFor({ state: 'detached' })
  check(
    id,
    [
      await p.locator('.session-layers').count(),
      await input.inputValue(),
      await focused(button(p, '当前会话更多操作')),
    ],
    [0, prior, true],
  )
}
export async function detached(p) {
  const id = 'W19-053'
  check(
    id,
    [
      await p.getByText('请先接入会话。').isVisible(),
      await button(p, '刷新').count(),
      await p.getByText('迟到答复').count(),
      await p.evaluate(() => window.reads.slice(-2)),
    ],
    [true, 0, 0, ['pending', 'aborted']],
  )
}
export async function resumed(p, row) {
  const id = 'W19-054'
  check(
    id,
    [
      await p.evaluate(() => window.reads.slice(-3)),
      await row.isVisible(),
      await button(p, '刷新').isEnabled(),
      await p.getByText('迟到答复').count(),
    ],
    [['pending', 'aborted', 'list'], true, true, 0],
  )
}
export async function abort(p) {
  const id = 'W19-051'
  check(
    id,
    [await p.evaluate(() => window.reads), await p.getByRole('dialog').count()],
    [['list', 'pending', 'aborted', 'pending', 'aborted', 'list', 'pending', 'aborted'], 0],
  )
}
