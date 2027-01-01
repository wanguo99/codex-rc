import assert from 'node:assert/strict'
import { api, origin, password, login, fixture, check, pair, mode } from './registry_fixture.mjs'
import { step } from './epoch_locator_pair.mjs'
import { readerAccess } from './reader_fixture.mjs'

function install() {
  const send = window.fetch,
    open = window.WebSocket
  const data = (window.gap = { sockets: 0, closed: 0, order: 0, frames: 0 })
  let channel
  window.WebSocket = class extends open {
    constructor(...args) {
      super(...args)
      channel = this
      const n = ++data.sockets
      this.addEventListener('message', (e) => {
        const f = JSON.parse(e.data)
        if (f.type === 'targets.changed' && n === 2 && !data.recovered) data.recovered = ++data.order
        if (f.type === 'transcript.live' && f.activity?.items?.some((i) => i.id === 'observation'))
          data.frames++
      })
      this.addEventListener('close', () => {
        data.closed++
        if (n !== 1) return
        data.lost = ++data.order
        requestAnimationFrame(() =>
          requestAnimationFrame(() => {
            const dock = document.querySelector('.interaction-submit-status')
            data.observed = ++data.order
            data.waiting = dock?.textContent.trim() === '请求状态待核对，暂时无法提交。'
            data.gone = !document.querySelector('.activity-body-inline .tool-item')
            data.empty = !document.querySelector('.quota-control')
          }),
        )
      })
    }
  }
  window.interrupt = () => {
    if (channel.readyState !== 1 || data.sockets !== 1) throw new Error('Expected active workspace')
    channel.close()
  }
  // Hold only delivery of the initial quota result, not the actual HTTP read.
  window.fetch = function (input, init) {
    const answer = send(input, init)
    if (!new URL(input, location.href).pathname.endsWith('/limits') || data.started || init.method !== 'GET')
      return answer
    data.started = true
    const stopped = new Promise((done) =>
      init.signal.addEventListener(
        'abort',
        () => {
          data.direct = init.signal.reason?.name === 'AbortError'
          data.cancelled = ++data.order
          done()
        },
        { once: true },
      ),
    )
    return answer.then(async (reply) => {
      await reply.clone().arrayBuffer()
      data.held = ++data.order
      await stopped
      data.released = ++data.order
      return reply
    })
  }
}

const reader = readerAccess()
async function run(page, writes, activate) {
  const rust = mode === 'rust'
  await page.addInitScript(install)
  await page.goto(origin)
  const wait = (endpoint) =>
    page.waitForResponse(
      (r) => r.request().method() === 'GET' && new URL(r.url()).pathname === new URL(endpoint).pathname,
    )
  const initial = wait(api + 'targets')
  const { deviceId } = await login(page, 'admin', password, activate)
  const [{ id: target }] = (await (await initial).json()).items
  const base = api + 'targets/' + encodeURIComponent(target)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const thread = await row.getAttribute('data-thread-id')
  const url = reader.select(base, thread)
  const ready = Promise.all([base + '/limits', url + '/transcript'].map(wait))
  await activate(row.locator('.thread-row'))
  const [quota, transcript] = await ready
  const body = await transcript.json()
  const limits = await quota.json()
  assert.ok(body.threadId === thread && body.targetId === target && body.epoch)
  const turn = body.turns[0].id
  const activity = wait(url + '/turns/' + encodeURIComponent(turn) + '/activity')
  await activate(page.getByRole('switch', { name: '实时执行记录' }))
  const history = await activity
  const panel = page.locator('.chat .turn-activity.activity-body-inline')
  const live = panel.locator('.tool-item').filter({ hasText: 'synthetic-fragment' })
  await step('activity')
  if (!rust) await live.waitFor()
  else await panel.getByRole('alert').waitFor()
  const detail = Promise.all([url + '/interactions', url + '/control'].map(wait))
  await step('question')
  const [questions, control] = await detail
  const pending = await questions.json()
  assert.ok(questions.ok() && control.ok() && pending.pending.length === 1 && pending.epoch === body.epoch)
  const dock = page.locator('.interaction-dock')
  await dock.locator('.interaction-banner-main').waitFor()
  await page.waitForFunction(() => window.gap.held)
  const state = () => page.evaluate(() => window.gap)
  const before = await state()
  if (!rust) assert.ok(before.frames && (await live.isVisible()))
  await page.evaluate(() => window.interrupt())
  await page.waitForFunction(() => window.gap.observed)
  const gap = await state()
  assert.ok(
    gap.held < gap.lost &&
      gap.lost < gap.cancelled &&
      gap.cancelled < gap.released &&
      gap.released < gap.observed &&
      gap.direct &&
      gap.gone &&
      gap.waiting &&
      gap.empty &&
      !gap.recovered,
  )
  await step('resolved')
  await page
    .locator('.chat .transcript')
    .getByText('alpha paired message restored', { exact: true })
    .waitFor()
  await dock.waitFor({ state: 'detached' })
  if (!rust) await live.waitFor()
  const after = await state()
  check(
    'W22-099.panels',
    after.sockets === 2 &&
      after.closed === 1 &&
      after.recovered > gap.observed &&
      (await quota.request().headerValue('x-rc-device')) === deviceId &&
      quota.ok() &&
      !writes.some((u) => u.endsWith('/responses')),
    '挂载中的临时 WSS 真关闭，旧 H064 交付前主动取消，已核问题转待核对。新 E04 后原生自行撤销的问题消失，正文同步到最新，无 Web 作答',
  )
  if (rust)
    check(
      'W22-099.panels.blocked',
      history.status() === 422 &&
        !before.frames &&
        !after.frames &&
        quota.headers()['x-rc-stub'] === 'true' &&
        !limits.available &&
        !(await live.count()),
      'Rust H064 占位、H109 拒绝，E05 无执行数据。撤销旧读取已验，未验证真实额度值或活动清除',
    )
  else
    check(
      'W22-099.activity',
      history.ok() &&
        !(await history.json()).items.length &&
        limits.items[0].windows[0].usedPercent === 12 &&
        after.frames > before.frames &&
        (await live.count()) === 1,
      'H109 初始无记录，仅 E05 有执行快照，断开清空，复连恢复一条。暂缓的 H064 原额度结果迟到未发布',
    )
}
await pair(() => fixture(false, run, reader.permit))
