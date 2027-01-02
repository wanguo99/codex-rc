// Hold exactly the validated same-session receipt. The native turn ends while
// the browser still shows "sending", before it receives the real HTTP result.
import { narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, rust as rustService, exact, selectActive } from './plan_fixture.mjs'
import { setTimeout as wait } from 'node:timers/promises'
import assert from 'node:assert/strict'
const running = process.env.FE8_START_ACTIVE === '1'
// Explicit diagnostics on bundles known to lock after this ordering.
// The default is always the strict post-fix assertion.
const previous = process.env.FE8_OBSERVE_EARLY_WAIT === '1'
const oldPrompt =
  '请按已确认的方案和实际进度调用 update_plan，每个阶段一项，按原顺序列出完整清单。已完成的保留并标为 completed，当前阶段为 in_progress，其余为 pending。保留 Goal，不重复执行。' +
  (running ? '从当前进度继续，每完成一个阶段就更新完整清单。' : '只核对进度，不启动开发。') +
  '工具不可用时请说明并在对话中列出进度。'
const turn = running ? 'synthetic-turn' : 'clarification-1'
async function run(page, writes, activate, currentPrompt) {
  const promptText = currentPrompt || oldPrompt
  const rust = rustService && !currentPrompt
  const { plan, read, header, path, base, raw, epoch, deviceId, control, requests, transcript } =
    await selectActive(page, activate)
  const messages = path + '/messages'
  const request = plan.locator('button.plan-request')
  const draft = page.getByLabel('会话消息输入', { exact: true })
  const prompt = 'unsent draft for early completion'
  await draft.fill(prompt)
  await signal('default')
  const first = await read('plan', () => activate(header))
  await exact(plan, '还没有方案').waitFor()
  const hint = exact(plan, currentPrompt ? '已发送，等待 Codex 上报阶段清单。' : '已发送，等待 Codex 回复')
  const count = () => requests.filter((q) => q.url() === messages).length
  if (rust) {
    const done = await read('plan', () => activate(button(plan, '刷新')))
    check(
      'FE8.early.unavailable',
      !first.thread.modeRevision &&
        !done.thread.modeRevision &&
        (await request.isDisabled()) &&
        !(await hint.isVisible()) &&
        !count() &&
        (await draft.inputValue()) === prompt,
      'Rust 目录缺少模式修订，明确刷新也不开放计划请求，未提交消息',
    )
    return
  }
  await plan.locator('button.plan-request:enabled').waitFor()
  const ready = Promise.withResolvers(),
    release = Promise.withResolvers()
  await page.route(
    messages,
    async (route) => {
      const q = route.request(),
        { connectionEpoch, operationId, text, inputVersion, expectedTurnId, ...extra } = q.postDataJSON()
      assert.ok(
        q.method() === 'POST' &&
          q.headers()['x-rc-device'] === deviceId &&
          connectionEpoch === epoch &&
          operationId &&
          text === promptText &&
          inputVersion &&
          (expectedTurnId ?? null) === (running ? turn : null) &&
          !Object.keys(extra).length,
      )
      const response = await route.fetch({ maxRedirects: 0 })
      ready.resolve({ receipt: await response.json(), operationId })
      await release.promise
      await route.fulfill({ response })
    },
    { times: 1 },
  )
  const active = running
    ? null
    : page.waitForResponse(
        async (r) => {
          if (!r.ok() || !(r.url() === base + '/active-threads' || r.url().startsWith(base + '/threads?')))
            return false
          try {
            return (await r.json()).threads.some(
              (t) =>
                t.id === raw &&
                t.status === 'active' &&
                t.activeTurnId === turn &&
                t.collaborationMode === 'default',
            )
          } catch {
            return false
          }
        },
        { timeout: 18000 },
      )
  active?.catch(() => undefined)
  const [pre] = await Promise.all([page.waitForResponse(control), activate(request)])
  const before = (await pre.json()).thread
  const { receipt, operationId } = await Promise.race([ready.promise, wait(12000, null, { ref: false })])
  await active
  const rereads = []
  if (currentPrompt)
    page.on('response', (r) => {
      if (r.url() === path + '/details?section=plan' && r.request().method() === 'GET') rereads.push(r)
    })
  const [catalog] = await Promise.all([
    page.waitForResponse(
      async (r) => {
        if (!r.ok() || !(r.url() === base + '/active-threads' || r.url().startsWith(base + '/threads?')))
          return false
        try {
          return (await r.json()).threads.some(
            (t) =>
              t.id === raw &&
              t.status === 'idle' &&
              !t.activeTurnId &&
              t.collaborationMode === 'default' &&
              t.planRevision === before.planRevision,
          )
        } catch {
          return false
        }
      },
      { timeout: 18000 },
    ),
    signal('clarification'),
  ])
  await exact(transcript, 'please clarify clarification').waitFor()
  check(
    'FE8.early.before',
    (first.thread.activeTurnId ?? null) === (running ? turn : null) &&
      before.id === raw &&
      (before.activeTurnId ?? null) === (running ? turn : null) &&
      before.collaborationMode === 'default' &&
      catalog.ok() &&
      receipt.state === 'confirmed' &&
      receipt.action === 'message' &&
      receipt.operationId === operationId &&
      (await request.isDisabled()) &&
      (await exact(plan, '正在发送计划请求').isVisible()) &&
      count() === 1,
    (running ? '原轮追加一次' : '新轮发起一次') +
      '，实际提交已确认。浏览器仍在等待回执时，先收到澄清正文和当前轮已结束的同修订目录',
  )
  const [delivered, post] = await Promise.all([
    page.waitForResponse(messages),
    page.waitForResponse(control),
    release.resolve(),
  ])
  const after = (await post.json()).thread
  await wait(800)
  const prior = await pre.json(),
    latest = await post.json()
  const acknowledged =
    delivered.ok() &&
    post.ok() &&
    after.id === raw &&
    after.status === 'idle' &&
    !after.activeTurnId &&
    after.collaborationMode === 'default' &&
    after.planRevision === before.planRevision &&
    prior.inputVersion &&
    latest.inputVersion &&
    latest.inputVersion !== prior.inputVersion &&
    latest.serialMessages &&
    after.attached &&
    after.canSend &&
    count() === 1 &&
    (await draft.inputValue()) === prompt
  const locked = await hint.isVisible()
  const enabled = await request.isEnabled()
  if (previous) {
    check(
      running ? 'W19-777.steer.different' : 'W19-777.start.different',
      acknowledged && locked && !enabled,
      '旧包差异。澄清与同修订轮次结束先到，H096 后确认，H086 已核实空闲和新输入版本，等待提示仍在且请求仍锁定',
    )
  } else {
    check(
      running ? 'W19-777.steer' : 'W19-777.start',
      acknowledged && !locked && enabled,
      '澄清与同修订轮次结束先到，H096 后确认，H086 复核空闲及新输入版本后允许重新请求，未自动重发',
    )
    check(
      running ? 'W19-358.steer' : 'W19-358.start',
      !locked && enabled && count() === 1 && (await draft.inputValue()) === prompt,
      '同模式且未变更阶段清单，晚到的成功回执没有重新建立等待，原草稿保留',
    )
    if (currentPrompt) {
      const ended = exact(plan, '本轮已结束，未收到新的阶段清单。请检查计划工具设置。')
      await ended.waitFor()
      const latestRead = rereads.at(-1)
      const details = await latestRead?.json()
      check(
        'W19-777.review',
        latestRead?.ok() &&
          !latestRead.headers()['x-rc-stub'] &&
          latestRead.request().headers()['x-rc-device'] === deviceId &&
          details.epoch === epoch &&
          details.targetId === first.targetId &&
          details.threadId === raw &&
          details.thread.id === raw &&
          !details.thread.activeTurnId &&
          !details.plan &&
          !details.lastPlan &&
          details.thread.planRevision === first.thread.planRevision &&
          (await ended.isVisible()) &&
          (await request.isEnabled()) &&
          count() === 1 &&
          (await draft.inputValue()) === prompt,
        '澄清未上报阶段，H088 实际重读同设备、目标、代次及原会话，仍无清单，提示核对工具且可再次主动请求',
      )
    }
  }
}
export { run }
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, reader.permit))
