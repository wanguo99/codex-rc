import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const goal = (p) => p.getByLabel('目标内容', { exact: true })
const draft = '预览中的修改'
export async function hidden(p, reason) {
  const id = { temporary: 'W19-472', 429: 'W19-473', 503: 'W19-474' }[reason]
  check(
    id,
    [
      await goal(p).count(),
      await button(p, '创建并开始').count(),
      await p.getByRole('alert').filter({ hasText: '测试异常' }).isVisible(),
      await p.evaluate(() => window.sample.fail),
    ],
    [0, 0, true, reason],
  )
}
export async function recovered(p, reason) {
  const id = { temporary: 'W19-472', 429: 'W19-473', 503: 'W19-474' }[reason]
  check(
    id,
    [
      await goal(p).inputValue(),
      await button(p, '返回工作计划').isVisible(),
      await p.getByRole('alert').count(),
      await p.evaluate(() => window.sample.reads.at(-1)),
    ],
    [draft, true, 0, 'goal'],
  )
}
export async function discarded(p, reason) {
  const id = { 403: 'W19-475', 409: 'W19-476', invalid: 'W19-477', detached: 'W19-478' }[reason]
  check(
    id,
    [
      await goal(p).inputValue(),
      await button(p, '返回工作计划').count(),
      await p.getByText('之前编辑的目标草稿').count(),
      await p.evaluate(() => window.sample.reads.at(-1)),
      await button(p, '创建并开始').isDisabled(),
    ],
    ['', 0, 0, 'goal', true],
  )
}
export async function deleted(p, reason) {
  const id = reason === 403 ? 'W19-481' : 'W19-482'
  check(
    id,
    [
      await p.getByText('实际目标', { exact: true }).isVisible(),
      await p.getByText('之前编辑的目标草稿').count(),
      await p.getByText(draft).count(),
      await goal(p).count(),
      await p.evaluate(() => window.sample.reads.at(-1)),
    ],
    [true, 0, 0, 0, 'goal'],
  )
}
