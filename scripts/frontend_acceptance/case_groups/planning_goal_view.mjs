import { check } from './check.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const exact = (p, text) => p.getByText(text, { exact: true })
export async function toggle(p, label, key, target, open) {
  const raw = label === '查看方案原文'
  if (!raw && (label !== '开工时的方案' || (await p.locator('.plan-steps').count()))) return
  const map = raw
    ? {
        click: ['W19-177', 'W19-178'],
        tap: ['W19-179', 'W19-180'],
        Enter: ['W19-181', 'W19-182'],
        Space: ['W19-183', 'W19-184'],
      }
    : {
        click: ['W19-185', 'W19-186'],
        tap: ['W19-187', 'W19-188'],
        Enter: ['W19-189', 'W19-190'],
        Space: ['W19-191', 'W19-192'],
      }
  const id = map[key][open ? 0 : 1]
  const body = target.locator('..').locator(raw ? '.task-text' : 'h2')
  if (open) await body.waitFor()
  check(
    id,
    [
      await target.evaluate((el) => el.parentElement.open),
      await target.isVisible(),
      await body.isVisible(),
      await body.textContent(),
    ],
    [open, true, open, raw ? '## 检查方案' : '已确认任务'],
  )
}
export async function original(goal, proposal, input, draft, commands) {
  const id = 'W19-176',
    edit = 'W19-232'
  const field = goal.getByLabel('目标内容')
  await goal.locator('summary').filter({ hasText: '查看方案原文' }).click()
  check(
    id,
    [await goal.locator('details .task-text').textContent(), await field.inputValue()],
    [proposal.text, '不用于自动提交的修改'],
  )
  check(
    edit,
    [await field.evaluate((el) => el.rows), await field.isEditable(), await input.inputValue(), commands],
    [6, true, draft, []],
  )
}
export async function enter(p) {
  const id = 'W19-173'
  await p.locator('.plan-window').waitFor()
  check(
    id,
    [
      await p.evaluate(() => [window.sample.reads, window.sample.changes, window.props.section]),
      await p.locator('.task-title h2').innerText(),
    ],
    [[['goal', 'plan'], [], 'plan'], '工作计划'],
  )
}
export async function paused(p, calls) {
  const id = 'W19-200'
  check(
    id,
    [
      await p.locator('.task-status').innerText(),
      calls.map((r) => r.creationMode),
      await button(p, '恢复目标').isEnabled(),
    ],
    ['已暂停', ['paused'], true],
  )
}
export async function status(p, status, label) {
  const ids = {
    blocked: 'W19-201',
    complete: 'W19-202',
    usageLimited: 'W19-203',
    budgetLimited: 'W19-204',
    null: 'W19-205',
    future: 'W19-206',
  }
  const id = ids[status]
  check(
    id,
    [
      await p.locator('.task-status').innerText(),
      await p.locator('.task-card .task-text').innerText(),
      await p.getByRole('button', { name: /恢复目标|暂停目标/ }).count(),
    ],
    [label, '保持原目标', 0],
  )
}
export async function denied(p) {
  const id = 'W19-700'
  check(
    id,
    [
      await p.getByRole('alert').innerText(),
      await p.locator('dd,.task-status').count(),
      await p.evaluate(() => window.sample.reads.length),
    ],
    ['模拟故障', 0, 2],
  )
}
export async function corrected(p, hidden) {
  // The archive retains the old alert expectation. Run the reviewed correction for both kinds of retry.
  const id = 'W19-700'
  check(
    id,
    [
      await p.getByRole('alert').count(),
      await exact(p, '已重新核对').isVisible(),
      await p.locator('dd').first().innerText(),
      await p.evaluate(() => [document.hidden, window.sample.reads.length, window.props.thread.goalRevision]),
    ],
    [0, true, '57', [false, 3, hidden ? 2 : 3]],
  )
}
export async function empty(p) {
  const id = 'W19-194'
  check(
    id,
    [
      await p.getByText(/目标跨轮次生效/).isVisible(),
      await p.locator('.task-sample').innerText(),
      await button(p, '创建目标').isEnabled(),
      await p.locator('.task-status,dd').count(),
    ],
    [true, '修复手机登录页。在 320 像素宽的屏幕上，输入框和登录按钮都要完整可见。', true, 0],
  )
}
export async function execution(p, status) {
  const ids = { attention: 'W19-207', active: 'W19-208', idle: 'W19-209' }
  const labels = {
    attention: '会话正在等待你的处理。',
    active: '会话正在执行。可在工作计划中查看阶段进度。',
    idle: '当前会话空闲，尚未确认目标正在执行。',
  }
  const id = ids[status]
  check(
    id,
    [
      await p.locator('.task-card .task-status').innerText(),
      await p.locator('.task-card [role=status]').allTextContents(),
    ],
    ['已激活', [labels[status]]],
  )
}
export async function views(p, stage, initial) {
  const unavailable = 'W19-193',
    plan = 'W19-197',
    chars = 'W19-215',
    lines = 'W19-216',
    expand = 'W19-217',
    fold = 'W19-218',
    attached = 'W19-219',
    lost = 'W19-220',
    active = 'W19-221',
    paused = 'W19-222'
  const refresh = button(p, '刷新')
  await stage(p, {})
  await p.evaluate(() => (window.scenario.info.hasGoals = false))
  await refresh.click()
  check(
    unavailable,
    [
      await p.getByText(/当前后台暂时无法提供目标信息/).isVisible(),
      await button(p, '创建目标').count(),
      await refresh.isEnabled(),
    ],
    [true, 0, true],
  )
  await stage(p, { thread: { collaborationMode: 'plan' } })
  check(
    plan,
    [
      await p.getByText(/可从工作计划核对方案/).isVisible(),
      await button(p, '创建目标').count(),
      await button(p, '查看工作计划').isEnabled(),
    ],
    [true, 0, true],
  )
  for (const [id, objective] of [
    [chars, '目'.repeat(101)],
    [lines, '甲\n乙\n丙\n丁\n戊'],
  ]) {
    const raw = p.locator('.task-card .task-text')
    const toggle = button(p, '展开完整目标')
    await stage(p, { goal: { ...initial, objective: objective.slice(0, -1).trimEnd() } })
    check(id, [await raw.textContent(), await toggle.count()], [objective.slice(0, -1).trimEnd(), 0])
    await stage(p, { goal: { ...initial, objective } })
    check(
      id,
      [
        await toggle.getAttribute('aria-expanded'),
        await raw.evaluate((el) => el.classList.contains('clipped')),
        await raw.textContent(),
      ],
      ['false', true, objective],
    )
    await p.evaluate(() => {
      window.count = 0
      const source = window.props.adapter.readSessionDetails
      window.props.adapter.readSessionDetails = (...args) => {
        window.count++
        return source(...args)
      }
    })
    await toggle.click()
    const collapse = button(p, '收起目标')
    check(
      expand,
      [
        await collapse.getAttribute('aria-expanded'),
        await raw.evaluate((el) => el.classList.contains('clipped')),
        await raw.textContent(),
        await p.evaluate(() => window.count),
      ],
      ['true', false, objective, 0],
    )
    await collapse.click()
    check(
      fold,
      [
        await toggle.getAttribute('aria-expanded'),
        await raw.evaluate((el) => el.classList.contains('clipped')),
        await p.evaluate(() => window.count),
      ],
      ['false', true, 0],
    )
  }
  const source = '附件中的验收目标'.repeat(20)
  await stage(p, {
    thread: { canSend: true },
    goal: { ...initial, objective: source, attachment: 'file', tokensUsed: 123 },
  })
  await button(p, '展开完整目标').click()
  check(
    attached,
    [
      await exact(p, '预期结果 · 附件全文').isVisible(),
      await p.locator('.task-card .task-text').textContent(),
      await p.locator('dd').first().innerText(),
    ],
    [true, source, '123'],
  )
  await button(p, '重新制定目标').click()
  check(attached, await p.getByLabel('目标内容').inputValue(), source)
  for (const status of ['active', 'paused']) {
    await stage(p, { goal: { ...initial, objective: '不应显示的引用', attachment: 'unavailable', status } })
    const id = status === 'active' ? active : paused
    check(
      lost,
      [
        await p.getByText(/目标附件暂时无法读取/).isVisible(),
        await p.getByText(/不应显示的引用/).count(),
        await p.locator('.task-card .task-text').count(),
      ],
      [true, 0, 0],
    )
    check(
      id,
      await p
        .getByRole('button', { name: /^(暂停目标|清除目标|编辑目标|恢复目标|重新制定目标)$/ })
        .allTextContents(),
      status === 'active' ? ['暂停目标', '清除目标'] : ['清除目标'],
    )
  }
}
