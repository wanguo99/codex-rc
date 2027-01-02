// Hold only the first real H096 before it reaches the Python service. Never alter a request or response.
import assert from 'node:assert/strict'
import { api, button, check, fixture, mode, narrow, pair } from './registry_fixture.mjs'
import { exact, reader, selectActive, signal } from './plan_fixture.mjs'
const prompt = process.env.RC_FE13_PLAN_PROMPT
assert.ok(mode === 'python' && prompt)
let permitted
function permit(q) {
  if (reader.permit(q)) return true
  if (q !== permitted) return false
  permitted = undefined
  return true
}
async function run(page, writes, activate) {
  const { plan, read, header, base, path, control, requests, target, raw, deviceId, epoch } =
    await selectActive(page, activate)
  const messages = path + '/messages'
  const operations = base + '/operations?' + new URLSearchParams({ threadId: raw })
  const box = page.getByRole('checkbox', { name: 'Plan 模式' })
  const draft = page.getByLabel('会话消息输入', { exact: true })
  const retained = 'synthetic draft retained'
  await draft.fill(retained)
  await read('plan', () => activate(header))
  await signal('default')
  const request = plan.locator('button.plan-request')
  const ready = () => plan.locator('button.plan-request:enabled').waitFor({ timeout: 18000 })
  await ready()
  assert.equal(await request.innerText(), '生成计划')
  assert.ok(!(await box.isChecked()))
  const own = (response, method = 'GET') =>
    response.ok() &&
    !response.headers()['x-rc-stub'] &&
    response.request().method() === method &&
    response.request().headers()['x-rc-device'] === deviceId
  const same = (value) =>
    value.targetId === target &&
    value.epoch === epoch &&
    value.thread.id === raw &&
    value.thread.attached &&
    value.thread.status === 'idle' &&
    !value.thread.activeTurnId
  const held = Promise.withResolvers()
  await page.route(messages, async (route) => {
    if (await held.promise) await route.fallback()
    else await route.abort()
  })
  const start = requests.length
  let q, body, before, initial
  try {
    const [message] = await Promise.all([page.waitForRequest(messages), activate(request)])
    q = message
    body = q.postDataJSON()
    const prior = requests.slice(start, requests.indexOf(q))
    async function readBack(url) {
      const response = await prior.findLast((r) => r.url() === url).response()
      assert.ok(own(response))
      return response.json()
    }
    before = await readBack(control)
    initial = (await readBack(api + 'targets')).items.find((t) => t.id === target)
    const audit = await readBack(operations)
    check(
      'FE13.refusal.preflight',
      same(before) &&
        initial.manageable &&
        initial.connectionState === 'online' &&
        initial.configRevision &&
        audit.items.length === 0 &&
        !before.thread.needsAttention &&
        !before.thread.pendingCount &&
        !before.thread.pendingUncertain &&
        !before.thread.flags.length &&
        before.thread.collaborationMode === 'default' &&
        before.thread.modeRevision &&
        before.inputVersion &&
        q.method() === 'POST' &&
        q.headers()['x-rc-device'] === deviceId &&
        Object.keys(body).sort().join() === 'connectionEpoch,expectedTurnId,inputVersion,operationId,text' &&
        body.operationId &&
        body.connectionEpoch === epoch &&
        body.inputVersion === before.inputVersion &&
        body.expectedTurnId === null &&
        body.text === prompt &&
        (await request.isDisabled()) &&
        (await draft.inputValue()) === retained,
      '当前设备 H045、H067 和 H086 确认目标可管理、操作为空、会话空闲且处于普通模式。H096 待交付，核对输入版本、代次和完整提示词，保留草稿。',
    )
    const [changed] = await Promise.all([
      page.waitForResponse(async (r) => {
        if (!(r.url() === base + '/active-threads' || r.url().startsWith(base + '/threads?')) || !own(r))
          return false
        const data = await r.json()
        return (
          data.epoch === epoch &&
          data.threads.some(
            (t) => t.id === raw && t.collaborationMode === 'plan' && t.status === 'idle' && !t.activeTurnId,
          )
        )
      }),
      signal('plan'),
    ])
    check(
      'FE13.refusal.peer',
      own(changed) && !writes.includes(messages),
      'H096 尚未交付，合成对端已切入讨论模式，同目标目录实读到原会话的新模式。',
    )
    permitted = q
  } finally {
    if (!permitted) held.resolve(false)
  }
  // Only reads initiated after the H096 response belong to the post-submit recheck.
  let index = Infinity
  const mark = (response) => {
    if (response.request() === q) index = requests.length
  }
  page.on('response', mark)
  const next = (url) => page.waitForResponse((r) => r.url() === url && requests.indexOf(r.request()) >= index)
  const [post, updated, recent, targets] = await Promise.all([
    page.waitForResponse((r) => r.request() === q),
    next(control),
    next(operations),
    next(api + 'targets'),
    held.resolve(true),
  ])
  page.off('response', mark)
  const [receipt, after, history, catalog] = await Promise.all(
    [post, updated, recent, targets].map((r) => r.json()),
  )
  const error = exact(plan, '操作未执行。')
  await error.waitFor()
  await ready()
  const quiet = () =>
    !permitted &&
    writes.filter((u) => u === messages).length === 1 &&
    requests.filter((r) => r.url() === messages).length === 1 &&
    !writes.includes(path + '/settings')
  check(
    'W19-357.refused',
    own(post, 'POST') &&
      [updated, recent, targets].every((r) => own(r)) &&
      receipt.action === 'message' &&
      receipt.state === 'rejected' &&
      receipt.threadId === raw &&
      receipt.targetId === target &&
      receipt.operationId === body.operationId &&
      same(after) &&
      after.thread.collaborationMode === 'plan' &&
      after.thread.modeRevision &&
      after.thread.modeRevision !== before.thread.modeRevision &&
      after.inputVersion &&
      after.inputVersion !== before.inputVersion &&
      history.items.length === 1 &&
      history.items.some(
        (item) =>
          item.targetId === target &&
          item.threadId === raw &&
          item.action === 'message' &&
          item.operationId === body.operationId &&
          item.state === 'rejected',
      ) &&
      catalog.items.some(
        (item) =>
          item.id === target &&
          item.manageable &&
          item.connectionState === 'online' &&
          item.configRevision === initial.configRevision,
      ) &&
      (await box.isChecked()) &&
      (await error.isVisible()) &&
      (await request.isEnabled()) &&
      !(await exact(plan, '已发送，等待 Codex 回复').count()) &&
      !(await exact(plan, '已发送，等待 Codex 上报阶段清单。').count()) &&
      quiet() &&
      (await draft.inputValue()) === retained,
    '同一操作号被真实服务拒绝。收到回执后 H045、H067 和 H086 实读原目标、唯一拒绝记录、更新的输入版本与讨论模式。浮窗提示未执行并解除等待。',
  )
  await signal('default')
  await button(plan, '开启 Plan').waitFor()
  await ready()
  check(
    'W19-358.error',
    !(await box.isChecked()) &&
      (await error.isVisible()) &&
      quiet() &&
      (await draft.inputValue()) === retained,
    '对端切回普通模式，拒绝提示与未发送草稿保留。全程只有一次消息请求，没有自动重放或设置写入。',
  )
}
await pair(() => fixture(narrow, run, permit))
