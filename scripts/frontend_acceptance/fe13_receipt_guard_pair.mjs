// Supplemental case. Keep receipt_publication_pair's frozen guard unchanged.
import assert from 'node:assert/strict'
import { api, button, check, field, fixture, narrow, pair } from './registry_fixture.mjs'
import { init, pending, send, permit, peers } from './receipt_targets_pair.mjs'
import { stage, until } from './interaction_pair.mjs'

// The real target and operation remain unchanged. Only the browser copy
// of a marked control, a denied control and the rejected receipt may change.
// Register each phase on the activating click, before Vue starts its GETs.
function observe({ urls, epoch, target, thread, id }) {
  const native = window.fetch
  const state = (window.controlReview = {
    release() {
      window.fetch = native
      delete window.controlReview
    },
  })
  const exact = (r) =>
    r?.operationId === id &&
    r.targetId === target &&
    r.threadId === thread &&
    r.action === 'message' &&
    r.state === 'unknown' &&
    !r.reviewed
  window.fetch = async function (input, options) {
    const row = state.current
    const index = urls.indexOf(new URL(input, location.href).href)
    if (!row || options?.method !== 'GET' || index < 0 || (index === 3 && !row.trio))
      return Reflect.apply(native, this, arguments)
    const response = await Reflect.apply(native, this, arguments)
    if (!response.ok || response.headers.get('x-rc-stub') === 'true') return response
    const data = await response.clone().json()
    const valid = [
      () =>
        data.targetId === target && data.epoch === epoch && data.thread.id === thread && data.thread.attached,
      () => data.items.some(exact),
      () => data.items.some((t) => t.id === target && t.manageable && t.connectionState === 'online'),
      () => exact(data),
    ]
    if (!valid[index]()) return response
    row.seen[index] = true
    row.trio = [0, 1, 2].every((i) => row.seen[i])
    // Start the denial only after this click has verified all three reads.
    // Otherwise a new refresh can overlap the first pair of authorization reads.
    if (row.kind === 'deny' && row.trio) row.gate.resolve()
    const deliver = (value, status = 200) =>
      new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } })
    if (index === 0 && row.kind === 'mark') {
      data.thread.blockingAttention = data.thread.needsAttention = true
      return deliver(data)
    }
    if (index === 0 && row.kind === 'deny') {
      await row.gate.promise
      return deliver({ detail: '合成控制读取失败' }, 403)
    }
    if (index === 3 && row.kind === 'restore') await row.gate.promise
    if (index === 3 && row.kind === 'reject') return deliver({ ...data, state: 'rejected' })
    return response
  }
}

async function sendAndSettle(page, activate, a) {
  // An unknown submission schedules a catalog refresh in addition to its
  // immediate control read. Exercise manual review after both have completed.
  let received = false
  const reads = []
  const sent = (response) => {
    if (response.request().method() === 'POST' && response.url() === a.path + '/messages') received = true
  }
  const collect = (q) => {
    if (!received || q.method() !== 'GET') return
    if (q.url().startsWith(a.base + '/threads?') || q.url() === a.path + '/control') reads.push(q)
  }
  page.on('response', sent)
  page.on('request', collect)
  try {
    await send(page, activate, a)
    const directory = await until(() => reads.find((q) => q.url().startsWith(a.base + '/threads?')))
    const control = await until(() =>
      reads.slice(reads.indexOf(directory) + 1).find((q) => q.url() === a.path + '/control'),
    )
    const [history, latest] = await Promise.all([directory.response(), control.response()])
    assert.ok(history?.ok() && latest?.ok())
    const row = await latest.json()
    check(
      'FE13.guard.catalog',
      !history.headers()['x-rc-stub'] &&
        !latest.headers()['x-rc-stub'] &&
        (await history.json()).epoch === a.epoch &&
        row.targetId === a.target &&
        row.epoch === a.epoch &&
        row.thread.id === a.thread &&
        row.thread.attached,
      '未决发送后目录和随后发起的控制读取均已返回，核对原目标、连接代次与会话',
    )
  } finally {
    page.off('response', sent)
    page.off('request', collect)
  }
}

