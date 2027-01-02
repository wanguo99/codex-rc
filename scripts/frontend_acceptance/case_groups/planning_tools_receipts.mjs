import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const retry = (p) => button(p, '核对结果')
const reviewed = (p) => button(p, '已核对配置')
const hiddenWrites = (p) => p.getByRole('button', { name: /开启计划工具|关闭计划工具/ }).count()
const pending = 'd'.repeat(32)
const path = '/api/v2/targets/east/operations/' + pending
const identifier = (p) => p.locator('.plan-tool code').textContent()
const get = ['GET', path]
const state = async (p, message) => [
  await p.getByText(message).isVisible(),
  await reviewed(p).isEnabled(),
  await hiddenWrites(p),
]
export async function waiting(p, thread, fixture) {
  if (!thread) return
  const id = 'W19-386'
  await retry(p).waitFor()
  check(
    id,
    [
      await identifier(p),
      await p.getByText(/保存结果待核对，请勿重复提交/).isVisible(),
      await hiddenWrites(p),
      fixture.operations,
      fixture.writes,
    ],
    [pending, true, 0, [], []],
  )
}
export async function inherited(p, thread, fixture) {
  const id = thread ? 'W19-388' : 'W19-422',
    looked = 'W19-387'
  check(
    id,
    [await state(p, /当前账号配置未单独设置/), await identifier(p), fixture.operations],
    [[true, true, 0], pending, [get]],
  )
  if (thread) {
    check(
      looked,
      [fixture.operations, fixture.reads, await identifier(p), fixture.writes],
      [[get], ['tool', 'tool'], pending, []],
    )
  }
  fixture.prompts = []
  p.on('dialog', (dialog) => fixture.prompts.push([dialog.type(), dialog.message()]))
}
export async function declined(p, thread, fixture) {
  const ask = thread ? 'W19-391' : 'W19-425',
    cancel = thread ? 'W19-392' : 'W19-426'
  check(ask, fixture.prompts, [['confirm', '确认已核对配置？不会重新写入。']])
  check(
    cancel,
    [
      await reviewed(p).isEnabled(),
      await identifier(p),
      await retry(p).isEnabled(),
      fixture.operations,
      fixture.writes,
    ],
    [true, pending, true, [get], []],
  )
}
export async function folded(p, thread, fixture) {
  const id = thread ? 'W19-386' : 'W19-426'
  check(
    id,
    [
      await identifier(p),
      await reviewed(p).count(),
      await hiddenWrites(p),
      fixture.operations,
      fixture.writes,
    ],
    [pending, 0, 0, [get], []],
  )
}
export async function off(p, thread, fixture) {
  const id = thread ? 'W19-390' : 'W19-424'
  check(
    id,
    [await state(p, /当前账号配置已关闭/), await identifier(p), fixture.operations, fixture.writes],
    [[true, true, 0], pending, [get, get], []],
  )
}
export async function confirmed(panel, id, lookups, reads, patches) {
  const active = 'W19-423'
  check(
    active,
    [await state(panel, /当前账号配置已开启/), lookups, reads, patches.length],
    [[true, true, 0], [['GET', id]], Array(5).fill('e1'), 1],
  )
}
export async function accepted(p, thread, fixture, tools, t) {
  const id = thread ? 'W19-393' : 'W19-427',
    active = 'W19-389',
    changed = 'W19-387',
    waiting = 'W19-386'
  check(
    id,
    [
      fixture.operations,
      fixture.reads,
      fixture.writes,
      await retry(p).count(),
      await button(p, '开启计划工具').isEnabled(),
    ],
    [[get, get, get, ['POST', path + '/review']], Array(4).fill('tool'), [], 0, true],
  )
  if (!thread) return
  const { p: page, fixture: f, summary } = await tools(t, true, { pendingOperationId: pending })
  await summary.click()
  await retry(page).click()
  await reviewed(page).waitFor()
  check(
    active,
    [await state(page, /当前账号配置已开启/), f.operations, f.writes],
    [[true, true, 0], [get], []],
  )
  f.tool.pendingOperationId = 'f'.repeat(32)
  await retry(page).click()
  await page.getByText(f.tool.pendingOperationId, { exact: true }).waitFor()
  check(
    changed,
    [f.operations, await reviewed(page).count(), await identifier(page), f.writes],
    [[get, get], 0, 'f'.repeat(32), []],
  )
  const { p: uncertain, fixture: newWrite, summary: show } = await tools(t, true)
  newWrite.change = { state: 'unknown' }
  await show.click()
  await button(uncertain, '关闭计划工具').click()
  await button(uncertain, '确认关闭').click()
  await retry(uncertain).waitFor()
  check(
    waiting,
    [await identifier(uncertain), await hiddenWrites(uncertain), newWrite.writes.length, newWrite.operations],
    [newWrite.writes[0].operationId, 0, 1, []],
  )
}
