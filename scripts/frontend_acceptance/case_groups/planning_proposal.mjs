import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const opened = (target) => target.evaluate((el) => el.parentElement.open)
const value = (p, t) => p.getByText(t, { exact: true })
const recipe = '请按阶段列出计划和验收条件，等我确认后再实施。'
export async function stale(p, emitted) {
  const invalid = 'W19-139',
    manual = 'W19-171'
  check(
    invalid,
    [
      await p.getByText(/方案版本待核对/).isVisible(),
      await button(p, '创建目标').count(),
      await button(p, '创建或执行').isEnabled(),
    ],
    [true, 0, true],
  )
  check(manual, (await emitted(p)).at(-1), ['goal', undefined])
}
export async function pending(p) {
  const id = 'W19-135'
  check(
    id,
    [
      await value(p, '上次方案').isVisible(),
      await value(p, '最新方案').count(),
      await value(p, 'Codex 正在整理新方案…').isVisible(),
      await button(p, '创建目标').count(),
    ],
    [true, 0, true, 0],
  )
}
export async function valid(p, proposal, patch, emitted) {
  const id = 'W19-134',
    short = 'W19-138',
    select = 'W19-141'
  check(
    id,
    [
      (await emitted(p)).at(-1),
      await button(p, '创建目标').isEnabled(),
      await value(p, '最新方案').isVisible(),
    ],
    [['goal', proposal], true, true],
  )
  const heading = p.getByRole('heading', { name: '检查方案' })
  await heading.waitFor()
  const selection = await heading.evaluate((el) => {
    const range = document.createRange()
    range.selectNodeContents(el)
    const s = getSelection()
    s.removeAllRanges()
    s.addRange(range)
    return [s.toString(), getComputedStyle(el.closest('details')).userSelect]
  })
  check(select, selection, ['检查方案', 'text'])
  await patch(p, { data: { proposal: { ...proposal, truncated: true } } })
  check(
    short,
    [
      await heading.isVisible(),
      await value(p, '方案内容已截断，无法据此创建目标。').isVisible(),
      await button(p, '创建目标').count(),
      await button(p, '创建或执行').isEnabled(),
    ],
    [true, true, 0, true],
  )
}
export async function initial(p, label, target) {
  if (!['最新方案', '上次方案', '开工时的方案'].includes(label)) return
  const id = 'W19-137'
  const present = await p.locator('ol[aria-label=本轮阶段]').count()
  check(id, [await opened(target), await target.isVisible()], [!present && label === '最新方案', true])
}
export async function toggle(p, label, key, target, open) {
  const cases = {
    最新方案: {
      click: ['W19-142', 'W19-143'],
      tap: ['W19-144', 'W19-145'],
      Enter: ['W19-146', 'W19-147'],
      Space: ['W19-148', 'W19-149'],
    },
    上次方案: {
      click: ['W19-150', 'W19-151'],
      tap: ['W19-152', 'W19-153'],
      Enter: ['W19-154', 'W19-155'],
      Space: ['W19-156', 'W19-157'],
    },
    开工时的方案: {
      click: ['W19-158', 'W19-159'],
      tap: ['W19-160', 'W19-161'],
      Enter: ['W19-162', 'W19-163'],
      Space: ['W19-164', 'W19-165'],
    },
  }
  if (!cases[label] || (label === '开工时的方案' && !(await p.locator('.plan-steps').count()))) return
  const id = cases[label][key][open ? 0 : 1]
  const heading = target.locator('..').locator('h2')
  if (open) await heading.waitFor()
  check(
    id,
    [await opened(target), await target.isVisible(), await heading.isVisible(), await heading.textContent()],
    [open, true, open, label === '开工时的方案' ? '已确认任务' : '检查方案'],
  )
}
export async function sample(p) {
  const id = 'W19-166'
  check(
    id,
    [
      await value(p, '还没有方案').isVisible(),
      await p.locator('.task-sample').innerText(),
      await button(p, '复制计划示例').isEnabled(),
      await p.locator('progress,details[open]').count(),
    ],
    [true, recipe, true, 0],
  )
  await p.evaluate(() => {
    const command = document.execCommand
    document.execCommand = (cmd) => {
      const el = document.activeElement
      window.copyData = [cmd, el.value.slice(el.selectionStart, el.selectionEnd), el.readOnly]
      return command(cmd)
    }
  })
}
export async function copied(p, emitted) {
  const id = 'W19-167'
  check(
    id,
    [
      await p.evaluate(() => window.copyData),
      await value(p, '已复制，请回到对话粘贴。').isVisible(),
      await p.locator('textarea[readonly]').count(),
      await emitted(p),
    ],
    [['copy', recipe, true], true, 0, []],
  )
}
export async function manual(goal, sections, commands, settings) {
  const id = 'W19-781'
  check(
    id,
    [
      sections,
      await button(goal, '创建目标').isEnabled(),
      await goal.getByLabel('目标内容').count(),
      commands,
      settings,
    ],
    [['plan', 'goal'], true, 0, [], []],
  )
  await button(goal, '创建目标').click()
  const field = goal.getByLabel('目标内容')
  check(
    id,
    [await field.inputValue(), await field.evaluate((el) => el.required), commands, settings],
    ['', true, [], []],
  )
  await button(goal, '取消').click()
}
export async function draft(goal, sections, proposal, commands, settings) {
  const id = 'W19-172'
  const field = goal.getByLabel('目标内容')
  await field.waitFor()
  check(
    id,
    [await field.inputValue(), await field.isEditable(), sections, commands, settings],
    [proposal.text, true, ['plan', 'goal', 'goal', 'plan', 'goal'], [], []],
  )
}
