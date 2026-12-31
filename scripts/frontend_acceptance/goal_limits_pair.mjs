import { button, field, check, api } from './registry_fixture.mjs'
import { details, dialog, exact, task, scope, ids, reads } from './task_fixture_pair.mjs'
import { signal } from './plan_fixture.mjs'
import { goalReads } from './goal_reads.mjs'

const scenario = process.env.RC_TASK_SCENARIO
const manual = scenario === 'manual'

await task(async (page, activate) => {
  const { path } = scope
  const panel = dialog(page, '工作计划')
  const view = dialog(page, '任务目标')
  const input = field(view, '目标内容')
  const start = button(view, '创建并开始')
  const pause = button(view, '仅创建目标')
  const draft = manual ? '合成手动开工前编辑' : '合成方案预览内编辑'
  const plan = await details(page, activate, button(page.locator('.chat-header'), '工作计划'), 'plan')
  const detail = await details(page, activate, button(panel, manual ? '创建或执行' : '创建目标'), 'goal')
  if (manual) await activate(button(view, '创建目标'))
  const initial = detail.thread
  const original = initial.proposalRevision
  check(
    'FE8.limits.initial',
    initial.attached &&
      initial.status === 'idle' &&
      initial.modeRevision &&
      initial.collaborationMode === 'default' &&
      !initial.pendingCount &&
      !initial.needsAttention &&
      detail.goal.creationModes &&
      !detail.goal.goal &&
      (manual
        ? !original
        : original &&
          original === plan.proposal.revision &&
          (await input.inputValue()) === plan.proposal.text),
    '已接入的空闲会话可选两种创建方式，手动编辑从空目标开始，方案预览核对完整版本和原文',
  )
  await input.fill(draft)
  const ready = async () => {
    await start.and(view.locator(':enabled')).waitFor()
    return (await pause.isEnabled()) && (await input.inputValue()) === draft && !ids.length
  }
  check('FE8.limits.enabled', await ready(), '编辑后两种操作都可用，尚未提交')
  const noWrite = async () => {
    await start.evaluate((el) => el.click())
    if (!manual) await pause.evaluate((el) => el.click())
    await view.locator('form').evaluate((el) => el.requestSubmit())
    return (
      (await start.isDisabled()) &&
      (await pause.isVisible()) &&
      (await pause.isDisabled()) === !manual &&
      (await input.isEditable()) &&
      (await input.inputValue()) === draft &&
      !ids.length &&
      reads.filter((r) => r.url() === path + '/details?section=goal').length === 1 &&
      reads.filter((r) => r.url().startsWith(path + '/transcript?')).every((r) => r.ok())
    )
  }
  async function limit(step, text, match) {
    const control = goalReads()
    await signal(step)
    await exact(view, text).waitFor({ timeout: 11000 })
    return (
      (await control.observed(
        (thread, operations, env) =>
          env.manageable &&
          !operations.length &&
          (step === 'revised' || thread.proposalRevision === original) &&
          match(thread),
      )) && (await noWrite())
    )
  }
  async function restore(step, prior = step) {
    const control = goalReads()
    await signal(step)
    check(
      'FE8.limits.restored.' + prior,
      (await ready()) &&
        (await control.observed(
          (thread, operations, env) =>
            env.manageable &&
            !operations.length &&
            thread.status === 'idle' &&
            !thread.activeTurnId &&
            !thread.pendingCount &&
            !thread.needsAttention &&
            thread.modeRevision &&
            thread.collaborationMode === 'default' &&
            thread.proposalRevision === original,
        )),
      '真实控制再确认空闲、无待办、模式和原方案，原编辑仍在且需另行确认',
    )
  }
  const partial = (thread) => !thread.modeRevision && thread.collaborationMode === 'default'
  if (scenario === 'permission') {
    // Keep the genuine control, operations and account. Deny only this
    // synthetic target's management flag in a separate, browser-only case.
    let denied = 0
    const deny = async (route) => {
      if (route.request().method() !== 'GET') return route.fallback()
      const response = await route.fetch({ maxRedirects: 0 })
      const data = await response.json()
      const row = data.items.find((item) => item.id === scope.target)
      if (response.ok() && row?.manageable && row.connectionState === 'online') {
        denied++
        row.manageable = false
      }
      await route.fulfill({ response, json: data })
    }
    const url = api + 'targets'
    const readOnly = () =>
      !ids.length && reads.filter((r) => r.url() === path + '/details?section=goal').length === 1
    await page.route(url, deny)
    try {
      const [reply] = await Promise.all([
        page.waitForResponse(
          async (r) =>
            r.url() === url &&
            r.ok() &&
            (await r.json()).items.some((t) => t.id === scope.target && t.manageable === false),
        ),
        signal('default'),
      ])
      await view.waitFor({ state: 'detached' })
      check(
        'W19-022.permission',
        denied > 0 &&
          reply.headers()['x-rc-stub'] !== 'true' &&
          !(await panel.count()) &&
          !(await input.count()) &&
          !(await page.evaluate(() => history.state?.codexRcOpenSession)) &&
          readOnly(),
        '浏览器读取的目标管理权撤下后，关闭任务窗口并清除定位，不提交或重读目标',
      )
    } finally {
      await page.unroute(url, deny)
    }
    await signal('default')
    check(
      'W19-022.afterSignal',
      !(await view.count()) && readOnly(),
      '后续模式通知不自动打开已撤下的目标窗口或提交旧稿',
    )
    return
  }
  const waiting = await limit(
    'request',
    manual ? '请先处理待交互请求。' : '请先处理会话中的待交互请求。',
    (thread) => thread.pendingCount === 1 && thread.needsAttention,
  )
  if (manual) {
    check('W19-242', waiting, '合成端发来待答问题，阻止手动开工，仍可选仅创建目标，未代答或写入')
  } else {
    check('W19-272', waiting, '合成端发来待答问题，阻止方案预览的两种创建方式，保留输入且无代答或写入')
  }
  await restore('settled')
  if (manual) {
    check(
      'W19-244',
      await limit('partial', '会话模式待核对，暂时只能创建暂停目标。', partial),
      '原生设置不完整，服务保留普通模式但不签发版本，手动仅可选暂停目标',
    )
    return restore('default', 'manual')
  }
  check(
    'W19-273',
    await limit(
      'busy',
      '请等当前轮结束再开始。',
      (thread) => thread.status === 'active' && thread.activeTurnId === 'synthetic-other',
    ),
    '另一端开始新轮次，预览的两种创建均禁用，旧输入不变，未中断或提交',
  )
  await restore('idle')
  check(
    'W19-271',
    await limit(
      'unknown',
      '当前模式待核对，暂时无法开始。',
      (thread) => !thread.collaborationMode && !thread.modeRevision,
    ),
    '服务收到不含协作模式的设置通知，模式与版本均待核，两种创建均禁用',
  )
  await restore('default', 'unknown')
  check(
    'W19-274',
    await limit('partial', '暂时无法开始，请核对会话状态和操作权限。', partial),
    '仍有目标管理权且模式名已知，控制失去可核对版本，预览保留并停用两种创建',
  )
  await restore('default', 'partial')
  check(
    'W19-270',
    await limit(
      'revised',
      '方案正在更新或已变化，请返回工作计划核对。',
      (thread) =>
        thread.status === 'idle' &&
        !thread.activeTurnId &&
        !thread.proposalPending &&
        thread.proposalRevision &&
        thread.proposalRevision !== original,
    ),
    '合成端发来另一份完整方案，当前控制版本变化，旧编辑须返回计划核对，两种创建均禁用',
  )
})
