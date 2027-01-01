// Keep the original FE8 counterexample intact. Use the same synthetic peer for both services.
import { touchDrag } from '../../frontend/tests/workspace/touch.mjs'
import { narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, exact, selectActive } from './plan_fixture.mjs'

async function run(page, writes, activate) {
  const { plan, header, h088, requests, read, transcript, path, deviceId } = await selectActive(
    page,
    activate,
  )
  const reads = () => requests.filter((q) => q.url() === h088 + 'plan').length
  const noWrite = () => !writes.some((u) => u.startsWith(path + '/') && !u.startsWith(path + '/reading?'))
  const controls = plan.locator('.plan-controls')
  const resume = button(page, '恢复会话')
  const previous = plan.getByRole('progressbar', { name: '上次已完成阶段', exact: true })
  const liveOnly = plan.locator('[aria-current=step],progress[aria-label="已完成阶段"],.plan-controls')
  await signal('stages')
  await exact(transcript, 'alpha paired message ready').waitFor()
  const fresh = await read('plan', () => activate(header))
  await exact(plan, '全部阶段').waitFor()
  check(
    'W19-053.attached',
    fresh.thread.attached && fresh.plan?.steps.length === 2 && (await controls.isVisible()),
    '已接入会话展示合成上游的当前清单和操作区',
  )
  const releaseAt = requests.length
  await signal('release')
  await resume.waitFor({ timeout: 18000 })
  // The catalog may omit the row between the active and history pages, closing the window.
  await page.waitForFunction(() => {
    const view = document.querySelector('.plan-window')
    return !view || (!view.querySelector('.plan-controls') && view.textContent.includes('上次阶段'))
  })
  const retained = !!(await plan.count())
  check(
    retained ? 'W19-053.history' : 'W19-053.release',
    !(await liveOnly.count()) &&
      (await resume.isEnabled()) &&
      (retained ? await previous.isVisible() : await header.isEnabled()) &&
      noWrite(),
    '解除接入后仅允许上次进度或关闭旧窗，保留明确恢复入口',
  )
  if (retained) {
    const q = requests.slice(releaseAt).findLast((req) => req.url() === h088 + 'plan')
    const response = await q.response()
    const history = await response.json()
    check(
      'W19-053.history.read',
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
        history.lastPlan?.turnId === fresh.plan.turnId &&
        (await button(plan, '刷新').isEnabled()),
      '原窗留存时自动重读同设备同代次历史，保留刷新入口',
    )
    await activate(button(plan, '关闭工作计划'))
    await plan.waitFor({ state: 'detached' })
  }
  const before = reads()
  const cold = await read('plan', () => activate(header))
  await previous.waitFor()
  const group = plan.locator('.plan-steps > details')
  const toggle = group.locator(':scope > summary')
  const rows = group.locator('li')
  const excerpt = plan.locator('details.plan-excerpt')
  check(
    'W19-115',
    reads() === before + 1 &&
      !cold.thread.attached &&
      !cold.plan &&
      !cold.proposal &&
      cold.lastPlan?.turnId === fresh.plan.turnId &&
      cold.lastPlanConfirmedAt === fresh.planConfirmedAt &&
      cold.lastPlanConfirmedAt > 0 &&
      (await group.evaluate((el) => el.open)) &&
      (await excerpt.evaluate((el) => !el.open)) &&
      (await exact(plan, '上次进行到阶段 2').isVisible()) &&
      (await exact(toggle, '上次阶段').isVisible()) &&
      (await previous.evaluate((el) => el.value === 1 && el.max === 2)) &&
      (await rows.count()) === 2 &&
      (await exact(rows.last(), 'retain checked history').isVisible()) &&
      (await exact(rows.first(), 'never treat this as active').isVisible()) &&
      (await exact(rows.last(), '已完成').isVisible()) &&
      (await exact(rows.first(), '上次进行中').isVisible()) &&
      !(await liveOnly.count()) &&
      !(await plan.getByRole('button', { name: /创建|讨论|更新计划|生成计划|任务目标|开启 Plan/ }).count()) &&
      (await button(plan, '刷新').isEnabled()) &&
      (await button(plan, '关闭工作计划').isEnabled()) &&
      (await resume.isEnabled()) &&
      noWrite(),
    '历史清单默认展开，摘要单行折叠，显示同一轮次上次确认的两项和历史进度，没有当前阶段或写入口',
  )
  await activate(toggle)
  await rows.first().waitFor({ state: 'hidden' })
  await activate(toggle)
  await rows.first().waitFor()
  if (narrow) {
    const gesture = await touchDrag(page)
    const note = plan.locator('.progress-body p[role=status]').first()
    await note.scrollIntoViewIfNeeded()
    await gesture(note, 76, 195)
    await plan.waitFor({ state: 'detached' })
  }
  check(
    narrow ? 'W19-489' : 'W19-488',
    (await resume.isVisible()) &&
      !(await page.getByRole('dialog', { name: '会话管理' }).count()) &&
      reads() === before + 1 &&
      noWrite(),
    '收放历史清单没有额外读取，保留恢复入口' + (narrow ? '，右滑返回聊天' : ''),
  )
  if (narrow) {
    await read('plan', () => activate(header))
    await previous.waitFor()
  }
  const live = await read('plan', () => signal('return'))
  await controls.waitFor()
  await resume.waitFor({ state: 'detached', timeout: 18000 })
  check(
    'W19-054',
    live.thread.attached && !live.plan && (await controls.isVisible()) && noWrite(),
    '合成对端重新接入后自动读取当前分区并恢复操作区，没有浏览器恢复或任务写入',
  )
}
await pair(() => fixture(narrow, run, reader.permit))
