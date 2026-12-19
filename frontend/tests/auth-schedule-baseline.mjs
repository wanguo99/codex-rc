// Fixed A0 performance fixture for the actual Central production frontend.
// All identities, messages, requests and responses are synthetic; no SSH,
// network target, account or operation outside this loopback fixture exists.
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { preview } from 'vite'
import { launchFixtureBrowser, engine } from './fixture-browser.mjs'

const root = fileURLToPath(new URL('../', import.meta.url))
const server = await preview({
  root,
  configFile: false,
  preview: { host: '127.0.0.1', port: 0 },
  logLevel: 'silent',
})
const origin = 'http://127.0.0.1:' + server.httpServer.address().port
const browser = await launchFixtureBrowser()
const scenarios = [
  { name: 'fast', delay: 0, slowPending: 0 },
  { name: '120ms', delay: 120, slowPending: 0 },
  { name: '150ms', delay: 150, slowPending: 0 },
  { name: '150ms-slow-peer', delay: 150, slowPending: 1500 },
  { name: 'active-first', delay: 150, slowPending: 0, slowHistory: 1500 },
]
const samples = Number(process.env.RC_AUTH_BASELINE_SAMPLES || 3)
assert.ok(Number.isInteger(samples) && samples >= 1 && samples <= 10)
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
const row = (target) => ({
  id: 'shared',
  title: '合成项目 ' + target,
  cwd: '/fixture/project',
  source: 'cli',
  model: 'fixture-model',
  updatedAt: 10,
  lastInputAt: 10,
  status: 'idle',
  flags: [],
  pendingCount: 0,
  pendingKeys: [],
  needsAttention: false,
  blockingAttention: false,
  pendingUncertain: false,
  attached: true,
  attachNote: '',
  canSend: true,
  activeTurnId: null,
})
const identity = 'fixture-device'
const user = { id: 'fixture-user', username: 'fixture', platformRole: 'user' }
const workspace = { id: 'fixture-workspace', label: 'Fixture' }
const targets = ['east', 'west'].map((id) => ({
  id,
  label: id,
  kind: 'ssh',
  status: 'unconfigured',
  role: 'owner',
  manageable: true,
  connectionState: 'online',
}))
const expectedMessage = '合成消息 east'
const syntheticApproval = {
  key: 'fixture-request',
  contextVersion: 'a'.repeat(64),
  title: '命令执行审批',
  method: 'item/commandExecution/requestApproval',
  reason: '',
  command: 'fixture command only',
  options: ['accept', 'decline'],
  submitted: false,
}

