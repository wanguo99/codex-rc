// Time delivery of unmodified responses only. All selected files use the native browser upload.
import assert from 'node:assert/strict'
import { stage, until } from './interaction_pair.mjs'
import { readerAccess } from './reader_fixture.mjs'
import {
  api,
  button,
  check,
  fixture,
  login,
  mode,
  narrow,
  origin,
  pair,
  password,
} from './registry_fixture.mjs'

const group = process.env.RC_GROUP
const scenario = process.env.RC_DESTINATION
const current = ['B', 'D'].includes(group)
const stable = scenario === 'stable'
const late = scenario === 'late'
const reader = readerAccess()
const draft = '待发送的合成草稿'
const files = (stable ? ['first', 'second'] : ['first']).map((name) => ({
  name: name + '.bin',
  mimeType: 'application/octet-stream',
  buffer: Buffer.from('synthetic-' + name),
}))
const counts = { case: scenario, group, attempts: 0, statuses: [], exactReceipts: 0 }
let expected

function permit(req) {
  if (reader.permit(req)) return true
  const file = files[counts.attempts]
  if (!expected || !file || req.method() !== 'POST' || req.url() !== expected.url) return false
  const headers = req.headers()
  if (
    headers['x-rc-device'] !== expected.device ||
    headers['x-rc-file-name'] !== file.name ||
    headers['content-type'] !== file.mimeType
  )
    return false
  counts.attempts++
  return true
}

// Delay actual callbacks in the late case. No events, replies, requests or state are synthesized.
function observe(late) {
  const stats = {
    sequence: [],
    held: 0,
    movedCatalog: 0,
    movedControl: 0,
    sameScope: true,
    queuedEvents: 0,
    queuedReads: 0,
    released: 0,
    sentSizes: [],
  }
  const queue = []
  let paused = false
  let scope
  let arm = false
  let release
  const older = new Promise((resolve) => {
    release = resolve
  })
  const gate = (window.destinationGate = {
    stats,
    begin(data) {
      scope = data
      arm = data.arm
    },
    pause() {
      paused = true
    },
    release,
    drain() {
      release()
      paused = false
      for (const deliver of queue.splice(0)) deliver()
    },
  })
  if (late) {
    const handler = Object.getOwnPropertyDescriptor(WebSocket.prototype, 'onmessage')
    Object.defineProperty(WebSocket.prototype, 'onmessage', {
      ...handler,
      set(fn) {
        if (typeof fn !== 'function') return handler.set.call(this, fn)
        handler.set.call(this, function (event) {
          if (!paused) return fn.call(this, event)
          stats.queuedEvents++
          queue.push(() => fn.call(this, event))
        })
      },
    })
  }
  const read = window.fetch
  window.fetch = async (...args) => {
    const response = await read(...args)
    if (!scope || !response.url.startsWith(scope.base + '/') || (args[1]?.method ?? 'GET') !== 'GET')
      return response
    if (paused) {
      stats.queuedReads++
      await new Promise((resolve) => queue.push(resolve))
    }
    if (response.ok && response.url === scope.selected + '/control') {
      const data = await response.clone().json()
      const thread = data.thread
      const original = thread.cwd === '/workspace'
      stats.sameScope &&=
        data.targetId === scope.target &&
        data.epoch === scope.epoch &&
        thread.id === scope.thread &&
        thread.activeTurnId == null &&
        thread.canSend === true &&
        (original || thread.cwd === '/workspace/example')
      stats.sequence.push(original ? 'old' : 'new')
      if (arm && original) {
        arm = false
        stats.held++
        if (late) gate.pause()
        await older
        stats.released++
      }
      if (!original) stats.movedControl++
    } else if (response.ok && response.url.split('?')[0] === scope.base + '/threads') {
      const data = await response.clone().json()
      if (
        data.epoch === scope.epoch &&
        data.threads?.some(
          (row) =>
            row.id === scope.thread &&
            row.cwd === '/workspace/example' &&
            row.activeTurnId == null &&
            (late || row.title === 'moved current'),
        )
      )
        stats.movedCatalog++
    }
    return response
  }
  const send = XMLHttpRequest.prototype.send
  XMLHttpRequest.prototype.send = function (body) {
    if (scope && body instanceof File) {
      stats.sequence.push('post')
      stats.sentSizes.push(body.size)
    }
    return Reflect.apply(send, this, arguments)
  }
}

