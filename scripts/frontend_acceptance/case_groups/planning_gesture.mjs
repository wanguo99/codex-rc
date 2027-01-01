import { check } from './check.mjs'

const position = (p) => p.locator('[data-swipe=task]').count()
const state = (p) => p.evaluate(() => [window.sample.backs, window.sample.reads, window.sample.changes])
const button = (p, name) => p.getByRole('button', { name, exact: true })
export async function control(p, selector) {
  const id = selector === '.dialog-header' ? 'W19-650' : selector === 'DIV' ? 'W19-652' : 'W19-651'
  check(id, [await position(p), await state(p)], [0, [0, ['plan'], []]])
  if (selector === 'DIV') {
    check(
      id,
      await p
        .locator('#test-controls > div')
        .evaluate((el) => [el.scrollWidth > el.clientWidth, getComputedStyle(el).overflowX]),
      [true, 'auto'],
    )
  }
}
export async function outside(p, x, dx, dy) {
  const id = x < 24 || x > p.viewportSize().width - 24 ? 'W19-654' : 'W19-655'
  check(
    id,
    [await position(p), await state(p), x < 24 || x > 366 || dx <= 16 || dx < dy * 1.5],
    [0, [0, ['plan'], []], true],
  )
}
export async function distance(p, kind) {
  const [id, backs] = { short: ['W19-659', 0], fast: ['W19-657', 1], slow: ['W19-658', 2] }[kind]
  check(
    id,
    [await position(p), await state(p), await p.locator('.plan-window').isVisible()],
    [0, [backs, ['plan'], []], true],
  )
}
export async function blocked(p, body, swipe, values) {
  const interrupted = 'W19-664',
    locked = 'W19-670'
  check(
    interrupted,
    [await position(p), await values(), await state(p)],
    [0, ['', '', ''], [0, ['plan'], []]],
  )
  await swipe(body, 60, 180, 0, 'hold')
  check(
    locked,
    [await p.evaluate(() => window.props.mode.changing), await position(p), await values(), await state(p)],
    [true, 0, ['', '', ''], [0, ['plan'], []]],
  )
}
export async function preview(p, text) {
  const id = 'W19-625'
  check(
    id,
    [await state(p), await text.count(), await p.locator('.plan-window').isVisible()],
    [[0, ['goal', 'plan', 'goal', 'plan'], []], 0, true],
  )
}
export async function parent(p) {
  const id = 'W19-626'
  check(
    id,
    [
      await state(p),
      await p.getByText('已更新的目标', { exact: true }).isVisible(),
      await p.locator('.plan-window').count(),
    ],
    [[0, ['goal', 'plan', 'goal', 'plan', 'goal'], []], true, 0],
  )
}
export async function pop(p, result) {
  const id = 'W19-630'
  check(
    id,
    [result.backs, result.reads, result.changes, await p.evaluate(() => window.props.section)],
    [1, ['goal', 'plan', 'goal'], [], 'goal'],
  )
}
export async function context(p, section) {
  const id = 'W19-649'
  check(
    id,
    [await position(p), await p.evaluate(() => [window.props.section, !!window.props.back]), await state(p)],
    [0, [section, section === 'children'], [0, [section], []]],
  )
}
export async function unloaded(p, progress, swipe, tick) {
  const parent = 'W19-627',
    historic = 'W19-628'
  for (const section of ['goal', 'plan']) {
    await progress(p, { section, empty: true, data: { proposal: null } })
    const first = section === 'goal'
    if (first) await button(p, '查看工作计划').click()
    else await p.getByRole('button', { name: /^(查看任务目标|创建或执行)$/ }).click()
    const body = p.locator('.progress-body')
    await p.evaluate(() => (window.props.thread.attached = false))
    if (first) await p.getByText(/当前只读/).waitFor()
    else await p.getByText(/请先接入/).waitFor()
    await swipe(body, 60, 195)
    if (first) await p.waitForFunction(() => window.sample.backs === 1)
    else await p.getByText(/当前只读/).waitFor()
    await tick(p)
    const id = first ? parent : historic
    check(
      id,
      [
        await state(p),
        await p.evaluate(() => window.props.section),
        await button(p, '刷新').isEnabled(),
        await p.getByRole('button', { name: /创建或执行|创建目标|继续讨论|查看任务目标/ }).count(),
      ],
      [[Number(first), first ? ['goal', 'plan', 'plan'] : ['plan', 'goal', 'plan'], []], 'plan', true, 0],
    )
  }
}
export async function checking(p) {
  const id = 'W19-668'
  check(
    id,
    [
      await position(p),
      await state(p),
      await p.getByLabel('目标内容').isDisabled(),
      await p.evaluate(() => window.sample.controls),
    ],
    [0, [0, ['goal'], []], true, 1],
  )
}
export async function review(p) {
  const id = 'W19-669'
  check(
    id,
    [
      await position(p),
      await p.evaluate(() => [
        window.sample.backs,
        window.sample.changes.length,
        window.sample.reviews.length,
      ]),
      await button(p, '核对结果').isVisible(),
    ],
    [0, [0, 1, 0], true],
  )
}