async function run(scenario, sample) {
  const page = await browser.newPage({ serviceWorkers: 'block', viewport: { width: 1280, height: 800 } })
  const versions = { east: { epoch: 'east-epoch', revision: 1 }, west: { epoch: 'west-epoch', revision: 1 } }
  const rows = { east: row('east'), west: row('west') }
  const records = []
  const writes = []
  const echoed = []
  let authenticated = false
  let activeSlot
  let socket
  let measured = false
  let slowPeerStarted = false
  let slowPeerCompleted = false
  let slowHistoryStarted = false
  let slowHistoryCompleted = false
  const requestedHistoryPages = []
  let approval = false
  const publish = () => socket?.send(JSON.stringify({ type: 'targets.changed', targets: versions }))
  await page.routeWebSocket('**/events', (stream) => {
    assert.ok(authenticated)
    assert.equal(new URL(stream.url()).pathname, '/api/v2/tabs/' + activeSlot + '/events')
    socket = stream
    stream.onClose(() => {
      if (socket === stream) socket = null
    })
    stream.onMessage((raw) => {
      const { type, sequence } = JSON.parse(raw)
      if (type === 'workbench.ping')
        return stream.send(JSON.stringify({ type: 'workbench.pong', schemaVersion: 2, sequence }))
      assert.equal(type, 'transcript.subscribe')
    })
    publish()
  })
  await page.addInitScript(() => {
    window.fixtureMarks = {}
    window.fixtureRequests = []
    const originalFetch = window.fetch
    window.fetch = function (input, init) {
      const url = new URL(input instanceof Request ? input.url : String(input), location.href)
      if (url.origin === location.origin && url.pathname.startsWith('/api/')) {
        const entry = {
          path: url.pathname,
          method: init?.method ?? (input instanceof Request ? input.method : 'GET'),
          startTime: performance.now(),
          identity: /\/auth\/session$/.test(url.pathname) && !url.searchParams.has('capabilities'),
        }
        window.fixtureRequests.push(entry)
        return originalFetch.call(this, input, init).then((response) => {
          entry.responseEnd = performance.now()
          return response
        })
      }
      return originalFetch.call(this, input, init)
    }
    function mark(name) {
      if (!(name in window.fixtureMarks)) window.fixtureMarks[name] = Math.round(performance.now())
    }
    function inspect() {
      if (document.querySelector('[data-codex-startup]')) mark('html')
      if (document.querySelector('.unified-reader')) mark('workspace')
      if ([...document.querySelectorAll('h1')].some((e) => e.textContent?.trim() === '登录工作台'))
        mark('login')
      if ([...document.querySelectorAll('.thread-row')].some((e) => e.textContent.includes('合成项目 east')))
        mark('healthyRow')
      if (document.body?.textContent.includes('合成消息 east')) mark('message')
      if (window.fixtureMarks.sendClick) {
        if (document.querySelector('.composer .send[aria-busy="true"]')) mark('sendFeedback')
        if (document.querySelector('main.chat')?.textContent.includes('fixture synthetic message'))
          mark('sentMessage')
      }
      const approval = document.querySelector('.interaction-banner-title')
      if (
        approval?.textContent === '合成项目 west · west' &&
        approval.closest('.interaction-dock')?.querySelector('.interaction-banner-actions')
      )
        mark('approval')
      if (window.fixtureMarks.approval && !approval && window.fixtureApprovalClicked) mark('approvalClosed')
    }
    new MutationObserver(inspect).observe(document, { childList: true, subtree: true, attributes: true })
    document.addEventListener('DOMContentLoaded', inspect)
    document.addEventListener(
      'click',
      (event) => {
        if (event.target.closest('.composer .send')) window.fixtureMarks.sendClick ??= performance.now()
      },
      true,
    )
  })
  await page.route('**/api/**', async (route) => {
    const req = route.request()
    const url = new URL(req.url())
    const path = url.pathname
    if (measured) {
      if (scenario.slowPending && path.endsWith('/west/pending')) slowPeerStarted = true
      const slowHistory =
        scenario.slowHistory && path.endsWith('/east/threads') && !url.searchParams.has('cursor')
      if (slowHistory) slowHistoryStarted = true
      await sleep(
        scenario.delay +
          (path.endsWith('/west/pending') ? scenario.slowPending : 0) +
          (slowHistory ? scenario.slowHistory : 0),
      )
      if (slowHistory) slowHistoryCompleted = true
      if (scenario.slowPending && path.endsWith('/west/pending')) slowPeerCompleted = true
    }
    const reply = (json) => route.fulfill({ json })
    if (path === '/api/v2/deployment') return reply({ mode: 'central', apiVersion: 2 })
    const match = /^\/api\/v2\/(?:tabs\/([a-f0-9]{32})\/)?(.*)$/.exec(path)
    assert.ok(match, path)
    const [, slot, suffix] = match
    if (suffix === 'auth/session' && url.searchParams.get('capabilities') === 'tab-sessions') {
      assert.equal(slot, undefined)
      return reply({ authenticated: false, tabSessions: true })
    }
    assert.ok(slot, 'Private bootstrap/data must use the selected tab scope')
    activeSlot ??= slot
    assert.equal(slot, activeSlot)
    if (suffix === 'auth/session')
      return reply(
        authenticated
          ? { authenticated: true, deviceId: identity, user, workspace, tabSessions: true }
          : { authenticated: false, tabSessions: true },
      )
    if (suffix === 'auth/login') {
      assert.equal(req.method(), 'POST')
      assert.deepEqual(req.postDataJSON(), {
        username: 'fixture',
        password: 'synthetic-fixture',
        remember: false,
      })
      authenticated = true
      return reply({ authenticated: true })
    }
    assert.ok(authenticated)
    assert.equal(req.headers()['x-rc-device'], identity)
    if (suffix === 'targets') return reply({ items: targets })
    if (suffix === 'prompts') return reply({ revision: 0, items: [] })
    const catalogPage = (target) => ({
      targetId: target,
      epoch: versions[target].epoch,
      loadedIds: ['shared'],
      loadedComplete: true,
      nextCursor: null,
      threads: [rows[target]],
    })
    if (suffix === 'threads')
      return reply({
        items: targets.map((t) => ({
          targetId: t.id,
          label: t.id,
          available: true,
          page: catalogPage(t.id),
        })),
      })
    const target = suffix.split('/')[1]
    assert.ok(rows[target], suffix)
    const scope = { targetId: target, epoch: versions[target].epoch }
    if (suffix.endsWith('/active-threads')) return reply(catalogPage(target))
    if (suffix.endsWith('/threads')) {
      assert.equal(url.searchParams.get('limit'), '30')
      const page = catalogPage(target)
      if (scenario.slowHistory && target === 'east') {
        const cursor = url.searchParams.get('cursor')
        if (measured) requestedHistoryPages.push(cursor)
        const cold = (n) => ({
          ...row(target),
          id: 'cold-' + n,
          title: '合成历史 east-' + n,
          status: 'notLoaded',
          attached: false,
          canSend: false,
          updatedAt: -n,
          lastInputAt: -n,
        })
        page.threads = cursor
          ? [cold(30), cold(31), cold(32)]
          : [rows.east, ...Array.from({ length: 29 }, (_, n) => cold(n + 1))]
        page.nextCursor = cursor ? null : 'cold-2'
      }
      return reply(page)
    }
    if (suffix.endsWith('/message-time'))
      return reply({ ...scope, threadId: suffix.split('/')[3], lastMessageAt: 1700000000 })
    if (suffix.endsWith('/pending')) {
      const pendingKeys = target === 'west' && approval ? [syntheticApproval.key] : []
      return reply({
        ...scope,
        revision: versions[target].revision,
        complete: true,
        items: pendingKeys.length
          ? [
              {
                threadId: 'shared',
                title: rows[target].title,
                pendingKeys,
                pendingCount: 1,
                pendingUncertain: false,
                attached: true,
                blockingAttention: true,
              },
            ]
          : [],
      })
    }
    if (suffix.endsWith('/preferences'))
      return reply({
        ...scope,
        scope: (target === 'east' ? 'a' : 'b').repeat(64),
        revision: 0,
        writable: true,
        data: { pins: [], manualOrder: [], seen: {} },
      })
    if (suffix.endsWith('/limits')) return reply({ available: false, items: [] })
    if (suffix.endsWith('/control')) return reply({ ...scope, thread: rows[target] })
    if (suffix.endsWith('/operations'))
      return reply({ items: records.filter((op) => op.targetId === target) })
    if (/\/operations\/[^/]+$/.test(suffix))
      return reply(records.find((op) => op.operationId === suffix.split('/').at(-1)))
    if (suffix.endsWith('/transcript'))
      return reply({
        ...scope,
        threadId: 'shared',
        nextCursor: null,
        turns: [
          {
            id: 'turn',
            status: 'completed',
            hasActivity: false,
            items: [
              { id: 'reply', type: 'agentMessage', text: '合成消息 ' + target },
              ...(target === 'east' ? echoed : []),
            ],
          },
        ],
      })
    if (suffix.endsWith('/interactions'))
      return reply({
        ...scope,
        threadId: 'shared',
        attached: true,
        pendingUncertain: false,
        needsAttention: target === 'west' && approval,
        pending: target === 'west' && approval ? [syntheticApproval] : [],
      })
    if (suffix.endsWith('/messages') || suffix.endsWith('/responses')) {
      assert.equal(req.method(), 'POST')
      const body = req.postDataJSON()
      assert.equal(body.connectionEpoch, scope.epoch)
      assert.ok(body.operationId)
      const action = suffix.endsWith('/messages') ? 'message' : 'interaction'
      assert.equal(target, action === 'message' ? 'east' : 'west')
      assert.equal(writes.filter((item) => item === action).length, 0, 'Never repeat a synthetic mutation')
      writes.push(action)
      if (action === 'message') {
        assert.equal(body.text, 'fixture synthetic message')
        assert.equal(body.expectedTurnId, null)
        echoed.push({ id: 'sent', type: 'userMessage', text: body.text, clientId: body.operationId })
      } else {
        assert.ok(approval)
        assert.equal(body.choice, 'accept')
        assert.equal(body.contextVersion, syntheticApproval.contextVersion)
        approval = false
        Object.assign(rows.west, {
          pendingCount: 0,
          pendingKeys: [],
          needsAttention: false,
          blockingAttention: false,
        })
      }
      const op = {
        ...scope,
        threadId: 'shared',
        operationId: body.operationId,
        action,
        state: 'confirmed',
        reviewed: false,
        updatedAt: 1,
      }
      records.push(op)
      versions[target].revision++
      publish()
      return reply(op)
    }
    throw new Error('Unexpected fixture request: ' + suffix)
  })
  const stats = async (since = 0) =>
    page.evaluate((start) => {
      const entries = performance
        .getEntriesByType('resource')
        .filter((entry) => new URL(entry.name).pathname.startsWith('/api/') && entry.startTime >= start)
      const identity = (entry) =>
        /\/auth\/session$/.test(new URL(entry.name).pathname) &&
        !new URL(entry.name).searchParams.has('capabilities')
      const sent = window.fixtureRequests.filter((entry) => entry.startTime >= start)
      return {
        total: entries.length,
        identity: entries.filter(identity).length,
        startedTotal: sent.length,
        startedIdentity: sent.filter((entry) => entry.identity).length,
      }
    }, since)
  try {
    await page.goto(origin)
    await page.locator('input[name=username]').fill('fixture')
    await page.locator('input[name=password]').fill('synthetic-fixture')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    const session = page.locator('.thread-row').filter({ hasText: '合成项目 east' })
    await session.click()
    await page.getByText(expectedMessage, { exact: true }).waitFor()
    // Allow the initial setup traffic to finish before starting measured reload.
    await page.waitForTimeout(600)
    assert.equal(writes.length, 0)
    measured = true
    await page.reload({ waitUntil: 'domcontentloaded' })
    await page.getByText(expectedMessage, { exact: true }).waitFor({ timeout: 20000 })
    if (scenario.slowHistory) {
      assert.equal(slowHistoryStarted, true)
      assert.equal(slowHistoryCompleted, false, 'Active transcript must not wait for native history')
    }
    if (scenario.slowPending) {
      assert.equal(slowPeerStarted, true, 'Slow peer request must already be in flight')
      assert.equal(
        slowPeerCompleted,
        false,
        'Healthy transcript must mount before slow peer pending response',
      )
    }
    await page.waitForTimeout(600)
    const marks = await page.evaluate(() => window.fixtureMarks)
    assert.ok(
      marks.workspace && marks.healthyRow && marks.message,
      'All startup milestones must be observable',
    )
    assert.equal(marks.login, undefined, 'Authenticated refresh never displays a transient login screen')
    const startup = await stats()
    assert.ok(
      startup.startedIdentity === 1,
      'Healthy startup has exactly one identity restoration; ordinary reads do not query identity',
    )
    assert.equal(writes.length, 0, 'Reload never submits native operations')
    const result = { engine, scenario: scenario.name, sample, marks, startup }
    if (scenario.name === '120ms') {
      const send = page.getByRole('button', { name: '发送', exact: true })
      await page.getByLabel('会话消息输入').fill('fixture synthetic message')
      await page.waitForFunction(() => !document.querySelector('.composer button[type=submit]')?.disabled)
      const start = await page.evaluate(() => performance.now())
      const sent = page.waitForResponse((r) => new URL(r.url()).pathname.endsWith('/messages'))
      await send.click()
      await (await sent).finished()
      const timing = await page.evaluate(() => {
        const { sendClick, sendFeedback, sentMessage } = window.fixtureMarks
        const entries = window.fixtureRequests.filter((entry) => entry.startTime >= sendClick)
        const post = entries.find((entry) => entry.method === 'POST' && entry.path.endsWith('/messages'))
        const reads = ['/control', '/operations', '/targets'].map((path) =>
          entries.find((entry) => entry.method === 'GET' && entry.path.endsWith(path)),
        )
        return {
          feedbackMs: Math.round(sendFeedback - sendClick),
          bubbleMs: Math.round(sentMessage - sendClick),
          parallel:
            reads.every(Boolean) &&
            Math.max(...reads.map((entry) => entry.startTime)) <
              Math.min(...reads.map((entry) => entry.responseEnd)),
          preflightMs: Math.round((post?.startTime ?? 0) - sendClick),
          feedbackBeforePreflight: reads.every((entry) => entry && sendFeedback < entry.responseEnd),
        }
      })
      assert.ok(timing.parallel, 'Sending reads the control, operations and target list concurrently')
      assert.ok(timing.feedbackBeforePreflight, 'Sending feedback appears while preflight is still pending')
      assert.ok(Number.isFinite(timing.bubbleMs) && timing.bubbleMs >= 0)
      assert.ok(timing.preflightMs >= 0)
      result.message = {
        ...(await stats(start)),
        ms: Math.round(await page.evaluate((s) => performance.now() - s, start)),
        ...timing,
      }
      await page.waitForTimeout(800)
      // A different target produces the approval; the current east session
      // and its scope remain unchanged throughout the interaction.
      approval = true
      Object.assign(rows.west, {
        pendingCount: 1,
        pendingKeys: [syntheticApproval.key],
        needsAttention: true,
        blockingAttention: true,
      })
      versions.west.revision++
      const arrived = await page.evaluate(() => performance.now())
      publish()
      const accept = page.getByRole('button', { name: '同意本次', exact: true })
      await accept.waitFor({ timeout: 20000 })
      const opened = await page.evaluate(() => window.fixtureMarks.approval)
      result.approvalOpen = { ...(await stats(arrived)), ms: Math.round(opened - arrived) }
      const clicked = await page.evaluate(() => {
        window.fixtureApprovalClicked = true
        return performance.now()
      })
      const submitted = page.waitForResponse((r) => new URL(r.url()).pathname.endsWith('/responses'))
      await accept.click()
      await accept.waitFor({ state: 'detached', timeout: 20000 })
      const closedMs = Math.round(await page.evaluate((s) => window.fixtureMarks.approvalClosed - s, clicked))
      // The card deliberately closes before its background submission starts.
      // Measure closing independently, but assert the actual write after its response.
      await (await submitted).finished()
      result.approvalSubmit = { ...(await stats(clicked)), ms: closedMs }

      assert.ok(Number.isFinite(result.approvalOpen.ms) && result.approvalOpen.ms >= 0)
      assert.ok(Number.isFinite(result.approvalSubmit.ms) && result.approvalSubmit.ms >= 0)
      assert.deepEqual(writes, ['message', 'interaction'])
      for (const phase of [result.message, result.approvalOpen, result.approvalSubmit])
        assert.equal(phase.startedIdentity, 0, 'Healthy operations must not independently query identity')
    }
    if (scenario.name === 'fast' && sample === 1) {
      // Exercise the non-mutating ordinary read path after the measured
      // startup window, including a different target with the same Thread ID.
      const began = await page.evaluate(() => performance.now())
      await page.locator('.thread-row').filter({ hasText: '合成项目 west' }).click()
      await page.getByText('合成消息 west', { exact: true }).waitFor()
      await page.locator('.thread-row').filter({ hasText: '合成项目 east' }).click()
      await page.getByText(expectedMessage, { exact: true }).waitFor()
      await page.waitForTimeout(600)
      const ordinaryReads = await stats(began)
      assert.ok(ordinaryReads.startedTotal > 0)
      assert.equal(ordinaryReads.startedIdentity, 0, 'Ordinary cross-target reads require no identity GET')
      assert.equal(writes.length, 0)
      result.ordinaryReads = ordinaryReads
    }
    if (scenario.slowHistory) {
      await page.locator('.thread-row').filter({ hasText: '合成历史 east-29' }).waitFor()
      assert.equal(slowHistoryCompleted, true)
      const firstPageRequests = requestedHistoryPages.filter((cursor) => cursor === null).length
      await page.locator('.thread-list').evaluate((el) => (el.scrollTop = el.scrollHeight))
      await page.locator('.thread-row').filter({ hasText: '合成历史 east-32' }).waitFor()
      assert.equal(requestedHistoryPages.filter((cursor) => cursor === 'cold-2').length, 1)
      assert.equal(requestedHistoryPages.filter((cursor) => cursor === null).length, firstPageRequests)
      assert.equal(writes.length, 0)
    }
    if (scenario.slowPending) {
      await page.locator('.thread-row').filter({ hasText: '合成项目 west' }).waitFor()
      assert.equal(slowPeerCompleted, true, 'Slow peer still finishes independently')
      assert.equal(writes.length, 0)
    }
    console.log(JSON.stringify(result))
  } finally {
    await page.close()
  }
}
try {
  const selectedScenario = process.env.RC_AUTH_BASELINE_SCENARIO
  const scheduled = scenarios.filter((scenario) => !selectedScenario || scenario.name === selectedScenario)
  assert.ok(scheduled.length, 'Unknown baseline scenario')
  for (const scenario of scheduled) for (let i = 1; i <= samples; i++) await run(scenario, i)
  console.log('PASS bounded identity/startup baseline and synthetic business operations: ' + engine)
} finally {
  await browser.close()
  await server.close()
}
