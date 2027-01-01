import { check } from './check.mjs'

const stats = (p) => p.locator('dd').allTextContents()
const reads = (p) => p.evaluate(() => window.sample.reads)
const exact = (p, text) => p.getByText(text, { exact: true })
const button = (root, name) => root.getByRole('button', { name, exact: true })
export async function zero(p) {
  const used = 'W19-212',
    budget = 'W19-213',
    clock = 'W19-214',
    zero = 'W19-583',
    progress = 'W19-585'
  const entries = await p
    .locator('dl div')
    .evaluateAll((els) =>
      els.map((el) => [el.querySelector('dt').textContent, el.querySelector('dd').textContent]),
    )
  check(used, entries[0], ['已用 Token', '0'])
  check(budget, [entries[1], await p.locator('progress').count()], [['Token 预算', '100'], 0])
  check(clock, entries[2], ['累计用时', '2s'])
  check(
    zero,
    [
      await p.getByText(/Codex 当前报告此目标已用 0 Token/).isVisible(),
      await p.getByText(/987/).count(),
      await p.evaluate(() => window.props.thread.tokenUsage.total.totalTokens),
    ],
    [true, 0, 987],
  )
  check(
    progress,
    [await p.getByText(/用时在本地递增/).isVisible(), await reads(p), await stats(p)],
    [true, ['goal'], ['0', '100', '2s']],
  )
}
export async function hidden(p) {
  const id = 'W19-586'
  check(
    id,
    [await p.evaluate(() => document.hidden), await stats(p), await reads(p)],
    [true, ['0', '100', '2s'], ['goal']],
  )
}
export async function foreground(p) {
  const note = 'W19-584',
    catchup = 'W19-587',
    same = 'W19-588'
  check(
    note,
    [
      await p.getByText(/Token 仅反映用量，完成状态由 Codex 报告/).isVisible(),
      await p.getByText(/当前报告此目标已用 0/).count(),
    ],
    [true, 0],
  )
  check(
    catchup,
    [await p.evaluate(() => document.hidden), await stats(p), await reads(p)],
    [false, ['27', '100', '7s'], ['goal', 'goal']],
  )
  check(
    same,
    [
      await p.evaluate(() => window.sample.info.goal.timeUsedSeconds),
      await p.locator('dd').last().innerText(),
    ],
    [0, '7s'],
  )
}
export async function origin(p) {
  const id = 'W19-589'
  check(
    id,
    [await stats(p), await p.evaluate(() => window.sample.info.goal.timeUsedSeconds)],
    [['27', '100', '0s'], 0],
  )
}
export async function missing(p, update, click) {
  const hidden = 'W19-593',
    calibrate = 'W19-589',
    stop = 'W19-592',
    pair = 'W19-594',
    used = 'W19-212',
    duration = 'W19-214'
  check(hidden, [await p.locator('dl').count(), await p.getByText(/在本地递增/).count()], [0, 0])
  await update(p, { timeUsedSeconds: 3679, tokensUsed: 123456 })
  await click(p, '刷新')
  const formatted = await p.evaluate(() => (123456).toLocaleString())
  check(used, await p.locator('dd').first().innerText(), formatted)
  check(duration, await stats(p), [formatted, '1h 1m 19s'])
  await p.clock.runFor(2060)
  check(calibrate, await stats(p), [formatted, '1h 1m 21s'])
  await update(p, { tokensUsed: 123457, timeUsedSeconds: 3681 })
  await click(p, '刷新')
  const latest = await p.evaluate(() => (123457).toLocaleString())
  check(
    pair,
    [
      await stats(p),
      await p.locator('.task-card .task-text').textContent(),
      await p.evaluate(() => window.sample.changes),
    ],
    [[latest, '1h 1m 21s'], '替换旧版目标', []],
  )
  await update(p, { status: 'paused', timeUsedSeconds: 3711 })
  await click(p, '刷新')
  await p.clock.runFor(3100)
  check(
    stop,
    [await stats(p), await p.getByText(/用时在本地递增/).count(), await exact(p, '已暂停').isVisible()],
    [[latest, '1h 1m 51s'], 0, true],
  )
}
export async function before(p) {
  const id = 'W19-604'
  check(id, [await reads(p), await stats(p)], [['goal'], ['0', '100', '0s']])
}
export async function resumed(p) {
  const restored = 'W19-597',
    once = 'W19-604'
  check(
    restored,
    [await reads(p), await stats(p), await p.evaluate(() => document.hidden)],
    [['goal', 'goal'], ['12', '100', '0s'], false],
  )
  check(once, [await button(p, '刷新').isEnabled(), await reads(p)], [true, ['goal', 'goal']])
}
export async function priority(p) {
  const id = 'W19-605',
    revision = 'W19-223'
  check(
    id,
    [await button(p, '刷新').isDisabled(), await exact(p, '正在处理…').isVisible(), await reads(p)],
    [true, true, ['goal', 'goal', 'goal']],
  )
  check(
    revision,
    [await p.evaluate(() => [window.props.thread.goalRevision, window.sample.changes]), await reads(p)],
    [
      [3, []],
      ['goal', 'goal', 'goal'],
    ],
  )
}
export async function quiet(p) {
  const id = 'W19-606'
  check(
    id,
    [
      await button(p, '刷新').isEnabled(),
      await button(p, '重新制定目标').isEnabled(),
      await exact(p, '正在处理…').count(),
      await p.locator('dd').first().innerText(),
    ],
    [true, true, 0, '38'],
  )
}
export async function started(p) {
  const id = 'W19-600'
  check(
    id,
    [
      await p.evaluate(() => window.props.thread.activeTurnId),
      await reads(p),
      await p.getByText(/会话正在执行/).isVisible(),
    ],
    ['one', ['goal'], true],
  )
}
export async function ended(p) {
  const id = 'W19-598'
  check(
    id,
    [
      await p.evaluate(() => [window.props.thread.activeTurnId, window.props.thread.goalRevision]),
      await reads(p),
      await p.locator('dd').first().innerText(),
    ],
    [[null, 2], ['goal', 'goal'], '0'],
  )
}
export async function draft(p, restore) {
  const id = 'W19-610'
  const field = p.getByLabel('目标内容')
  check(id, [await field.inputValue(), await reads(p)], ['方案草稿', ['plan', 'goal']])
  await field.fill('预览中的独立修改')
  await restore(p)
  await p.clock.runFor(1000)
  check(
    id,
    [await field.inputValue(), await reads(p), await p.evaluate(() => window.sample.changes)],
    ['预览中的独立修改', ['plan', 'goal'], []],
  )
}
export async function receipt(p, done) {
  const id = 'W19-611'
  check(
    id,
    [
      await reads(p),
      await p.evaluate(() => [window.sample.reviews, window.sample.changes.length]),
      await button(p, '核对结果').count(),
    ],
    [done ? ['goal', 'goal'] : ['goal'], [done ? ['demo'] : [], 1], done ? 0 : 1],
  )
}
export async function file(p, objective) {
  const id = 'W19-594'
  check(
    id,
    [await stats(p), await p.locator('.task-card .task-text').textContent(), await reads(p)],
    [['955', '100', '2s'], objective, ['goal', 'goal']],
  )
}
