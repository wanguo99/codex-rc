import { check } from './check.mjs'

const button = (loc, name) => loc.getByRole('button', { name, exact: true })
const focused = (loc) => loc.evaluate((el) => el === document.activeElement)
const calls = (p) => p.evaluate(() => window.detailCalls)
const activations = (p) => p.evaluate(() => window.activityCalls)
const visible = (p, text) => p.getByText(text, { exact: true }).isVisible()

export async function focus(p, dialog) {
  const forward = 'W12-060',
    backward = 'W12-061'
  const first = button(dialog, '关闭会话详情'),
    last = button(dialog, '导出已加载消息')
  await last.focus()
  await p.keyboard.press('Tab')
  check(forward, await focused(first), true)
  await p.keyboard.press('Shift+Tab')
  check(backward, await focused(last), true)
}
export async function cancelled(dialogs, downloads) {
  const id = 'W12-059'
  check(id, [dialogs.length, /敏感信息/.test(dialogs[0]), downloads], [1, true, []])
}
export async function download(file, data, requested) {
  const id = 'W12-057'
  check(
    id,
    [
      await file.failure(),
      file.suggestedFilename(),
      data.threadId,
      data.scope,
      data.turns.map((t) => t.items.map((i) => i.text)),
      requested.every((cursor) => cursor === null),
    ],
    [null, 'codex-rc-shared.json', 'shared', 'loaded-view', [['导出这一条']], true],
  )
}
export async function initial(p) {
  const id = 'W12-042'
  check(
    id,
    [
      await calls(p),
      await p.locator('.goal-card p').innerText(),
      await p.locator('.child-row span').innerText(),
    ],
    [['regular'], '合成目标', '↳ 示例子会话'],
  )
}
export async function overview(p) {
  const id = 'W12-051'
  const time = await p.evaluate(() => new Date(1000 * 1000).toLocaleString())
  check(id, await p.locator('.thread-extra p').allTextContents(), [
    '会话：sample',
    '来源：模拟来源 · idle',
    '最后活动：' + time,
    '分叉功能：等待官方真实隔离验收，当前不可用。',
  ])
}
export async function usage(p) {
  const id = 'W12-052'
  check(id, await p.locator('.thread-extra p').allTextContents(), [
    '后续模型：后续版本',
    '当前轮次重路由：实际版本',
    '上下文估计剩余：52%',
    '手动上下文压缩：等待官方真实隔离验收，当前不可用。',
  ])
}
export async function goal(p) {
  const id = 'W12-045'
  check(
    id,
    [
      await button(p, '目标/子会话').getAttribute('aria-pressed'),
      await p.locator('.goal-card p,.goal-card small,.child-row span,.child-row small').allTextContents(),
    ],
    ['true', ['合成目标', 'active · 13 Token / 40', '↳ 示例子会话', 'worker · idle']],
  )
}
export async function partial(p) {
  const id = 'W12-047'
  check(
    id,
    [
      await calls(p),
      await visible(p, '部分详情在当前后台不可用。'),
      await visible(p, '合成目标'),
      await visible(p, '↳ 示例子会话'),
    ],
    [['regular', 'partial'], true, true, true],
  )
}
export async function disconnected(p) {
  const emptyGoal = 'W12-049',
    emptyChildren = 'W12-050'
  check(
    emptyGoal,
    [
      await visible(p, '未报告任务目标'),
      await p.locator('.goal-card').count(),
      await button(p, '刷新').isDisabled(),
    ],
    [true, 0, true],
  )
  check(
    emptyChildren,
    [await visible(p, '无可见子会话'), await p.locator('.child-row').count(), await calls(p)],
    [true, 0, ['regular', 'partial', 'fail']],
  )
}
export async function reconnected(p) {
  const id = 'W12-043'
  check(
    id,
    [
      await calls(p),
      await button(p, '刷新').isEnabled(),
      await visible(p, '↳ 示例子会话'),
      await visible(p, '模拟详情读取异常'),
    ],
    [['regular', 'partial', 'fail', 'regular'], true, true, false],
  )
}
export async function readOnly(p) {
  const id = 'W12-048'
  check(
    id,
    [
      await calls(p),
      await visible(p, '恢复会话后可读取实时任务与子会话信息。'),
      await button(p, '刷新').isDisabled(),
      await p.locator('.child-row,.goal-card').count(),
    ],
    [['regular', 'partial', 'fail', 'regular'], true, true, 0],
  )
}
export async function refresh(p) {
  const restored = 'W12-044',
    reload = 'W12-046',
    reconnect = 'W12-043'
  const refresh = button(p, '刷新')
  check(
    restored,
    [
      await calls(p),
      await refresh.isEnabled(),
      await visible(p, '合成目标'),
      await visible(p, '↳ 示例子会话'),
    ],
    [['regular', 'partial', 'fail', 'regular', 'regular'], true, true, true],
  )
  await p.evaluate(() => {
    window.requests = []
    window.props.loadDetails = (signal) => new Promise((resolve) => window.requests.push({ signal, resolve }))
  })
  await refresh.click()
  await refresh.evaluate((button) => button.click())
  check(reload, [await refresh.isDisabled(), await p.evaluate(() => window.requests.length)], [true, 1])
  await p.evaluate(() => (window.props.connected = false))
  await p.evaluate(() => (window.props.connected = true))
  check(reconnect, await p.evaluate(() => window.requests.map((r) => r.signal.aborted)), [true, false])
  await p.evaluate(() => window.requests[0].resolve({ goal: { objective: '过期结果' }, children: [] }))
  check(reconnect, [await visible(p, '未报告任务目标'), await refresh.isDisabled()], [true, true])
  await p.evaluate(() => window.requests[1].resolve({ goal: { objective: '恢复结果' }, children: [] }))
  await p.getByText('恢复结果').waitFor()
  check(reconnect, [await visible(p, '过期结果'), await refresh.isEnabled()], [false, true])
  await refresh.click()
  await p.evaluate(() =>
    window.requests[2].resolve({
      goal: { objective: '刷新结果' },
      children: [{ id: 'new', title: '新增子会话' }],
    }),
  )
  await p.getByText('刷新结果').waitFor()
  check(
    reload,
    [await refresh.isEnabled(), await visible(p, '↳ 新增子会话'), await visible(p, '恢复结果')],
    [true, true, false],
  )
}
export async function activity(p, choice) {
  const id = 'W12-053'
  check(
    id,
    [
      await activations(p),
      await choice.inputValue(),
      await visible(p, '仅已加载轮次，执行记录不代表当前宿主文件内容。'),
    ],
    [[['turn11', null]], 'turn11', true],
  )
}
export async function previous(p, choice) {
  const id = 'W12-056'
  check(
    id,
    [await activations(p), await choice.inputValue(), await choice.locator('option:checked').innerText()],
    [
      [
        ['turn11', null],
        ['turn2', null],
      ],
      'turn2',
      '向前第 9 轮',
    ],
  )
}
export async function latest(p, choice) {
  const id = 'W12-055'
  check(
    id,
    [await activations(p), await choice.inputValue(), await choice.locator('option:checked').innerText()],
    [
      [
        ['turn11', null],
        ['turn2', null],
        ['turn11', null],
      ],
      'turn11',
      '最新一轮',
    ],
  )
}
export async function replaced(p, choice) {
  const id = 'W12-054'
  check(
    id,
    [await choice.count(), await activations(p)],
    [
      0,
      [
        ['turn11', null],
        ['turn2', null],
        ['turn11', null],
        ['single', null],
      ],
    ],
  )
  await p.evaluate(
    () =>
      (window.props.turns = Array.from({ length: 12 }, (_, i) => ({ id: 'extra' + i, hasActivity: true }))),
  )
  await choice.waitFor()
  check(
    id,
    await choice.locator('option').evaluateAll((nodes) => nodes.map((el) => el.value)),
    Array.from({ length: 10 }, (_, i) => 'extra' + (11 - i)),
  )
  await choice.selectOption('extra5')
  await p.evaluate(() => (window.props.turns = window.props.turns.filter((t) => t.id !== 'extra5')))
  check(
    id,
    [await choice.inputValue(), (await activations(p)).slice(-2)],
    [
      'extra11',
      [
        ['extra5', null],
        ['extra11', null],
      ],
    ],
  )
}
