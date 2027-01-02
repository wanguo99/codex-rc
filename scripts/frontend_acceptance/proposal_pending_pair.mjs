import { touchDrag } from '../../frontend/tests/workspace/touch.mjs'
import { button, field, narrow, check } from './registry_fixture.mjs'
import { task, python, dialog, details, ids, exact, scope } from './task_fixture_pair.mjs'

await task(async (page, activate) => {
  const view = dialog(page, '工作计划')
  const header = button(page.locator('.chat-header'), '工作计划')
  const draft = '合成查看计划草稿'
  const input = field(page, '会话消息输入')
  await input.fill(draft)
  if (!python) {
    const current = await details(page, activate, header, 'plan')
    await exact(view, '还没有方案').waitFor()
    check(
      'FE8.Rust.pending',
      !current.proposalPending &&
        !current.proposal &&
        !(await button(page, '方案整理中').count()) &&
        !(await button(page, '查看计划').count()),
      'Rust 未提供方案，不虚构查看计划或整理中入口',
    )
    return
  }
  const drag = narrow ? await touchDrag(page) : null
  const open = button(page, '查看计划')
  const first = await details(page, activate, open, 'plan')
  const attached = first.thread.attached && first.thread.status === 'idle' && !!first.proposal?.revision
  if (narrow) {
    const title = exact(view, '合成方案验收目标')
    await title.scrollIntoViewIfNeeded()
    await drag(title, 70, 215)
    await view.waitFor({ state: 'detached' })
    check(
      'W19-007.touch',
      attached && !(await dialog(page, '会话管理').count()) && (await input.inputValue()) === draft,
      '手机从输入区查看已确认方案，向右划回聊天，没有打开会话菜单',
    )
    await details(page, activate, open, 'plan')
  }
  let projected = false
  await page.route(scope.path + '/control', async (route) => {
    const response = await route.fetch()
    const data = await response.json()
    if (
      response.ok() &&
      data.thread.proposalPending &&
      data.thread.activeTurnId === 'pending-turn' &&
      data.thread.status === 'active'
    ) {
      projected = true
      data.thread.status = 'idle'
      data.thread.activeTurnId = null
    }
    await route.fulfill({ response, json: data })
  })
  await details(page, activate, button(view, '创建目标'), 'goal')
  const target = dialog(page, '任务目标')
  await activate(button(target, '关闭任务目标'))
  await target.waitFor({ state: 'detached' })
  const pending = await details(page, activate, button(page, '方案整理中'), 'plan')
  const notice = exact(view, 'Codex 正在整理新方案…')
  await notice.waitFor()
  const locked = !(await button(view, '创建目标').count())
  await notice.scrollIntoViewIfNeeded()
  if (narrow) await drag(notice, 70, 215)
  else await activate(button(view, '关闭工作计划'))
  await view.waitFor({ state: 'detached' })
  check(
    narrow ? 'W19-008' : 'FE8.pending',
    pending.proposalPending === true &&
      pending.thread.proposalPending &&
      pending.thread.status === 'active' &&
      projected &&
      locked &&
      !ids.length &&
      !(await dialog(page, '会话管理').count()) &&
      (await input.inputValue()) === draft,
    '原生端活跃轮次包含未完成方案，仅在 H086 交付时将其投影为空闲。查看整理中提示禁止按旧方案创建目标，关闭后回到原聊天草稿',
  )
})
