// Actual directory and command-control responses may arrive at different times.
// Only the timing of same-device GETs changes. No server data is fabricated.
import { narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, rust, exact, selectActive } from './plan_fixture.mjs'
import { setTimeout as wait } from 'node:timers/promises'
const progress =
  '请按已确认的方案和实际进度调用 update_plan，每个阶段一项，按原顺序列出完整清单。已完成的保留并标为 completed，当前阶段为 in_progress，其余为 pending。保留 Goal，不重复执行。只核对进度，不启动开发。工具不可用时请说明并在对话中列出进度。'
// Strict by default. The named setting requires the *opposite* result
// for an explicit reproduction against the original b769447f bundle only.
const reproduce = process.env.FE8_OBSERVE_OLD_WAIT === '1'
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
    text !== progress ||
    !inputVersion ||
    expectedTurnId ||
    Object.keys(extra).length
  )
    return false
  ids.add(operationId)
  expected = undefined
  return true
}
async function run(page, writes, activate) {
  const { plan, read, header, path, base, raw, epoch, control, requests, transcript } = await selectActive(
    page,
    activate,
  )
  const messages = path + '/messages',
    request = plan.locator('button.plan-request')
  const box = page.getByRole('checkbox', { name: 'Plan 模式' })
  const draft = page.getByLabel('会话消息输入', { exact: true })
  const text = 'draft for clarification'
  await draft.fill(text)
  await read('plan', () => activate(header))
  await exact(plan, '还没有方案').waitFor()
  const hint = exact(plan, '已发送，等待 Codex 回复')
  if (rust) {
    await signal('plan')
    await signal('default')
    const state = await read('plan', () => activate(button(plan, '刷新')))
    check(
      'FE8.wait.none',
      !state.thread.modeRevision && (await request.isDisabled()) && !writes.includes(messages),
      'Rust 无可核对的模式修订，不能进入计划消息等待',
    )
    return
  }
  const catalog = (u) => u === base + '/active-threads' || u.startsWith(base + '/threads?')
  const directory = (mode) =>
    page.waitForResponse(
      async (r) => {
        if (!catalog(r.url()) || !r.ok()) return false
        try {
          return (await r.json()).threads.some(
            (t) => t.id === raw && t.collaborationMode === mode && t.status === 'idle' && !t.activeTurnId,
          )
        } catch {
          return false
        }
      },
      { timeout: 22000 },
    )
  const [initial] = await Promise.all([directory('plan'), signal('plan')])
  await button(plan, '关闭 Plan').waitFor()
  await wait(120)
  const release = Promise.withResolvers()
  let delayed = true,
    post
  await page.route(
    (u) => catalog(u.href),
    async (route) => {
      if (route.request().method() !== 'GET' || !delayed) return route.fallback()
      const r = await route.fetch({ maxRedirects: 0 })
      await release.promise
      try {
        await route.fulfill({ response: r })
      } catch {
        if (!route.request().failure()) throw Error()
      }
    },
  )
  await page.route(control, async (route) => {
    if (route.request().method() !== 'GET' || !post || ids.size !== post.n) return route.fallback()
    const gate = post
    post = undefined
    const r = await route.fetch({ maxRedirects: 0 })
    gate.active.resolve((await r.json()).thread)
    await gate.resume.promise
    await route.fulfill({ response: r })
  })
  await signal('default')
  await button(plan, '开启 Plan').waitFor({ timeout: 18000 })
  for (const [i, step] of ['first', 'second'].entries()) {
    await plan.locator('button.plan-request:enabled').waitFor({ timeout: 18000 })
    const n = requests.length
    const gate = (post = { n: i + 1, active: Promise.withResolvers(), resume: Promise.withResolvers() })
    expected = { epoch, messages }
    const [r] = await Promise.all([page.waitForResponse(messages), activate(request)])
    const receipt = await r.json()
    const current = await Promise.race([gate.active.promise, wait(6500, null, { ref: false })])
    const pre = requests.slice(n).find((q) => q.url() === control)
    const before = (await (await pre.response()).json()).thread
    await wait(160)
    const staleSwitch = await box.isChecked()
    const staleLabel = await button(plan, '关闭 Plan').isVisible()
    const locked = await request.isDisabled()
    gate.resume.resolve()
    await button(plan, '开启 Plan').waitFor()
    await page.waitForFunction(() => document.querySelector('.plan-request')?.title === '追加消息核对进度')
    await wait(240)
    const visible = await hint.isVisible()
    const disabled = await request.isDisabled()
    const matched =
      initial.ok() &&
      r.ok() &&
      receipt.state === 'confirmed' &&
      receipt.action === 'message' &&
      receipt.operationId === r.request().postDataJSON().operationId &&
      ids.size === i + 1 &&
      before.id === raw &&
      current.id === raw &&
      before.status === 'idle' &&
      !before.activeTurnId &&
      current.status === 'active' &&
      current.activeTurnId === 'clarification-' + (i + 1) &&
      before.collaborationMode === 'default' &&
      current.collaborationMode === before.collaborationMode &&
      before.planRevision === current.planRevision &&
      locked &&
      (await draft.inputValue()) === text
    if (!i && reproduce) {
      check(
        'W19-356.stale.different',
        matched && staleSwitch && staleLabel && !visible && !disabled,
        '旧包差异。目录仍是 Plan，预检和在途回读均为 default。已确认后暂退旧模式，新轮活跃且修订未变，等待却提前解除，未重复点击',
      )
    } else {
      const id = i ? 'W19-356.aligned' : 'W19-356.stale'
      check(
        id,
        matched && !staleSwitch && !staleLabel && visible && disabled,
        '同模式、同阶段修订，确认回读期间不回退旧模式，新轮尚未结束时保留等待提示及按钮锁定' +
          (i ? '，目录与控制一致' : '，之前目录模式不同'),
      )
    }
    if (!i) {
      delayed = false
      release.resolve()
    }
    const freshCatalog = i === 0 ? directory('default') : undefined
    freshCatalog?.catch(() => undefined)
    const done = page.waitForResponse(
      async (q) => {
        if (q.url() !== control || !q.ok()) return false
        try {
          const t = (await q.json()).thread
          return t.status === 'idle' && !t.activeTurnId
        } catch {
          return false
        }
      },
      { timeout: 18000 },
    )
    await signal(step)
    const idle = (await (await done).json()).thread
    await exact(transcript, 'please clarify ' + step).waitFor()
    await plan.locator('button.plan-request:enabled').waitFor()
    if (freshCatalog) await freshCatalog
    const released =
      idle.id === raw &&
      idle.collaborationMode === 'default' &&
      !idle.activeTurnId &&
      idle.planRevision === current.planRevision &&
      !(await hint.isVisible()) &&
      (await request.isEnabled()) &&
      (await draft.inputValue()) === text
    if (i) {
      check(
        'W19-777',
        disabled && visible && released,
        '合成澄清回复结束且未变更计划修订，当前轮消失后解除已经确认的等待，按钮允许再次明确请求',
      )
      check(
        'W19-358.ended',
        released && writes.filter((u) => u === messages).length === 2,
        '两次明确发送各写一次，澄清结束后仅清除成功等待，无自动重试，保留草稿',
      )
    }
  }
}
await pair(() => fixture(narrow, run, permit))
