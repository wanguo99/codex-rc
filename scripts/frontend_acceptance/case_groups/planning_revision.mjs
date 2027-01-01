import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const focused = (p) => p.locator('.task-title h2').evaluate((el) => el === document.activeElement)
const reads = (p) => p.evaluate(() => window.sample.reads)
const opened = (p, title) =>
  p
    .locator('summary')
    .filter({ hasText: title })
    .evaluate((el) => el.parentElement.open)
export async function preserve(p, progress, tick) {
  const current = 'W19-641',
    prior = 'W19-642',
    candidate = 'W19-643',
    started = 'W19-644',
    roles = 'W19-646',
    adopt = 'W19-647'
  const refresh = 'W19-046',
    revision = 'W19-106',
    pending = 'W19-107',
    focus = 'W19-055'
  const plan = { turnId: 'today', steps: [{ step: '复查', status: 'completed' }] },
    lastPlan = { turnId: 'yesterday', steps: [{ step: '阅读', status: 'inProgress' }] },
    adoptedProposal = { text: '执行方案', revision: 'b'.repeat(64), truncated: false }
  await progress(p, { section: 'plan', data: { plan, lastPlan, adoptedProposal }, empty: true })
  const view = p.locator('.plan-window')
  await view.press('ArrowLeft')
  const pos = await view.boundingBox()
  const labels = ['全部阶段', '上次阶段', '最新方案', '开工时的方案']
  const states = () => Promise.all(labels.map((label) => opened(p, label)))
  check(roles, await states(), [true, false, false, false])
  for (const label of labels) await p.locator('summary').filter({ hasText: label }).click()
  await tick(p)
  await button(view, '刷新').click()
  await tick(p)
  check(
    refresh,
    [await states(), await view.boundingBox(), await reads(p)],
    [[false, true, true, true], pos, ['plan', 'plan']],
  )
  await button(view, '创建目标').click()
  await button(p, '返回工作计划').waitFor()
  check(
    focus,
    [await focused(p), await p.locator('.progress-body').evaluate((el) => el.scrollTop), await reads(p)],
    [true, 0, ['plan', 'plan', 'goal']],
  )
  await button(p, '返回工作计划').click()
  await button(view, '创建目标').waitFor()
  for (const [i, id] of [current, prior, candidate, started].entries()) {
    check(id, [await opened(p, labels[i]), await reads(p)], [i !== 0, ['plan', 'plan', 'goal', 'plan']])
  }
  await p.evaluate(() => {
    const info = window.sample.info
    info.lastPlan = info.plan
    info.plan = { turnId: 'next', steps: [{ step: '新任务', status: 'pending' }] }
    info.adoptedProposal = info.proposal
    info.proposal = { text: '新版本', revision: 'c'.repeat(64), truncated: false }
    Object.assign(window.props.thread, { proposalRevision: info.proposal.revision, planRevision: 2 })
  })
  await p.getByText('新任务', { exact: true }).waitFor()
  check(
    roles,
    [await states(), await p.locator('ol[aria-label=上次阶段] li p').textContent()],
    [[true, false, false, false], '复查'],
  )
  check(
    adopt,
    [
      await opened(p, '开工时的方案'),
      await opened(p, '最新方案'),
      await p.locator('details').filter({ hasText: '开工时的方案' }).count(),
    ],
    [false, false, 1],
  )
  await p.evaluate(() => {
    window.sample.delay = true
    window.sample.aborted = false
    window.props.thread.proposalPending = true
  })
  await p.waitForFunction(() => !!window.finishRead)
  check(
    pending,
    [
      await reads(p),
      await button(p, '刷新').isDisabled(),
      await p.getByText('Codex 正在整理新方案…').isVisible(),
    ],
    [['plan', 'plan', 'goal', 'plan', 'plan', 'plan'], true, true],
  )
  await p.evaluate(() => {
    const info = window.sample.info
    info.proposal = { text: '已完成新方案', revision: 'd'.repeat(64), truncated: false }
    Object.assign(window.props.thread, { proposalRevision: info.proposal.revision, proposalPending: false })
  })
  await button(p, '创建目标').waitFor()
  await p.evaluate(() => {
    window.sample.info.proposal.text = '先前返回'
    window.finishRead()
  })
  await p.locator('summary').filter({ hasText: '最新方案' }).click()
  await p.getByText('已完成新方案', { exact: true }).waitFor()
  check(
    revision,
    [
      await p.evaluate(() => [window.sample.aborted, window.sample.reads.length, window.sample.changes]),
      await p.getByText('先前返回').count(),
      await p.getByText('已完成新方案', { exact: true }).isVisible(),
    ],
    [[true, 7, []], 0, true],
  )
}
export async function same(p, detail) {
  const id = 'W19-645'
  check(
    id,
    [await detail.evaluate((el) => el.open), await detail.locator('summary').innerText(), await reads(p)],
    [false, '最新方案', ['goal', 'plan', 'plan']],
  )
}
export async function scroll(p, body, initial) {
  const id = 'W19-055'
  check(
    id,
    [initial > 0, await body.evaluate((el) => el.scrollTop), await focused(p), await reads(p)],
    [true, initial, true, ['goal', 'plan', 'plan', 'plan', 'goal']],
  )
}
export async function busy(p) {
  const id = 'W19-050'
  check(
    id,
    [await button(p, '刷新').isDisabled(), await p.getByText('正在处理…', { exact: true }).count()],
    [true, 1],
  )
}
export async function quiet(p) {
  const id = 'W19-050'
  check(
    id,
    [await button(p, '刷新').isEnabled(), await p.getByText('正在处理…', { exact: true }).count()],
    [true, 0],
  )
}
export async function failure(p, error) {
  const id = 'W19-050'
  check(
    id,
    [await error.isVisible(), await error.innerText(), await p.locator('dd').count()],
    [true, '模拟故障', 0],
  )
}