async function guard(page, writes, activate) {
  await init(page, activate)
  const [a, b] = peers
  await sendAndSettle(page, activate, a)
  const input = field(page, '会话消息输入'),
    refresh = button(page, '核对操作'),
    review = button(page, '核对上次操作')
  const card = page.locator('.message.user').filter({ hasText: a.text })
  const unknown = card.locator('.message-delivery[data-state="unknown"]')
  const alert = page.locator('.composer [role="alert"].error')
  const sendButton = page.locator('button.send')
  const draft = async () => (await input.inputValue()) === a.text + ' draft'
  const kept = async () =>
    (await pending(page, a)) &&
    (await draft()) &&
    (await sendButton.isDisabled()) &&
    (await review.isVisible())
  const quiet = () =>
    writes.filter((u) => u.endsWith('/messages')).length === 1 && !writes.some((u) => u.endsWith('/review'))
  const marked = async () => (await input.getAttribute('placeholder')).startsWith('等待交互后发送')
  await page.evaluate(observe, {
    urls: [
      a.path + '/control',
      a.base + '/operations?' + new URLSearchParams({ threadId: a.thread }),
      api + 'targets',
      a.exact,
    ],
    target: a.target,
    epoch: a.epoch,
    thread: a.thread,
    id: a.op,
  })
  async function manual(kind) {
    // A control invalidation may schedule a second read on the next render.
    // Require the same enabled button through paint before a single real click.
    await until(() =>
      refresh.evaluate(async (el) => {
        for (let i = 0; i < 2; i++) {
          if (el.disabled || !el.isConnected) return false
          await new Promise(requestAnimationFrame)
        }
        return el.isConnected && !el.disabled
      }),
    )
    await refresh.evaluate((el, kind) => {
      el.addEventListener(
        'click',
        () => {
          window.controlReview.current = { kind, seen: [], gate: Promise.withResolvers() }
        },
        { once: true, capture: true },
      )
    }, kind)
    await activate(refresh)
    assert.equal(await page.evaluate(() => window.controlReview.current?.kind), kind)
    await page.waitForFunction((kind) => {
      const row = window.controlReview.current
      return row?.kind === kind && row.trio && (kind === 'deny' || row.seen[3])
    }, kind)
  }
  await manual('mark')
  await until(marked)
  check(
    'FE13.guard.unknown',
    (await kept()) && (await unknown.isVisible()) && quiet(),
    '同号双目标仅向 alpha 发送一次，H096 返回未知。读取同一目标、代次和操作，控制副本加入等待标记，预览、未决及后续草稿都在',
  )
  await manual('deny')
  const denial = alert.filter({ hasText: '合成控制读取失败' })
  await denial.waitFor()
  const denied = async () => (await denial.isVisible()) && !(await marked()) && !(await card.count())
  check(
    'FE13.guard.W17-086',
    (await denied()) && (await kept()) && quiet(),
    '本次真实 H086 核验后只将交付副本改为 403。旧等待状态撤下，预览不在 DOM，保留未决及独立草稿，发送禁用',
  )
  // A follow-up read may temporarily disable the button after the error
  // appears. Assert privacy immediately and again when the action is ready.
  check(
    'FE13.guard.retry',
    (await until(() => refresh.isEnabled())) && (await denied()) && (await kept()) && quiet(),
    '核对按钮重新可用时，控制仍被拒绝，预览继续隐藏，原未决、独立草稿和禁止发送保持不变',
  )
  await manual('restore')
  try {
    check(
      'FE13.guard.held',
      (await kept()) && !(await card.count()) && (await refresh.isDisabled()) && quiet(),
      '新 H086、H067、H045 已核对，暂缓交付同号 H068。仍不显示预览，禁止重复核对与发送',
    )
  } finally {
    await page.evaluate(() => window.controlReview.current.gate.resolve())
  }
  await unknown.waitFor()
  await until(() => refresh.isEnabled())
  check(
    'FE13.guard.restored',
    (await kept()) &&
      (await card.count()) === 1 &&
      (await refresh.isEnabled()) &&
      !(await denial.count()) &&
      quiet(),
    '放行真实未知回执后旧控制错误消失，原预览恢复一次，保留原定位和后续草稿，并未把未知当作执行成功或拒绝',
  )
  await manual('reject')
  await alert.filter({ hasText: '操作未执行。' }).waitFor()
  check(
    'FE13.guard.W21-007',
    !(await pending(page, a)) &&
      !(await denial.count()) &&
      !(await review.count()) &&
      !(await refresh.count()) &&
      (await draft()) &&
      (await button(card, '发送失败').isVisible()) &&
      quiet(),
    '仅把同编号真实 H068 的浏览器副本改为明确拒绝。移除未决定位与核对入口，显示发送失败和未执行，保留独立草稿',
  )
  await page.evaluate(() => window.controlReview.release())
  if (narrow) await activate(button(page, '返回会话列表'))
  await activate(b.row.locator('.thread-row'))
  await page.locator('.chat .transcript').getByText('beta paired message', { exact: true }).waitFor()
  await until(() => input.isEditable())
  check(
    'FE13.guard.switch',
    a.target !== b.target &&
      a.thread === b.thread &&
      !(await card.count()) &&
      !(await alert.count()) &&
      !(await review.count()) &&
      !(await refresh.count()) &&
      (await input.inputValue()) === '' &&
      quiet(),
    '切至同原始会话号的 beta，alpha 预览、控制错误、未决入口和草稿均不显示，没有重发或人工核销',
  )
  await stage('verify')
  check(
    'FE13.guard.native',
    quiet(),
    'Python 独立核对 alpha 原生 turn/start 仅一次、beta 零次，服务端原操作仍为未知且未核销',
  )
}
await pair(() => fixture(narrow, guard, permit))
