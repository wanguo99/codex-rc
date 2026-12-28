// The wire H045/H067/H086 responses are real. Only a page-local copy of
// the control state temporarily differs from the loaded catalogue.
import { api, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

const access = readerAccess()
function capture(endpoint) {
  const q = (window.catalogSync = { reads: [], permissions: 0, operations: 0, sockets: 0 })
  const fetch = window.fetch.bind(window)
  window.fetch = async function (path, opts) {
    const url = new URL(path, location.href).href
    if (url === endpoint) q.permissions++
    if (q.operation && url.startsWith(q.operation)) q.operations++
    if (url !== q.path) return fetch(path, opts)
    const item = { at: performance.now(), original: false }
    q.reads.push(item)
    const r = await fetch(path, opts)
    const data = await r.clone().json()
    item.original =
      r.ok &&
      data.thread.attached === true &&
      data.targetId === q.id &&
      data.epoch === q.epoch &&
      data.thread.id === q.thread
    if (q.allow) return r
    const body = {
      ...data,
      attachmentPending: true,
      thread: { ...data.thread, attached: false, canSend: false },
    }
    return new Response(JSON.stringify(body), {
      status: r.status,
      headers: { 'Content-Type': 'application/json' },
    })
  }
  window.WebSocket = new Proxy(window.WebSocket, {
    construct(W, args) {
      const stream = new W(...args)
      if (!Array.isArray(args[1]) || !args[1].includes('codex-rc-v2')) return stream
      q.sockets++
      stream.addEventListener('message', (e) => {
        const m = JSON.parse(e.data)
        if (!e.isTrusted || m.schemaVersion !== 2 || m.type !== 'targets.changed') return
        if (q.initial) {
          e.stopImmediatePropagation()
          return
        }
        q.initial = m.targets
        q.emit = (catalog, allow) => {
          const value = JSON.parse(e.data)
          const v = value.targets[q.id]
          q.sequence = (q.sequence || 0) + 1
          v.revision += q.sequence
          v.catalogRevision = catalog
          q.allow = allow
          q.last = performance.now()
          stream.onmessage(new MessageEvent('message', { data: JSON.stringify(value) }))
        }
      })
      return stream
    },
  })
}
async function run(page, writes, activate) {
  const endpoint = api + 'targets'
  await page.addInitScript(capture, endpoint)
  const replies = []
  page.on('response', (r) => {
    if (r.ok() && r.url().startsWith(endpoint)) replies.push(r)
  })
  const info = page.waitForResponse(endpoint)
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const t = (await (await info).json()).items[0]
  const base = endpoint + '/' + encodeURIComponent(t.id)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const thread = await row.getAttribute('data-thread-id')
  const path = access.select(base, thread) + '/control'
  const operation = base + '/operations?'
  await page.waitForFunction(() => !!window.catalogSync.initial)
  // Settle an initial E04 delivered after H045, which legitimately schedules
  // a second full catalogue sweep independently of the selected control.
  await page.waitForLoadState('networkidle')
  const start = await page.evaluate(
    (v) => {
      const q = window.catalogSync
      const version = q.initial[v.id]
      Object.assign(q, v, { epoch: version.epoch })
      return { revision: version.catalogRevision, permissions: q.permissions }
    },
    { id: t.id, path, thread, operation },
  )
  const sync = page.getByText('正在同步会话状态…', { exact: true })
  const manual = page.getByRole('button', { name: /^(恢复会话|接入会话)$/ })
  const input = page.getByLabel('会话消息输入', { exact: true })
  const waitForRead = (n) =>
    page.waitForFunction(
      (n) => {
        const q = window.catalogSync
        return q.reads.length >= n && q.reads.at(-1).original
      },
      n,
      { timeout: 4500 },
    )
  const inspect = () =>
    page.evaluate(() => {
      const { reads, permissions, operations, sockets, last } = window.catalogSync
      return { reads, permissions, operations, sockets, last }
    })
  const emit = (catalog, allow = false) =>
    page.evaluate(([catalog, allow]) => window.catalogSync.emit(catalog, allow), [catalog, allow])
  await activate(row.locator('.thread-row'))
  await sync.waitFor()
  await waitForRead(2)
  await page.waitForTimeout(300)
  const first = await inspect()
  check(
    'W22-173.pending',
    first.reads.length === 2 &&
      first.reads.every((r) => r.original) &&
      first.permissions - start.permissions === 2 &&
      first.operations === 2 &&
      !(await manual.count()) &&
      (await sync.isVisible()),
    '已加载会话的 H086 实际已接入。仅交付副本标为附加待确认。立即按当前范围再取一次控制和操作，未开放手动接入或恢复',
  )
  await emit(start.revision)
  await page.waitForTimeout(350)
  const repeated = await inspect()
  const next = (start.revision ?? 0) + 1
  await emit(next)
  await waitForRead(3)
  await page.waitForTimeout(260)
  const changed = await inspect()
  check(
    'W22-173',
    repeated.reads.length === 2 &&
      changed.reads.length === 3 &&
      changed.reads[2].at - changed.last < 1300 &&
      changed.permissions - first.permissions === 1 &&
      changed.operations === 3 &&
      (await sync.isVisible()) &&
      !(await manual.count()),
    '同一代次的普通修订不重复读取。仅换目录修订后 H045、H067 和 H086 各复核一次，仍待同步时无手动恢复入口',
  )
  await emit(-1)
  await waitForRead(4)
  await page.waitForTimeout(300)
  await emit(1.5)
  await emit(String(next + 2))
  await page.waitForTimeout(350)
  const invalid = await inspect()
  await emit(0, true)
  await waitForRead(5)
  await sync.waitFor({ state: 'hidden' })
  await input.fill('catalog test, no send')
  await page.locator('.composer button.send:enabled').waitFor()
  const ready = await inspect()
  const control = replies.filter((r) => r.url() === path)
  const operations = replies.filter((r) => r.url().startsWith(operation))
  check(
    'W22-006',
    invalid.reads.length === 4 &&
      ready.reads.length === 5 &&
      ready.reads.every((r) => r.original) &&
      ready.sockets === 1 &&
      control.length === 5 &&
      operations.length === 5 &&
      [...control, ...operations].every(
        (r) => r.request().method() === 'GET' && r.request().headers()['x-rc-device'] === deviceId,
      ) &&
      operations.every((r) => new URL(r.url()).searchParams.get('threadId') === thread) &&
      !(await manual.count()) &&
      !writes.some((s) => s.endsWith('/messages')),
    '正整数改为负数时目录键转为缺省，小数与字符串保持缺省，不影响有效代次。零恢复合法修订，H086 原样交付后同步结束，仍是原会话。无任务提交',
  )
}
await pair(() => fixture(narrow, run, access.permit))
