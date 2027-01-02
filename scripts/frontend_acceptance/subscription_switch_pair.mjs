// A real socket subscription is the acceptance result. The published H040
// ticket comes only from the isolated provider recorder in notice_mute_pair.py.
import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'
import {
  api,
  mode,
  narrow,
  origin,
  password,
  login,
  fixture,
  button,
  check,
  pair,
  secret,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
import { background, barkDevice, device, notice } from './notice_mute_pair.mjs'
const reader = readerAccess()
const bark = barkDevice(reader)
const python = mode === 'python'
async function until(test) {
  const until = performance.now() + 10000
  while (!test()) {
    assert.ok(performance.now() < until)
    await wait(20)
  }
}
async function run(page, writes, activate) {
  const sent = [],
    frames = [],
    reads = []
  page.on('websocket', (ws) => {
    ws.on('framesent', ({ payload }) => {
      const frame = JSON.parse(payload)
      if (frame.type === 'transcript.subscribe') sent.push(frame)
    })
    ws.on('framereceived', ({ payload }) => {
      const frame = JSON.parse(payload)
      if (frame.type === 'transcript.live') frames.push(frame)
    })
  })
  page.on('request', (r) => {
    if (new URL(r.url()).pathname.endsWith('/transcript')) reads.push(r)
  })
  await page.goto(origin)
  const list = page.waitForResponse(api + 'targets')
  const user = await login(page, 'admin', password, activate)
  const [{ id: target }] = (await (await list).json()).items
  if (python && narrow) await device(page, activate, bark.arm)
  const entry = (name) => page.locator('.thread-entry').filter({ has: page.getByText(name, { exact: true }) })
  const active = entry('alpha current')
  const thread = await active.getAttribute('data-thread-id')
  const base = api + 'targets/' + encodeURIComponent(target)
  reader.select(base, thread)
  await activate(active.locator('.thread-row'))
  const text = page.locator('.chat .transcript').getByText('alpha paired message', { exact: true })
  await text.waitFor()
  const original = await page.evaluate(() => history.state?.codexRcOpenSession)
  assert.ok(original.target === target && original.threadId === thread && original.epoch)
  const last = () => sent.at(-1)
  const attached = () =>
    last()?.scope?.target === target &&
    last().scope.threadId === thread &&
    last().scope.epoch === original.epoch
  const matched = () =>
    frames.some(
      (f) =>
        f.subscription === last().subscription &&
        f.schemaVersion === 2 &&
        f.targetId === target &&
        f.threadId === thread &&
        f.epoch === original.epoch,
    )
  await until(() => attached() && matched())
  const first = last().subscription
  const empty = () => last()?.scope === null && last().subscription > first
  if (narrow) {
    if (python) await background(page, true)
    const ticket = python ? await notice('issue') : secret()
    if (python) await background(page, false)
    await activate(button(page, '返回会话列表'))
    await until(empty)
    await activate(button(page, '展开导航侧栏'))
    await page.locator('.rail-drawer').waitFor()
    const prior = last().subscription
    const offset = reads.length
    const [reply] = await Promise.all([
      page.waitForResponse(api + 'notifications/open/' + ticket),
      page.evaluate(
        (ticket) =>
          navigator.serviceWorker.dispatchEvent(
            new MessageEvent('message', { data: { type: 'rc-open-notice', ticket } }),
          ),
        ticket,
      ),
    ])
    assert.ok((await reply.request().headerValue('x-rc-device')) === user.deviceId)
    if (!python) {
      check(
        'W22-209.blocked',
        reply.status() === 422 &&
          empty() &&
          (await page.locator('.rail-drawer').isVisible()) &&
          reads.length === offset,
        '列表已发空订阅。Rust H040 以 422 拒绝格式正确的合成票据，未恢复正文订阅，未从目标预读',
      )
      return
    }
    const home = await reply.json()
    assert.ok(reply.ok() && home.thread === thread && home.target === target)
    await until(() => attached() && last().subscription > prior && matched())
    check(
      'W22-209',
      (await page.locator('.rail-scrim').isVisible()) &&
        (await page.locator('.chat').evaluate((el) => el.inert)) &&
        (await text.isVisible()) &&
        reads.length === offset,
      '列表发出空 E01 后，真实 H040 通过。恢复更高订阅号、同目标、会话与代次，收到对应 E05。遮罩可见且正文 inert，未重新读取 H108',
    )
    return
  }
  await page.getByRole('combobox', { name: '筛选类型', exact: true }).selectOption('status')
  const [archive] = await Promise.all([
    page.waitForResponse(
      (r) =>
        r.url().startsWith(base + '/threads?') && new URL(r.url()).searchParams.get('archived') === 'true',
    ),
    page.getByRole('combobox', { name: '筛选值', exact: true }).selectOption('archived'),
  ])
  await until(empty)
  if (!python) {
    check(
      'W22-119.blocked',
      archive.status() === 422 &&
        (await archive.headerValue('x-rc-stub')) === 'true' &&
        empty() &&
        !(await entry('alpha archived').count()),
      'Rust 进入归档后真实 E01 转空，H080 归档入口 422，不能继续读取归档历史',
    )
    return
  }
  const cold = entry('alpha archived')
  const id = await cold.getAttribute('data-thread-id')
  const view = await archive.json()
  assert.ok(
    archive.ok() && view.threads.length === 1 && view.threads[0].id === id && !view.threads[0].attached,
  )
  const before = sent.length
  const [history] = await Promise.all([
    page.waitForResponse(
      (r) =>
        r.url().startsWith(base + '/threads/' + encodeURIComponent(id) + '/transcript?') &&
        new URL(r.url()).searchParams.get('archived') === 'true',
    ),
    activate(cold.locator('.thread-row')),
  ])
  await page.getByRole('heading', { name: 'alpha archived', exact: true }).waitFor()
  const data = await history.json()
  check(
    'W22-119',
    history.ok() &&
      data.threadId === id &&
      data.targetId === target &&
      data.epoch === original.epoch &&
      empty() &&
      sent.slice(before).every((f) => f.scope === null) &&
      !writes.some((url) => url.endsWith('/resume')),
    '真实活跃 E01 与 E05 后进入归档，更高订阅号清为空。打开未加载的归档行只读 H108，原目标代次一致，不重新订阅正文，不恢复会话',
  )
}
await pair(() => fixture(narrow, run, bark.permit))
