// One open browser, one login and a complete process replacement.
import assert from 'node:assert/strict'
import { EventEmitter, once } from 'node:events'
import {
  api,
  origin,
  narrow,
  button,
  check,
  pair,
  fixture,
  recordFailureCounts,
} from './registry_fixture.mjs'
import { reader, signal, exact, selectActive } from './plan_fixture.mjs'

async function run(page, writes, activate) {
  const events = new EventEmitter()
  const channels = []
  const stream = origin.replace('https:', 'wss:') + '/api/v2/events'
  page.on('websocket', (socket) => {
    if (socket.url() !== stream) return
    const seen = new Set()
    channels.push({ socket, seen })
    socket.on('framereceived', ({ payload }) => {
      const frame = JSON.parse(payload)
      if (frame.schemaVersion !== 2 || frame.type !== 'targets.changed') return
      for (const [id, item] of Object.entries(frame.targets)) {
        if (item.epoch) {
          seen.add(item.epoch)
          events.emit('changed', id, item.epoch, socket)
        }
      }
    })
  })
  const { plan, target, raw, header, read, deviceId, epoch, h088, path } = await selectActive(page, activate)
  const before = await read('plan', () => activate(header))
  assert.ok(!before.plan && !before.lastPlan)
  const first = await read('plan', () => signal('confirmed'))
  assert.deepEqual(first.plan.steps, [
    { step: 'confirmed first', status: 'completed' },
    { step: 'confirmed second', status: 'inProgress' },
  ])
  await exact(plan, '当前阶段 2').waitFor()
  const meter = plan.getByRole('progressbar', { name: '已完成阶段', exact: true })
  check(
    'INT.restart.before',
    first.thread.attached &&
      first.thread.activeTurnId === first.plan.turnId &&
      first.planConfirmedAt > 0 &&
      !first.planIssue &&
      channels.length === 1 &&
      channels[0].seen.has(epoch) &&
      (await meter.evaluate((el) => el.max === 2 && el.value === 1)) &&
      (await exact(plan.locator('li[aria-current=step]'), '阶段 2').isVisible()),
    '首轮真实清单与当前代次一致，进度一半，第二步进行中。',
  )
  await activate(button(plan, '关闭工作计划'))
  await plan.waitFor({ state: 'detached' })
  const original = channels[0].socket
  const fresh = new EventEmitter()
  events.on('changed', (id, next, current) => {
    if (id === target && next && next !== epoch && current !== original) fresh.emit('online', next)
  })
  const [[newEpoch]] = await Promise.all([
    once(fresh, 'online', { signal: AbortSignal.timeout(18000) }),
    signal('restart'),
  ])
  check(
    'INT.restart.socket',
    original.isClosed() && !!newEpoch && channels.at(-1).seen.has(newEpoch),
    '原工作台通道关闭，同页重新收到目标的新代次。',
  )
  const session = await page.evaluate(async (url) => (await fetch(url)).json(), api + 'auth/session')
  check(
    'INT.restart.identity',
    session.authenticated &&
      session.deviceId === deviceId &&
      writes.filter((u) => u === api + 'auth/login').length === 1,
    '同一页、同一设备，未重新登录。',
  )
  const row = page.locator('.thread-entry').filter({ has: exact(page, 'alpha current') })
  const back = button(page, '返回会话列表')
  const resume = button(page, '恢复会话')
  let step = 0
  try {
    if (narrow) {
      // A narrow chat can remain selected after reattachment. Wait for the
      // history action or the actual list before choosing the navigation path.
      const visible = (locator) => locator.filter({ visible: true })
      await visible(resume).or(visible(row)).first().waitFor()
      step = 1
      if (await resume.isVisible()) {
        await activate(back)
        step = 2
        await row.waitFor()
        check(
          'INT.restart.return',
          !(await back.isVisible()),
          '触摸视口先从聊天返回列表，再核对同一条历史会话。',
        )
      }
    }
    step = 3
    assert.equal(await row.getAttribute('data-thread-id'), raw)
    step = 4
    await activate(row.locator('.thread-row'))
    step = 5
    await resume.waitFor()
  } catch (error) {
    recordFailureCounts({
      step,
      rows: await row.count(),
      listed: Number(await row.isVisible()),
      back: Number(await back.isVisible()),
      header: Number(await header.isVisible()),
      resume: Number(await resume.isVisible()),
      dialogs: await page.getByRole('dialog').count(),
    })
    throw error
  }
  const [reply] = await Promise.all([
    page.waitForResponse((r) => r.url() === h088 + 'plan' && r.request().method() === 'GET'),
    activate(header),
  ])
  const observed = await reply.json()
  assert.ok(
    reply.ok() && !reply.headers()['x-rc-stub'] && reply.request().headers()['x-rc-device'] === deviceId,
  )
  assert.ok(
    observed.epoch === newEpoch &&
      observed.targetId === target &&
      observed.threadId === raw &&
      observed.thread.id === raw,
  )
  assert.deepEqual(observed.lastPlan, first.plan)
  assert.equal(observed.lastPlanConfirmedAt, first.planConfirmedAt)
  const list = plan.locator('ol[aria-label="上次阶段"]')
  await list.waitFor()
  await exact(plan, '上次进行到阶段 2').waitFor()
  const previous = plan.getByRole('progressbar', { name: '上次已完成阶段', exact: true })
  check(
    'W19-115.restart',
    !observed.thread.attached &&
      !observed.plan &&
      !observed.planConfirmedAt &&
      !observed.proposal &&
      !observed.planIssue &&
      !observed.thread.planReportId &&
      (await list.evaluate((el) => el.closest('details').open)) &&
      (await previous.evaluate((el) => el.max === 2 && el.value === 1)) &&
      (await list.locator('li').count()) === 2 &&
      (await plan.locator('progress').count()) === 1 &&
      (await plan.locator('.history-time').isVisible()) &&
      (await plan
        .locator('.history-time')
        .evaluate(
          (el, ms) => el.textContent.trim().endsWith(new Date(ms).toLocaleString('zh-CN', { hour12: false })),
          first.planConfirmedAt,
        )) &&
      (await exact(list.locator('li[value="1"]'), 'confirmed first').isVisible()) &&
      (await exact(list.locator('li[value="1"]'), '已完成').isVisible()) &&
      (await exact(list.locator('li[value="2"]'), 'confirmed second').isVisible()) &&
      (await exact(list.locator('li[value="2"]'), '上次进行中').isVisible()),
    '服务重启后仍保留原始清单、编号、确认时间与上次进度。',
  )
  check(
    'INT.restart.checked',
    !(await plan.locator('.plan-controls,[aria-current=step]').count()) &&
      (await resume.isEnabled()) &&
      (await button(plan, '刷新').isEnabled()) &&
      (await button(plan, '关闭工作计划').isEnabled()) &&
      !(await plan.getByRole('button', { name: /创建|讨论|更新计划|生成计划|任务目标|开启 Plan/ }).count()) &&
      !writes.some((u) => u.startsWith(path + '/') && !u.startsWith(path + '/reading?')),
    '仅历史查看，无自动恢复和任务写入。',
  )
}
await pair(() => fixture(narrow, run, reader.permit))
