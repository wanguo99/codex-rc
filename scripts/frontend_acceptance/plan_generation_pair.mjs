import { api, narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, rust, exact, selectActive } from './plan_fixture.mjs'
import { setTimeout as wait } from 'node:timers/promises'
const discuss = (verb) =>
  '请根据已讨论的需求和反馈' + verb + '方案，按阶段列出实施步骤和验收条件。只讨论，不执行任务或修改文件。'
const progress = (body) =>
  '请按已确认的方案和实际进度调用 update_plan，每个阶段一项，按原顺序列出完整清单。已完成的保留并标为 completed，当前阶段为 in_progress，其余为 pending。保留 Goal，不重复执行。' +
  body +
  '工具不可用时请说明并在对话中列出进度。'
const prompts = [
  discuss('生成'),
  discuss('修订'),
  progress('只核对进度，不启动开发。'),
  progress('从当前进度继续，每完成一个阶段就更新完整清单。'),
]
const ids = new Set()
let expected
function permit(q) {
  if (reader.permit(q)) return true
  if (rust || !expected || q.url() !== expected.messages || q.method() !== 'POST') return false
  const { operationId, connectionEpoch, text, inputVersion, expectedTurnId, ...extra } = q.postDataJSON()
  if (
    !operationId ||
    ids.has(operationId) ||
    connectionEpoch !== expected.epoch ||
    text !== prompts[expected.index] ||
    !inputVersion ||
    (expectedTurnId ?? null) !== (expected.index === 3 ? 'synthetic-2' : null) ||
    Object.keys(extra).length
  )
    return false
  ids.add(operationId)
  expected = undefined
  return true
}
async function run(page, writes, activate) {
  const { plan, read, header, path, base, raw, epoch, target, deviceId, control, requests, transcript } =
    await selectActive(page, activate)
  const messages = path + '/messages'
  const operations = base + '/operations?' + new URLSearchParams({ threadId: raw })
  const targets = api + 'targets'
  const request = plan.locator('button.plan-request')
  const box = page.getByRole('checkbox', { name: 'Plan 模式' })
  const draft = page.getByLabel('会话消息输入', { exact: true })
  const text = 'private local draft'
  await draft.fill(text)
  await read('plan', () => activate(header))
  await exact(plan, '还没有方案').waitFor()
  if (rust) {
    await signal('plan')
    const a = await read('plan', () => activate(button(plan, '刷新')))
    await signal('default')
    const b = await read('plan', () => activate(button(plan, '刷新')))
    await request.evaluate((el) => el.click())
    check(
      'W19-775.unavailable',
      !a.thread.collaborationMode &&
        !a.thread.modeRevision &&
        !b.thread.collaborationMode &&
        !b.thread.modeRevision &&
        (await request.isDisabled()) &&
        (await box.isDisabled()) &&
        (await exact(plan, '请核对会话模式、待办和权限').isVisible()) &&
        !writes.includes(messages),
      'Rust 收到两种原生模式事件后 H088 仍无可核对的模式修订，禁用请求并提示核对，未发 H096',
    )
    return
  }
  // Wait for a real catalog carrying the selected mode. plan_wait_pair
  // separately holds the earlier directory across the confirmation read.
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
  let gate
  await page.route(control, async (route) => {
    if (!gate || route.request().method() !== 'GET' || !expected) return route.fallback()
    const hold = gate
    gate = undefined
    const response = await route.fetch({ maxRedirects: 0 })
    hold.ready.resolve(true)
    await hold.resume.promise
    await route.fulfill({ response })
  })
  await announce('plan')
  const sent = exact(plan, '已发送，等待 Codex 回复')
  let prior
  for (const [index, key] of ['proposal', 'revision', 'steps', 'steer'].entries()) {
    if (index === 2) await announce('default')
    await plan.locator('button.plan-request:enabled').waitFor({ timeout: 18000 })
    const title = await request.getAttribute('title')
    const caption = await request.innerText()
    const discussing = index < 2
    const mode = discussing ? 'plan' : 'default'
    const n = requests.length
    expected = { messages, index, epoch }
    const hold = (gate = { ready: Promise.withResolvers(), resume: Promise.withResolvers() })
    const response = page.waitForResponse(messages)
    response.catch(() => undefined)
    const back = page.waitForResponse(
      async (r) => {
        if (r.url() !== control || !r.ok() || ids.size !== index + 1) return false
        try {
          return (await r.json()).thread.activeTurnId === 'synthetic-' + Math.min(index, 2)
        } catch {
          return false
        }
      },
      { timeout: 18000 },
    )
    back.catch(() => undefined)
    let locked = false
    try {
      await activate(request)
      const arrived = await Promise.race([hold.ready.promise, wait(5600, false, { ref: false })])
      locked =
        arrived &&
        (await request.innerText()) === '正在发送…' &&
        (await request.isDisabled()) &&
        (await box.isDisabled()) &&
        (await plan.locator('button.plan-mode').isDisabled()) &&
        (await exact(plan, '正在发送计划请求').isVisible())
      await request.evaluate((el) => el.click())
    } finally {
      hold.resume.resolve()
    }
    const [r, post] = await Promise.all([response, back])
    const data = await r.json(),
      current = (await post.json()).thread
    const body = r.request().postDataJSON()
    const qs = requests.slice(n)
    const sending = qs.findIndex((q) => q.url() === messages)
    const before = qs.slice(0, sending)
    const get = async (url) => {
      const res = await before.findLast((q) => q.url() === url).response()
      if (!res.ok() || res.request().headers()['x-rc-device'] !== deviceId) throw Error()
      return res.json()
    }
    const snapshot = await get(control)
    const t = snapshot.thread
    const device = (await get(targets)).items.find((x) => x.id === target)
    const recent = await get(operations)
    const preflight =
      device.manageable &&
      device.connectionState === 'online' &&
      device.configRevision &&
      snapshot.epoch === epoch &&
      snapshot.targetId === target &&
      t.id === raw &&
      t.attached &&
      !t.needsAttention &&
      !t.pendingCount &&
      !t.pendingUncertain &&
      !t.flags.length &&
      t.collaborationMode === mode &&
      t.modeRevision &&
      t.activeTurnId === body.expectedTurnId &&
      snapshot.inputVersion === body.inputVersion &&
      recent.items.every((x) => x.state === 'confirmed')
    const confirmed =
      r.ok() &&
      r.request().headers()['x-rc-device'] === deviceId &&
      data.state === 'confirmed' &&
      data.action === 'message' &&
      data.threadId === raw &&
      data.targetId === target &&
      data.operationId === body.operationId &&
      body.text === prompts[index] &&
      !expected &&
      ids.size === index + 1 &&
      qs.filter((q) => q.url() === messages).length === 1 &&
      current.id === raw &&
      current.status === 'active' &&
      current.collaborationMode === mode &&
      (await draft.inputValue()) === text
    const choice =
      caption === (index ? '更新计划' : '生成计划') &&
      title === (discussing ? '发消息整理方案' : index === 2 ? '发消息整理阶段清单' : '追加消息核对进度')
    const id = ['W19-772', 'W19-773', 'W19-349', 'W19-350'][index]
    await sent.waitFor()
    const waiting =
      (await request.isDisabled()) &&
      current.planRevision === t.planRevision &&
      current.proposalRevision === t.proposalRevision
    check(
      id,
      !!preflight && !!confirmed && choice && locked && (await box.isChecked()) === discussing,
      (discussing
        ? '仅讨论，明确禁止执行或修改文件，' + (index ? '修订现有方案' : '生成分阶段方案')
        : index === 2
          ? '空闲时只核对进度，不启动开发'
          : '向已核对的同一活跃轮追加进度要求') + '，按原轮次和输入版本提交一次，复核同会话回执并保留草稿',
    )
    if (!index)
      check(
        'W19-355.sending',
        locked && confirmed,
        '预检期间两处模式和请求均禁用，显示正在发送，尝试重复点击没有第二次请求',
      )
    if (index === 2)
      check(
        'W19-351',
        body.text === prompts[2] && !('followCurrent' in body) && (await draft.inputValue()) === text,
        '核对固定原文的阶段顺序、三种状态、保留 Goal、不重复执行和工具不可用时的报告要求，不使用聊天草稿',
      )
    if (index === 3) {
      await exact(transcript, prompts[index]).first().waitFor()
      check(
        'W19-356',
        current.planRevision === t.planRevision &&
          (await request.isDisabled()) &&
          (await exact(plan, '已完成 0 / 1').isVisible()),
        '追加一次已确认的进度请求，提示已发送并锁定，回复区保留实际请求，阶段仍是 0/1',
      )
    }
    if (index < 3) {
      const result = await read('plan', () => signal(key))
      if (index < 2) {
        await exact(plan, 'synthetic ' + key).waitFor()
        const p = result.proposal
        check(
          'FE8.reply.' + key,
          p.itemId === key &&
            p.text === 'synthetic ' + key &&
            p.revision &&
            p.revision !== prior &&
            p.revision === result.thread.proposalRevision,
          '原生计划候选到达，重读对应的方案修订与正文',
        )
        await plan.locator('button.plan-request:enabled').waitFor()
        if (index === 1) {
          check(
            'W19-778.proposal',
            waiting && p.revision !== prior && !(await sent.count()) && (await request.isEnabled()),
            '讨论模式的请求已确认且仍在等待，方案修订前进后解除等待，允许手动再次发起',
          )
        }
        prior = p.revision
      } else {
        await exact(plan, '已完成 0 / 1').waitFor()
        await plan.locator('button.plan-request:enabled').waitFor()
        check(
          'W19-778.steps',
          waiting &&
            result.thread.proposalRevision === prior &&
            result.thread.planRevision !== t.planRevision &&
            !(await sent.count()) &&
            (await request.isEnabled()),
          '进度更新只改变阶段修订，现有方案保留，允许再次明确追加',
        )
        check(
          'W19-358.revision',
          waiting &&
            current.activeTurnId === result.thread.activeTurnId &&
            current.planRevision !== result.thread.planRevision &&
            !(await sent.count()) &&
            (await request.isEnabled()),
          '轮次保持活跃，阶段修订实际变化后才解除成功等待',
        )
      }
    }
  }
  check(
    'FE8.generation.bounds',
    writes.filter((u) => u === messages).length === 4 && ids.size === 4,
    '四次明确请求分别送至三个新轮和一次原轮追加，未提交设置或目标',
  )
}
await pair(() => fixture(narrow, run, permit))
