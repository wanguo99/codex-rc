import { api, narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, rust, exact, selectActive } from './plan_fixture.mjs'
import { setTimeout as wait } from 'node:timers/promises'
const progress =
  '请按已确认的方案和实际进度调用 update_plan，每个阶段一项，按原顺序列出完整清单。已完成的保留并标为 completed，当前阶段为 in_progress，其余为 pending。保留 Goal，不重复执行。只核对进度，不启动开发。工具不可用时请说明并在对话中列出进度。'
const ids = new Set()
let expected
function permit(q) {
  if (reader.permit(q)) return true
  if (rust || !expected || q.url() !== expected.url || q.method() !== expected.method) return false
  const { operationId, connectionEpoch, ...body } = q.postDataJSON()
  if (!operationId || ids.has(operationId) || connectionEpoch !== expected.epoch) return false
  if (q.method() === 'POST') {
    const { text, inputVersion, expectedTurnId, ...more } = body
    if (text !== progress || !inputVersion || expectedTurnId || Object.keys(more).length) return false
  } else {
    const { collaborationMode, expectedModeRevision, ...more } = body
    if (collaborationMode !== 'plan' || !expectedModeRevision || Object.keys(more).length) return false
  }
  ids.add(operationId)
  expected = undefined
  return true
}
async function run(page, writes, activate) {
  const { plan, read, header, path, base, target, epoch, raw, deviceId, control, requests } =
    await selectActive(page, activate)
  const messages = path + '/messages',
    settings = path + '/settings'
  const request = plan.locator('button.plan-request')
  const box = page.getByRole('checkbox', { name: 'Plan 模式' })
  const draft = page.getByLabel('会话消息输入', { exact: true })
  await draft.fill('retained input')
  await read('plan', () => activate(header))
  const start = button(plan, '开启 Plan')
  await start.waitFor()
  await signal('default')
  if (rust) {
    const d = await read('plan', () => activate(button(plan, '刷新')))
    check(
      'FE8.no-mode',
      !d.thread.modeRevision && (await request.isDisabled()) && (await start.isDisabled()),
      'Rust 缺少修订，不具备触发原生目标冲突的条件',
    )
    return
  }
  let peer = false
  await page.route(control, async (route) => {
    if (peer && ids.size === 2 && route.request().method() === 'GET') {
      peer = false
      await signal('peer')
      await wait(250)
    }
    await route.fallback()
  })
  await page.route(messages, async (route) => {
    if (route.request().method() === 'POST' && expected?.url === messages) {
      await signal('conflict')
      await wait(250)
    }
    await route.fallback()
  })
  for (const index of [0, 1, 2]) {
    if (index === 1) {
      await signal('clear')
      await wait(500)
      peer = true
    }
    await plan.locator('button.plan-mode:enabled').waitFor({ timeout: 18000 })
    const url = index < 2 ? settings : messages
    expected = { url, epoch, method: index < 2 ? 'PATCH' : 'POST' }
    const n = requests.length
    const [r] = await Promise.all([page.waitForResponse(url), activate(index < 2 ? start : request)])
    const data = await r.json()
    const message = [
      '未切换模式，请核对是否有活跃目标或待处理的交互。',
      '模式已变化，请核对当前状态后再发消息。',
      '操作未执行。',
    ][index]
    const feedback = index === 2 ? exact(plan, message) : page.getByText(message, { exact: false }).first()
    await feedback.waitFor()
    await plan.locator('button.plan-mode:enabled').waitFor()
    const qs = requests.slice(n)
    const dispatched = qs.indexOf(r.request())
    const after = qs.slice(dispatched + 1)
    const checked = (url) =>
      after.some((q) => q.url() === url && q.headers()['x-rc-device'] === deviceId && q.method() === 'GET')
    const controlAfter = (await (await after.findLast((q) => q.url() === control).response()).json()).thread
    const controlBefore = (
      await (
        await qs
          .slice(0, dispatched)
          .findLast((q) => q.url() === control)
          .response()
      ).json()
    ).thread
    const receipt =
      r.ok() &&
      !expected &&
      ids.size === index + 1 &&
      r.request().headers()['x-rc-device'] === deviceId &&
      data.threadId === raw &&
      data.targetId === target &&
      data.operationId === r.request().postDataJSON().operationId &&
      data.action === (index === 2 ? 'message' : 'settings') &&
      qs.filter((q) => q.url() === url).length === 1
    const settled =
      controlBefore.id === raw &&
      controlBefore.collaborationMode === 'default' &&
      controlAfter.id === raw &&
      controlAfter.collaborationMode === (index === 2 ? 'plan' : 'default') &&
      checked(control) &&
      checked(base + '/operations?' + new URLSearchParams({ threadId: raw })) &&
      checked(api + 'targets') &&
      (await feedback.isVisible()) &&
      (await box.isChecked()) === (index === 2) &&
      (await draft.inputValue()) === 'retained input'
    if (index === 0) {
      check(
        'W19-334',
        receipt && settled && data.state === 'rejected' && (await start.isEnabled()),
        '原生目标仍活跃，模式设置回执拒绝，提示检查目标或交互，复核设备、操作和当前控制仍是普通模式，未自动重试',
      )
    } else if (index === 1) {
      check(
        'W19-335',
        receipt &&
          settled &&
          data.state === 'confirmed' &&
          !peer &&
          controlAfter.modeRevision !== controlBefore.modeRevision &&
          (await start.isEnabled()),
        '确认进入 Plan 后合成对端切回普通模式，提交后的真实回读与请求不同，提示发送前复核状态',
      )
    } else {
      check(
        'W19-357',
        receipt &&
          settled &&
          data.state === 'rejected' &&
          (await request.isEnabled()) &&
          !(await exact(plan, '已发送，等待 Codex 回复').count()),
        '进度预检通过后对端在 H096 分派前切换模式，旧输入被明确拒绝，浮窗显示未执行并允许核对后重新发起',
      )
    }
  }
  await signal('reset')
  await start.waitFor()
  await plan.locator('button.plan-request:enabled').waitFor()
  check(
    'W19-358.error',
    !(await box.isChecked()) &&
      (await exact(plan, '操作未执行。').isVisible()) &&
      writes.filter((u) => u === messages).length === 1 &&
      writes.filter((u) => u === settings).length === 2,
    '对端重新切回普通模式，浮窗保留未核对的错误，未重放旧请求',
  )
}
await pair(() => fixture(narrow, run, permit))
