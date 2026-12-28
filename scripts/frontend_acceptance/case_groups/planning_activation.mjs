import { check, cancellation } from './check.mjs'

export async function open(p, group, key, section, panel, reads, writes, life, historical) {
  if (section === 'children') return
  const ids = {
    全部操作: { Enter: { plan: 'W19-679', goal: 'W19-680' }, Space: { plan: 'W19-682', goal: 'W19-683' } },
    常用操作: { Enter: { plan: 'W19-685', goal: 'W19-686' }, Space: { plan: 'W19-688', goal: 'W19-689' } },
  }
  const id = ids[group][key][section]
  check(
    id,
    [
      await p.evaluate(() => window.activation),
      reads,
      await panel.locator('.task-title h2').innerText(),
      await p.locator('.session-menu-scrim[inert][aria-hidden=true]').count(),
      writes,
      life,
    ],
    [
      [
        ['keydown', key, true],
        ['click', 0, true],
      ],
      [['GET', '?section=' + section]],
      section === 'plan' ? '工作计划' : '任务目标',
      1,
      [],
      [],
    ],
  )
  if (historical) {
    check(
      id,
      [
        await panel.getByRole('button', { name: /更新计划|生成计划|创建或执行|创建目标|继续讨论/ }).count(),
        await panel.getByText(/历史 · 上次确认/).count(),
      ],
      [0, 1],
    )
  }
}
export async function pending(ctx, touch, submitted, request) {
  const id = touch ? (submitted ? 'W19-766' : 'W19-765') : submitted ? 'W19-764' : 'W19-763'
  const { page: p, input, commandWrites, commandRecords } = ctx
  const status = submitted
    ? commandRecords.find((r) => r.operationId === request.postDataJSON().operationId)?.state
    : request.failure().errorText
  check(
    id,
    [
      request.method(),
      status,
      commandWrites.map((w) => w.action),
      await input.inputValue(),
      await p.locator('.plan-window').isVisible(),
      ctx.goals,
      ctx.settingsWrites,
    ],
    [
      submitted ? 'POST' : 'GET',
      submitted ? 'confirmed' : cancellation(p),
      submitted ? ['message'] : [],
      '计划外的草稿',
      true,
      [],
      [],
    ],
  )
}
