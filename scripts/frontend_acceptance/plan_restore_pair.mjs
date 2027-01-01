// Both native updates are made by the synthetic peer. The browser does not
// POST resume, start a turn, or mark the pending history as current work.
import { touchDrag } from '../../frontend/tests/workspace/touch.mjs'
import { narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, rust, exact, selectActive } from './plan_fixture.mjs'
async function run(page, writes, activate) {
  const { plan, header, h088, requests, read, transcript, path, base, deviceId } = await selectActive(
    page,
    activate,
  )
  const details = () => requests.filter((q) => q.url() === h088 + 'plan').length
  await signal('stages')
  await exact(transcript, 'alpha paired message ready').waitFor()
  const fresh = await read('plan', () => activate(header))
  await exact(plan, rust ? '还没有方案' : '全部阶段').waitFor()
  const resume = button(page, '恢复会话')
  const controls = plan.locator('.plan-controls')
  const rows = plan.locator('.plan-steps li')
  const noWrite = () => !writes.some((u) => u.startsWith(path + '/') && !u.startsWith(path + '/reading?'))
  check(
    'FE8.beforeRelease',
    fresh.thread.attached &&
      (await controls.isVisible()) &&
      (rust ? !fresh.plan : fresh.plan.steps.length === 2),
    '同一会话在释放前可见操作区，核对原生阶段有无',
  )
  const marker = rust ? '暂无已保存的阶段记录。' : '上次阶段'
  const beforeRelease = requests.length
  // Reproduce an observed ordering deterministically on Rust. The real active
  // directory may have been served while the history request is still pending.
  // No response bodies are changed and no browser operation restores the row.
  const between = rust && process.env.FE8_RELEASE_BETWEEN === '1'
  if (between) {
    await page.route(
      (u) => u.href.startsWith(base + '/threads?'),
      async (route) => {
        if (route.request().method() !== 'GET') return route.abort()
        await signal('release')
        await new Promise((done) => setTimeout(done, 600))
        await route.fulfill({ response: await route.fetch({ maxRedirects: 0 }) })
      },
      { times: 1 },
    )
  } else await signal('release')
  await resume.waitFor({ timeout: between ? 30000 : 18000 })
  // If the active page briefly omits the selected ID, the workspace closes
  // the window. An uninterrupted same-ID transition may retain the window and
  // automatically re-read its history. A stale live pane must fail either way.
  await page.waitForFunction((marker) => {
    const view = document.querySelector('.plan-window')
    return !view || (!view.querySelector('.plan-controls') && view.textContent.includes(marker))
  }, marker)
  const retained = !!(await plan.count())
  if (retained) {
    const q = requests.slice(beforeRelease).findLast((q) => q.url() === h088 + 'plan')
    const response = await q.response()
    const history = await response.json()
    check(
      'W19-053.history',
      response.ok() &&
        !response.headers()['x-rc-stub'] &&
        q.method() === 'GET' &&
        q.headers()['x-rc-device'] === deviceId &&
        history.targetId === fresh.targetId &&
        history.epoch === fresh.epoch &&
        history.threadId === fresh.threadId &&
        history.thread.id === fresh.thread.id &&
        !history.thread.attached &&
        !history.plan &&
        !history.proposal &&
        (rust ? !history.lastPlan : history.lastPlan?.turnId === fresh.plan.turnId) &&
        (await exact(plan, marker).isVisible()) &&
        !(await controls.count()) &&
        !(await plan.locator('progress,[aria-current=step]').count()) &&
        !(await plan
          .getByRole('button', { name: /创建|讨论|更新计划|生成计划|任务目标|开启 Plan/ })
          .count()) &&
        (await button(plan, '刷新').isEnabled()) &&
        (await resume.isEnabled()) &&
        noWrite(),
      '原会话仍在授权目录，接入解除后原窗自动读取同代次历史，不残留当前阶段和写入口，保留刷新与明确恢复',
    )
    await activate(button(plan, '关闭工作计划'))
    await plan.waitFor({ state: 'detached' })
  } else {
    check(
      'W19-053.release',
      !between &&
        !(await controls.count()) &&
        !(await rows.count()) &&
        (await header.isEnabled()) &&
        (await resume.isEnabled()) &&
        noWrite(),
      '合成原生端卸载后，原浮窗关闭，旧阶段及操作区清除，保留历史计划与明确恢复入口',
    )
  }
  const n = details()
  const cold = await read('plan', () => activate(header))
  await exact(plan, marker).waitFor()
  const refresh = button(plan, '刷新')
  const close = button(plan, '关闭工作计划')
  const detailsEl = plan.locator('.plan-steps details')
  let safe =
    details() === n + 1 &&
    !cold.thread.attached &&
    !cold.plan &&
    !cold.proposal &&
    !(await controls.count()) &&
    !(await plan.getByRole('button', { name: /创建|讨论|更新计划|生成计划|任务目标|开启 Plan/ }).count()) &&
    (await resume.isEnabled()) &&
    (await refresh.isEnabled()) &&
    (await close.isEnabled())
  if (!rust) {
    const past = cold.lastPlan
    const folded = await detailsEl.evaluate((el) => !el.open)
    await activate(detailsEl.locator('summary'))
    await rows.first().waitFor()
    safe &&=
      folded &&
      past.turnId === fresh.plan.turnId &&
      cold.lastPlanConfirmedAt === fresh.planConfirmedAt &&
      cold.lastPlanConfirmedAt > 0 &&
      (await rows.count()) === 2 &&
      (await exact(rows.last(), 'retain checked history').isVisible()) &&
      (await exact(rows.first(), 'never treat this as active').isVisible()) &&
      (await exact(rows.last(), '已完成').isVisible()) &&
      (await exact(rows.first(), '上次进行中').isVisible()) &&
      !(await plan.locator('[aria-current=step],progress').count()) &&
      details() === n + 1
    check(
      'W19-115',
      safe,
      '未接入的历史阶段取回同轮次及确认时间，默认收起，展开后保留上次状态且不显示当前进度',
    )
  } else {
    safe &&= !cold.lastPlan && !(await rows.count())
    check('W19-116', safe, 'Rust 未保存阶段，显示无历史提示，保留刷新和关闭，移除全部讨论与写入口')
  }
  if (narrow) {
    const gesture = await touchDrag(page)
    const note = plan.locator('.progress-body p[role=status]').first()
    await note.scrollIntoViewIfNeeded()
    await gesture(note, 76, 195)
    await plan.waitFor({ state: 'detached' })
    safe &&=
      (await resume.isVisible()) &&
      !(await page.getByRole('dialog', { name: '会话管理' }).count()) &&
      details() === n + 1
  }
  const id = narrow ? 'W19-489' : 'W19-488'
  check(
    rust ? id + '.unavailable' : id,
    safe && noWrite(),
    (narrow ? '轻点标题栏计划并右扫返回聊天' : '点击标题栏计划') +
      '，只读 plan 分区，保留恢复入口，' +
      (rust ? 'Rust 无法提供已发布的旧清单' : '允许展开上次确认的原生清单'),
  )
  if (narrow) {
    await read('plan', () => activate(header))
    await exact(plan, marker).waitFor()
  }
  const before = details()
  const live = await read('plan', () => signal('return'))
  await controls.waitFor()
  await resume.waitFor({ state: 'detached', timeout: 18000 })
  check(
    'W19-054',
    live.thread.attached && details() > before && !live.plan && (await controls.isVisible()) && noWrite(),
    '保持历史计划打开，合成对端重新载入同会话后，自动读取当前分区并恢复操作区，无浏览器恢复或任务请求',
  )
}
await pair(() => fixture(narrow, run, reader.permit))
