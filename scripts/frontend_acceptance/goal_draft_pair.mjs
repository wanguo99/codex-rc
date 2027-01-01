import { button, field, check } from './registry_fixture.mjs'
import { task, python, details, dialog, exact, scope, ids } from './task_fixture_pair.mjs'

const scenario = process.env.RC_TASK_SCENARIO
await task(async (page, activate) => {
  const panel = dialog(page, '工作计划')
  const plan = await details(page, activate, button(page.locator('.chat-header'), '工作计划'), 'plan')
  if (!python) {
    await exact(panel, '还没有方案').waitFor()
    check(
      'FE8.Rust.no-draft',
      !plan.proposal && !(await button(panel, '创建目标').count()) && !ids.length,
      'Rust 不提供方案预览，未创建目标或触发编辑',
    )
    return
  }
  const view = dialog(page, '任务目标')
  const input = field(view, '目标内容')
  await details(page, activate, button(panel, '创建目标'), 'goal')
  await input.waitFor()
  const entry = button(view, '刷新')
  const read = () => details(page, activate, entry, 'goal')
  const draft = '合成修改后的方案'
  const saved = exact(view, '之前编辑的目标草稿')
  const { target, epoch, id, path } = scope
  const url = path + '/details?section=goal'
  const existing = exact(view, '合成已有目标')
  if (scenario === 'unchanged') {
    const original = await input.inputValue()
    const current = await read()
    await existing.waitFor()
    check(
      'W19-479',
      original === plan.proposal.text &&
        current.goal.goal.objective === '合成已有目标' &&
        !(await saved.count()) &&
        !(await input.count()) &&
        !ids.length,
      '预览未改动，重查已有目标后不保存重复草稿',
    )
    return
  }
  await input.fill(draft)
  async function failure(code) {
    let verified = false
    await page.route(
      url,
      async (route) => {
        const response = await route.fetch()
        const body = await response.json()
        verified = response.ok() && body.targetId === target && body.epoch === epoch && body.threadId === id
        const json =
          code === 200
            ? { ...body, threadId: 'other' }
            : { detail: '合成目标刷新失败', code: code === 503 ? 'TARGET_READ_UNAVAILABLE' : 'read_error' }
        await route.fulfill({ status: code, json })
      },
      { times: 1 },
    )
    const [res] = await Promise.all([page.waitForResponse(url), activate(entry)])
    await view.getByRole('alert').first().waitFor()
    check(
      'FE8.draft.failure.' + code,
      verified &&
        res.status() === code &&
        !(await input.count()) &&
        !(await saved.count()) &&
        !(await existing.count()) &&
        !ids.length,
      '浏览器对真实服务的成功读施加受控失败，目标、编辑和草稿暂不可见',
    )
  }
  if (scenario !== 'recovery') {
    const [code, tag] = { denied: [403, 'W19-475'], scope: [409, 'W19-476'], malformed: [200, 'W19-477'] }[
      scenario
    ]
    await failure(code)
    const fresh = await read()
    await button(view, '创建目标').waitFor()
    check(
      tag,
      !fresh.goal.goal && !(await saved.count()) && !(await input.count()) && !ids.length,
      '拒绝、范围冲突或错误会话编号后的成功刷新不恢复旧编辑',
    )
    return
  }
  for (const [code, tag] of [
    [429, 'W19-473'],
    [503, 'W19-474'],
  ]) {
    await failure(code)
    const fresh = await read()
    await input.waitFor()
    check(
      tag,
      !fresh.goal.goal &&
        (await input.inputValue()) === draft &&
        (await button(view, '仅创建目标').isEnabled()),
      '受控 ' + code + ' 后再次从当前服务端读回空目标，恢复未提交预览正文',
    )
  }
  check(
    'W19-472',
    (await input.inputValue()) === draft && !(await saved.count()) && !ids.length,
    '两种临时失败都只恢复当前编辑，不写入也不重复保存',
  )
  const conflict = await read()
  await saved.waitFor()
  check(
    'W19-275',
    conflict.goal.goal.objective === '合成已有目标' &&
      (await existing.isVisible()) &&
      !(await input.count()) &&
      !(await button(view, '创建并开始').count()),
    '合成原生端产生已有目标，退出预览，保留已改动的草稿供核对',
  )
  await failure(503)
  await read()
  await activate(saved)
  check(
    'W19-480',
    (await view.locator('details[open] .task-text').textContent()) === draft &&
      (await existing.isVisible()) &&
      !ids.length,
    '临时刷新失败后，成功重查可展开原冲突草稿，当前目标仍为原生端已有目标',
  )
  await failure(403)
  await read()
  await existing.waitFor()
  check(
    'W19-481',
    !(await saved.count()) && !(await input.count()) && !(await exact(view, draft).count()) && !ids.length,
    '拒绝读取后重新核对已有目标，不恢复旧冲突草稿',
  )
})
