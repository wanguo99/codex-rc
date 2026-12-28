import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'
import { mode, narrow, fixture, pair, check } from './registry_fixture.mjs'
import { attach, permit } from './status_controls_pair.mjs'

const s = {}
const labels = {
  waiting: '当前额度已用完，发送新消息可能仍会失败。',
  unavailable: '暂时无法核对额度。',
  ready: '额度已恢复，发送新消息可继续此会话。',
}
async function run(page, writes, activate) {
  const reads = []
  const attempts = []
  page.on('request', (req) => {
    if (s.base && req.url() === s.base + '/limits') attempts.push(performance.now())
  })
  page.on('response', (response) => {
    if (s.path && [s.base + '/limits', s.path + '/control'].includes(response.url()))
      reads.push({ response, at: performance.now() })
  })
  // Use the ordinary timer phase between workspace launch and a user opening a
  // row. Avoid racing the 30s age threshold with the third directory refresh.
  await attach(s, page, writes, async (entry) => {
    if (mode === 'python' && (await entry.getAttribute('data-thread-id'))) await wait(1600)
    await activate(entry)
  })
  const composer = page.locator('.composer')
  const hints = (key) => composer.getByText(labels[key], { exact: true })
  const controls = () => reads.filter((item) => item.response.url() === s.path + '/control')
  const usage = () => reads.filter((item) => item.response.url() === s.base + '/limits')
  const noWrites = () => !s.writesOnly().length
  if (mode === 'rust') {
    if (!controls().length) await page.waitForResponse(s.path + '/control')
    const first = controls()[0]
    const state = await first?.response.json()
    check(
      'FE8.Rust.quota_recovery.blocked',
      first?.response.ok() &&
        state.targetId === s.base.split('/').at(-1) &&
        state.thread.id === s.id &&
        !state.quotaRecovery &&
        !s.usage.available &&
        !(await s.quota.count()) &&
        (await Promise.all(Object.keys(labels).map((k) => hints(k).count()))).every((n) => !n) &&
        noWrites(),
      '额度占位时没有恢复提示或自动消息，不声称已支持配额恢复',
    )
    return
  }
  const status = async (key) => {
    await hints(key).waitFor({ timeout: 32000 })
    const response = controls().at(-1).response
    const data = await response.json()
    const t = data.thread
    assert.ok(
      response.ok() &&
        data.targetId === s.base.split('/').at(-1) &&
        data.epoch === s.epoch &&
        data.quotaRecovery === key &&
        t.id === s.id &&
        t.status === 'systemError' &&
        t.attached &&
        t.canSend &&
        !t.activeTurnId &&
        !t.needsAttention &&
        !t.pendingUncertain,
    )
    assert.deepEqual(
      await Promise.all(Object.keys(labels).map((k) => hints(k).count())),
      Object.keys(labels).map((k) => +(k === key)),
    )
    assert.ok(noWrites())
  }
  await status('waiting')
  check(
    'W20-124',
    s.usage.items[0].id === 'single' &&
      usage().length === 1 &&
      Number.isSafeInteger(s.usage.updatedAt) &&
      (await page.getByLabel('会话消息输入', { exact: true }).isEnabled()),
    '合成上一轮额度失败，已接入、可直接输入、无活动轮和待交互，唯一非 codex 组可用于首次核对',
  )
  check(
    'W20-126',
    s.usage.items[0].windows[0].usedPercent === 100 && (await hints('waiting').isVisible()),
    '唯一组达到 100%，控制快照 waiting 提醒新消息仍可能失败',
  )
  await status('unavailable')
  check(
    'W20-127',
    (await hints('unavailable').isVisible()) && !(await hints('waiting').count()),
    '两个非 codex 组均未用尽但无法选定，控制快照 unavailable 且不声称恢复',
  )
  await status('ready')
  if (usage().length === 1) await page.waitForResponse(s.base + '/limits')
  const states = await Promise.all(
    controls().map(async ({ response }) => (await response.json()).quotaRecovery),
  )
  check(
    'W20-125',
    [...new Set(states)].join() === 'waiting,unavailable,ready' &&
      states.filter((k) => k === 'waiting').length >= 2 &&
      states.filter((k) => k === 'unavailable').length >= 2 &&
      reads.every(({ response }) => response.ok() && response.request().method() === 'GET') &&
      controls().length >= 5 &&
      controls().at(-1).at - controls()[0].at >= 35000 &&
      [10000, 20000, 30000].every((offset) =>
        controls().some(({ at }) => Math.abs(controls().at(-1).at - at - offset) < 2200),
      ) &&
      attempts.length === 2 &&
      attempts[1] - attempts[0] >= 30000 &&
      usage().length === 2 &&
      (await page.evaluate(() => document.visibilityState === 'visible')),
    '前台约四十秒内每十秒均有控制核对，允许事件触发的额外控制读，额度 GET 只出现两次且相隔至少 30 秒，目标端三次限额读取相隔至少 15 秒',
  )
  const input = page.getByLabel('会话消息输入', { exact: true })
  await input.fill('合成未发送草稿')
  const send = page.locator('button.send:enabled')
  await send.waitFor()
  check(
    'W20-128',
    (await hints('ready').isVisible()) &&
      (await send.isEnabled()) &&
      (await input.inputValue()) === '合成未发送草稿' &&
      !(await hints('unavailable').count()) &&
      noWrites(),
    '首组仍用尽，codex 组已可用，明确提示由用户发送新消息继续，全程无消息或指令写入',
  )
  await input.fill('')
}
await pair(() => fixture(narrow, run, (req) => permit(s, req)))