async function run(page, writes, activate) {
  assert.ok(['stable', 'visible', 'late'].includes(scenario))
  assert.equal(mode, ['A', 'B'].includes(group) ? 'python' : 'rust')
  await page.addInitScript(observe, late)
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const identity = await login(page, 'admin', password, activate)
  const { items } = await (await targets).json()
  assert.equal(items.length, 1)
  const target = items[0].id
  const base = api + 'targets/' + encodeURIComponent(target)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const thread = await row.getAttribute('data-thread-id')
  const selected = reader.select(base, thread)
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url() === selected + '/control' && r.ok()),
    activate(row.locator('.thread-row')),
  ])
  const original = await response.json()
  const epoch = original.epoch
  const heading = page.locator('.chat-header h2')
  const editor = page.getByLabel('会话消息输入', { exact: true })
  const more = page.locator('.attachment-upload-toggle:enabled')
  const paint = () =>
    page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
  const snapshot = () => page.evaluate(() => window.destinationGate.stats)
  await heading.filter({ hasText: 'alpha current' }).waitFor()
  await more.waitFor()
  await editor.fill(draft)
  await stage('original')
  check(
    'INT.destination.original',
    !!thread &&
      !!epoch &&
      original.targetId === target &&
      original.thread.id === thread &&
      original.thread.activeTurnId == null &&
      original.thread.canSend &&
      original.thread.cwd === '/workspace',
    counts,
  )
  await activate(more)
  const [picker] = await Promise.all([
    page.waitForEvent('filechooser'),
    activate(button(page, '上传到工程目录')),
  ])
  const authorized = {
    url: selected + '/project-files?connectionEpoch=' + encodeURIComponent(epoch),
    device: identity.deviceId,
  }
  const replies = []
  page.on('response', (reply) => {
    if (reply.url() === authorized.url) replies.push(reply)
  })
  const arm = !stable && current
  await page.evaluate((data) => window.destinationGate.begin(data), {
    target,
    base,
    thread,
    epoch,
    selected,
    arm,
  })
  check(
    'INT.destination.picker',
    picker.isMultiple() && !!authorized.device && !counts.attempts,
    '同一会话的工程上传',
  )
  try {
    if (arm) {
      await picker.setFiles(files)
      await page.waitForFunction(() => window.destinationGate.stats.held === 1)
    } else if (late) {
      await page.evaluate(() => window.destinationGate.pause())
    }
    if (!stable) await stage('move')
    if (scenario === 'visible') {
      await heading.filter({ hasText: 'moved current' }).waitFor()
      await page.waitForFunction(() => window.destinationGate.stats.movedCatalog > 0)
      await paint()
    }
    const prior = await snapshot()
    counts.visibleBefore = await heading.filter({ hasText: 'moved current' }).isVisible()
    counts.catalogBefore = prior.movedCatalog
    counts.controlsBefore = prior.movedControl
    check(
      'INT.destination.before',
      !counts.attempts &&
        prior.sameScope &&
        prior.held === Number(arm) &&
        !prior.released &&
        (scenario === 'visible'
          ? counts.visibleBefore && counts.catalogBefore > 0
          : !counts.visibleBefore && !counts.catalogBefore && !counts.controlsBefore),
      '已核对服务端生效与页面可见时序，尚未写入',
    )
    expected = authorized
    if (arm) await page.evaluate(() => window.destinationGate.release())
    else await picker.setFiles(files)

    const note = page.getByRole('status').filter({ hasText: /已上传到工程目录|已完成 \d+\/\d+，已停止/ })
    await note.waitFor()
    await more.waitFor()
    await paint()
    const text = await note.innerText()
    counts.changedNotice = text.includes('工作目录已变化，请重新选择')
    counts.successNotice = text.includes('已上传到工程目录') && text.includes(files.at(-1).name)
    counts.draft = (await editor.inputValue()) === draft
    counts.transport = await snapshot()
    await until(() => replies.length === counts.attempts)
    for (const [index, reply] of replies.entries()) {
      counts.statuses.push(reply.status())
      if (reply.status() === 201) {
        const body = await reply.json()
        if (body.name === files[index].name && body.size === files[index].buffer.length)
          counts.exactReceipts++
      }
    }
    const end = counts.transport
    check(
      'INT.destination.receipt',
      end.sameScope &&
        end.held === end.released &&
        (!late || (!end.movedCatalog && !end.movedControl)) &&
        end.sentSizes.length === counts.attempts &&
        end.sentSizes.every((n, i) => n === files[i].buffer.length) &&
        counts.statuses.length === counts.attempts &&
        counts.statuses.filter((s) => s === 201).length === counts.exactReceipts,
      '仅记录实际上传字节数、状态和回执，落点另由合成 SFTP 核对',
    )
  } finally {
    if (!counts.transport) counts.transport = await snapshot()
    await page.evaluate(() => window.destinationGate.drain())
  }
  await paint()
  await stage('finish')
  check(
    'INT.destination.finish',
    counts.attempts === counts.statuses.length &&
      writes.filter((url) => url.includes('/project-files?')).length === counts.attempts &&
      !writes.some((url) => /\/(messages|interrupt|responses)$/.test(url)),
    '同一目标和会话，未新增消息或交互动作',
  )
}

await pair(() => fixture(narrow, run, permit))
