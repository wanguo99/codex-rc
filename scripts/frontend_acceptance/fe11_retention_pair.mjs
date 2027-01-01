// Fresh browser contexts rule out page memory. Only the loopback peer supplies the steps.
import assert from 'node:assert/strict'
import { api, origin, password, login, narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, exact, dialog, selectActive } from './plan_fixture.mjs'

const expected = [
  { step: 'confirmed first', status: 'completed' },
  { step: 'confirmed second', status: 'inProgress' },
]
const epochs = new Set()
const devices = new Set()
let original

async function seed(page, writes, activate) {
  const { plan, header, read, deviceId } = await selectActive(page, activate)
  const before = await read('plan', () => activate(header))
  assert.ok(!before.plan && !before.lastPlan)
  original = await read('plan', () => signal('confirmed'))
  assert.deepEqual(original.plan.steps, expected)
  epochs.add(original.epoch)
  devices.add(deviceId)
  await exact(plan, '当前阶段 2').waitFor()
  const meter = plan.getByRole('progressbar', { name: '已完成阶段', exact: true })
  check(
    'FE11.retention.confirmed',
    original.thread.attached &&
      original.thread.activeTurnId === original.plan.turnId &&
      Number.isSafeInteger(original.planConfirmedAt) &&
      original.planConfirmedAt > 0 &&
      !original.planIssue &&
      (await meter.evaluate((el) => el.max === 2 && el.value === 1)) &&
      (await exact(plan.locator('li[aria-current=step]'), '阶段 2').isVisible()),
    '真实 H088 与合成原生事件同轮，两个阶段、一个完成、第二项高亮。',
  )
}

async function revisit(page, writes, activate, phase) {
  const initial = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  assert.ok(deviceId && !devices.has(deviceId))
  devices.add(deviceId)
  const targets = (await (await initial).json()).items
  assert.deepEqual(
    targets.map((t) => t.id),
    [original.targetId],
  )
  const base = api + 'targets/' + encodeURIComponent(original.targetId)
  const row = page.locator('.thread-entry').filter({ has: exact(page, 'alpha current') })
  const raw = await row.getAttribute('data-thread-id')
  assert.equal(raw, original.threadId)
  const path = reader.select(base, raw)
  const header = button(page.locator('.chat-header'), '工作计划')
  const resume = button(page, '恢复会话')
  await activate(row.locator('.thread-row'))
  await resume.waitFor()
  const [reply] = await Promise.all([page.waitForResponse(path + '/details?section=plan'), activate(header)])
  const data = await reply.json()
  const plan = dialog(page, '工作计划')
  const id = phase
  await button(plan, '刷新').waitFor()
  check(
    'FE11.retention.scope.' + id,
    reply.ok() &&
      !reply.headers()['x-rc-stub'] &&
      reply.request().method() === 'GET' &&
      reply.request().headers()['x-rc-device'] === deviceId &&
      data.targetId === original.targetId &&
      data.threadId === raw &&
      data.thread.id === raw &&
      !!data.epoch &&
      !epochs.has(data.epoch) &&
      !data.thread.attached &&
      !data.plan &&
      !data.planConfirmedAt &&
      !data.proposal &&
      !data.thread.planReportId &&
      !data.planIssue &&
      !(await plan.locator('.plan-controls,[aria-current=step]').count()) &&
      (await resume.isEnabled()) &&
      (await button(plan, '刷新').isEnabled()) &&
      (await button(plan, '关闭工作计划').isEnabled()) &&
      !(await plan.getByRole('button', { name: /创建|讨论|更新计划|生成计划|任务目标|开启 Plan/ }).count()) &&
      !writes.some((u) => u.startsWith(path + '/') && !u.startsWith(path + '/reading?')),
    '独立设备仅查看已卸载的同目标、同会话，H088 返回全新代次，无本轮计划、提交入口或恢复动作。',
  )
  epochs.add(data.epoch)
  const list = plan.locator('ol[aria-label="上次阶段"]')
  assert.deepEqual(data.lastPlan, original.plan)
  await exact(plan, '上次进行到阶段 2').waitFor()
  await list.waitFor()
  const previous = plan.getByRole('progressbar', { name: '上次已完成阶段', exact: true })
  check(
    'W19-115.' + id,
    data.lastPlanConfirmedAt > 0 &&
      data.lastPlanConfirmedAt === original.planConfirmedAt &&
      (await list.evaluate((el) => el.closest('details').open)) &&
      (await previous.evaluate((el) => el.max === 2 && el.value === 1)) &&
      (await plan.locator('progress').count()) === 1 &&
      (await plan.locator('.history-time').isVisible()) &&
      (await plan
        .locator('.history-time')
        .evaluate(
          (el, ms) => el.textContent.trim().endsWith(new Date(ms).toLocaleString('zh-CN', { hour12: false })),
          original.planConfirmedAt,
        )) &&
      (await list.locator('li').count()) === 2 &&
      (await exact(list.locator('li[value="1"]'), 'confirmed first').isVisible()) &&
      (await exact(list.locator('li[value="1"]'), '已完成').isVisible()) &&
      (await exact(list.locator('li[value="2"]'), 'confirmed second').isVisible()) &&
      (await exact(list.locator('li[value="2"]'), '上次进行中').isVisible()) &&
      !(await plan.locator('[aria-current=step]').count()),
    'H088 历史清单及确认时间与换代前相同。默认展开，上次进度 1/2，状态与原编号一致，无本轮进行项。',
  )
}
await pair(async () => {
  await fixture(narrow, seed, reader.permit)
  for (const phase of ['reconnect', 'restart']) {
    await signal(phase)
    await fixture(narrow, (page, writes, activate) => revisit(page, writes, activate, phase), reader.permit)
  }
  assert.equal(epochs.size, 3)
  assert.equal(devices.size, 3)
})
