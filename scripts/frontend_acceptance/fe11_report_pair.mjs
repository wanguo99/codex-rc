// No HTTP or WSS response is replaced. Dispatch is limited to one exact synthetic input at a time.
import assert from 'node:assert/strict'
import { narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, legacyPlan, exact, selectActive } from './plan_fixture.mjs'

const waitForTimeout = process.env.RC_FE11_PROFILE === 'timeout'
const observeMainGap = process.env.RC_FE11_PROFILE === 'observe-main-gap'
delete process.env.RC_FE11_PROFILE
function prompt(index) {
  if (index < 2)
    return (
      '请根据已讨论的需求和反馈' +
      (index ? '修订' : '生成') +
      '方案，按阶段列出实施步骤和验收条件。只讨论，不执行任务或修改文件。'
    )
  return (
    ([4, 5].includes(index)
      ? '请按已确认的需求、方案和实际进度重新生成计划，可重新划分阶段。'
      : '请按已确认的方案和实际进度核对计划，保持阶段原顺序。') +
    '请调用 update_plan，每个阶段一项，一次上报完整清单，即使进度未变也请重新上报。已完成的保留并标为 completed，当前阶段为 in_progress，其余为 pending。保留 Goal，不重复执行。' +
    (index > 2 ? '从当前进度继续，每完成一个阶段就更新完整清单。' : '只核对进度，不启动开发。') +
    '工具不可用时请说明并在对话中列出进度。'
  )
}
const ids = new Set()
let expected
function permit(q) {
  if (reader.permit(q)) return true
  if (!expected || q.url() !== expected.messages || q.method() !== 'POST') return false
  const { operationId, connectionEpoch, text, inputVersion, expectedTurnId, ...extra } = q.postDataJSON()
  if (
    !operationId ||
    ids.has(operationId) ||
    connectionEpoch !== expected.epoch ||
    text !== prompt(expected.index) ||
    !inputVersion ||
    (expectedTurnId ?? null) !== (expected.index > 2 ? 'synthetic-2' : null) ||
    Object.keys(extra).length
  )
    return false
  ids.add(operationId)
  expected = undefined
  return true
}
async function run(page, writes, activate) {
  const {
    plan,
    read,
    header,
    path,
    base,
    raw,
    epoch,
    target,
    deviceId,
    control,
    requests,
    transcript,
    h088,
  } = await selectActive(page, activate)
  const messages = path + '/messages'
  const request = plan.locator('button.plan-request')
  const regenerate = button(plan, '重新生成计划')
  const draft = page.getByLabel('会话消息输入', { exact: true })
  const text = 'local draft, not the request'
  await draft.fill(text)
  await read('plan', () => activate(header))
  await exact(plan, '还没有方案').waitFor()
  assert.equal(await request.innerText(), '生成计划')
  async function announce(mode) {
    await Promise.all([
      page.waitForResponse(
        async (r) => {
          if (!r.ok() || !(r.url() === base + '/active-threads' || r.url().startsWith(base + '/threads?')))
            return false
          try {
            return (await r.json()).threads.some(
              (t) => t.id === raw && t.collaborationMode === mode && t.status === 'idle' && !t.activeTurnId,
            )
          } catch {
            return false
          }
        },
        { timeout: 24000 },
      ),
      signal(mode),
    ])
    await button(plan, mode === 'plan' ? '关闭 Plan' : '开启 Plan').waitFor({ timeout: 18000 })
  }
  const ready = () => plan.locator('button.plan-request:enabled').waitFor({ timeout: 18000 })
  const submitted = exact(plan, '已发送，等待 Codex 上报阶段清单。')
  const count = () => writes.filter((u) => u === messages).length
  async function confirm(yes) {
    const pending = page.waitForEvent('dialog')
    const action = activate(regenerate)
    const dialog = await pending
    assert.equal(dialog.type(), 'confirm')
    assert.equal(dialog.message(), '向 Codex 发消息重新划分阶段？收到有效清单前会保留原进度。')
    if (yes) await dialog.accept()
    else await dialog.dismiss()
    await action
  }
  async function send(index) {
    await ready()
    const proposal = index < 2
    const label = proposal ? (index === 0 ? '生成方案' : '更新方案') : '更新计划'
    assert.equal(await request.innerText(), label)
    const title = proposal ? '发消息整理方案' : index === 2 ? '发消息整理阶段清单' : '追加消息核对进度'
    assert.equal(await request.getAttribute('title'), title)
    const n = requests.length
    expected = { messages, epoch, index }
    const [r] = await Promise.all([
      page.waitForResponse(messages),
      [4, 5].includes(index) ? confirm(true) : activate(request),
    ])
    const receipt = await r.json(),
      body = r.request().postDataJSON()
    const pre = requests.slice(n, requests.indexOf(r.request())).findLast((q) => q.url() === control)
    const response = await pre.response()
    const before = await response.json()
    assert.ok(
      response.ok() &&
        response.request().headers()['x-rc-device'] === deviceId &&
        before.epoch === epoch &&
        before.targetId === target &&
        before.thread.id === raw &&
        before.thread.attached &&
        before.thread.collaborationMode === (proposal ? 'plan' : 'default') &&
        before.thread.modeRevision &&
        before.thread.activeTurnId === body.expectedTurnId &&
        before.inputVersion === body.inputVersion,
    )
    assert.ok(
      r.ok() &&
        r.request().headers()['x-rc-device'] === deviceId &&
        receipt.state === 'confirmed' &&
        receipt.action === 'message' &&
        receipt.operationId === body.operationId &&
        receipt.threadId === raw &&
        receipt.targetId === target &&
        body.text === prompt(index) &&
        !expected &&
        ids.size === index + 1 &&
        count() === ids.size,
    )
    if (observeMainGap && index === 3) {
      const ended = exact(plan, '本轮已结束，未收到新的阶段清单。请检查计划工具设置。')
      await ended.waitFor()
      await ready()
      const post = requests.slice(requests.indexOf(r.request()) + 1).find((q) => q.url() === control)
      const after = await (await post.response()).json()
      const current = await read('plan', () => activate(button(plan, '刷新')))
      await ready()
      check(
        'W19-356.earlyEnd.gap',
        after.thread.id === raw &&
          after.epoch === epoch &&
          after.targetId === target &&
          after.thread.status === 'active' &&
          after.thread.activeTurnId === 'synthetic-2' &&
          current.thread.activeTurnId === 'synthetic-2' &&
          current.thread.status === 'active' &&
          current.thread.planReportId === before.thread.planReportId &&
          (await ended.isVisible()) &&
          (await request.isEnabled()) &&
          count() === 4 &&
          (await draft.inputValue()) === text,
        '主线缺陷复现。追加回执已确认，控制和计划重读仍为同一活跃轮，界面却报本轮结束并已解锁',
      )
      return
    }
    await (proposal ? exact(plan, '已发送，等待 Codex 回复') : submitted).waitFor()
    assert.ok((await request.isDisabled()) && (await draft.inputValue()) === text)
    await request.evaluate((el) => el.click())
    assert.equal(count(), index + 1)
  }
  await announce('plan')
  let prior
  for (const [index, key] of ['proposal', 'revision'].entries()) {
    await send(index)
    const result = await read('plan', () => signal(key))
    await exact(plan, 'synthetic ' + key).waitFor()
    await ready()
    const p = result.proposal
    check(
      index ? 'W19-773.revision' : 'W19-772.proposal',
      p.itemId === key &&
        p.text === 'synthetic ' + key &&
        p.revision &&
        p.revision !== prior &&
        p.revision === result.thread.proposalRevision &&
        count() === index + 1,
      (index ? '更新方案' : '生成方案') +
        '使用仅讨论原文，匹配 H096 回执及对应的 H088 方案修订，保留聊天草稿',
    )
    prior = p.revision
  }
  await announce('default')
  const started = performance.now()
  await send(2)
  await exact(transcript, prompt(2)).first().waitFor()
  const first = await read('plan', () => signal('steps'))
  if (legacyPlan) {
    await exact(plan, '已完成 0 / 1').waitFor()
    check(
      'FE11.rust.report.gap',
      first.thread.proposalRevision === prior &&
        first.plan?.turnId === 'synthetic-2' &&
        first.plan.steps.length === 1 &&
        !first.thread.planReportId &&
        count() === 3 &&
        (await submitted.isVisible()) &&
        (await request.isDisabled()),
      '普通模式消息已确认且本轮清单可见，但没有上报编号，界面仍等待，阻止再次请求',
    )
    if (waitForTimeout) await timeout(first, started, 3)
    return
  }
  await exact(plan, '已收到本轮清单。').waitFor()
  await ready()
  check(
    'W19-349.report',
    first.thread.proposalRevision === prior &&
      first.plan?.turnId === 'synthetic-2' &&
      first.plan.steps.length === 1 &&
      first.thread.planReportId &&
      count() === 3 &&
      !(await submitted.count()),
    '普通模式新轮核对进度，H096 回执后仍等上报，有效清单到达后才确认',
  )
  await send(3)
  if (observeMainGap) return
  const repeat = await read('plan', () => signal('repeat'))
  await exact(plan, '已收到本轮清单，阶段和进度未变。').waitFor()
  await ready()
  assert.deepEqual(repeat.plan, first.plan)
  check(
    'W19-778.repeat',
    repeat.thread.planReportId &&
      first.thread.planReportId !== repeat.thread.planReportId &&
      repeat.thread.planRevision === first.thread.planRevision &&
      count() === 4,
    '本轮追加一次核对指令，相同进度再次上报，仅上报编号变化，提示清单未变，恢复请求入口',
  )
  await confirm(false)
  check(
    'W19-350.cancel',
    count() === 4 && (await request.isEnabled()) && (await regenerate.isEnabled()),
    '取消重新划分阶段未发送消息，原有入口仍可用',
  )
  await send(4)
  const invalid = await read('plan', () => signal('invalid'))
  await exact(plan, '计划未更新。没有收到有效的阶段列表。').waitFor()
  await ready()
  assert.deepEqual(invalid.plan, first.plan)
  check(
    'W19-357.invalid',
    invalid.planIssue === '没有收到有效的阶段列表。' &&
      invalid.thread.planReportId &&
      invalid.thread.planReportId !== repeat.thread.planReportId &&
      count() === 5 &&
      (await regenerate.isEnabled()),
    '明确要求重新生成后收到空表，提示失败原因，保留最近确认的进度并可重试',
  )
  await send(5)
  const refreshed = await read('plan', () => signal('replacement'))
  await exact(plan, '已收到本轮清单。').waitFor()
  await exact(plan, '已完成 1 / 2').waitFor()
  await ready()
  check(
    'W19-350.replacement',
    refreshed.plan?.turnId === 'synthetic-2' &&
      refreshed.plan.steps[1].step === 'two' &&
      !refreshed.planIssue &&
      refreshed.thread.planReportId &&
      refreshed.thread.planReportId !== invalid.thread.planReportId &&
      count() === 6 &&
      (await draft.inputValue()) === text,
    '重试确认重新划分阶段，收到本轮有效清单才替换，旧错误解除',
  )
  if (waitForTimeout) {
    const start = performance.now()
    await send(6)
    await timeout(refreshed, start, 7)
  }
  async function timeout(previous, start, submittedCount) {
    const refreshedAfterWait = await page.waitForResponse(
      (r) => r.ok() && r.url() === h088 + 'plan' && performance.now() - start >= 60000,
      { timeout: 72000 },
    )
    await exact(plan, '已等待 60 秒，尚未收到新清单。可刷新核对或检查计划工具设置。').waitFor()
    await ready()
    const last = await refreshedAfterWait.json()
    assert.deepEqual(last.plan, previous.plan)
    check(
      'W19-358.timeout',
      last.thread.planReportId === previous.thread.planReportId &&
        last.threadId === raw &&
        last.targetId === target &&
        last.epoch === epoch &&
        count() === submittedCount &&
        (await draft.inputValue()) === text,
      '实等至少 60 秒后重新读取同一清单，提示超时并解锁，未重放发送，进度和草稿仍在',
    )
  }
}
await pair(() => fixture(narrow, run, permit))
