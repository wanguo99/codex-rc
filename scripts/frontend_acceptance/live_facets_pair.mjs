import assert from 'node:assert/strict'
import { api, mode, origin, password, login, fixture, check, pair } from './registry_fixture.mjs'
import { step, until } from './epoch_locator_pair.mjs'
import { readerAccess } from './reader_fixture.mjs'

function pauseControl() {
  // An initial snapshot delivered after the directory has settled queues
  // its own 250 ms full scan and another control read. Keep that startup
  // path separate from the collaboration hint under test. Do not alter
  // any event, response, timer or subsequent read.
  const open = window.WebSocket
  const snapshot = new Promise((ready) => {
    window.WebSocket = class extends open {
      constructor(...args) {
        super(...args)
        this.addEventListener('message', ({ data }) => {
          const frame = JSON.parse(data)
          if (frame.type === 'targets.changed' && frame.schemaVersion === 2)
            requestAnimationFrame(() => ready(frame.targets))
        })
      }
    }
  })
  let initial = true
  const send = window.fetch
  const gate = new Promise((done) => (window.allowControl = done))
  window.fetch = function (input, init) {
    const path = new URL(input, location.href).pathname
    const answer = send(input, init)
    if (initial && init.method === 'GET' && path === '/api/v2/targets') {
      initial = false
      return answer.then(async (reply) => {
        const { items } = await reply.clone().json()
        const versions = await snapshot
        if (!reply.ok || items.length !== 1 || !versions[items[0].id]?.epoch)
          throw new Error('Expected the enrolled fixture target')
        return reply
      })
    }
    if (!window.heldControl && init.method === 'GET' && path.endsWith('/control')) {
      window.heldControl = true
      return answer.then(async (reply) => {
        await reply.clone().arrayBuffer()
        window.controlReady = reply.ok
        await gate
        return reply
      })
    }
    return answer
  }
}
const reader = readerAccess()
async function run(page, writes, activate) {
  const rust = mode === 'rust'
  await page.addInitScript(pauseControl)
  const send = [],
    frames = [],
    gets = []
  page.on('websocket', (socket) => {
    socket.on('framesent', ({ payload }) => {
      const frame = JSON.parse(payload)
      if (frame.type === 'transcript.subscribe') send.push(frame)
    })
    socket.on('framereceived', ({ payload }) => {
      const frame = JSON.parse(payload)
      if (frame.type === 'transcript.live') frames.push(frame)
    })
  })
  page.on('request', (r) => {
    if (r.method() === 'GET' && r.url().startsWith(api + 'targets')) gets.push(new URL(r.url()))
  })
  await page.goto(origin)
  const initial = page.waitForResponse(api + 'targets')
  const { deviceId } = await login(page, 'admin', password, activate)
  const [{ id: target }] = (await (await initial).json()).items
  const base = api + 'targets/' + encodeURIComponent(target)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const thread = await row.getAttribute('data-thread-id')
  const url = reader.select(base, thread)
  const content = (text = '') =>
    page.locator('.chat .transcript').getByText('alpha paired message' + text, { exact: true })
  const box = page.getByRole('checkbox', { name: 'Plan 模式', exact: true })
  const wait = (endpoint) =>
    page.waitForResponse(
      (r) => r.request().method() === 'GET' && new URL(r.url()).pathname === new URL(endpoint).pathname,
    )
  const controls = () => Promise.all([url + '/control', base + '/operations', api + 'targets'].map(wait))
  await page.waitForLoadState('networkidle')
  const first = controls()
  const transcript = wait(url + '/transcript')
  await activate(row.locator('.thread-row'))
  const replies = await first
  const record = await (await transcript).json()
  const epoch = record.epoch,
    turn = record.turns[0].id
  const old = await replies[0].json()
  assert.ok(!old.thread?.collaborationMode && !old.collaborationMode)
  await page.waitForFunction(() => window.controlReady)
  await content().waitFor()
  await until(() => frames.some((f) => f.reset))
  assert.ok(await page.evaluate(() => document.visibilityState === 'visible'))
  const scoped = (f) => f.targetId === target && f.threadId === thread && f.epoch === epoch
  const matched = (s) => s?.scope?.target === target && s.scope.threadId === thread && s.scope.epoch === epoch
  const counted = (name) => gets.filter((u) => u.pathname.endsWith('/' + name)).length
  const count = counted('control')
  await step('mode')
  let hint
  if (!rust) {
    await until(() => frames.some((f) => f.collaboration?.mode === 'plan'))
    hint = frames.find((f) => f.collaboration?.mode === 'plan')
    assert.ok(hint && scoped(hint) && !hint.reset && !hint.turns.length && counted('control') === count)
  }
  const reread = rust ? null : controls()
  await page.evaluate(() => window.allowControl())
  if (reread) {
    const second = await reread
    const [control, operations, targets] = await Promise.all(second.map((r) => r.json()))
    for (const r of [...replies, ...second])
      assert.ok(r.ok() && (await r.request().headerValue('x-rc-device')) === deviceId)
    await page.waitForFunction(() => document.querySelector('input[aria-label="Plan 模式"]')?.checked)
    const verdict = control.thread ?? control
    check(
      'W22-111',
      counted('control') === count + 1 &&
        control.epoch === epoch &&
        !!verdict.modeRevision &&
        verdict.collaborationMode === 'plan' &&
        verdict.modeRevision === hint.collaboration.revision &&
        (await box.isChecked()) &&
        targets.items.some((t) => t.id === target) &&
        new URL(second[1].url()).searchParams.get('threadId') === thread &&
        !operations.items.length &&
        !gets.some((u) => u.pathname.includes('/operations/')),
      '首读 H086 暂缓，E05 协作提示先到且无正文。交付旧控制后复读 H045/H067/H086，切换为新 Plan 模式。无未决项，无 H068',
    )
  }
  const toggle = page.getByRole('switch', { name: '实时执行记录' })
  const panel = page.locator('.chat .turn-activity.activity-body-inline')
  const activity = wait(url + '/turns/' + encodeURIComponent(turn) + '/activity')
  const original = send.at(-1)
  assert.ok(matched(original) && !original.activity)
  const before = frames.length
  await activate(toggle)
  const reply = await activity
  const activityList = await reply.json()
  await panel.waitFor()
  await until(() => send.at(-1).activity && frames.slice(before).some((f) => scoped(f) && f.reset))
  await step('activity')
  if (!rust) {
    await until(() => frames.some((f) => f.activity?.items?.some((i) => i.id === 'observation')))
    const live = frames.find((f) => f.activity?.items?.some((i) => i.id === 'observation'))
    await panel.locator('.tool-item').filter({ hasText: 'synthetic-fragment' }).waitFor()
    assert.ok(
      reply.ok() &&
        !activityList.items.length &&
        scoped(live) &&
        !live.reset &&
        live.turns.every((t) => t.id === turn && t.hasActivity && !t.items.length) &&
        live.activity.turnId === turn &&
        (await content().isVisible()),
    )
  }
  const index = frames.length
  await step('text')
  await content(' live').waitFor()
  const on = send.at(-1)
  const delta = frames
    .slice(index)
    .find((f) => scoped(f) && f.turns.some((t) => t.id === turn && t.items.some((i) => i.id === 'answer')))
  assert.ok(on.activity && matched(on) && delta)
  if (rust) {
    check(
      'W22-111.blocked',
      frames.every((f) => !Object.hasOwn(f, 'collaboration')) &&
        !(await box.isChecked()) &&
        counted('control') === count,
      'Rust 真 E05 能送正文，本次原生模式提示无 collaboration 字段，页面未误切为 Plan，未能走提示触发的重读分支',
    )
    const error = panel.getByRole('alert')
    await error.waitFor()
    check(
      'W22-112.blocked',
      reply.status() === 422 &&
        activityList.code === 'NOT_IMPLEMENTED' &&
        !(await panel.locator('.tool-item').count()) &&
        frames.every((f) => !Object.hasOwn(f, 'activity')),
      'Rust H109 拒绝并呈现错误，E05 未携带 activity。未出现伪造执行记录',
    )
  }
  const next = frames.length
  await activate(toggle)
  await until(() => !send.at(-1).activity && frames.slice(next).some((f) => scoped(f) && f.reset))
  const off = send.at(-1)
  const after = frames.length
  await step('after')
  await content(' live off').waitFor()
  const active = frames.slice(after).some((f) => scoped(f) && f.turns.length && !Object.hasOwn(f, 'activity'))
  check(
    'W22-112',
    matched(off) &&
      !off.activity &&
      active &&
      !(await panel.count()) &&
      counted('activity') === 1 &&
      counted('transcript') === 1 &&
      !writes.some((u) => u.endsWith('/resume')),
    rust
      ? 'Rust E01 更改执行标志，开关两侧 E05 有正文并可见，关闭后面板消失。执行摘要另列受阻'
      : 'E01 打开后E05 活动与轮次元数据独立展示，无新增正文。增量正文同时更新，关闭后面板消失且正文继续，未补读历史',
  )
}
await pair(() => fixture(false, run, reader.permit))
