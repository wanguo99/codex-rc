// Browser-only fixture. Never contacts a live Codex session or uses real credentials.
import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { resolve, sep } from 'node:path'
import { engine, launchFixtureBrowser } from './fixture-browser.mjs'
import axe from 'axe-core'
import { assertStableLongDraft } from './composer-geometry.mjs'
import { assertStatusTextAlignment } from './status-geometry.mjs'
import { assertClipboardImageDraft } from './clipboard-images.mjs'
import { sessionFilter } from './session-filter.mjs'
const localOnly = process.argv.includes('--local')
const localSettingsLabel = localOnly ? '系统设置' : '界面设置'
assert.ok(
  localOnly || process.env.CODEX_RC_LEGACY_DIST,
  'Set CODEX_RC_LEGACY_DIST to the archived original workspace build',
)
const root =
  resolve(process.env.CODEX_RC_LEGACY_DIST ?? fileURLToPath(new URL('../dist/', import.meta.url))) + sep
let invalidShell = false
let assetProbes = 0
const server = createServer(async (req, res) => {
  const url = new URL(req.url, 'http://localhost')
  if (invalidShell && url.pathname === '/') {
    res
      .writeHead(200, { 'Content-Type': 'text/html', 'Cache-Control': 'no-store' })
      .end('<html><body></body></html>')
    return
  }
  if (url.pathname === '/assets/frp-recovery-test.js') {
    assetProbes++
    const broken = assetProbes === 1
    res
      .writeHead(200, {
        'Content-Type': broken ? 'text/html' : 'application/javascript',
        'Cache-Control': 'no-store',
      })
      .end(broken ? '<html>Gateway</html>' : '/* recovered */')
    return
  }
  const file = resolve(root, url.pathname === '/' ? 'index.html' : url.pathname.slice(1))
  if (!file.startsWith(root)) {
    res.writeHead(404).end()
    return
  }
  try {
    const bytes = await readFile(file)
    res.setHeader(
      'Content-Type',
      file.endsWith('.js')
        ? 'text/javascript'
        : file.endsWith('.css')
          ? 'text/css'
          : file.endsWith('.woff2')
            ? 'font/woff2'
            : file.endsWith('.woff')
              ? 'font/woff'
              : file.endsWith('.ttf')
                ? 'font/ttf'
                : 'text/html',
    )
    res.end(bytes)
  } catch {
    res.writeHead(404).end()
  }
})
await new Promise((r) => server.listen(0, '127.0.0.1', r))
const origin = `http://127.0.0.1:${server.address().port}`
let browser
try {
  browser = await launchFixtureBrowser()
  const page = await browser.newPage({ serviceWorkers: 'block', viewport: { width: 1280, height: 800 } })
  const formulaRequests = []
  page.on('request', (req) => {
    if (/\/assets\/mathRenderer-.*\.js$/.test(new URL(req.url()).pathname)) formulaRequests.push(req.url())
  })
  page.on('pageerror', (error) => console.error('Fixture page error:', error.message))
  page.on('requestfailed', (req) =>
    console.warn('Fixture request failed:', new URL(req.url()).pathname, req.failure()?.errorText),
  )
  if (engine === 'chromium')
    await page.context().grantPermissions(['clipboard-read', 'clipboard-write'], { origin })
  const assertClipboard = async (expected) => {
    if (engine === 'chromium')
      assert.equal(await page.evaluate(() => navigator.clipboard.readText()), expected)
    else await page.locator('.toast').filter({ hasText: '已复制' }).waitFor()
  }
  const assertDockAbove = async (targetPage, dockSelector, composerSelector) => {
    await targetPage.waitForFunction(
      ([dockSelector, composerSelector]) => {
        const dock = document.querySelector(dockSelector)?.getBoundingClientRect()
        const composer = document.querySelector(composerSelector)?.getBoundingClientRect()
        return (
          dock &&
          composer &&
          dock.height > 0 &&
          Math.abs(composer.top - dock.bottom - 8) <= 2 &&
          dock.left >= composer.left - 1 &&
          dock.right <= composer.right + 1
        )
      },
      [dockSelector, composerSelector],
    )
  }
  const auditAccessibility = async (label, targetPage = page) => {
    await targetPage.addScriptTag({ content: axe.source })
    const violations = await targetPage.evaluate(async () => {
      const result = await window.axe.run(document, {
        runOnly: {
          type: 'rule',
          values: [
            'button-name',
            'label',
            'aria-valid-attr-value',
            'aria-required-attr',
            'aria-allowed-attr',
            'html-has-lang',
            'link-name',
            'color-contrast',
          ],
        },
      })
      return result.violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => ({ target: n.target, summary: n.failureSummary })),
      }))
    })
    if (process.env.CODEX_RC_A11Y_REPORT === '1') console.log('A11Y', label, JSON.stringify(violations))
    else assert.deepEqual(violations, [], `Accessibility gate: ${label}`)
  }
  let socket,
    revision = 0,
    catalogRevision = 0,
    answerCount = 0,
    submitted = [],
    prefRevision = 0,
    sharedEnabled = false,
    remotePrefs = { pins: [], hidden: [], groups: [], assignments: {}, seen: {} },
    prefWrites = 0,
    queueItems = [],
    queueWrites = 0,
    queueReads = 0,
    quotaRequests = 0,
    quotaAvailable = true,
    fixtureRestricted = true,
    createdCount = 0,
    imageSent = 0,
    uncertainId = null,
    uncertainAttempts = 0,
    stateFailure = null,
    fixtureEpoch = 'fixture-epoch',
    fixtureDevice = 'fixture-device',
    preferenceScope = 'fixture-scope',
    initialDeploymentFailures = 1,
    initialIdentityFailures = 1,
    activityFailure = false,
    wsConnections = 0,
    fixtureAuthMode = 'token',
    fixtureAuthenticated = true,
    fixtureMustChange = false,
    sshInitializations = 0
  const workspaceItems = [{ id: 'workspace-fixture', name: 'Fixture project', cwd: '/fixture/project' }]
  const fixtureMessageAt = Math.floor(Date.now() / 1000) - 120
  const meta = (id, title, marker) => ({
    id,
    title,
    cwd: ['one', 'two', 'three'].includes(id) ? '/fixture/team/project' : `/fixture/${id}`,
    model: 'fixture',
    updatedAt: Math.floor(Date.now() / 1000),
    lastInputAt: id === 'one' ? 200 : id === 'two' ? 100 : 50,
    lastMessageAt: fixtureMessageAt,
    source: 'cli',
    status: 'idle',
    flags: [],
    pendingCount: 0,
    needsAttention: false,
    attached: true,
    attachNote: '',
    activeTurnId: null,
    canSend: true,
    lastAgentVersion: marker,
    lastMessage: { role: 'agent', preview: 'Fixture reply' },
  })
  const markdown =
    '## Fixture heading\n\n**Important text**\n\n```sh\nprintf fixture\n```\n\n| Field | Value | Third column with a wide name | Fourth column with a wide name | Fifth column with a wide name | Sixth column with a wide name | Seventh column with a wide name |\n| --- | --- | --- | --- | --- | --- | --- |\n| Fixture | Readable table | Column value one | Column value two | Column value three | Column value four | Column value five |\n\n<img src=bad onerror=alert(1)>\n\n[unsafe](javascript:alert(1))'
  const live = {
    id: 'live',
    status: 'completed',
    startedAt: Math.floor(Date.now() / 1000),
    items: [
      {
        id: 'fixture-command',
        type: 'commandExecution',
        text: 'Lazy fixture command',
        output: 'Lazy fixture output',
        status: 'completed',
      },
      {
        id: 'fixture-diff',
        type: 'fileChange',
        text: 'fixture.py',
        output: '+Lazy fixture diff',
        status: 'completed',
      },
      { id: 'prompt', type: 'userMessage', text: '测试提示词', startedAtMs: 1760000000000 },
      {
        id: 'm',
        type: 'agentMessage',
        text: markdown,
        startedAtMs: 1760000002000,
        completedAtMs: 1760000003000,
      },
    ],
  }
  const first = {
    ...meta('one', 'Session one', 'a'.repeat(24)),
    turns: [live],
    pending: [],
    historyCursor: 'initial',
  }
  const second = {
    ...meta('two', 'Session two', 'b'.repeat(24)),
    status: 'active',
    activeTurnId: 'turn',
    flags: ['waitingOnApproval'],
    pendingCount: 1,
    needsAttention: true,
    turns: [],
    historyCursor: null,
    pending: [
      {
        key: 'approval',
        method: 'item/commandExecution/requestApproval',
        title: '命令执行审批',
        reason: 'fixture',
        command: 'printf fixture',
        options: ['accept', 'cancel'],
        submitted: false,
      },
    ],
  }
  const third = {
    ...meta('three', 'Session three', null),
    cwd: '/fixture/team/project/',
    turns: [],
    pending: [],
    historyCursor: null,
  }
  const threads = [first, second]
  const savedOne = {
    ...meta('saved-one', 'Saved session alpha', null),
    cwd: '/fixture/history/project',
    status: 'notLoaded',
    attached: false,
    canSend: false,
    lastInputAt: null,
    lastMessageAt: null,
    recencyAt: 25,
    turns: [
      {
        id: 'restored-turn',
        status: 'completed',
        items: [
          ...Array.from({ length: 32 }, (_, i) => ({
            id: 'cold-' + i,
            type: 'agentMessage',
            text: 'Saved earlier ' + i,
          })),
          { id: 'restored-item', type: 'agentMessage', text: 'Original saved history' },
          {
            id: 'cold-command',
            type: 'commandExecution',
            text: 'Saved fixture execution',
            output: 'Synthetic output',
          },
        ],
      },
    ],
    pending: [],
    historyCursor: null,
  }
  const savedTwo = {
    ...meta('saved-two', 'Saved session beta', null),
    cwd: '/fixture/history/project/',
    lastInputAt: null,
    lastMessageAt: null,
    recencyAt: 20,
    status: 'notLoaded',
    attached: false,
    canSend: false,
    turns: [],
    pending: [],
    historyCursor: null,
  }
  let resumeCount = 0,
    archived = [],
    deleteCount = 0,
    batchCalls = [],
    batchRejectedOperations = new Set(),
    modelUpdates = 0
  const catalogCalls = []
  const templateSends = []
  const findThread = (id) => threads.find((t) => t.id === id) ?? [savedOne, savedTwo].find((t) => t.id === id)
  const transcriptCalls = []
  const activityCalls = []
  let nativePageLag = 0
  let holdOlder = null
  let steerBody, releaseSteer, releaseReject
  const localInterrupts = []
  const rejection = new Promise((resolve) => {
    releaseReject = resolve
  })
  const steering = new Promise((resolve) => {
    releaseSteer = resolve
  })
  const flatten = (turns) => turns.flatMap((turn) => turn.items.map((item) => ({ turn, item })))
  const isMessage = (item) => item.type === 'agentMessage' || item.type === 'userMessage'
  const messageRows = (turns) => flatten(turns).filter(({ item }) => isMessage(item))
  const groupRows = (rows) => {
    const turns = new Map()
    for (const { turn, item } of rows) {
      if (!turns.has(turn.id))
        turns.set(turn.id, { ...turn, hasActivity: turn.items.some((i) => !isMessage(i)), items: [] })
      turns.get(turn.id).items.push(item)
    }
    return [...turns.values()]
  }
  const anchor = ({ turn, item }) => JSON.stringify([turn.id, item.id])
  const invalidate = () => {
    revision++
    socket?.send(JSON.stringify({ type: 'changed', revision }))
  }
  await page.routeWebSocket('**/api/v1/events', (ws) => {
    wsConnections++
    socket = ws
    ws.send(JSON.stringify({ type: 'changed', revision }))
  })
  const localPrompts = new Map()
  await page.route('**/api/**', async (route) => {
    const req = route.request(),
      path = new URL(req.url()).pathname
    let data = {}
    if (path === '/api/v1/prompts' && fixtureAuthenticated) {
      const prior = localPrompts.get(fixtureAuthMode) ?? { revision: 0, items: [] }
      if (req.method() === 'PUT') {
        const body = req.postDataJSON()
        assert.equal(body.revision, prior.revision)
        data = { revision: prior.revision + 1, items: body.items }
        localPrompts.set(fixtureAuthMode, data)
      } else data = prior
    } else if (path === '/api/deployment' && initialDeploymentFailures > 0) {
      initialDeploymentFailures--
      await route.fulfill({ status: 502, body: 'fixture boot temporarily unavailable' })
      return
    } else if (path === '/api/v1/auth/session' && initialIdentityFailures > 0) {
      initialIdentityFailures--
      await route.abort('failed')
      return
    } else if (path === '/api/deployment') data = { mode: 'local', apiVersion: 1, stage: 'stable-local' }
    else if (path === '/api/v1/auth/session')
      data = {
        authenticated: fixtureAuthenticated,
        authMode: fixtureAuthMode,
        ...(fixtureAuthenticated
          ? {
              deviceId: fixtureDevice,
              role: 'owner',
              mustChangePassword: fixtureMustChange,
              permissions: ['read', 'message', 'approve', 'manage', 'model', 'delete', 'devices'],
              ...(fixtureAuthMode === 'ssh'
                ? { authMethod: 'ssh', linuxUid: 1000, linuxUser: 'fixture' }
                : fixtureAuthMode === 'password'
                  ? { authMethod: 'password', username: 'fixture-admin' }
                  : {}),
            }
          : {}),
      }
    else if (path === '/api/v1/auth/login' && fixtureAuthMode === 'password') {
      assert.deepEqual(req.postDataJSON(), {
        username: 'fixture-admin',
        password: 'synthetic-fixture-password',
        remember: true,
      })
      fixtureAuthenticated = true
      data = { authenticated: true }
    } else if (path === '/api/v1/auth/password' && fixtureAuthMode === 'password') {
      assert.deepEqual(req.postDataJSON(), {
        currentPassword: 'synthetic-fixture-password',
        newPassword: 'synthetic-fixture-replacement',
        remember: true,
      })
      fixtureMustChange = false
      data = { authenticated: true }
    } else if (path === '/api/v1/auth/ssh') {
      assert.equal(fixtureAuthMode, 'ssh')
      assert.deepEqual(req.postDataJSON(), {}, 'SSH transport requires no browser credential')
      sshInitializations++
      fixtureAuthenticated = true
      data = { authenticated: true }
    } else if (path === '/api/v1/auth/logout') {
      fixtureAuthenticated = false
      data = { authenticated: false }
    } else if (path === '/api/v1/devices' && fixtureAuthMode !== 'token') {
      data = {
        currentDeviceId: 'fixture-device',
        items: [
          {
            id: 'fixture-device',
            label: 'SSH browser',
            role: 'owner',
            createdAt: 1,
            authMethod: 'ssh',
            linuxUid: 1000,
            linuxUser: 'fixture',
          },
        ],
      }
    } else if (path === '/api/state' || path === '/api/v1/state') {
      if (stateFailure === 'network') {
        await route.abort('failed')
        return
      }
      if (stateFailure === 'gateway') {
        await route.fulfill({
          status: 502,
          body: '<html>Fixture gateway temporarily unavailable</html>',
          contentType: 'text/html',
        })
        return
      }
      data = {
        connected: true,
        restricted: fixtureRestricted,
        epoch: fixtureEpoch,
        revision,
        threads: threads.map(({ turns: _turns, pending, historyCursor: _cursor, ...summary }) => ({
          ...summary,
          pendingKeys: (pending ?? []).filter((request) => !request.submitted).map((request) => request.key),
        })),
        preferencesRevision: prefRevision,
        catalogRevision,
        usageRevision: revision,
      }
    } else if (/^\/api\/v1\/threads\/[^/]+\/message-time$/.test(path)) {
      data = { lastMessageAt: path.includes('saved-one') ? fixtureMessageAt - 600 : null }
    } else if (path === '/api/v1/threads/scan' && req.method() === 'POST') {
      if (!threads.includes(third)) threads.push(third)
      invalidate()
      data = { total: 3, added: 1, removed: 0, unreadable: 0 }
    } else if (path === '/api/v1/threads' && new URL(req.url()).searchParams.get('kind') === 'catalog') {
      const params = new URL(req.url()).searchParams
      const search = params.get('search')
      const cursor = params.get('cursor')
      catalogCalls.push({ search, cursor })
      const eligible = [savedOne, savedTwo].filter(
        (t) => !archived.some((a) => a.id === t.id) && !(t.id === savedOne.id && deleteCount),
      )
      const rows = search
        ? [...threads, ...eligible].filter((t) =>
            (t.title + ' ' + t.id).toLowerCase().includes(search.toLowerCase()),
          )
        : cursor === 'catalog-last'
          ? eligible.filter((t) => t.id === savedTwo.id)
          : cursor === 'catalog-middle'
            ? []
            : [...threads, ...eligible.filter((t) => t.id === savedOne.id)]
      data = {
        threads: [
          ...new Map(
            rows.map(({ turns: _turns, pending: _pending, historyCursor: _cursor, ...t }) => [t.id, t]),
          ).values(),
        ],
        nextCursor:
          search || cursor === 'catalog-last'
            ? null
            : cursor === 'catalog-middle'
              ? 'catalog-last'
              : 'catalog-middle',
      }
    } else if (path === '/api/saved-threads') {
      const q = new URL(req.url()).searchParams
      const term = q.get('search')
      const list = term
        ? [savedOne, savedTwo].filter((t) => t.title.includes(term))
        : q.get('cursor')
          ? [savedTwo]
          : [savedOne]
      data = {
        threads: list.filter((t) => !threads.some((x) => x.id === t.id)),
        nextCursor: !term && !q.get('cursor') ? 'saved-page2' : null,
      }
    } else if (path === '/api/v1/threads/saved-one/resume' && req.method() === 'POST') {
      resumeCount++
      const restored = {
        ...savedOne,
        status: 'idle',
        attached: true,
        canSend: true,
        turns: savedOne.turns,
      }
      threads.push(restored)
      invalidate()
      data = { accepted: true, resourceId: restored.id, thread: restored }
    } else if (path === '/api/v1/workspaces') data = { complete: true, items: workspaceItems }
    else if (path === '/api/v1/threads' && req.method() === 'POST') {
      const body = req.postDataJSON()
      assert.equal(body.workspaceId, 'workspace-fixture')
      assert.ok(body.operationId)
      createdCount++
      threads.push({
        ...meta('created-fixture', 'New fixture session', null),
        cwd: '/fixture/project',
        turns: [],
        pending: [],
        historyCursor: null,
      })
      data = { accepted: true, resourceId: 'created-fixture' }
      invalidate()
    } else if (
      path.endsWith('/messages') &&
      req.method() === 'POST' &&
      [
        'Fixture reusable prompt',
        'Mobile reusable prompt',
        'Rejected reusable prompt',
        'Mobile keyboard send fixture',
      ].includes(req.postDataJSON()?.text)
    ) {
      const body = req.postDataJSON()
      assert.ok(body.operationId)
      assert.equal(body.images, undefined, 'Template sends only the selected text')
      templateSends.push({ path, text: body.text })
      if (body.text === 'Rejected reusable prompt') {
        await route.fulfill({ status: 422, json: { detail: '模拟常用提示词发送失败' } })
        return
      }
      const thread = findThread(path.split('/').at(-2))
      const turn = thread.turns.at(-1)
      turn.items.push({
        id: 'template-' + body.operationId,
        clientId: body.operationId,
        type: 'userMessage',
        text: body.text,
        startedAtMs: Date.now(),
      })
      data = { accepted: true }
      invalidate()
    } else if (path === '/api/v1/threads/created-fixture/messages' && req.method() === 'POST') {
      const body = req.postDataJSON()
      if (body.text === 'Uncertain fixture') {
        uncertainAttempts++
        if (uncertainAttempts === 1) {
          uncertainId = body.operationId
          await route.fulfill({ status: 503, json: { detail: '操作结果未知' } })
          return
        }
        assert.equal(
          body.operationId,
          uncertainId,
          'The same logical operation must keep its ID after reload',
        )
        await route.fulfill({ json: { accepted: true, operationId: uncertainId, state: 'confirmed' } })
        return
      }
      if (body.text === 'Legacy echo fixture') {
        const created = threads.find((t) => t.id === 'created-fixture')
        created.turns.push({
          id: 'legacy-turn',
          status: 'completed',
          items: [{ id: 'legacy-echo', type: 'userMessage', text: body.text, startedAtMs: Date.now() }],
        })
        await route.fulfill({ json: { accepted: true, operationId: body.operationId, state: 'confirmed' } })
        invalidate()
        return
      }
      if (body.text === 'Reject fixture') {
        await rejection
        await route.fulfill({ status: 422, json: { detail: '模拟发送失败' } })
        return
      }
      if (body.text === 'Steer fixture') {
        assert.equal(body.expectedTurnId, 'created-turn')
        steerBody = body
        await steering
        data = { accepted: true, operationId: body.operationId }
        if (data?.accepted && req.method() !== 'GET') {
          const op = req.postDataJSON()?.operationId
          if (op)
            data = {
              ...data,
              operationId: op,
              state: path.endsWith('/responses') ? 'awaiting_confirmation' : 'confirmed',
            }
        }
        await route.fulfill({ json: data })
        return
      }
      assert.equal(body.text, 'Image fixture')
      assert.ok(body.operationId)
      assert.equal(body.images.length, 1)
      assert.ok(body.images[0].startsWith('data:image/png;base64,'))
      imageSent++
      const created = threads.find((t) => t.id === 'created-fixture')
      created.turns = [
        {
          id: 'created-turn',
          status: 'inProgress',
          startedAt: Math.floor(Date.now() / 1000) - 195,
          items: [
            {
              id: 'image-prompt',
              type: 'userMessage',
              clientId: body.operationId,
              text: 'Image fixture\n[image]',
              startedAtMs: Date.now(),
            },
          ],
        },
      ]
      created.status = 'active'
      created.activeTurnId = 'created-turn'
      created.activeTurnStartedAt = created.turns[0].startedAt
      data = { accepted: true }
      invalidate()
    } else if (path === '/api/v1/threads/created-fixture/interrupt' && req.method() === 'POST') {
      const body = req.postDataJSON()
      const created = threads.find((t) => t.id === 'created-fixture')
      assert.equal(body.expectedTurnId, created.activeTurnId)
      assert.ok(body.operationId)
      localInterrupts.push(body)
      created.turns[0].status = 'interrupted'
      created.status = 'idle'
      created.activeTurnId = null
      created.activeTurnStartedAt = null
      data = { accepted: true, operationId: body.operationId, state: 'confirmed' }
      invalidate()
    } else if (path.startsWith('/api/v1/operations/'))
      data = { state: batchRejectedOperations.has(path.split('/').pop()) ? 'rejected' : 'unknown' }
    else if (path === '/api/v1/threads/created-fixture/children')
      data = { items: [{ id: 'child-fixture', title: 'Fixture child', status: 'idle' }] }
    else if (path === '/api/v1/threads/created-fixture/goal')
      data = { goal: { objective: 'Fixture goal', status: 'active', tokensUsed: 10 } }
    else if (path === '/api/v1/threads/one/history-search') {
      const body = req.postDataJSON()
      assert.equal(body.query, '测试提示词')
      data = body.cursor
        ? { matches: [], scanned: 5, partialCount: 0, nextCursor: null }
        : {
            matches: [
              {
                turnId: 'fixture-old-turn',
                itemId: 'fixture-old-message',
                role: 'user',
                excerpt: '历史测试提示词',
                startedAtMs: 1760000000000,
              },
            ],
            scanned: 20,
            partialCount: 0,
            nextCursor: 'fixture-search-next',
          }
    } else if (path === '/api/v1/threads/one/items/fixture-old-message') {
      assert.equal(new URL(req.url()).searchParams.get('turnId'), 'fixture-old-turn')
      data = { text: '完整历史测试提示词', nextOffset: null, totalLength: 9 }
    } else if (path === '/api/v1/threads/one/queue') {
      if (req.method() === 'GET') queueReads++
      if (req.method() === 'POST') {
        const body = req.postDataJSON()
        assert.ok(body.operationId)
        assert.equal(body.expectedSnapshot, String(queueWrites).padStart(32, '0'))
        queueItems.push({ id: 'queued-fixture', text: body.text, editable: true, truncated: false })
        queueWrites++
      }
      data =
        req.method() === 'POST'
          ? { accepted: true }
          : { available: true, items: queueItems, snapshot: String(queueWrites).padStart(32, '0') }
    } else if (path === '/api/v1/threads/one/queue/queued-fixture' && req.method() === 'PATCH') {
      const body = req.postDataJSON()
      assert.equal(body.expectedSnapshot, String(queueWrites).padStart(32, '0'))
      queueItems[0].text = body.text
      queueWrites++
      data = { accepted: true }
    } else if (path === '/api/v1/preferences' && sharedEnabled) {
      if (!process.env.CODEX_RC_LEGACY_DIST) {
        const device = req.headers()['x-rc-device']
        assert.ok(device)
        if (device !== fixtureDevice) {
          await route.fulfill({ status: 401, json: { detail: 'Fixture device changed' } })
          return
        }
      }
      if (req.method() === 'PATCH') {
        const body = req.postDataJSON()
        assert.equal(body.revision, prefRevision)
        remotePrefs = body.data
        prefRevision++
        prefWrites++
        invalidate()
      }
      data = { scope: preferenceScope, revision: prefRevision, data: remotePrefs, writable: true }
    } else if (path === '/api/v1/account/limits') {
      quotaRequests++
      data = {
        available: quotaAvailable,
        items: [
          {
            id: 'fixture',
            label: 'Codex',
            windows: [{ kind: 'primary', usedPercent: 25, durationMinutes: 90, resetsAt: 2000000000 }],
          },
        ],
        updatedAt: 2000000000,
      }
    } else if (path === '/api/v1/account') data = { type: 'chatgpt', plan: 'fixture' }
    else if (path === '/api/v1/threads/saved-one/models')
      data = {
        items: [
          {
            model: 'fixture',
            displayName: 'Fixture',
            supportedReasoningEfforts: [{ reasoningEffort: 'medium' }],
          },
          {
            model: 'fixture-other',
            displayName: 'Fixture other',
            defaultReasoningEffort: 'high',
            supportedReasoningEfforts: [{ reasoningEffort: 'high' }],
            serviceTiers: [
              { id: 'priority', name: 'Fast', description: 'Fixture Fast' },
              { id: 'flex', name: 'Flex', description: 'Fixture Flex' },
            ],
          },
        ],
      }
    else if (path === '/api/v1/threads/saved-one/permission-profiles') {
      data = {
        current: null,
        items: [
          { id: 'fixture-restricted', allowed: true },
          { id: 'fixture-disabled', allowed: false },
        ],
      }
    } else if (
      path === '/api/v1/threads/saved-one/settings' &&
      req.method() === 'PATCH' &&
      req.postDataJSON().permissions
    ) {
      const body = req.postDataJSON()
      assert.deepEqual(Object.keys(body).sort(), ['operationId', 'permissions'])
      assert.equal(body.permissions, 'fixture-restricted')
      threads.find((t) => t.id === 'saved-one').permissionProfile = body.permissions
      invalidate()
      data = { accepted: true }
    } else if (path === '/api/v1/threads/saved-one/settings' && req.method() === 'PATCH') {
      const body = req.postDataJSON()
      assert.ok(body.operationId)
      assert.equal(body.model, 'fixture-other')
      assert.equal(body.serviceTier, modelUpdates === 0 ? 'priority' : null)
      modelUpdates++
      const t = threads.find((t) => t.id === 'saved-one')
      t.model = body.model
      t.reasoningEffort = body.effort
      t.serviceTier = body.serviceTier
      invalidate()
      data = { accepted: true }
    } else if (/^\/api\/v1\/threads\/batch-[a-z]+(?:\/archive)?$/.test(path) && req.method() !== 'GET') {
      const id = path.split('/')[4],
        body = req.postDataJSON()
      const action = req.method() === 'DELETE' ? 'delete' : 'archive'
      batchCalls.push({ id, action })
      assert.ok(body.operationId)
      if (id === 'batch-reject') {
        batchRejectedOperations.add(body.operationId)
        await route.fulfill({ status: 409, json: { detail: '派生会话仍在运行' } })
        return
      }
      if (id === 'batch-unknown') {
        await route.fulfill({ status: 503, json: { detail: '模拟结果未知' } })
        return
      }
      if (action === 'archive') {
        assert.equal(body.archived, false)
        const i = threads.findIndex((t) => t.id === id)
        assert.ok(i >= 0)
        archived.push({ ...threads.splice(i, 1)[0], status: 'notLoaded' })
      } else {
        assert.equal(body.confirmId, id)
        assert.equal(body.archived, true)
        archived = archived.filter((t) => t.id !== id)
      }
      catalogRevision++
      invalidate()
      data = { accepted: true }
    } else if (path === '/api/v1/threads/saved-one/archive') {
      const idx = threads.findIndex((t) => t.id === 'saved-one')
      archived.push({ ...threads.splice(idx, 1)[0], status: 'notLoaded' })
      invalidate()
      data = { accepted: true }
    } else if (path === '/api/v1/threads' && new URL(req.url()).searchParams.get('kind') === 'archived')
      data = { threads: archived, nextCursor: null }
    else if (path === '/api/v1/threads/saved-one' && req.method() === 'DELETE') {
      const body = req.postDataJSON()
      assert.equal(body.confirmId, 'saved-one')
      assert.ok(body.operationId)
      archived = []
      deleteCount++
      invalidate()
      data = { accepted: true }
    } else if (path.endsWith('/activity')) {
      if (activityFailure) {
        await route.abort('failed')
        return
      }
      const parts = path.split('/'),
        id = parts.at(-4),
        turnId = parts.at(-2)
      activityCalls.push({ id, turnId })
      const t = findThread(id).turns.find((t) => t.id === turnId)
      data = { items: t.items.filter((item) => !isMessage(item)).slice(-30), nextCursor: null }
    } else if (path.endsWith('/transcript')) {
      const id = path.split('/').at(-2),
        params = new URL(req.url()).searchParams
      const limit = Number(params.get('limit')),
        cursor = params.get('cursor')
      assert.ok(limit >= 1 && limit <= 30)
      assert.equal(params.get('view'), 'messages')
      if (!cursor) assert.equal(limit, 30)
      transcriptCalls.push({ id, cursor, limit })
      const t = findThread(id)
      if (t === first && first.turns[0] === live) {
        data = cursor
          ? {
              turns: [
                {
                  id: 'old',
                  status: 'completed',
                  items: [
                    ...Array.from({ length: 11 }, (_, n) => ({
                      id: 'fixture-input-' + n,
                      type: 'userMessage',
                      text: 'Earlier input ' + (n + 1),
                    })),
                    { id: 'old-m', type: 'agentMessage', text: 'Earlier fixture message' },
                  ],
                },
              ],
              nextCursor: null,
            }
          : { turns: groupRows(messageRows([live])), nextCursor: 'fixture-initial' }
      } else {
        const allRows = messageRows(t.turns)
        const rows = !cursor && t === first && nativePageLag ? allRows.slice(0, -nativePageLag) : allRows
        const end = cursor ? rows.findIndex((r) => anchor(r) === cursor) : rows.length
        assert.ok(end >= 0, 'The earlier page cursor must remain anchored after live appends')
        const start = Math.max(0, end - limit)
        data = { turns: groupRows(rows.slice(start, end)), nextCursor: start ? anchor(rows[start]) : null }
      }
      if (cursor && holdOlder) {
        const waiting = holdOlder
        holdOlder = null
        await waiting
      }
    } else if (/^\/api\/v1\/threads\/(one|two)\/interactions$/.test(path)) {
      const thread = path.split('/')[4] === 'one' ? first : second
      data = { pending: thread.pending, needsAttention: thread.needsAttention }
    } else if (path.includes('/interactions/') && path.endsWith('/responses')) {
      answerCount++
      const { operationId, connectionEpoch, ...answer } = req.postDataJSON()
      if (connectionEpoch !== undefined) assert.equal(connectionEpoch, fixtureEpoch)
      const request = second.pending.find((item) => item.key === decodeURIComponent(path.split('/').at(-2)))
      assert.ok(request && !request.submitted)
      assert.ok(operationId)
      submitted.push(answer)
      request.submitted = true
      invalidate()
      data = { accepted: true }
    } else if (path.startsWith('/api/threads/') || path.startsWith('/api/v1/threads/')) {
      data = findThread(path.split('/').pop())
      if (data && path.startsWith('/api/v1/threads/')) {
        assert.equal(new URL(req.url()).searchParams.get('itemLimit'), '30')
        assert.equal(new URL(req.url()).searchParams.get('view'), 'messages')
        data = {
          ...data,
          turns: data.status === 'notLoaded' ? [] : groupRows(messageRows(data.turns).slice(-30)),
        }
      }
    } else {
      await route.fulfill({ status: 404, json: { detail: 'fixture not found' } })
      return
    }
    if (data?.accepted && req.method() !== 'GET') {
      const op = req.postDataJSON()?.operationId
      if (op)
        data = {
          ...data,
          operationId: op,
          state: path.endsWith('/responses') ? 'awaiting_confirmation' : 'confirmed',
        }
    }
    await route.fulfill({ json: data })
  })
  const row = (title) => page.locator('.thread-row').filter({ hasText: title })
  async function assertReadableTranscript() {
    const colors = await page
      .locator('.message.agent .bubble')
      .first()
      .evaluate((bubble) => {
        const rgb = (color) =>
          color
            .match(/\d+(?:\.\d+)?/g)
            .slice(0, 3)
            .map(Number)
        const luminosity = (color) =>
          rgb(color)
            .map((n) => n / 255)
            .map((n) => (n <= 0.04045 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4))
            .reduce((sum, n, i) => sum + n * [0.2126, 0.7152, 0.0722][i], 0)
        const ratio = (a, b) =>
          (Math.max(luminosity(a), luminosity(b)) + 0.05) / (Math.min(luminosity(a), luminosity(b)) + 0.05)
        const bg = getComputedStyle(bubble).backgroundColor,
          markdown = bubble.querySelector('.markdown-body'),
          heading = bubble.querySelector('h2'),
          code = bubble.querySelector('pre code'),
          box = bubble.querySelector('.code-block')
        return {
          bg,
          body: ratio(bg, getComputedStyle(markdown).color),
          heading: ratio(bg, getComputedStyle(heading).color),
          code: ratio(getComputedStyle(box).backgroundColor, getComputedStyle(code).color),
        }
      })
    assert.notEqual(colors.bg, 'rgb(255, 255, 255)')
    assert.ok(colors.body >= 4.5 && colors.heading >= 4.5 && colors.code >= 4.5, JSON.stringify(colors))
  }

  const entry = (title) => page.locator('.thread-entry').filter({ has: row(title) })
  async function assertComposerToolbar() {
    const metrics = await page.locator('.composer').evaluate((composer, legacy) => {
      const toolbar = composer.querySelector('.composer-bottom')
      const input = composer.querySelector('textarea')
      const names = [
        'paste-button',
        'cut-button',
        'attach-button',
        ...(legacy ? ['queue-button'] : []),
        'template-toggle',
        'send',
      ]
      const buttons = names.map((name) => toolbar.querySelector('.' + name))
      const rects = buttons.map((button) => button.getBoundingClientRect())
      const bounds = toolbar.getBoundingClientRect()
      return {
        hint: input.placeholder,
        movedHint: !toolbar.textContent.includes('Shift+Enter'),
        bottom:
          toolbar.parentElement.lastElementChild === toolbar &&
          bounds.top >= input.getBoundingClientRect().bottom,
        oldToolbar: composer.querySelectorAll('.composer-input-tools').length,
        queueButtons: toolbar.querySelectorAll('.queue-button').length,
        labels: buttons.map((button) => button.textContent.replace(/\s+/g, '')),
        ordered: rects.every((rect, index) => index === 0 || rect.left >= rects[index - 1].right - 1),
        compact: rects.every((rect) => rect.height >= 28 && rect.height <= 34),
        allAligned: rects.every(
          (rect) => Math.abs(rect.top - rects[0].top) < 1 && Math.abs(rect.height - rects[0].height) < 1,
        ),
        stopAligned:
          !toolbar.querySelector('.composer-stop') ||
          (() => {
            const stop = toolbar.querySelector('.composer-stop').getBoundingClientRect()
            const send = rects.at(-1)
            return (
              Math.abs(stop.top - send.top) < 1 &&
              Math.abs(stop.height - send.height) < 1 &&
              stop.right <= send.left + 1 &&
              stop.left >= bounds.left
            )
          })(),
        draftCountFits:
          !toolbar.querySelector('.draft-count') ||
          bounds.width > 380 ||
          getComputedStyle(toolbar.querySelector('.draft-count')).display === 'none',
        sendRight: Math.abs(rects.at(-1).right - bounds.right) < 1,
        fits: toolbar.scrollWidth <= toolbar.clientWidth + 1,
      }
    }, !localOnly)
    assert.equal(metrics.hint, 'Enter 发送 · Shift+Enter 换行')
    assert.deepEqual(metrics.labels, [
      '粘贴',
      '剪切',
      '+图片',
      ...(!localOnly ? ['队列↑'] : []),
      '提示词↑',
      '发送',
    ])
    assert.equal(metrics.queueButtons, localOnly ? 0 : 1)
    assert.ok(
      metrics.movedHint &&
        metrics.bottom &&
        !metrics.oldToolbar &&
        metrics.compact &&
        metrics.allAligned &&
        metrics.stopAligned &&
        metrics.ordered &&
        metrics.sendRight &&
        metrics.fits &&
        metrics.draftCountFits,
      JSON.stringify(metrics),
    )
  }
  async function sortFromScrolledList(select, value) {
    const list = page.locator('.thread-list')
    const before = await list.evaluate((el) => {
      el.style.maxHeight = '96px'
      el.scrollTop = el.scrollHeight
      return el.scrollTop
    })
    assert.ok(before > 0, 'Fixture list must be scrolled before sorting')
    await select.selectOption(value)
    await page.waitForFunction(() => document.querySelector('.thread-list')?.scrollTop === 0)
    await list.evaluate((el) => el.style.removeProperty('max-height'))
  }
  async function assertManagementToolbar() {
    const metrics = await page.locator('.group-toolbar').evaluate((toolbar) => {
      const batch = [...toolbar.querySelectorAll('button')]
        .find((button) => button.textContent.trim() === '批量管理')
        ?.getBoundingClientRect()
      const bounds = toolbar.getBoundingClientRect()
      const search = toolbar.querySelector('.list-search-toggle')?.getBoundingClientRect()
      const scan = toolbar.querySelector('.scan-button')?.getBoundingClientRect()
      const create = toolbar.querySelector('.list-create-toggle')?.getBoundingClientRect()
      const center = (box) => box.top + box.height / 2
      return {
        separated: getComputedStyle(toolbar).borderTopWidth === '1px',
        batchOffset: batch ? batch.left - bounds.left : null,
        fits: toolbar.scrollWidth <= toolbar.clientWidth + 1,
        aligned:
          !!batch &&
          !!search &&
          !!scan &&
          Math.abs(center(batch) - center(search)) <= 2 &&
          Math.abs(center(batch) - center(scan)) <= 2 &&
          search.right <= scan.left &&
          scan.right <= bounds.right + 1,
        createAligned:
          !create ||
          (!!search &&
            Math.abs(center(create) - center(search)) <= 2 &&
            create.right <= search.left &&
            Math.abs(create.height - search.height) <= 1),
        oldGroupManagement: !!toolbar.querySelector('.group-manage'),
      }
    })
    assert.ok(
      metrics.separated &&
        metrics.fits &&
        metrics.batchOffset <= 4 &&
        metrics.aligned &&
        metrics.createAligned &&
        !metrics.oldGroupManagement,
      JSON.stringify(metrics),
    )
    assert.equal(await page.locator('.list-header .list-search-toggle, .list-header .scan-button').count(), 0)
  }
  async function assertFilterLayout() {
    const metrics = await page.locator('.sessions').evaluate((panel) => {
      const search = panel.querySelector('.search')?.getBoundingClientRect()
      const filters = panel.querySelector('.session-filters')
      const boxes = [...filters.querySelectorAll('select')].map((select) => select.getBoundingClientRect())
      const panelBounds = panel.getBoundingClientRect()
      const gutter = parseFloat(getComputedStyle(panel).getPropertyValue('--session-control-gutter'))
      return {
        count: boxes.length,
        captions: [...filters.querySelectorAll('.session-filter-field > span')].map((span) =>
          span.textContent.trim(),
        ),
        uniformHeight: boxes.every((box) => Math.abs(box.height - boxes[0].height) < 1 && box.height <= 36),
        aligned: search
          ? Math.abs(boxes[0].left - search.left) < 1 && Math.abs(boxes.at(-1).right - search.right) < 1
          : Math.abs(boxes[0].left - panelBounds.left - gutter) < 2 &&
            Math.abs(panelBounds.right - gutter - boxes.at(-1).right) < 2,
        sideBySide: boxes
          .slice(1)
          .every((box, i) => boxes[i].right < box.left && Math.abs(boxes[i].top - box.top) < 1),
      }
    })
    assert.deepEqual(metrics, {
      count: localOnly ? 2 : 3,
      captions: localOnly ? [] : ['状态', '目录', '标签'],
      uniformHeight: true,
      aligned: true,
      sideBySide: true,
    })
  }
  async function assertCompactMore(locator) {
    const metrics = await locator.evaluate((button) => {
      const bounds = button.getBoundingClientRect()
      const dots = button.querySelector('svg')
      const icon = dots.getBoundingClientRect()
      return {
        width: bounds.width,
        height: bounds.height,
        dx: Math.abs(bounds.left + bounds.width / 2 - icon.left - icon.width / 2),
        dy: Math.abs(bounds.top + bounds.height / 2 - icon.top - icon.height / 2),
        circles: dots.querySelectorAll('circle').length,
        iconWidth: icon.width,
      }
    })
    assert.ok(
      metrics.width >= 24 &&
        metrics.width <= 28 &&
        metrics.height >= 24 &&
        metrics.height <= 28 &&
        metrics.dx < 1 &&
        metrics.dy < 1 &&
        metrics.circles === 3 &&
        metrics.iconWidth <= 18,
      JSON.stringify(metrics),
    )
  }
  async function openListSearch() {
    const input = page.getByRole('textbox', { name: '搜索会话' })
    if (!(await input.isVisible())) await page.getByRole('button', { name: '搜索会话', exact: true }).click()
    await input.waitFor()
    return input
  }
  async function assertCompactDesktop() {
    const tools = page.getByRole('complementary', { name: '工作台工具' })
    const create = (localOnly ? page.locator('.group-toolbar') : tools).getByRole('button', {
      name: '新建会话',
      exact: true,
    })
    if (localOnly) assert.equal(await tools.getByRole('button', { name: '新建会话', exact: true }).count(), 0)
    await create.waitFor()
    assert.equal(await page.getByRole('button', { name: '新建会话', exact: true }).count(), 1)
    assert.equal(await tools.getByRole('button', { name: '设备', exact: true }).count(), 1)
    assert.equal(
      await page
        .locator('.list-header .count, .list-footer, .list-header .eyebrow, .new-session-action')
        .count(),
      0,
    )
    const opening = tools.getByRole('button', { name: '展开侧栏', exact: true })
    if (await opening.count()) {
      await opening.click()
      if (localOnly) await create.waitFor()
      else await create.getByText('新建会话', { exact: true }).waitFor()
      await tools.getByRole('button', { name: '收起侧栏', exact: true }).click()
    }
    const close = page.getByRole('button', { name: '关闭会话搜索', exact: true })
    if (await close.count()) await close.click()
    assert.equal(await page.getByRole('textbox', { name: '搜索会话' }).count(), 0)
    const list = page.locator('.thread-list')
    const compactHeight = (await list.boundingBox()).height
    assert.ok((await page.locator('.list-header').boundingBox()).height <= 64)
    const input = await openListSearch()
    assert.equal(await input.evaluate((el) => document.activeElement === el), true)
    assert.ok((await list.boundingBox()).height < compactHeight - 30)
    await assertFilterLayout()
    await page.keyboard.press('Escape')
    await input.waitFor({ state: 'detached' })
    assert.equal(
      await page
        .getByRole('button', { name: '搜索会话', exact: true })
        .evaluate((el) => document.activeElement === el),
      true,
    )
    assert.ok(Math.abs((await list.boundingBox()).height - compactHeight) <= 1)
  }

  const statusFilter = sessionFilter(page, 'status', !localOnly ? '按状态筛选' : undefined)
  const dirFilter = sessionFilter(page, 'directory', !localOnly ? '按工作目录筛选' : undefined)
  const tagSelector = sessionFilter(page, 'tag', !localOnly ? '按标签筛选' : undefined)
  const statusIds = {
    全部: 'all',
    待处理: 'attention',
    运行中: 'running',
    未读: 'unread',
    空闲: 'idle',
    历史: 'history',
    归档: 'archived',
  }
  const tab = (label) => ({ click: () => statusFilter.selectOption(statusIds[label]) })

  const resolvePending = () => {
    second.pending = []
    second.needsAttention = false
    second.pendingCount = 0
    second.status = 'idle'
    second.flags = []
    second.activeTurnId = null
    invalidate()
  }
  await page.goto(origin)
  try {
    await row('Session two').locator('.red-dot').waitFor({ timeout: 15000 })
  } catch (error) {
    console.error('Fixture startup state:', (await page.locator('body').innerText()).slice(0, 500))
    throw error
  }
  await row('Saved session alpha').waitFor()
  // The automatic dock never takes focus or submits a response.
  const automaticPopup = page.getByRole('region', { name: '待处理交互', exact: true })
  await automaticPopup.locator('.interaction-banner').getByText('命令执行审批', { exact: true }).waitFor()
  assert.equal(await automaticPopup.evaluate((el) => el.contains(document.activeElement)), false)
  assert.equal(await automaticPopup.locator('.request-card').isVisible(), false)
  assert.equal(await page.locator('.local-interaction-dock').getAttribute('data-tone'), 'ordinary')
  assert.equal(
    await automaticPopup.getByRole('button', { name: '展开待处理交互' }).getAttribute('aria-expanded'),
    'false',
  )
  assert.equal(await page.locator('.workspace .chat[inert],.workspace .sessions[inert]').count(), 0)
  assert.equal(answerCount, 0, 'Opening the default action never submits')
  await page.evaluate(() =>
    document.activeElement.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Enter', repeat: true, bubbles: true, cancelable: true }),
    ),
  )
  assert.equal(answerCount, 0, 'A previously held Enter must not approve a new popup')
  await automaticPopup.getByTitle('关闭快捷处理').click()
  await automaticPopup.waitFor({ state: 'detached' })
  assert.equal(await row('Session two').locator('.red-dot').count(), 1)
  invalidate()
  await new Promise((r) => setTimeout(r, 350))
  assert.equal(await automaticPopup.count(), 0, 'The same request must not reopen on refresh')
  second.pending[0].key = 'approval-replaced'
  invalidate()
  await automaticPopup.locator('.interaction-banner').getByText('命令执行审批', { exact: true }).waitFor()
  await automaticPopup.getByTitle('关闭快捷处理').click()
  await automaticPopup.waitFor({ state: 'detached' })
  await page.getByRole('button', { name: localSettingsLabel, exact: true }).click()
  const interactionSettings = page.getByRole('dialog', { name: localSettingsLabel, exact: true })
  await interactionSettings.getByLabel('待处理交互', { exact: true }).selectOption({ label: '在会话内处理' })
  await interactionSettings.getByRole('button', { name: '保存设置' }).click()
  assert.equal(
    await page.evaluate(
      () => JSON.parse(localStorage.getItem('codex-rc.appearance.v1')).autoInteractionPopup,
    ),
    false,
  )
  assert.equal(initialDeploymentFailures, 0)
  assert.equal(initialIdentityFailures, 0)
  assert.equal(await page.locator('.bootstrap-reconnecting').count(), 0)
  const liveClock = row('Session one').locator('.time time')
  assert.equal(await liveClock.getAttribute('datetime'), new Date(fixtureMessageAt * 1000).toISOString())
  const coldClock = row('Saved session alpha').locator('.time time')
  await coldClock.waitFor()
  assert.equal(
    await coldClock.getAttribute('datetime'),
    new Date((fixtureMessageAt - 600) * 1000).toISOString(),
  )
  const layoutToggle = localOnly
    ? page.getByRole('navigation', { name: '会话列表视图', exact: true })
    : page.getByRole('group', { name: '会话显示方式' })
  const allTab = layoutToggle.getByRole('button', { name: localOnly ? '全部会话' : '不分组', exact: true })
  const directoryTab = layoutToggle.getByRole('button', {
    name: localOnly ? '目录列表' : '按目录',
    exact: true,
  })
  if (localOnly) {
    assert.equal(await layoutToggle.getByRole('button').count(), 3)
    assert.deepEqual(
      await layoutToggle
        .getByRole('button')
        .evaluateAll((buttons) =>
          buttons.map((button) => button.getAttribute('aria-label') || button.textContent.trim()),
        ),
      ['全部会话', '活跃会话', '目录列表'],
    )
    assert.equal(await page.locator('.group-toolbar .session-view-toggle').count(), 0)
  } else {
    assert.deepEqual(
      (await layoutToggle.getByRole('button').allTextContents()).map((label) => label.trim()),
      ['不分组', '按目录'],
    )
  }
  assert.equal(await allTab.getAttribute('aria-pressed'), 'true')
  assert.equal(await page.locator('.folder-header').count(), 0)
  // Old versions auto-saved a directory layout without indicating user choice.
  await page.evaluate(() => {
    const key = 'codex-rc.appearance.v1'
    const value = JSON.parse(localStorage.getItem(key) || '{}')
    delete value.sessionLayoutVersion
    localStorage.setItem(key, JSON.stringify({ ...value, sessionLayout: 'directory' }))
  })
  await page.reload()
  await row('Saved session alpha').waitFor()
  assert.equal(await allTab.getAttribute('aria-pressed'), 'true')
  assert.equal(await page.locator('.folder-header').count(), 0)
  assert.equal(await page.locator('.thread-row').count(), 3)
  assert.equal(resumeCount, 0)
  assert.equal(await row('Saved session alpha').count(), 1)
  await assertManagementToolbar()
  await assertFilterLayout()
  assert.equal(
    await page.getByRole('button', { name: '新建会话', exact: true }).count(),
    0,
    'Restricted scope must not show creation',
  )
  await page.getByRole('button', { name: '扫描会话' }).click()
  await page.getByRole('status').filter({ hasText: '扫描完成' }).waitFor()
  assert.equal(await page.locator('.scan-notice').count(), 0)
  await row('Session three').waitFor()
  const idsInOrder = () =>
    page
      .locator('.thread-entry')
      .evaluateAll((rows) =>
        rows.map((r) => r.dataset.threadId).filter((id) => ['one', 'two', 'three'].includes(id)),
      )
  assert.deepEqual(await idsInOrder(), ['two', 'one', 'three'])
  third.updatedAt = Date.now() / 1000 + 999
  third.lastAgentVersion = 'new-agent'
  third.lastMessage = { role: 'agent', preview: 'Agent output does not reorder' }
  third.lastMessageAt = fixtureMessageAt + 30
  invalidate()
  await row('Session three').getByText('Agent output does not reorder').waitFor()
  assert.deepEqual(await idsInOrder(), ['two', 'one', 'three'])
  const catalogSort = page.getByLabel('会话排序')
  await catalogSort.selectOption('message-recent')
  assert.deepEqual(await idsInOrder(), ['two', 'three', 'one'])
  await catalogSort.selectOption('message-oldest')
  assert.deepEqual(await idsInOrder(), ['two', 'one', 'three'])
  await catalogSort.selectOption('title-desc')
  assert.deepEqual(await idsInOrder(), ['two', 'three', 'one'])
  await catalogSort.selectOption('title-asc')
  assert.deepEqual(await idsInOrder(), ['two', 'one', 'three'])
  await catalogSort.selectOption('recent')
  await statusFilter.selectOption('attached')
  assert.equal(await row('Saved session alpha').count(), 0)
  await statusFilter.selectOption('source-cli')
  await row('Session one').waitFor()
  await statusFilter.selectOption('source-other')
  assert.equal(await row('Session one').count(), 0)
  await statusFilter.selectOption('all')
  await row('Session three').waitFor()
  assert.equal(
    await row('Session three').locator('.time time').getAttribute('datetime'),
    new Date((fixtureMessageAt + 30) * 1000).toISOString(),
  )
  third.needsAttention = true
  third.pendingCount = 1
  invalidate()
  await page.waitForFunction(
    () =>
      [...document.querySelectorAll('.thread-entry')]
        .map((e) => e.dataset.threadId)
        .filter((id) => ['one', 'two', 'three'].includes(id))
        .join(',') === 'two,three,one',
  )
  third.needsAttention = false
  third.pendingCount = 0
  invalidate()
  await page.waitForFunction(
    () =>
      [...document.querySelectorAll('.thread-entry')]
        .map((e) => e.dataset.threadId)
        .filter((id) => ['one', 'two', 'three'].includes(id))
        .join(',') === 'two,one,three',
  )
  third.lastInputAt = 300
  invalidate()
  await page.waitForFunction(
    () =>
      [...document.querySelectorAll('.thread-entry')]
        .map((e) => e.dataset.threadId)
        .filter((id) => ['one', 'two', 'three'].includes(id))
        .join(',') === 'two,three,one',
  )
  third.lastInputAt = 50
  third.lastAgentVersion = null
  invalidate()
  await page.waitForFunction(
    () =>
      [...document.querySelectorAll('.thread-entry')]
        .map((e) => e.dataset.threadId)
        .filter((id) => ['one', 'two', 'three'].includes(id))
        .join(',') === 'two,one,three',
  )

  const dragHandle = localOnly
    ? row('Session three')
    : page.getByRole('button', { name: '拖动排序 Session three' })
  if (localOnly) {
    assert.equal(await page.locator('.session-drag-handle').count(), 0)
    assert.equal(await row('Session three').locator('.reorder-avatar').count(), 1)
    assert.equal(await row('Session two').locator('.reorder-avatar').count(), 0)
  }
  await dragHandle.waitFor()
  assert.equal(await page.getByRole('button', { name: '拖动排序 Session two' }).count(), 0)
  const selectedRows = () =>
    page.locator('.thread-entry.selected').evaluateAll((nodes) => nodes.map((node) => node.dataset.threadId))
  const selectedBeforeDrag = await selectedRows()
  const handleBox = await dragHandle.boundingBox()
  const targetBox = await entry('Session one').boundingBox()
  await page.mouse.move(handleBox.x + handleBox.width / 2, handleBox.y + handleBox.height / 2)
  await page.mouse.down()
  await page.mouse.move(targetBox.x + targetBox.width / 2, targetBox.y + 5, { steps: 8 })
  await page.locator('.thread-entry.drop-before').waitFor()
  await page.mouse.up()
  await page.waitForFunction(
    () =>
      [...document.querySelectorAll('.thread-entry')]
        .map((e) => e.dataset.threadId)
        .filter((id) => ['one', 'two', 'three'].includes(id))
        .join(',') === 'two,three,one',
  )
  assert.deepEqual(await selectedRows(), selectedBeforeDrag)
  const orderKey = process.env.CODEX_RC_LEGACY_DIST
    ? 'codex-rc.ui.v1'
    : 'codex-rc.ui.v2:' + JSON.stringify(fixtureDevice) + ':' + JSON.stringify(['epoch', fixtureEpoch])
  const persistedOrder = await page.evaluate(
    (key) => JSON.parse(localStorage.getItem(key)).manualOrder,
    orderKey,
  )
  assert.ok(persistedOrder.indexOf('three') < persistedOrder.indexOf('one'))
  await dragHandle.focus()
  await page.keyboard.press('ArrowDown')
  await page.waitForFunction(
    () =>
      [...document.querySelectorAll('.thread-entry')]
        .map((e) => e.dataset.threadId)
        .filter((id) => ['one', 'two', 'three'].includes(id))
        .join(',') === 'two,one,three',
  )
  if (localOnly && engine === 'chromium') {
    const avatar = await row('Session three').locator('.reorder-avatar').boundingBox()
    const target = await entry('Session one').boundingBox()
    const cdp = await page.context().newCDPSession(page)
    try {
      await cdp.send('Input.dispatchTouchEvent', {
        type: 'touchStart',
        touchPoints: [{ x: avatar.x + avatar.width / 2, y: avatar.y + avatar.height / 2 }],
      })
      await cdp.send('Input.dispatchTouchEvent', {
        type: 'touchMove',
        touchPoints: [{ x: target.x + 30, y: target.y + 5 }],
      })
      await page.locator('.thread-entry.drop-before').waitFor()
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
      await page.waitForFunction(
        () =>
          [...document.querySelectorAll('.thread-entry')]
            .map((e) => e.dataset.threadId)
            .filter((id) => ['one', 'two', 'three'].includes(id))
            .join(',') === 'two,three,one',
      )
      assert.deepEqual(await selectedRows(), selectedBeforeDrag)
    } finally {
      await cdp.detach()
    }
    await dragHandle.press('ArrowDown')
    await page.waitForFunction(
      () =>
        [...document.querySelectorAll('.thread-entry')]
          .map((e) => e.dataset.threadId)
          .filter((id) => ['one', 'two', 'three'].includes(id))
          .join(',') === 'two,one,three',
    )
  }
  await page.getByLabel('会话排序').selectOption('reset')
  assert.equal(await page.getByLabel('会话排序').locator('option[value=reset]').count(), 0)
  await row('Session one').click()
  await page.getByRole('heading', { name: 'Fixture heading' }).waitFor()
  await assertReadableTranscript()
  assert.equal(
    await page.locator('.message.user time').getAttribute('datetime'),
    new Date(1760000000000).toISOString(),
  )
  assert.equal(
    await page.locator('.message.agent time').getAttribute('datetime'),
    new Date(1760000002000).toISOString(),
  )
  await page.locator('.message.agent .message-timestamp').click()
  await page.locator('.message.agent .timestamp-full').waitFor()
  await page.locator('.message.agent .message-timestamp').click()
  const requestsBeforeSearch = transcriptCalls.length
  await page.getByRole('button', { name: '查找消息', exact: true }).click()
  await page.getByLabel('查找已加载消息').fill('测试提示词')
  await page.locator('.message.user.message-match').waitFor()
  assert.equal(transcriptCalls.length, requestsBeforeSearch)
  await page.getByRole('button', { name: '搜索更早历史', exact: true }).click()
  const historical = page.getByRole('dialog', { name: '搜索会话历史' })
  await historical.getByRole('button', { name: '开始搜索' }).click()
  await historical.getByText('历史测试提示词', { exact: true }).waitFor()
  await historical.getByRole('button', { name: '查看原消息' }).click()
  await historical.getByText('完整历史测试提示词', { exact: true }).waitFor()
  await historical.getByRole('button', { name: '继续搜索更早历史' }).click()
  await historical.getByText(/已扫描 25 项/).waitFor()
  await historical.getByRole('button', { name: '关闭历史搜索' }).click()
  assert.equal(transcriptCalls.length, requestsBeforeSearch)
  await page.getByRole('button', { name: '关闭消息查找' }).click()
  const templateInput = page.getByLabel('会话消息输入')
  await assertComposerToolbar()
  // History recall is read-only, lazy, limited to ten distinct inputs, and
  // keeps the draft and timeline intact.
  await templateInput.fill('unsent history draft')
  await templateInput.press('ArrowUp')
  assert.equal(await templateInput.inputValue(), '测试提示词')
  assert.equal(transcriptCalls.length, requestsBeforeSearch)
  await templateInput.press('ArrowUp')
  await page.waitForFunction(
    () => document.querySelector('[aria-label="会话消息输入"]')?.value === 'Earlier input 11',
  )
  assert.equal(transcriptCalls.length, requestsBeforeSearch + 1)
  for (let i = 0; i < 12; i++) await templateInput.press('ArrowUp')
  assert.equal(await templateInput.inputValue(), 'Earlier input 3')
  assert.equal(await page.getByText('Earlier fixture message', { exact: true }).count(), 0)
  for (let i = 0; i < 10; i++) await templateInput.press('ArrowDown')
  assert.equal(await templateInput.inputValue(), 'unsent history draft')
  assert.equal(templateSends.length, 0)
  // The same bounded cursor is available through touch-sized controls
  // without hiding the keyboard or adding buttons to the bottom toolbar.
  const historyPrevious = page.getByRole('button', { name: '上一条历史输入', exact: true })
  const historyNext = page.getByRole('button', { name: '下一条历史输入', exact: true })
  assert.equal(await historyPrevious.isVisible(), false)
  const beforeTouchViewport = page.viewportSize()
  await page.setViewportSize({ width: 320, height: 700 })
  await historyPrevious.waitFor()
  assert.equal(await historyNext.isDisabled(), true)
  await templateInput.fill('mobile history draft')
  await historyPrevious.click()
  assert.equal(await templateInput.inputValue(), '测试提示词')
  assert.equal(await templateInput.evaluate((el) => document.activeElement === el), true)
  await historyPrevious.click()
  await page.waitForFunction(
    () => document.querySelector('[aria-label="会话消息输入"]')?.value === 'Earlier input 11',
  )
  for (let i = 0; i < 8; i++) await historyPrevious.click()
  assert.equal(await templateInput.inputValue(), 'Earlier input 3')
  assert.equal(await historyPrevious.isDisabled(), true)
  assert.equal(await page.getByText('Earlier fixture message', { exact: true }).count(), 0)
  for (let i = 0; i < 10; i++) await historyNext.click()
  assert.equal(await templateInput.inputValue(), 'mobile history draft')
  assert.equal(await historyNext.isDisabled(), true)
  assert.equal(templateSends.length, 0)
  await assertComposerToolbar()
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
  await page.setViewportSize(beforeTouchViewport)
  assert.equal(await historyPrevious.isVisible(), false)

  await templateInput.fill('first line\nsecond line')
  await templateInput.evaluate((el) => el.setSelectionRange(el.value.length, el.value.length))
  await templateInput.press('ArrowUp')
  assert.equal(await templateInput.inputValue(), 'first line\nsecond line')
  await templateInput.evaluate((el) =>
    el.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'ArrowUp', isComposing: true, bubbles: true, cancelable: true }),
    ),
  )
  assert.equal(await templateInput.inputValue(), 'first line\nsecond line')
  await templateInput.fill('')

  const promptToggle = page.getByRole('button', { name: '常用提示词', exact: true })
  const picker = page.getByRole('dialog', { name: '常用提示词', exact: true })
  const promptChoice = picker.getByRole('button', { name: 'Fixture reusable prompt', exact: true })
  const addPrompt = picker.locator('.template-footer').getByRole('button', { name: /添加常用提示词/ })
  await templateInput.fill('Fixture reusable prompt')
  await promptToggle.click()
  await picker.waitFor()
  await addPrompt.click()
  const promptEditor = picker.getByLabel('新的常用提示词')
  assert.equal(await promptEditor.inputValue(), 'Fixture reusable prompt')
  await picker.getByRole('button', { name: '添加', exact: true }).click()
  await promptChoice.waitFor()
  await auditAccessibility('prompt picker')
  await picker.getByRole('button', { name: '关闭常用提示词' }).click()
  await picker.waitFor({ state: 'detached' })
  await templateInput.fill('')
  await promptToggle.click()
  await promptChoice.click()
  await picker.waitFor({ state: 'detached' })
  await page.waitForFunction(() => document.querySelectorAll('.outgoing-message').length === 0)
  assert.equal(await templateInput.inputValue(), '')
  assert.deepEqual(templateSends, [{ path: '/api/v1/threads/one/messages', text: 'Fixture reusable prompt' }])
  await templateInput.press('ArrowUp')
  assert.equal(await templateInput.inputValue(), 'Fixture reusable prompt')
  await templateInput.press('ArrowDown')
  assert.equal(await templateInput.inputValue(), '')

  // Selecting a template sends a separate message without changing the current draft.
  await templateInput.fill('前后')
  await templateInput.evaluate((el) => el.setSelectionRange(1, 1))
  await promptToggle.click()
  await promptChoice.click()
  await page.waitForFunction(() => document.querySelectorAll('.outgoing-message').length === 0)
  assert.equal(await templateInput.inputValue(), '前后')
  assert.equal(templateSends.length, 2)
  assert.equal(templateSends[1].text, 'Fixture reusable prompt')
  await promptToggle.click()
  await addPrompt.click()
  await promptEditor.fill('Rejected reusable prompt')
  await picker.getByRole('button', { name: '添加', exact: true }).click()
  await picker.getByRole('button', { name: 'Rejected reusable prompt', exact: true }).click()
  await page.locator('.outgoing-error').getByText('模拟常用提示词发送失败', { exact: true }).waitFor()
  assert.equal(await templateInput.inputValue(), '前后')
  await templateInput.fill('')
  await page.locator('.outgoing-error').getByRole('button', { name: '恢复草稿' }).click()
  assert.equal(await templateInput.inputValue(), 'Rejected reusable prompt')
  await templateInput.fill('')
  // Keep the fixture's original message history for later pagination tests.
  live.items = live.items.filter((i) => !i.id.startsWith('template-'))
  invalidate()
  await promptToggle.click()
  await addPrompt.click()
  await promptEditor.fill('Another reusable prompt')
  await picker.getByRole('button', { name: '添加', exact: true }).click()
  const addedOption = picker.locator('.template-option').filter({ hasText: 'Another reusable prompt' })
  await addedOption.getByRole('button', { name: '移除常用提示词' }).click()
  await addedOption.waitFor({ state: 'detached' })
  await page.keyboard.press('Escape')
  await picker.waitFor({ state: 'detached' })
  assert.ok(await promptToggle.evaluate((el) => el === document.activeElement))
  // Desktop navigation labels expand without losing the conversation, and the preference is stored.
  const rail = page.getByRole('complementary', { name: '工作台工具' })
  if (localOnly) {
    const toggle = rail.locator('.rail-footer button.rail-toggle')
    assert.equal(await rail.locator('button.rail-head').count(), 0)
    assert.ok(
      await toggle.evaluate(
        (node) =>
          node.getBoundingClientRect().bottom > node.closest('.rail').getBoundingClientRect().bottom - 30,
      ),
    )
    await toggle.press('Enter')
  } else await rail.getByRole('button', { name: '展开侧栏' }).click()
  assert.equal(await rail.getByRole('button', { name: '操作记录', exact: true }).count(), 0)
  if (localOnly) {
    assert.equal(await rail.locator('.account-trigger').count(), 0)
    assert.equal(await page.locator('.account-trigger').count(), 1)
    assert.ok(
      await page.locator('.chat-header').evaluate((el) => {
        const rect = el.getBoundingClientRect()
        const account = el.querySelector('.account-trigger').getBoundingClientRect()
        return account.right > rect.right - 30 && account.bottom <= rect.bottom
      }),
    )
  } else {
    assert.ok(
      await rail.evaluate((el, legacy) => {
        const account = el.querySelector('.account-trigger').getBoundingClientRect()
        const toggle = el.querySelector(legacy ? '.rail-toggle' : 'button.rail-toggle')
        const bounds = el.getBoundingClientRect()
        const toggleBounds = toggle.getBoundingClientRect()
        const validPosition = legacy
          ? toggleBounds.bottom <= account.top + 1
          : !!toggle.querySelector('.brandmark') &&
            toggleBounds.top < bounds.top + 36 &&
            !el.querySelector('.rail-footer .rail-logo-toggle, .rail-footer .rail-toggle')
        const avatar = el.querySelector('.account-trigger .account-avatar').getBoundingClientRect()
        const status = el.querySelector('.account-connection-dot').getBoundingClientRect()
        return (
          validPosition &&
          account.bottom > bounds.bottom - 40 &&
          Math.abs(status.right - avatar.right) <= 2 &&
          Math.abs(status.bottom - avatar.bottom) <= 2 &&
          status.width === 12 &&
          !el.querySelector('.rail-connection')
        )
      }, !localOnly),
    )
  }
  const accountTrigger = page.getByRole('button', { name: '用户账户菜单' })
  await accountTrigger.click()
  const avatarMenu = page.getByRole('menu', { name: '用户账户菜单' })
  await avatarMenu.getByRole('menuitem', { name: '用户资料' }).waitFor()
  await avatarMenu.getByRole('menuitem', { name: '退出登录' }).waitFor()
  await auditAccessibility('desktop account menu')
  await page.keyboard.press('Escape')
  await avatarMenu.waitFor({ state: 'detached' })
  assert.ok(await accountTrigger.evaluate((el) => el === document.activeElement))
  await auditAccessibility('desktop expanded rail')
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-rail-expanded.png' })
  assert.equal(await rail.getByRole('button', { name: '收起侧栏' }).getAttribute('aria-expanded'), 'true')
  assert.equal(
    await page.evaluate(() => JSON.parse(localStorage.getItem('codex-rc.appearance.v1')).railExpanded),
    true,
  )
  await page.setViewportSize({ width: 900, height: 800 })
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true)
  assert.ok((await page.locator('.chat').evaluate((el) => el.getBoundingClientRect().width)) >= 300)
  await page.setViewportSize({ width: 1280, height: 800 })
  await rail.getByRole('button', { name: '收起侧栏' }).click()
  assert.equal(await rail.locator('.rail-label').count(), 0)
  await (localOnly ? page.getByRole('navigation', { name: '会话列表视图' }) : rail)
    .getByRole('button', { name: localOnly ? '活跃会话' : '待处理会话', exact: true })
    .click()
  await row('Session two').waitFor()
  if (localOnly) {
    await row('Session one').waitFor()
    await row('Saved session alpha').waitFor({ state: 'detached' })
    assert.equal(await statusFilter.inputValue(), 'loaded')
  }
  await rail.getByRole('button', { name: '会话列表', exact: true }).click()
  await row('Session one').waitFor()

  // Read-side connection notices automatically clear on a fresh healthy snapshot.
  for (const failure of ['network', 'gateway']) {
    stateFailure = failure
    invalidate()
    await page.locator('.sync-error-strip').waitFor()
    assert.ok(await page.locator('.composer .send').isDisabled())
    stateFailure = null
    // No new WS notification or manual refresh; the read retry must recover.
    await page.locator('.sync-error-strip').waitFor({ state: 'detached' })
    await page.waitForFunction(() => !document.querySelector('.composer textarea')?.disabled)
  }
  // Backend service restart also drops the event stream; reconnect it independently.
  const previousSockets = wsConnections
  const previousConversation = await page.locator('.chat-heading h2').innerText()
  stateFailure = 'gateway'
  await socket.close({ code: 1012, reason: 'fixture backend restart' })
  await page.locator('.sync-error-strip').waitFor()
  fixtureEpoch = 'fixture-epoch-after-restart'
  stateFailure = null
  await page.locator('.sync-error-strip').waitFor({ state: 'detached' })
  await page.waitForFunction(() => document.querySelector('.live-label')?.textContent?.includes('实时'))
  assert.ok(wsConnections > previousSockets)
  assert.equal(await page.locator('.chat-heading h2').innerText(), previousConversation)

  // Paste is an explicit clipboard read, inserts at the selected range, and never sends.
  const paste = page.getByRole('button', { name: '粘贴文字' })
  const pasted = '新\n文本'
  await templateInput.fill('前旧后')
  if (engine === 'chromium') {
    await page.evaluate((text) => navigator.clipboard.writeText(text), pasted)
  } else {
    await page.evaluate(
      (text) =>
        Object.defineProperty(navigator, 'clipboard', {
          configurable: true,
          value: { readText: async () => text },
        }),
      pasted,
    )
  }
  await templateInput.evaluate((el) => {
    el.focus()
    el.setSelectionRange(1, 2)
  })
  await paste.click()
  await page.waitForFunction(() => document.querySelector('.composer textarea')?.value === '前新\n文本后')
  assert.equal(await templateInput.evaluate((el) => el.selectionStart), 1 + pasted.length)
  if (engine !== 'chromium') await page.evaluate(() => delete navigator.clipboard)

  // Cut-all copies the exact full draft, not only the selected range.
  const cut = page.getByRole('button', { name: '剪切全部' })
  const fullDraft = ' 前文\n后文 '
  await templateInput.fill(fullDraft)
  await templateInput.evaluate((el) => el.setSelectionRange(1, 2))
  if (engine !== 'chromium')
    await page.evaluate(() =>
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: {
          writeText: async (text) => {
            window.fixtureCutText = text
          },
        },
      }),
    )
  await cut.click()
  await page.getByText('已剪切全部文字。').waitFor()
  assert.equal(await templateInput.inputValue(), '')
  assert.ok(await cut.isDisabled())
  if (engine === 'chromium')
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), fullDraft)
  else assert.equal(await page.evaluate(() => window.fixtureCutText), fullDraft)

  // A denied clipboard, or edits while copying, must not erase a draft.
  await templateInput.fill('保留原文')
  await page.evaluate(() => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: () => Promise.reject(new Error('denied')) },
    })
    window.fixtureExecCommand = document.execCommand
    document.execCommand = () => false
  })
  await cut.click()
  await page.getByText(/限制剪贴板写入/).waitFor()
  assert.equal(await templateInput.inputValue(), '保留原文')
  await page.evaluate(() => {
    document.execCommand = window.fixtureExecCommand
    delete window.fixtureExecCommand
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        writeText: () =>
          new Promise((resolve) => {
            window.fixtureCutResolve = resolve
          }),
      },
    })
  })
  await cut.click()
  await page.waitForFunction(() => typeof window.fixtureCutResolve === 'function')
  await templateInput.fill('复制期间的新草稿')
  await page.evaluate(() => window.fixtureCutResolve())
  await page.getByText(/当前草稿已变化，未清空/).waitFor()
  assert.equal(await templateInput.inputValue(), '复制期间的新草稿')
  await page.evaluate(() => {
    delete navigator.clipboard
    delete window.fixtureCutResolve
    delete window.fixtureCutText
  })
  await templateInput.fill('前新\n文本后')
  // Blocked clipboard access preserves the existing draft and returns focus for a manual paste.
  await page.evaluate(() =>
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { readText: () => Promise.reject(new Error('fixture denied')) },
    }),
  )
  await paste.click()
  await page.getByText(/浏览器限制剪贴板读取/).waitFor()
  assert.equal(await templateInput.inputValue(), '前新\n文本后')
  assert.equal(await templateInput.evaluate((el) => document.activeElement === el), true)
  await page.evaluate(() => delete navigator.clipboard)
  await templateInput.fill('Original fixture draft')
  // A delayed clipboard permission/result must never get inserted into another thread.
  await page.evaluate(() =>
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        readText: () =>
          new Promise((resolve) => {
            window.fixturePasteResolve = resolve
          }),
      },
    }),
  )
  await paste.click()
  await page.waitForFunction(() => typeof window.fixturePasteResolve === 'function')
  await row('Session three').click()
  await page.locator('.chat-heading h2').getByText('Session three', { exact: true }).waitFor()
  await page.evaluate(() => window.fixturePasteResolve('Must not cross thread'))
  await page.evaluate(() => {
    delete navigator.clipboard
    delete window.fixturePasteResolve
  })
  await templateInput.waitFor()
  assert.equal(await templateInput.inputValue(), '')
  await row('Session one').click()
  await page.locator('.chat-heading h2').getByText('Session one', { exact: true }).waitFor()
  await templateInput.waitFor()
  assert.equal(await templateInput.inputValue(), 'Original fixture draft')
  await templateInput.fill('')

  await auditAccessibility('desktop light')
  const tableRegion = page.getByRole('region', { name: '表格，可横向滚动' })
  await tableRegion.waitFor()
  assert.equal(await tableRegion.getAttribute('tabindex'), '0')
  await page.getByRole('button', { name: '阅读表格', exact: true }).click()
  const tableReader = page.getByRole('dialog', { name: '表格阅读' })
  await tableReader.getByText('Readable table', { exact: true }).waitFor()
  await tableReader.getByRole('button', { name: '复制表格 TSV' }).click()
  await tableReader.getByRole('button', { name: '已复制 TSV' }).waitFor()
  await page.keyboard.press('Escape')
  await tableReader.waitFor({ state: 'detached' })
  assert.equal(await page.evaluate(() => document.activeElement?.textContent), '阅读表格')
  const quotaControl = page.locator('.session-statusbar').getByRole('button', { name: /额度 75%/ })
  await quotaControl.waitFor()
  const resetControl = page.locator('.session-statusbar .quota-reset-control')
  await resetControl.filter({ hasText: /重置 90m \d/ }).waitFor({ state: 'attached' })
  const quotaResetTitle = await resetControl.getAttribute('title')
  assert.match(quotaResetTitle, /额度重置时间（浏览器本地时间）：90m \d{4}\/\d{2}\/\d{2} \d{2}:\d{2}/)
  const priorQuota = quotaRequests
  invalidate()
  invalidate()
  invalidate()
  await new Promise((r) => setTimeout(r, 500))
  assert.equal(quotaRequests, priorQuota, 'WebSocket usage revisions do not trigger quota polling')
  await row('Session two').click()
  await quotaControl.waitFor()
  await row('Session one').click()
  await quotaControl.waitFor()
  assert.equal(quotaRequests, priorQuota, 'Switching conversations reuses the account quota')
  await page.getByRole('heading', { name: 'Fixture heading' }).waitFor()
  assert.equal(activityCalls.length, 0, 'Opening a session must not request execution records')
  assert.equal(await page.locator('.tool-item').count(), 0)
  assert.equal(await page.getByText('Lazy fixture command', { exact: true }).count(), 0)
  const activity = page.locator('.turn-activity')
  assert.equal(await activity.count(), 1, 'One compact activity button per turn')
  activityFailure = true
  await activity.getByRole('button', { name: '查看本轮执行记录' }).click()
  await page.locator('.sync-error-strip').waitFor()
  activityFailure = false
  await page.locator('.sync-error-strip').waitFor({ state: 'detached' })
  await activity.getByText('Lazy fixture command', { exact: true }).first().waitFor()
  assert.equal(activityCalls.length, 1)
  assert.equal(await activity.locator('.tool-item').count(), 2)
  await activity.locator('.tool-item').first().locator('summary').click()
  await activity.getByText('Lazy fixture output', { exact: true }).waitFor()
  const collapse = activity.getByRole('button', { name: '收起执行记录' })
  assert.equal(
    await activity.locator('.activity-body > :last-child').getAttribute('aria-expanded'),
    'true',
    'Collapse control belongs at the end of the expanded execution panel',
  )
  assert.ok(
    (await collapse.boundingBox()).y >=
      (await activity.locator('.tool-item').last().boundingBox()).y +
        (await activity.locator('.tool-item').last().boundingBox()).height,
    'Collapse control is below all execution items',
  )
  await collapse.click()
  assert.equal(await page.locator('.tool-item').count(), 0)
  assert.equal(await activity.getByRole('button', { name: '查看本轮执行记录' }).count(), 1)
  await activity.getByRole('button', { name: '查看本轮执行记录' }).click()
  await activity.getByText('Lazy fixture command', { exact: true }).first().waitFor()
  assert.equal(activityCalls.length, 1, 'Reopening the panel reuses cached execution records')
  await collapse.click()
  await page.getByRole('button', { name: '复制当前会话 ID' }).click()
  await assertClipboard('one')
  async function openFullMenu(title) {
    const header = page.getByRole('button', { name: '当前会话更多操作', exact: true })
    const heading = page.locator('.chat-heading h2')
    if (!(await header.isVisible()) || (await heading.textContent()) !== title) {
      const back = page.getByTitle('返回会话列表', { exact: true })
      if (await back.isVisible()) await back.click()
      await row(title).click()
    }
    await header.click()
  }
  async function quickMark(title, action) {
    const target = entry(title)
    await target.locator('.row-more').click()
    await target.locator('.row-quick-actions').getByRole('button', { name: action, exact: true }).click()
  }
  const listQuick = entry('Session two').locator('.row-more')
  await listQuick.click()
  assert.deepEqual(await entry('Session two').locator('.row-quick-actions button').allTextContents(), [
    '待办',
    '置顶',
    '隐藏',
    '删除',
  ])
  assert.equal(await entry('Session two').locator('.quick-delete').isDisabled(), true)
  assert.equal(await page.locator('.chat-heading h2').innerText(), 'Session one')
  assert.equal(await page.locator('.session-menu-dialog').count(), 0)
  await listQuick.click()
  await assertCompactMore(listQuick)
  await openFullMenu('Session two')
  const sessionMenu = page.locator('.session-menu-dialog')
  await sessionMenu.waitFor()
  const assertFullMenu = async (mobile = false, cold = false, pinned = false) => {
    const labels = [
      '复制会话 ID',
      '复制恢复命令',
      pinned ? '取消置顶' : '置顶会话',
      '标记为待办',
      '隐藏会话',
      '编辑标签',
      '重命名会话',
    ]
    if (cold) labels.push('恢复会话')
    labels.push('查看会话详情', '快捷动作', '归档会话', '永久删除会话')
    assert.deepEqual(
      await sessionMenu.evaluate((el) =>
        Array.from(el.querySelectorAll('.menu-action'), (button) => button.textContent.trim()),
      ),
      labels,
    )
    assert.equal(await sessionMenu.locator('code').count(), 0)
    await sessionMenu.getByLabel('本会话阅读模式').waitFor()
    const layout = await sessionMenu.evaluate((el) => {
      const [left, right] = el.querySelectorAll('.menu-action')
      return {
        width: el.getBoundingClientRect().width,
        height: el.getBoundingClientRect().height,
        sameRow: Math.abs(left.getBoundingClientRect().top - right.getBoundingClientRect().top) < 2,
        fits: el.scrollWidth <= el.clientWidth + 1,
      }
    })
    assert.ok(
      layout.sameRow && layout.fits && layout.width <= 324 && layout.height < page.viewportSize().height,
      JSON.stringify(layout),
    )
  }
  await assertFullMenu()
  await assertCompactMore(page.locator('.row-more').first())
  assert.equal(await sessionMenu.getByRole('button', { name: '归档会话' }).isEnabled(), false)
  assert.equal(await sessionMenu.getByRole('button', { name: '永久删除会话' }).isEnabled(), false)
  assert.equal(await page.locator('.thread-entry .row-menu').count(), 0)
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-list-menu-desktop.png' })
  await page.getByRole('button', { name: '复制会话 ID', exact: true }).click()
  await page.locator('.session-menu-dialog').waitFor({ state: 'detached' })
  await assertClipboard('two')
  await openFullMenu('Session two')
  await sessionMenu.getByRole('button', { name: '复制终端恢复命令', exact: true }).click()
  await sessionMenu.waitFor({ state: 'detached' })
  await assertClipboard('codex resume --remote unix:// two')
  await row('Session one').click()
  await page.locator('.markdown-body strong').waitFor()
  assert.equal(await page.locator('.markdown-body strong').innerText(), 'Important text')
  assert.equal(await page.locator('.markdown-body img').count(), 0)
  assert.equal(await page.locator('.markdown-body a[href^="javascript:"]').count(), 0)
  assert.equal(formulaRequests.length, 0, 'Ordinary messages do not load the math runtime')
  live.items.find((i) => i.id === 'm').text =
    markdown +
    '\n\nInline math $x^2+1$ and display $$x=2$$. \n\nInvalid math $\\notacodexmacro{x}$; code literal `$no_math$`; unsafe $\\href{https://example.invalid}{link}$.'
  invalidate()
  await page.locator('.rc-math-source .katex').first().waitFor()
  assert.equal(formulaRequests.length, 1)
  await page.locator('.rc-math-source').filter({ hasText: 'notacodexmacro' }).waitFor()
  assert.equal(await page.locator('.rc-math-source a[href],.rc-math-source img').count(), 0)
  assert.equal(await page.locator('.markdown-body code').filter({ hasText: '$no_math$' }).count(), 1)
  await openFullMenu('Session one')
  await assertFullMenu()
  assert.equal(await sessionMenu.getByRole('button', { name: '永久删除会话' }).isEnabled(), true)
  await auditAccessibility('compact list menu')
  await page.keyboard.press('Escape')
  await sessionMenu.waitFor({ state: 'detached' })
  await page.waitForFunction(() => document.activeElement?.getAttribute('aria-label') === '当前会话更多操作')
  await page.getByRole('button', { name: '当前会话更多操作' }).click()
  await sessionMenu.getByLabel('本会话阅读模式').waitFor()
  await sessionMenu.getByRole('button', { name: '查看会话详情' }).waitFor()
  await sessionMenu.getByRole('button', { name: '复制终端恢复命令' }).waitFor()
  await page.getByRole('button', { name: '快捷动作', exact: true }).click()
  const shortcut = page.getByRole('dialog', { name: '会话快捷动作' })
  await shortcut.getByLabel('筛选快捷动作').fill('复制会话 ID')
  await shortcut.getByRole('button', { name: /复制会话 ID/ }).click()
  await shortcut.waitFor({ state: 'detached' })
  await assertClipboard('one')

  await page.locator('.code-block button').waitFor()
  if (!(await page.getByText('Earlier fixture message', { exact: true }).count()))
    await page.getByRole('button', { name: /加载更早消息/ }).evaluate((el) => el.click())
  await page.getByText('Earlier fixture message', { exact: true }).waitFor()
  assert.equal(await page.getByRole('heading', { name: 'Fixture heading' }).count(), 1)
  // Directory identity follows cwd automatically for both live and saved
  // sessions; equal basenames with distinct paths are not merged.
  const teamPath = '/fixture/team/project'
  const historyPath = '/fixture/history/project'
  const longGroup = 'zz-移动端长名称测试工作目录用于验证完整路径自动换行'
  const waitingPath = '/fixture/aaa/' + longGroup
  const folderByPath = (path) =>
    page.locator('.folder-section').filter({ has: page.locator('.folder-name[title="' + path + '"]') })
  const teamFolder = folderByPath(teamPath)
  const historyFolder = folderByPath(historyPath)
  await directoryTab.click()
  await teamFolder.waitFor()
  await historyFolder.waitFor()
  assert.equal(await teamFolder.locator('.thread-entry').count(), 3)
  assert.equal(await historyFolder.locator('.thread-entry').count(), 1)
  assert.equal(await teamFolder.locator('.folder-name').innerText(), teamPath)
  assert.equal(await historyFolder.locator('.folder-name').innerText(), historyPath)
  await openFullMenu('Session one')
  assert.equal(await page.getByRole('button', { name: /移动分组/ }).count(), 0)
  await page.getByTitle('关闭会话管理').click()
  assert.equal(await page.getByRole('button', { name: '分组管理', exact: true }).count(), 0)
  await teamFolder.locator('.group-toggle').click()
  await row('Session one').waitFor({ state: 'detached' })
  await teamFolder.locator('.group-toggle').click()
  await row('Session one').waitFor()

  // A cwd update determines membership without any preference write.
  second.cwd = waitingPath
  invalidate()
  const waitingFolder = folderByPath(waitingPath)
  await waitingFolder.locator('.folder-pending').waitFor()
  assert.equal(await waitingFolder.locator('.folder-name').innerText(), waitingPath)
  // Group ordering follows the same time direction as the rows; directories
  // with pending requests remain first, even when collapsed.
  const timeSort = page.getByLabel('会话排序')
  assert.equal(await timeSort.inputValue(), 'directory')
  await timeSort.selectOption('recent')
  const folderOrder = () => page.locator('.folder-name').allTextContents()
  const teamOrder = () =>
    teamFolder.locator('.thread-entry').evaluateAll((rows) => rows.map((r) => r.dataset.threadId))
  const selectedConversationBeforeSort = await page.locator('.chat-heading h2').innerText()
  assert.deepEqual(await folderOrder(), [waitingPath, teamPath, historyPath])
  assert.deepEqual(await teamOrder(), ['one', 'three'])
  await sortFromScrolledList(timeSort, 'oldest')
  assert.deepEqual(await folderOrder(), [waitingPath, historyPath, teamPath])
  assert.equal(await page.locator('.chat-heading h2').innerText(), selectedConversationBeforeSort)
  assert.deepEqual(await teamOrder(), ['three', 'one'])
  await sortFromScrolledList(timeSort, 'recent')
  assert.deepEqual(await folderOrder(), [waitingPath, teamPath, historyPath])
  if (localOnly) await page.getByLabel('筛选类型', { exact: true }).selectOption('directory')
  const directoryOptions = page
    .getByLabel(localOnly ? '筛选值' : '按工作目录筛选', { exact: true })
    .locator('option')
  assert.deepEqual(await directoryOptions.allTextContents(), ['全部', historyPath, teamPath, waitingPath])
  assert.equal(await teamFolder.locator('.thread-entry').count(), 2)
  assert.equal(await waitingFolder.locator('.thread-entry').count(), 1)
  await page.getByRole('button', { name: '折叠全部目录' }).click()
  await row('Session two').waitFor({ state: 'detached' })
  await waitingFolder.locator('.folder-pending').waitFor()
  await allTab.click()
  await row('Session two').waitFor()
  assert.equal(await page.locator('.folder-header').count(), 0)
  assert.equal(await page.getByRole('button', { name: '展开全部目录' }).count(), 0)
  const visibleIds = () =>
    page.locator('.thread-entry').evaluateAll((rows) => rows.map((row) => row.dataset.threadId))
  assert.deepEqual(await visibleIds(), ['two', 'one', 'three', 'saved-one'])
  await sortFromScrolledList(timeSort, 'oldest')
  assert.deepEqual(await visibleIds(), ['two', 'saved-one', 'three', 'one'])
  await sortFromScrolledList(timeSort, 'recent')
  assert.deepEqual(await visibleIds(), ['two', 'one', 'three', 'saved-one'])
  // Flat view allows ordering across cwd, without moving any thread.
  await (
    localOnly
      ? row('Saved session alpha')
      : page.getByRole('button', { name: '拖动排序 Saved session alpha' })
  ).focus()
  await page.keyboard.press('ArrowUp')
  assert.deepEqual(await visibleIds(), ['two', 'one', 'saved-one', 'three'])
  assert.equal(await timeSort.inputValue(), 'manual')
  await timeSort.selectOption('recent')
  assert.deepEqual(await visibleIds(), ['two', 'one', 'three', 'saved-one'])
  await timeSort.selectOption('manual')
  assert.deepEqual(await visibleIds(), ['two', 'one', 'saved-one', 'three'])
  await sortFromScrolledList(timeSort, 'reset')
  assert.deepEqual(await visibleIds(), ['two', 'one', 'three', 'saved-one'])
  await directoryTab.click()
  await row('Session two').waitFor({ state: 'detached' })
  await waitingFolder.locator('.folder-pending').waitFor()
  await tab('待处理').click()
  await row('Session two').waitFor()
  assert.equal(await page.locator('.folder-header').count(), 0)
  await tab('全部').click()
  await page.getByRole('button', { name: '展开全部目录' }).click()
  await row('Session two').waitFor()
  assert.equal(
    await page.locator('.sessions select').count(),
    localOnly ? 3 : 4,
    'Exactly the filter dropdowns and sort dropdown',
  )
  assert.equal(await page.locator('.sessions .filter-chip,.sessions .list-view-switch').count(), 0)
  const groupFilterSelect = dirFilter
  await groupFilterSelect.selectOption('cwd:' + waitingPath)
  await row('Session two').waitFor()
  await row('Session one').waitFor({ state: 'detached' })
  assert.equal(await page.locator('.folder-header').count(), 0)
  await tab('空闲').click()
  await row('Session two').waitFor({ state: 'detached' })
  await tab('待处理').click()
  await row('Session two').waitFor()
  assert.equal(await groupFilterSelect.inputValue(), localOnly ? '' : 'cwd:' + waitingPath)
  await groupFilterSelect.selectOption('cwd:' + teamPath)
  await row('Session two').waitFor({ state: 'detached' })
  await (localOnly ? page.getByRole('navigation', { name: '会话列表视图' }) : rail)
    .getByRole('button', { name: localOnly ? '活跃会话' : '待处理会话', exact: true })
    .click()
  assert.equal(await groupFilterSelect.inputValue(), '')
  await row('Session two').waitFor()
  await rail.getByRole('button', { name: '会话列表', exact: true }).click()
  await waitingFolder.waitFor()
  const folderSearch = await openListSearch()
  await folderSearch.fill(longGroup)
  await row('Session two').waitFor()
  await row('Session one').waitFor({ state: 'detached' })
  await folderSearch.fill('')
  await row('Session one').waitFor()
  await auditAccessibility('folder hierarchy')
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-groups-desktop.png' })
  await page.getByRole('button', { name: localSettingsLabel, exact: true }).click()
  const groupAppearance = page.getByRole('dialog', { name: localSettingsLabel, exact: true })
  await groupAppearance.locator('select').first().selectOption('dark')
  await groupAppearance.getByRole('button', { name: '保存设置' }).click()
  await auditAccessibility('folder hierarchy dark')
  await page.getByRole('button', { name: localSettingsLabel, exact: true }).click()
  await groupAppearance.locator('select').first().selectOption('system')
  await groupAppearance.getByRole('button', { name: '保存设置' }).click()
  await page.setViewportSize({ width: 320, height: 844 })
  if (await page.locator('.chat').isVisible()) await page.locator('.back').click()
  await waitingFolder.waitFor()
  await assertManagementToolbar()
  await assertFilterLayout()
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true)
  await allTab.click()
  await row('Session one').waitFor()
  assert.equal(await page.locator('.folder-header').count(), 0)
  await auditAccessibility('mobile flat directory')
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-flat-mobile.png' })
  await directoryTab.click()
  await waitingFolder.waitFor()
  const pathMetrics = await waitingFolder.locator('.folder-name').evaluate((node) => ({
    text: node.textContent,
    wrapped: getComputedStyle(node).whiteSpace === 'normal',
    fits: node.scrollWidth <= node.clientWidth + 1,
    height: node.getBoundingClientRect().height,
    lineHeight: parseFloat(getComputedStyle(node).lineHeight),
  }))
  assert.equal(pathMetrics.text, waitingPath)
  assert.ok(
    pathMetrics.wrapped && pathMetrics.fits && pathMetrics.height > pathMetrics.lineHeight,
    JSON.stringify(pathMetrics),
  )
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-groups-mobile.png' })
  await assertCompactMore(page.locator('.row-more').first())
  await openFullMenu('Session one')
  await assertFullMenu(true)
  await auditAccessibility('compact mobile list menu')
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-list-menu-mobile.png' })
  await page.keyboard.press('Escape')
  await sessionMenu.waitFor({ state: 'detached' })
  await page.setViewportSize({ width: 1280, height: 800 })
  // Labels organize visible sessions without suppressing pending attention.
  await openFullMenu('Session two')
  await page.getByRole('button', { name: '编辑标签', exact: true }).click()
  const tagDialog = page.getByRole('dialog', { name: '管理会话标签' })
  await tagDialog.getByLabel('标签名称').fill('项目测试')
  await tagDialog.getByLabel('标签颜色').selectOption('green')
  await tagDialog.getByLabel('标签符号').fill('★')
  await tagDialog.getByRole('button', { name: '添加标签', exact: true }).click()
  assert.equal(await tagDialog.getByLabel('选择标签 项目测试').isChecked(), true)
  await tagDialog.getByLabel('标签名称').fill('临时标签')
  await tagDialog.getByLabel('标签颜色').selectOption('orange')
  await tagDialog.getByRole('button', { name: '添加标签', exact: true }).click()
  await tagDialog.getByRole('button', { name: '编辑标签 临时标签' }).click()
  await tagDialog.getByLabel('标签名称').fill('第二项目')
  await tagDialog.getByLabel('标签颜色').selectOption('red')
  await tagDialog.getByRole('button', { name: '更新标签', exact: true }).click()
  assert.equal(await tagDialog.getByLabel('选择标签 第二项目').isChecked(), true)
  await auditAccessibility('tag editor')

  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-tag-editor.png' })

  await tagDialog.getByRole('button', { name: '保存', exact: true }).click()
  await tagDialog.waitFor({ state: 'detached' })
  await row('Session two').locator('.tag-dot-item[title="项目测试"]').waitFor()
  assert.equal(await row('Session two').locator('.tag-symbol').innerText(), '★')
  assert.equal(await row('Session two').locator('.tag-dot-item[title="第二项目"] .tag-color-dot').count(), 1)
  await row('Session one').click()
  const previousTitle = second.title
  second.title = 'Session two ' + 'Long project session title '.repeat(8)
  invalidate()
  await page.waitForFunction(() =>
    document
      .querySelector('[data-thread-id="two"] .session-title-text')
      ?.textContent?.includes('Long project'),
  )
  assert.ok(
    await entry('Session two').evaluate((el) => {
      const title = el.querySelector('.session-title-line').getBoundingClientRect()
      const dot = el.querySelector('.tag-dot-item').getBoundingClientRect()
      return dot.left >= title.left && dot.right <= title.right + 1
    }),
    'Long session names must retain the tag markers',
  )
  second.title = previousTitle
  invalidate()
  await page.waitForFunction(
    (title) =>
      document.querySelector('[data-thread-id="two"] .session-title-text')?.textContent?.trim() === title,
    previousTitle,
  )

  assert.equal(await row('Session two').locator('.red-dot').count(), 1)
  await tagSelector.selectOption({ label: '项目测试' })
  await row('Session one').waitFor({ state: 'detached' })
  await tab('待处理').click()
  await row('Session two').waitFor()
  await entry('Session two').getByRole('button', { name: '快捷处理 Session two' }).click()
  const dialog = page.locator('.quick-dialog')
  await dialog.waitFor()
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-quick.png' })
  assert.equal(await page.locator('.chat-heading h2').innerText(), 'Session one')
  const card = dialog.locator('.request-card')
  await card.waitFor()
  const localOrigin = card.locator('.request-origin')
  assert.equal((await localOrigin.innerText()).trim(), '来源会话：Session two')
  assert.ok(
    await card.evaluate(
      (el) =>
        el.querySelector('.request-origin').getBoundingClientRect().top >=
        el.querySelector('.request-heading').getBoundingClientRect().bottom - 1,
    ),
  )
  await auditAccessibility('quick approval')
  const options = card.locator('.option-list')
  assert.equal(await options.locator('.chosen').getByText('允许本次', { exact: true }).count(), 1)
  assert.equal(answerCount, 0, 'Opening an approval must never send a response')
  await page.waitForFunction(() =>
    document.activeElement?.matches('.quick-dialog .option-list button.chosen'),
  )
  await page.keyboard.press('Enter')
  await dialog.getByText('已提交，等待确认').waitFor()
  assert.deepEqual(submitted[0], { choice: 'accept' })
  assert.equal(await row('Session two').locator('.red-dot').count(), 1)
  resolvePending()
  await dialog.waitFor({ state: 'detached' })
  await page.locator('.toast').getByText('交互已处理', { exact: true }).waitFor()
  assert.equal(await page.locator('.chat-heading h2').innerText(), 'Session one')
  await tab('全部').click()
  await tagSelector.selectOption('')
  await row('Session two').waitFor()
  await openFullMenu('Session two')
  await page.getByRole('button', { name: '编辑标签', exact: true }).click()
  await tagDialog.getByLabel('选择标签 项目测试').uncheck()
  await tagDialog.getByLabel('选择标签 第二项目').uncheck()
  await tagDialog.getByRole('button', { name: '保存', exact: true }).click()
  await tagDialog.waitFor({ state: 'detached' })
  assert.equal(await row('Session two').locator('.tag-dot-item').count(), 0)
  await row('Session one').click()
  // A click on the actual operation button needs no additional confirmation, and another outstanding request keeps the popup open.
  second.status = 'active'
  second.activeTurnId = 'quick2'
  second.flags = ['waitingOnApproval']
  second.pendingCount = 2
  second.needsAttention = true
  second.pending = [
    {
      key: 'first-quick',
      method: 'item/commandExecution/requestApproval',
      title: '命令执行审批',
      reason: 'fixture',
      command: 'printf first\n' + 'printf fixture\n'.repeat(1500) + '# context-end',
      options: ['accept', 'cancel'],
      submitted: false,
    },
    {
      key: 'second-quick',
      method: 'item/commandExecution/requestApproval',
      title: '网络访问审批',
      networkContext: { host: 'example.invalid', protocol: 'https' },
      reason: 'printf second',
      options: ['cancel'],
      submitted: false,
    },
  ]
  invalidate()
  await entry('Session two').locator('.quick-key').click()
  if (!process.env.CODEX_RC_LEGACY_DIST) {
    const approval = page.getByRole('region', { name: '命令执行审批 · Session two', exact: true })
    const network = page.getByRole('region', { name: '网络访问审批 · Session two', exact: true })
    await approval.waitFor()
    await network.waitFor()
    assert.equal(await dialog.count(), 2)
    assert.ok((await approval.locator('.request-code').innerText()).endsWith('# context-end'))
    assert.ok((await network.locator('.request-code').innerText()).includes('example.invalid'))
    assert.equal(await dialog.locator('.request-card .error').count(), 0)
    await page.getByRole('button', { name: localSettingsLabel, exact: true }).click()
    await interactionSettings
      .getByLabel('待处理交互', { exact: true })
      .selectOption({ label: '独立交互区（默认）' })
    await interactionSettings.getByRole('button', { name: '保存设置' }).click()
    first.pending = [
      {
        key: 'first-quick',
        method: 'item/tool/requestUserInput',
        title: '其他会话问答',
        reason: '',
        options: [],
        submitted: false,
        questions: [{ id: 'q', header: '备注', question: '填写备注', isOther: true }],
      },
    ]
    first.needsAttention = true
    first.pendingCount = 1
    const chatDraft = page.getByLabel('会话消息输入')
    await chatDraft.focus()
    invalidate()
    const other = page.getByRole('region', { name: '其他会话问答 · Session one', exact: true })
    await other.getByRole('textbox', { name: '备注：其他操作或答案' }).waitFor()
    assert.equal(await chatDraft.evaluate((el) => document.activeElement === el), true)
    assert.equal(await dialog.count(), 3)
    first.pending = []
    first.needsAttention = false
    first.pendingCount = 0
    invalidate()
    await other.waitFor({ state: 'detached' })
    await approval.waitFor()
    await network.waitFor()
    const networkBox = await network.boundingBox()
    const approvalBox = await approval.boundingBox()
    assert.ok(approvalBox.y < networkBox.y && approvalBox.y + approvalBox.height <= networkBox.y)
    const expandApproval = approval.getByRole('button', { name: '展开待处理交互', exact: true })
    if (await expandApproval.isVisible()) await expandApproval.click()
    await approval.locator('.option-list').press('ArrowUp')
    await approval.locator('.option-list').press('Enter')
    await approval.getByText('已提交，等待确认').waitFor()
    assert.deepEqual(submitted[1], { choice: 'cancel' })
    assert.equal(second.pending[1].submitted, false)
    second.pending.shift()
    second.pendingCount = 1
    invalidate()
    await dialog.locator('.request-card').filter({ hasText: 'printf first' }).waitFor({ state: 'detached' })
    await dialog.getByRole('button', { name: '拒绝并中断', exact: true }).click()
    // The remaining request may have collapsed after focus returns to the editor.
    // Assert the actual submitted state, rather than requiring a hidden form.
    await dialog.getByText('已提交，等待确认', { exact: true }).waitFor()
    const expandNetwork = dialog.getByRole('button', { name: '展开待处理交互', exact: true })
    if (await expandNetwork.isVisible()) await expandNetwork.click()
    await dialog.locator('.request-card.submitted').filter({ hasText: 'printf second' }).waitFor()
    assert.deepEqual(submitted[2], { choice: 'cancel' })
    resolvePending()
    await dialog.waitFor({ state: 'detached' })
    assert.equal(await page.locator('.chat-heading h2').innerText(), 'Session one')
    await page.getByRole('button', { name: localSettingsLabel, exact: true }).click()
    await interactionSettings
      .getByLabel('待处理交互', { exact: true })
      .selectOption({ label: '在会话内处理' })
    await interactionSettings.getByRole('button', { name: '保存设置' }).click()
  } else {
    await dialog.locator('.request-card').first().getByRole('button', { name: '折叠请求' }).click()
    assert.equal(await dialog.locator('.request-card').first().locator('.option-list').isVisible(), false)
    await dialog.locator('.request-card').first().getByRole('button', { name: '展开请求' }).click()
    assert.ok(
      (await dialog.locator('.request-card').first().locator('.request-code').innerText()).endsWith(
        '# context-end',
      ),
    )
    assert.ok((await dialog.getByText('网络访问审批', { exact: true }).count()) === 1)
    assert.ok(
      (await dialog.locator('.request-card').last().locator('.request-code').innerText()).includes(
        'example.invalid',
      ),
    )
    assert.equal(await dialog.locator('.request-card .error').count(), 0)
    const firstOptions = dialog.locator('.request-card').first().locator('.option-list')
    await firstOptions.press('ArrowUp')
    await firstOptions.press('Enter')
    await dialog.getByText('已提交，等待确认').waitFor()
    assert.deepEqual(submitted[1], { choice: 'cancel' })
    second.pending.shift()
    second.pendingCount = 1
    invalidate()
    await dialog.locator('.request-card').filter({ hasText: 'printf first' }).waitFor({ state: 'detached' })
    await dialog.locator('.request-card').filter({ hasText: 'printf second' }).locator('.option').click()
    await dialog.getByText('已提交，等待确认').waitFor()
    assert.deepEqual(submitted[2], { choice: 'cancel' })
    resolvePending()
    await dialog.waitFor({ state: 'detached' })
    assert.equal(await page.locator('.chat-heading h2').innerText(), 'Session one')
  }
  // A new background reply is distinct from a pending request.
  second.lastAgentVersion = 'c'.repeat(24)
  invalidate()
  await row('Session two').locator('.unread-dot').waitFor()
  await tab('未读').click()
  await row('Session two').click()
  await row('Session two').waitFor({ state: 'detached' })
  await tab('全部').click()
  assert.equal(await row('Session two').locator('.unread-dot').count(), 0)
  // Entering a waiting conversation focuses the single-use approval.
  second.status = 'active'
  second.activeTurnId = 'enter-turn'
  second.flags = ['waitingOnApproval']
  second.pendingCount = 1
  second.needsAttention = true
  second.pending = [
    {
      key: 'enter-approval',
      method: 'item/commandExecution/requestApproval',
      title: '命令执行审批',
      reason: 'fixture',
      command: 'fixture',
      options: ['acceptForSession', 'accept', 'cancel'],
      submitted: false,
    },
  ]
  await row('Session one').click()
  invalidate()
  await row('Session two').locator('.red-dot').waitFor()
  await row('Session two').click()
  await page.waitForFunction(() => document.activeElement?.matches('.interaction-panel .option-list'))
  assert.equal(
    await page.locator('.interaction-panel .chosen').getByText('允许本次', { exact: true }).count(),
    1,
  )
  assert.equal(answerCount, 3)
  await page.keyboard.press('Enter')
  await page.locator('.interaction-panel').getByText('已提交，等待确认').waitFor()
  assert.deepEqual(submitted[3], { choice: 'accept' })
  resolvePending()
  await page.locator('.interaction-panel').waitFor({ state: 'detached' })
  // Structured question and keyboard selection in conversation view.
  second.status = 'active'
  second.activeTurnId = 'turn2'
  second.flags = ['waitingOnUserInput']
  second.pendingCount = 1
  second.needsAttention = true
  second.pending = [
    {
      key: 'question',
      method: 'item/tool/requestUserInput',
      title: 'Codex 提问',
      reason: '',
      options: [],
      submitted: false,
      questions: [
        {
          id: 'q',
          header: '测试问题',
          question: '选择一个选项',
          options: [
            { label: 'A', description: 'First' },
            { label: 'B', description: 'Second' },
          ],
        },
      ],
    },
  ]
  invalidate()
  const question = page.locator('.interaction-panel .question-choice-group')
  await question.waitFor()
  assert.equal(await page.locator('.interaction-panel .question input').count(), 0)
  await question.focus()
  await question.press('ArrowUp')
  await question.press('Enter')
  await page.locator('.interaction-panel .request-card').getByText('已提交，等待确认').waitFor()
  assert.deepEqual(submitted[4], { answers: { q: ['B'] } })
  resolvePending()
  await page.locator('.interaction-panel').waitFor({ state: 'detached' })
  // Multiple questions use the same choice buttons but only submit a complete, explicit answer set.
  second.status = 'active'
  second.activeTurnId = 'turn2'
  second.flags = ['waitingOnUserInput']
  second.pendingCount = 1
  second.needsAttention = true
  second.pending = [
    {
      key: 'question-multiple-fixture',
      method: 'item/tool/requestUserInput',
      title: 'Codex 提问',
      reason: '',
      options: [],
      submitted: false,
      questions: [
        {
          id: 'first',
          header: '选择',
          question: '请选择类型',
          options: [{ label: '选项一', description: 'Synthetic' }],
        },
        {
          id: 'second',
          header: '自定义',
          question: '希望执行什么操作',
          isOther: true,
          options: [{ label: '常用选项', description: 'Synthetic' }],
        },
      ],
    },
  ]
  invalidate()
  const questionCard = page.locator('.interaction-panel .request-card')
  await questionCard.getByRole('button', { name: /选项一/ }).click()
  assert.equal(answerCount, 5)
  const customAnswer = questionCard.getByRole('textbox', { name: '自定义：其他操作或答案' })
  await customAnswer.fill('用户明确提供的模拟操作')
  await customAnswer.evaluate((el) => {
    el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
    el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }))
    el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true }))
  })
  assert.equal(answerCount, 5)
  await customAnswer.press('Enter')
  await questionCard.getByText('已提交，等待确认').waitFor()
  assert.deepEqual(submitted[5], { answers: { first: ['选项一'], second: ['用户明确提供的模拟操作'] } })
  resolvePending()
  await page.locator('.interaction-panel').waitFor({ state: 'detached' })
  // Non-blocking async questions use the same controls without disabling normal conversation input.
  second.status = 'active'
  second.activeTurnId = 'turn2'
  second.flags = []
  second.pendingCount = 1
  second.needsAttention = true
  second.blockingAttention = false
  second.pending = [
    {
      key: 'async-question-fixture',
      method: 'agentMessage/asyncQuestion',
      title: 'Codex 提问（异步）',
      reason: '',
      options: [],
      blocking: false,
      submitted: false,
      questions: [
        {
          id: 'async-q',
          header: '异步问题',
          question: 'Choose or type',
          isOther: true,
          options: [{ label: '继续测试', description: '' }],
        },
      ],
    },
  ]
  invalidate()
  const asyncCard = page.locator('.interaction-panel .request-card')
  await asyncCard.getByText('Codex 提问（异步）', { exact: true }).waitFor()
  await page.getByLabel('会话消息输入').fill('Other draft remains possible')
  assert.equal(await page.locator('.composer .send').isEnabled(), true)
  await page.getByLabel('会话消息输入').fill('')
  await asyncCard.getByRole('button', { name: '继续测试', exact: true }).click()
  await asyncCard.getByText('已提交，等待确认').waitFor()
  assert.deepEqual(submitted[6], { answers: { 'async-q': ['继续测试'] } })
  resolvePending()
  delete second.blockingAttention
  await page.locator('.interaction-panel').waitFor({ state: 'detached' })
  // Pin, reload and mobile navigation retain only organization preferences.
  await quickMark('Session one', '置顶')
  await row('Session one').locator('.pin-mark').waitFor()
  await allTab.click()
  await timeSort.selectOption('oldest')
  await page.reload()
  await row('Session one').locator('.pin-mark').waitFor()
  assert.equal(await allTab.getAttribute('aria-pressed'), 'true')
  assert.equal(await page.locator('.folder-header').count(), 0)
  assert.equal(await timeSort.inputValue(), 'oldest')
  await timeSort.selectOption('recent')
  await directoryTab.click()
  await teamFolder.waitFor()
  await page.reload()
  await teamFolder.waitFor()
  assert.equal(await directoryTab.getAttribute('aria-pressed'), 'true')
  if (process.env.CODEX_RC_SCREENSHOT_DIR) {
    await row('Session one').click()
    await page.getByRole('heading', { name: 'Session one', exact: true }).waitFor()
    await page.locator('.composer textarea').waitFor()
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-desktop.png' })
  }
  await page.setViewportSize({ width: 390, height: 844 })
  if (await page.locator('.back').isVisible()) await page.locator('.back').click()
  await sortFromScrolledList(timeSort, 'oldest')
  await sortFromScrolledList(timeSort, 'recent')
  await row('Session one').click()
  await page.locator('.composer textarea').waitFor()
  await promptToggle.click()
  await promptChoice.waitFor()
  await picker.getByRole('button', { name: '关闭常用提示词' }).click()
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-mobile.png' })
  await page.getByRole('button', { name: '当前会话更多操作' }).click()
  await page.locator('.session-menu-dialog').waitFor()
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-mobile-menu.png' })
  await page.getByRole('button', { name: '复制会话 ID', exact: true }).click()
  await assertClipboard('one')
  await page.locator('.session-menu-dialog').waitFor({ state: 'detached' })
  assert.equal(await page.locator('.chat-heading h2').innerText(), 'Session one')
  await page.locator('.back').click()
  await row('Session two').waitFor()
  assert.equal(answerCount, 7)
  // The default directory includes cold history. Filtering, grouping, preview and
  // pagination are read-only; recovery is an explicit action on the original ID.
  await page.setViewportSize({ width: 1280, height: 800 })
  await tab('全部').click()
  await row('Saved session alpha').waitFor()
  assert.equal(await row('Saved session alpha').count(), 1)
  await tab('历史').click()
  assert.equal(await row('Session one').count(), 0)
  const coldRow = row('Saved session alpha')
  await coldRow.waitFor()
  await groupFilterSelect.selectOption('cwd:' + teamPath)
  await coldRow.waitFor({ state: 'detached' })
  await groupFilterSelect.selectOption('cwd:' + historyPath)
  await coldRow.waitFor()
  await groupFilterSelect.selectOption('')
  assert.equal(resumeCount, 0)
  await entry('Saved session alpha').locator('.row-more').click()
  await entry('Saved session alpha').locator('.quick-delete').click()
  const quickDeleteDialog = page.getByRole('dialog', { name: '永久删除会话' })
  await quickDeleteDialog.getByText('saved-one', { exact: true }).waitFor()
  assert.equal(deleteCount, 0)
  assert.equal(resumeCount, 0)
  await quickDeleteDialog.getByRole('button', { name: '取消', exact: true }).click()
  await quickDeleteDialog.waitFor({ state: 'detached' })
  assert.equal(await sessionMenu.count(), 0)
  await coldRow.waitFor()
  assert.equal(deleteCount, 0)
  await openFullMenu('Saved session alpha')
  await assertFullMenu(false, true)
  assert.equal(await sessionMenu.getByRole('button', { name: '恢复会话' }).isEnabled(), true)
  assert.equal(resumeCount, 0, 'Opening the menu must not restore the saved session')
  await page.getByRole('button', { name: '复制会话 ID', exact: true }).click()
  await assertClipboard('saved-one')
  await coldRow.click()
  await page.getByText('Original saved history', { exact: true }).waitFor()
  await page.locator('.cold-composer').waitFor()
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-cold-preview.png' })
  assert.equal(await page.locator('.composer textarea').count(), 0)
  assert.equal(resumeCount, 0)
  assert.equal(await page.locator('.transcript .message').count(), 30)
  // Scrolling to the top also triggers the existing lazy-page path. Do not
  // race the auto-page with Playwright's own scroll-to-click behavior.
  await page.locator('.transcript').evaluate((el) => (el.scrollTop = 0))
  await page.getByText('Saved earlier 0', { exact: true }).waitFor()
  assert.equal(resumeCount, 0)
  const searchBox = await openListSearch()
  await searchBox.fill('beta')
  await row('Saved session beta').waitFor()
  assert.ok(catalogCalls.some((call) => call.search === 'beta'))
  await searchBox.fill('')
  await page.getByRole('button', { name: /加载更多会话/ }).click()
  await row('Saved session beta').waitFor()
  await row('Saved session beta').click()
  await page.locator('.cold-composer').waitFor()
  // The original CLI may activate or unload the same ID while we are browsing.
  const nativeActivated = { ...savedTwo, status: 'idle', attached: true, canSend: true }
  threads.push(nativeActivated)
  invalidate()
  await page.locator('.composer textarea').waitFor()
  assert.equal(resumeCount, 0)
  await tab('全部').click()
  assert.equal(await row('Saved session beta').count(), 1)
  threads.splice(threads.indexOf(nativeActivated), 1)
  invalidate()
  await page.locator('.cold-composer').waitFor()
  assert.equal(await row('Saved session beta').count(), 1)
  assert.equal(resumeCount, 0)
  await tab('历史').click()
  await openListSearch()
  await searchBox.fill('alpha')
  await row('Saved session beta').waitFor({ state: 'detached' })
  await coldRow.click()
  await page.getByText('Original saved history', { exact: true }).waitFor()
  await page.locator('.cold-composer').getByRole('button', { name: '恢复会话' }).click()
  await row('Saved session alpha').waitFor()
  await page.getByText('Original saved history', { exact: true }).waitFor()
  await page.locator('.composer textarea').waitFor()
  assert.equal(resumeCount, 1)
  assert.equal(await row('Saved session alpha').count(), 1)
  assert.equal(await page.locator('.chat-heading h2').innerText(), 'Saved session alpha')
  await page.getByRole('button', { name: '复制当前会话 ID' }).click()
  await assertClipboard('saved-one')

  // Permission selection during an active turn applies only to subsequent turns.
  const restoredFixture = threads.find((t) => t.id === 'saved-one')
  restoredFixture.status = 'active'
  restoredFixture.activeTurnId = 'active-fixture'
  invalidate()
  await page.locator('.composer .composer-stop').waitFor()
  await page.getByRole('button', { name: '选择权限模式' }).click()
  const profilePanel = page.getByRole('dialog', { name: '选择权限模式' })
  assert.ok(await profilePanel.getByRole('option', { name: /fixture-disabled/ }).isDisabled())
  await profilePanel.getByLabel('后续轮次权限模式').selectOption('fixture-restricted')
  await profilePanel.getByText('当前任务保持原来的权限模式；本次设置仅用于后续轮次。').waitFor()
  assert.ok(await profilePanel.getByRole('button', { name: '应用权限模式' }).isEnabled())
  await profilePanel.getByRole('button', { name: '应用权限模式' }).click()
  await profilePanel.waitFor({ state: 'detached' })
  await page.getByRole('button', { name: '选择权限模式' }).filter({ hasText: 'fixture-restricted' }).waitFor()
  restoredFixture.status = 'idle'
  restoredFixture.activeTurnId = null
  invalidate()
  await page.locator('.composer .composer-stop').waitFor({ state: 'detached' })
  await page.locator('.session-statusbar .model-control').click()
  await page.getByRole('dialog', { name: '模型与推理' }).waitFor()
  await page.waitForFunction(() => document.activeElement?.getAttribute('aria-label') === '关闭状态详情')
  await page.keyboard.press('Shift+Tab')
  assert.equal(await page.evaluate(() => Boolean(document.activeElement?.closest('.status-dialog'))), true)
  const modelPanel = page.getByRole('dialog', { name: '模型与推理' })
  const fast = modelPanel.getByRole('switch', { name: 'Fast', exact: true })
  await fast.waitFor()
  assert.equal(await fast.isEnabled(), false, 'Unsupported model cannot enable Fast')
  assert.equal(await modelPanel.getByLabel('服务档位').count(), 0)
  await page.getByLabel('模型', { exact: true }).selectOption('fixture-other')
  assert.equal(await fast.getAttribute('aria-checked'), 'false')
  await fast.click()
  assert.equal(await fast.getAttribute('aria-checked'), 'true')
  assert.equal(modelUpdates, 0, 'Fast is applied only after explicit save')
  await page.getByRole('button', { name: '应用到后续轮次' }).click()
  await page.locator('.model-control').getByText('fixture-other', { exact: false }).waitFor()
  assert.equal(modelUpdates, 1)
  await page.locator('.session-statusbar .model-control').click()
  await fast.waitFor()
  assert.equal(await fast.getAttribute('aria-checked'), 'true')
  await fast.click()
  assert.equal(await fast.getAttribute('aria-checked'), 'false')
  await page.getByRole('button', { name: '应用到后续轮次' }).click()
  await modelPanel.waitFor({ state: 'detached' })
  assert.equal(modelUpdates, 2)
  await page.locator('.session-statusbar').getByRole('button', { name: /额度/ }).click()
  await page.getByText('90 分钟 · 75% 剩余').waitFor()
  quotaAvailable = false
  await page.getByRole('button', { name: '刷新额度', exact: true }).click()
  await page.getByText('暂时无法更新，显示上次有效额度。').waitFor()
  await page.getByText('90 分钟 · 75% 剩余').waitFor()
  assert.equal(await resetControl.getAttribute('title'), quotaResetTitle + ' · 上次读取')
  quotaAvailable = true
  await page.getByRole('button', { name: '刷新额度', exact: true }).click()
  await page.getByText('暂时无法更新，显示上次有效额度。').waitFor({ state: 'detached' })
  await page.getByRole('button', { name: '关闭状态详情' }).click()
  await openFullMenu('Saved session alpha')
  await page.getByRole('button', { name: '归档会话', exact: true }).click()
  await page.getByRole('dialog', { name: '归档会话' }).getByRole('button', { name: '归档会话' }).click()
  await row('Saved session alpha').waitFor({ state: 'detached' })
  await tab('归档').click()
  const archiveCard = page.locator('.saved-entry').filter({ hasText: 'Saved session alpha' })
  await archiveCard.waitFor()
  await archiveCard.getByRole('button', { name: '删除', exact: true }).click()
  const deletion = page.getByRole('dialog', { name: '永久删除会话' })
  await deletion.waitFor()
  assert.equal(await deletion.locator('input').count(), 0)
  assert.equal(await deletion.getByRole('button', { name: '确认删除', exact: true }).isEnabled(), true)
  assert.equal(deleteCount, 0)
  await deletion.getByRole('button', { name: '取消', exact: true }).click()
  await deletion.waitFor({ state: 'detached' })
  assert.equal(deleteCount, 0)
  await archiveCard.getByRole('button', { name: '删除', exact: true }).click()
  await deletion.waitFor()
  await deletion.getByRole('button', { name: '确认删除', exact: true }).click()
  await archiveCard.waitFor({ state: 'detached' })
  assert.equal(deleteCount, 1)

  // Import another device's preference snapshot, then save a new shared revision.
  sharedEnabled = true
  prefRevision = 1
  remotePrefs = {
    pins: ['two'],
    hidden: ['two'],
    groups: [{ id: 'legacy', label: 'Legacy manual group' }],
    assignments: { two: 'legacy' },
    seen: {},
  }
  invalidate()
  await tab('全部').click()
  await row('Session two').locator('.pin-mark').waitFor()
  await quickMark('Session two', '取消置顶')
  await page.waitForFunction(() => !document.querySelector('[data-thread-id="two"] .pin-mark'))
  await new Promise((r) => setTimeout(r, 800))
  assert.ok(prefWrites > 0)
  assert.ok(!remotePrefs.pins.includes('two'))
  assert.deepEqual(remotePrefs.hidden, [])
  assert.deepEqual(remotePrefs.tagAssignments.two, ['legacy-hidden'])
  await row('Session two').locator('.tag-dot-item[title="原隐藏"]').waitFor()

  assert.equal(await page.getByText('Legacy manual group', { exact: true }).count(), 0)
  assert.equal('groups' in remotePrefs, false)
  assert.equal('assignments' in remotePrefs, false)
  if (!remotePrefs.seen.one || remotePrefs.seen.one !== first.lastAgentVersion) {
    const seenSaved = page.waitForResponse((response) => {
      const request = response.request()
      return (
        new URL(request.url()).pathname === '/api/v1/preferences' &&
        request.method() === 'PATCH' &&
        request.postDataJSON().data.seen.one === first.lastAgentVersion
      )
    })
    await row('Session one').click()
    await seenSaved
  } else if (process.env.CODEX_RC_SCREENSHOT_DIR) {
    await row('Session one').click()
  }
  const priorPreferenceWrites = prefWrites
  await page.getByRole('button', { name: '批量管理', exact: true }).click()
  const library = page.getByRole('region', { name: '批量管理会话' })
  assert.equal(await library.locator('option[value=group]').count(), 0)
  assert.equal(await library.getByLabel('批量操作').inputValue(), 'delete')
  assert.equal(
    await library.getByRole('button', { name: '确认删除 0 个会话', exact: true }).isEnabled(),
    false,
  )
  assert.equal(await page.locator('.batch-row-check input:checked').count(), 0)
  assert.equal(await page.locator('.modal-scrim').count(), 0)
  assert.equal(await page.locator('.chat[inert]').count(), 0)
  await library.getByLabel('批量操作').selectOption('pin')
  const listTagFilter = tagSelector
  await listTagFilter.selectOption('tag:legacy-hidden')
  await library.getByRole('button', { name: '选择当前可操作会话（最多 100）' }).click()
  assert.equal(await page.getByLabel('选择会话 Session two', { exact: true }).isChecked(), true)
  // An invisible row must not stay selected when the ordinary list filters change.
  await listTagFilter.selectOption('untagged')
  assert.equal(await page.locator('.batch-row-check input:checked').count(), 0)
  await listTagFilter.selectOption('tag:legacy-hidden')
  await page.getByLabel('选择会话 Session two', { exact: true }).check()
  const confirmLibrary = library.getByRole('button', { name: '确认置顶 1 个会话' })
  assert.equal(await confirmLibrary.innerText(), '确认')
  const libraryLayout = await library.evaluate((panel) => {
    const toolbar = document.querySelector('.group-toolbar').getBoundingClientRect()
    const bounds = panel.getBoundingClientRect()
    const select = panel.querySelector('select[aria-label="批量操作"]').getBoundingClientRect()
    const confirm = panel.querySelector('.batch-action-row button').getBoundingClientRect()
    const check = document.querySelector('[data-thread-id="two"] .batch-row-check').getBoundingClientRect()
    const row = document.querySelector('[data-thread-id="two"] .thread-row').getBoundingClientRect()
    return {
      below: bounds.top - toolbar.bottom,
      width: confirm.width,
      vertical: select.y - confirm.y,
      leftOfRow: check.right <= row.left + 1,
      contained: bounds.left >= toolbar.left - 1 && bounds.right <= toolbar.right + 1,
    }
  })
  assert.ok(
    libraryLayout.below >= 0 &&
      libraryLayout.width < 100 &&
      Math.abs(libraryLayout.vertical) <= 3 &&
      libraryLayout.leftOfRow &&
      libraryLayout.contained,
    'Batch selection belongs to the list with a compact aligned action row: ' + JSON.stringify(libraryLayout),
  )
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-batch.png' })
  const beforeBatchViewport = page.viewportSize()
  await page.setViewportSize({ width: 320, height: 700 })
  if (await page.locator('.back').isVisible()) await page.locator('.back').click()
  await library.waitFor()
  assert.equal(await page.getByLabel('选择会话 Session two', { exact: true }).isChecked(), true)
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-batch-mobile.png' })
  await page.setViewportSize(beforeBatchViewport)
  await confirmLibrary.click()
  await library.waitFor({ state: 'detached' })
  await listTagFilter.selectOption('')
  await page.waitForFunction(() => Boolean(document.querySelector('[data-thread-id="two"] .pin-mark')))
  await new Promise((r) => setTimeout(r, 800))
  assert.equal(prefWrites, priorPreferenceWrites + 1)
  assert.ok(remotePrefs.pins.includes('two'))
  assert.ok(!remotePrefs.pins.includes('one'))
  // Batch assignment uses the same shared definitions and never invokes deletion.
  await page.getByRole('button', { name: '批量管理', exact: true }).click()
  await library.getByLabel('批量操作').selectOption('tag-add')
  await library.getByLabel('批量标签').selectOption('legacy-hidden')
  await page.getByLabel('选择会话 Session one', { exact: true }).check()
  await library.getByRole('button', { name: '确认添加标签 1 个会话' }).click()
  await library.waitFor({ state: 'detached' })
  await page.waitForFunction(
    () => !!document.querySelector('[data-thread-id="one"] .tag-dot-item[title="原隐藏"]'),
  )

  await page.getByRole('button', { name: localSettingsLabel, exact: true }).click()
  const appearance = page.getByRole('dialog', { name: localSettingsLabel, exact: true })
  await appearance.locator('select').first().selectOption('dark')
  await appearance.getByRole('button', { name: '保存设置' }).click()
  assert.equal(await page.evaluate(() => document.documentElement.dataset.theme), 'dark')

  await tab('全部').click()
  await row('Session one').click()
  await page.getByRole('heading', { name: 'Fixture heading' }).waitFor()
  await assertReadableTranscript()
  const selectedBg = await entry('Session one').evaluate((node) => getComputedStyle(node).backgroundColor)
  assert.ok(
    selectedBg
      .match(/\d+/g)
      .slice(0, 3)
      .map(Number)
      .every((channel) => channel < 120),
    'Dark selected row must not use a light background',
  )
  await auditAccessibility('desktop dark')
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-chat-dark.png' })
  if (localOnly) {
    assert.equal(await page.locator('.composer .queue-button').count(), 0)
    await openFullMenu('Session one')
    await page.getByRole('button', { name: '快捷动作', exact: true }).click()
    await shortcut.getByLabel('筛选快捷动作').fill('队列')
    await shortcut.getByText('无匹配的可用内置动作。').waitFor()
    await shortcut.getByRole('button', { name: '关闭快捷动作', exact: true }).click()
    assert.equal(queueReads, 0)
    assert.equal(queueWrites, 0)
  } else {
    await page.getByRole('button', { name: '队列', exact: true }).click()
    const queue = page.getByRole('dialog', { name: '原生消息队列' })
    await queue.waitFor()
    await queue.locator('textarea').fill('Queued fixture')
    await queue.getByRole('button', { name: '加入队列' }).click()
    await queue.getByText('Queued fixture', { exact: true }).waitFor()
    await queue.getByRole('button', { name: '编辑' }).click()
    await queue.locator('textarea').fill('Updated queue fixture')
    await queue.getByRole('button', { name: '保存修改' }).click()
    await queue.getByText('Updated queue fixture', { exact: true }).waitFor()
    assert.equal(queueWrites, 2)
    await queue.getByRole('button', { name: '复制到草稿' }).click()
    await queue.waitFor({ state: 'detached' })
    assert.equal(await page.getByLabel('会话消息输入').inputValue(), 'Updated queue fixture')
    await page.getByLabel('会话消息输入').fill('')
  }

  fixtureRestricted = false
  invalidate()
  const createSession = page.getByRole('button', { name: '新建会话', exact: true })
  await createSession.waitFor()
  await assertCompactDesktop()
  await assertManagementToolbar()
  await assertFilterLayout()
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-toolbar-desktop.png' })
  await page.setViewportSize({ width: 320, height: 844 })
  if (await page.locator('.back').isVisible()) await page.locator('.back').click()
  await createSession.waitFor({ state: localOnly ? 'visible' : 'detached' })
  const compactList = page.locator('.thread-list')
  const compactSearch = page.getByRole('textbox', { name: '搜索会话' })
  const searchToggle = page.locator('.list-search-toggle')
  const mobileStatus = page.locator('.mobile-list-status')
  if (localOnly) await page.locator('.list-header .account-connection-dot[data-state="online"]').waitFor()
  else await mobileStatus.getByText('已连接', { exact: true }).waitFor()
  assert.equal(await page.locator('.list-header .count, .list-footer, .list-header .eyebrow').count(), 0)
  assert.equal(await compactSearch.count(), 0)
  assert.equal(await searchToggle.getAttribute('aria-expanded'), 'false')
  const compactHeight = (await compactList.boundingBox()).height
  assert.ok(compactHeight >= 844 * 0.72, 'The session list should occupy most of the mobile viewport')
  assert.ok((await page.locator('.list-header').boundingBox()).height <= 64)
  await searchToggle.click()
  await compactSearch.waitFor()
  assert.equal(await compactSearch.evaluate((el) => document.activeElement === el), true)
  assert.ok((await compactList.boundingBox()).height < compactHeight - 30)
  await assertManagementToolbar()
  await assertFilterLayout()
  await compactSearch.fill('Session one')
  await row('Session one').waitFor()
  await row('Session two').waitFor({ state: 'detached' })
  await page.keyboard.press('Escape')
  await compactSearch.waitFor({ state: 'detached' })
  await row('Session two').waitFor()
  assert.equal(await searchToggle.getAttribute('aria-expanded'), 'false')
  assert.ok(Math.abs((await compactList.boundingBox()).height - compactHeight) <= 1)
  const compactRail = page.getByRole('dialog', { name: '导航侧栏' })
  if (!localOnly) await page.getByRole('button', { name: '展开导航侧栏' }).click()
  const mobileCreate = (localOnly ? page.locator('.group-toolbar') : compactRail).getByRole('button', {
    name: '新建会话',
    exact: true,
  })
  await mobileCreate.waitFor()
  fixtureRestricted = true
  invalidate()
  await mobileCreate.waitFor({ state: 'detached' })
  fixtureRestricted = false
  invalidate()
  await mobileCreate.waitFor()
  await mobileCreate.click()
  await compactRail.waitFor({ state: 'hidden' })
  const mobileWorkspace = page.getByRole('dialog', { name: '新建会话' })
  await mobileWorkspace.getByLabel('查找授权工作目录').waitFor()
  await mobileWorkspace.getByRole('button', { name: '关闭新建会话' }).click()
  await mobileWorkspace.waitFor({ state: 'detached' })
  if (localOnly) assert.equal(await mobileCreate.evaluate((el) => el === document.activeElement), true)
  await page.getByRole('button', { name: '展开导航侧栏' }).click()
  if (localOnly)
    assert.equal(await compactRail.getByRole('button', { name: '新建会话', exact: true }).count(), 0)
  await compactRail.getByRole('button', { name: '设备', exact: true }).click()
  const mobileDevices = page.getByRole('dialog', { name: '设备授权' })
  await mobileDevices.waitFor()
  await mobileDevices.getByTitle('关闭').click()
  await mobileDevices.waitFor({ state: 'detached' })
  stateFailure = 'gateway'
  invalidate()
  if (localOnly)
    await page.locator('.list-header .account-connection-dot[data-state="reconnecting"]').waitFor()
  else await mobileStatus.getByText('重连中', { exact: true }).waitFor()
  stateFailure = null
  if (localOnly) await page.locator('.list-header .account-connection-dot[data-state="online"]').waitFor()
  else await mobileStatus.getByText('已连接', { exact: true }).waitFor()
  await page.getByRole('button', { name: '扫描会话' }).click()
  await page.getByRole('status').filter({ hasText: '扫描完成' }).waitFor()
  assert.equal(await page.locator('.scan-notice').count(), 0)
  const mobileScanButton = page.getByRole('button', { name: '扫描会话' })
  await mobileScanButton.hover()
  assert.ok(
    await mobileScanButton.evaluate((el) => {
      const swatch = document.createElement('span')
      swatch.style.backgroundColor = 'var(--chat-inset-bg)'
      el.parentElement.appendChild(swatch)
      const expected = getComputedStyle(swatch).backgroundColor
      const actual = getComputedStyle(el).backgroundColor
      swatch.remove()
      return actual === expected
    }),
    'The mobile scan hover surface follows the selected theme',
  )
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true)
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-toolbar-mobile.png' })
  await page.setViewportSize({ width: 1280, height: 800 })
  await createSession.click()
  const workspace = page.getByRole('dialog', { name: '新建会话' })
  await workspace.getByLabel('查找授权工作目录').waitFor()
  workspaceItems.push({ id: 'directory-new', name: 'New directory from CLI', cwd: '/fixture/new/project' })
  catalogRevision++
  invalidate()
  await workspace.getByText('New directory from CLI', { exact: true }).waitFor()
  workspaceItems.push({
    id: 'directory-manual',
    name: 'Manually refreshed directory',
    cwd: '/fixture/manual',
  })
  await workspace.getByRole('button', { name: '刷新目录' }).click()
  await workspace.getByText('Manually refreshed directory', { exact: true }).waitFor()
  await workspace.getByLabel('查找授权工作目录').fill('Fixture project')
  await workspace.getByText('Fixture project', { exact: true }).click()
  await workspace.getByRole('button', { name: '创建空白会话' }).click()
  await row('New fixture session').waitFor()
  await page.locator('.chat-heading h2').getByText('New fixture session', { exact: true }).waitFor()
  assert.equal(createdCount, 1)
  await page.waitForFunction(
    () =>
      document.querySelector('.transcript .history-label')?.textContent?.includes('已显示全部可用历史') &&
      !document.querySelector('.transcript .history-more'),
  )
  await page.getByText('暂无记录，发送一条消息开始。', { exact: true }).waitFor()
  assert.equal(
    transcriptCalls.some((call) => call.id === 'created-fixture' && !call.cursor),
    true,
  )
  assert.equal(await page.locator('.transcript [role="alert"]').count(), 0)
  await page
    .locator('input[type=file]')
    .setInputFiles(fileURLToPath(new URL('../public/icons/icon-192.png', import.meta.url)))
  await page.locator('.attachment-preview img').waitFor()
  if (localOnly) {
    await page.locator('.attachment-preview').getByRole('button', { name: '移除', exact: true }).click()
    await page.locator('.attachment-preview').waitFor({ state: 'detached' })
    await page.getByLabel('会话消息输入').fill('原有图片说明')
    await assertClipboardImageDraft(page)
    assert.equal(imageSent, 0)
  }
  await page.getByRole('button', { name: '预览图片 1' }).click()
  const imageReader = page.getByRole('dialog', { name: '待发送图片预览' })
  await imageReader.getByRole('button', { name: '放大' }).click()
  await imageReader.getByText('150%', { exact: true }).waitFor()
  await imageReader.getByRole('button', { name: '关闭图片预览' }).click()
  await imageReader.waitFor({ state: 'detached' })
  await page.locator('.composer textarea').fill('Image fixture')
  await page.locator('.composer .send').click()
  await page.locator('.attachment-preview').waitFor({ state: 'detached' })
  await page.locator('.outgoing-message').waitFor({ state: 'detached' })
  await page.locator('.message.user .bubble').filter({ hasText: 'Image fixture' }).waitFor()
  assert.equal(imageSent, 1)
  await page.waitForFunction(
    () => document.querySelector('.composer textarea')?.placeholder === 'Enter 发送 · Shift+Enter 换行',
  )
  await assertComposerToolbar()
  // The new transcript can arrive ahead of the summary carrying the active turn.
  const localStop = page.getByRole('button', { name: '停止当前任务', exact: true })
  await localStop.waitFor()
  assert.ok(
    await localStop.evaluate((el) => {
      const stop = el.getBoundingClientRect()
      const send = el.parentElement.querySelector('.send').getBoundingClientRect()
      return (
        Math.abs(stop.top - send.top) < 1 &&
        Math.abs(stop.height - send.height) < 1 &&
        stop.right <= send.left + 1
      )
    }),
  )
  const timerLabel = page.locator('.working-elapsed')
  await timerLabel.waitFor()
  assert.match(await timerLabel.innerText(), /^\d+m \d+s$/)
  assert.doesNotMatch(await page.locator('.working').innerText(), /Esc 停止/)
  const initialElapsed = await timerLabel.innerText()
  await page.waitForFunction(
    (previous) => document.querySelector('.working-elapsed')?.textContent !== previous,
    initialElapsed,
  )

  await page.locator('.composer textarea').fill('Steer fixture')
  await page.locator('.composer .send').click()
  await page.locator('.outgoing-message .bubble').getByText('Steer fixture', { exact: true }).waitFor()
  assert.equal(await page.locator('.composer textarea').inputValue(), '')
  assert.equal(await page.getByText('发送中…', { exact: true }).count(), 0)
  const created = threads.find((t) => t.id === 'created-fixture')
  const createdTurn = created.turns[0]
  const processingDot = page.locator('.working .processing-dot')
  await processingDot.waitFor()
  assert.equal(await processingDot.evaluate((el) => getComputedStyle(el).animationName), 'none')
  // A same-text prompt from the terminal is not the browser's optimistic row.
  createdTurn.items.push({ id: 'terminal-steer', type: 'userMessage', text: 'Steer fixture' })
  invalidate()
  await page.waitForFunction(
    () =>
      [...document.querySelectorAll('.message.user .bubble')].filter((e) => e.textContent === 'Steer fixture')
        .length === 2,
  )
  assert.equal(await page.locator('.outgoing-message').count(), 1)
  assert.ok(steerBody?.operationId)
  createdTurn.items.push({
    id: 'web-steer',
    type: 'userMessage',
    clientId: steerBody.operationId,
    text: 'Steer fixture',
  })
  invalidate()
  await page.locator('.outgoing-message').waitFor({ state: 'detached' })
  assert.equal(
    await page.locator('.message.user .bubble').getByText('Steer fixture', { exact: true }).count(),
    2,
  )
  releaseSteer()
  await page.waitForFunction(() => !document.querySelector('.composer textarea')?.disabled)
  let escapeCancelled = false
  page.once('dialog', async (dialog) => {
    escapeCancelled = true
    await dialog.dismiss()
  })
  await page.locator('.composer textarea').press('Escape')
  assert.equal(escapeCancelled, true)
  assert.equal(localInterrupts.length, 0)
  assert.equal(await localStop.isVisible(), true)
  page.once('dialog', async (dialog) => await dialog.accept())
  await page.locator('.composer textarea').press('Escape')
  await localStop.waitFor({ state: 'detached' })
  await timerLabel.waitFor({ state: 'detached' })
  assert.equal(localInterrupts.length, 1)
  assert.equal(localInterrupts[0].expectedTurnId, 'created-turn')
  await page.locator('.composer .send').getByText('发送', { exact: false }).waitFor()
  await page.locator('.composer textarea').fill('Legacy echo fixture')
  await page.locator('.composer .send').click()
  await page.locator('.message.user .bubble').getByText('Legacy echo fixture', { exact: true }).waitFor()
  await page.locator('.outgoing-message').waitFor({ state: 'detached' })
  assert.equal(
    await page.locator('.message.user .bubble').getByText('Legacy echo fixture', { exact: true }).count(),
    1,
  )
  await page.locator('.composer textarea').fill('Reject fixture')
  await page.locator('.composer .send').click()
  await page.locator('.outgoing-message .bubble').getByText('Reject fixture').waitFor()
  await page.locator('.composer textarea').fill('Next draft fixture')
  releaseReject()
  await page.getByText('模拟发送失败', { exact: true }).waitFor()
  assert.equal(await page.locator('.composer textarea').inputValue(), 'Next draft fixture')
  assert.ok(await page.getByRole('button', { name: '恢复草稿' }).isDisabled())
  await page.locator('.composer textarea').fill('')
  await page.getByRole('button', { name: '恢复草稿' }).click()
  assert.equal(await page.locator('.composer textarea').inputValue(), 'Reject fixture')
  await page.locator('.outgoing-message').waitFor({ state: 'detached' })
  await page.locator('.composer textarea').fill('')

  await page.getByRole('button', { name: '详情', exact: true }).click()
  await page.getByText('Fixture goal', { exact: true }).waitFor()
  await page.getByText('Fixture child', { exact: false }).waitFor()
  await page.locator('.composer textarea').fill('Uncertain fixture')
  await page.locator('.composer .send').click()
  await page.getByText(/操作结果未知/).waitFor()
  stateFailure = 'network'
  invalidate()
  await page.locator('.sync-error-strip').waitFor()
  stateFailure = null
  invalidate()
  await page.locator('.sync-error-strip').waitFor({ state: 'detached' })
  await page.getByText(/操作结果未知/).waitFor()
  assert.equal(uncertainAttempts, 1)
  assert.equal(
    await page.evaluate(() =>
      Object.values(sessionStorage).some((v) => String(v).includes('Uncertain fixture')),
    ),
    false,
  )
  await page.reload()
  await row('New fixture session').click()
  await page.locator('.composer textarea').fill('Uncertain fixture')
  await page.locator('.composer .send').click()
  await page.waitForFunction(() => document.querySelector('.composer textarea')?.value === '')
  assert.equal(uncertainAttempts, 2)
  // Reopening a transcript lands at the latest message; a live update must respect manual history reading.
  first.turns = Array.from({ length: 24 }, (_, i) => ({
    id: `long-${i}`,
    status: 'completed',
    items: [
      {
        id: `message-${i}`,
        type: 'agentMessage',
        text: `Long fixture ${i}\n\n${'Readable paragraph. '.repeat(i % 3 === 0 ? 1200 : 120)}`,
      },
      ...Array.from({ length: i % 3 === 0 ? 45 : 2 }, (_, j) => ({
        id: `tool-${i}-${j}`,
        type: 'commandExecution',
        status: 'completed',
        text: `Fixture command ${i}-${j}`,
        output: 'fixture output',
      })),
      ...Array.from({ length: 5 }, (_, j) => ({
        id: `commentary-${i}-${j}`,
        type: 'agentMessage',
        text: `Fixture commentary ${i}-${j}\n\n${'More readable text. '.repeat(j === 3 ? 400 : 35)}`,
      })),
    ],
  }))
  invalidate()
  const transcript = page.locator('.transcript')
  const rows = page.locator('.transcript .message')
  const waitRows = (n) =>
    page.waitForFunction((count) => document.querySelectorAll('.transcript .message').length === count, n)
  const assertLatest = async () => {
    await page.waitForFunction(() => {
      const el = document.querySelector('.transcript')
      const last = el?.querySelector('.turn:last-of-type')
      if (!el || !last) return false
      const viewport = el.getBoundingClientRect(),
        end = last.getBoundingClientRect()
      return (
        el.scrollHeight - el.scrollTop - el.clientHeight < 40 &&
        end.bottom <= viewport.bottom + 2 &&
        end.bottom > viewport.top
      )
    })
    // A placeholder-height scroll position can look correct for one frame and then drift.
    await page.waitForTimeout(700)
    assert.ok(
      await transcript.evaluate((el) => {
        const last = el.querySelector('.turn:last-of-type')?.getBoundingClientRect()
        const viewport = el.getBoundingClientRect()
        return (
          last &&
          el.scrollHeight - el.scrollTop - el.clientHeight < 40 &&
          last.bottom > viewport.top &&
          last.bottom <= viewport.bottom + 2
        )
      }),
      'Latest rendered turn must remain at the bottom after layout settles',
    )
  }
  // Opening via notification/deep link loads detail before the authenticated transcript is mounted.
  nativePageLag = 1
  await page.goto(`${origin}/#thread=one`)
  await page.reload()
  await waitRows(30)
  await assertLatest()
  await assertStableLongDraft(page, '.transcript')
  await assertLatest()
  assert.equal(await rows.count(), 30, 'A long session initially renders only one page')
  assert.equal(await page.locator('.transcript .tool-item').count(), 0)
  assert.equal(
    activityCalls.length,
    1,
    'Reopening or paging text never automatically fetches execution records',
  )
  const previousRequests = transcriptCalls.length
  await page.locator('.history-more').evaluate((el) => el.click())
  await waitRows(60)
  assert.equal(
    transcriptCalls.length,
    previousRequests + 1,
    'One explicit older request appends exactly one page',
  )
  assert.equal(
    transcriptCalls.at(-1).limit,
    29,
    'A live item ahead of the stored page must not drop the buffered boundary record',
  )
  const readingAnchor = await transcript.evaluate((el) => {
    el.scrollTop = 0
    const row = el.querySelector('.message,.tool-item')
    return { text: row.textContent, offset: row.getBoundingClientRect().top - el.getBoundingClientRect().top }
  })
  await waitRows(90)
  assert.equal(transcriptCalls.length, previousRequests + 2, 'Scrolling to the top loads one additional page')
  const compensatedPosition = await transcript.evaluate((el, anchor) => {
    const row = [...el.querySelectorAll('.message,.tool-item')].find((r) => r.textContent === anchor.text)
    return row ? row.getBoundingClientRect().top - el.getBoundingClientRect().top : Infinity
  }, readingAnchor)
  assert.ok(
    Math.abs(compensatedPosition - readingAnchor.offset) < 6,
    'Prepending must preserve the reading anchor',
  )
  nativePageLag = 0
  let releaseOlder
  holdOlder = new Promise((resolve) => {
    releaseOlder = resolve
  })
  await page.locator('.history-more').evaluate((el) => el.click())
  await page.waitForFunction(() => document.querySelector('.history-more')?.disabled)
  await row('Session one').click()
  await waitRows(30)
  releaseOlder()
  await page.waitForTimeout(400)
  assert.equal(await rows.count(), 30, 'An older response from the previous opening must be ignored')
  await row('Session two').click()
  await row('Session one').click()
  await waitRows(30)
  await assertLatest()
  await transcript.evaluate((el) => (el.scrollTop = 100))
  await page.waitForFunction(() => document.querySelector('.jump-bottom'))
  // Clicking the already selected row also means reopen at latest.
  await row('Session one').click()
  await waitRows(30)
  await assertLatest()
  first.turns.at(-1).items.push({
    id: 'streaming-growth',
    type: 'agentMessage',
    text: 'Streaming growth fixture. '.repeat(1800),
  })
  invalidate()
  await page.getByText(/^Streaming growth fixture/).waitFor({ state: 'attached' })
  await assertLatest()
  await page.setViewportSize({ width: 1024, height: 680 })
  await assertLatest()
  await transcript.evaluate((el) => (el.scrollTop = 100))
  await page.waitForFunction(
    () => document.querySelector('.transcript')?.scrollTop < 120 && document.querySelector('.jump-bottom'),
  )
  await assertStableLongDraft(page, '.transcript')
  await page.waitForFunction(
    () => document.querySelector('.transcript')?.scrollTop < 120 && document.querySelector('.jump-bottom'),
  )
  first.turns.push({
    id: 'newest-fixture',
    status: 'completed',
    items: [{ id: 'newest-message', type: 'agentMessage', text: 'Newest update fixture' }],
  })
  invalidate()
  await page.getByText('Newest update fixture', { exact: true }).waitFor({ state: 'attached' })
  assert.ok(
    await transcript.evaluate((el) => el.scrollTop < 120),
    'Live refresh must not pull a reader away from history',
  )
  first.turns.push({
    id: 'burst-fixture',
    status: 'completed',
    items: Array.from({ length: 35 }, (_, i) => ({
      id: `burst-${i}`,
      type: 'agentMessage',
      text: `Burst fixture ${i}\n\n${'More text. '.repeat(20)}`,
    })),
  })
  invalidate()
  await page.getByRole('button', { name: '↓ 重新加载最新消息' }).waitFor()
  assert.equal(
    await page.getByText(/^Burst fixture 34/).count(),
    0,
    'A disjoint live window must not silently skip history',
  )
  await page.getByRole('button', { name: '↓ 重新加载最新消息' }).click()
  await waitRows(30)
  await assertLatest()
  // Load many pages: only measured, offscreen blocks may be replaced with placeholders.
  for (const count of [60, 90, 120, 150, 180, 181]) {
    await page.locator('.history-more').evaluate((el) => el.click())
    await page.waitForFunction(
      (n) => Number(document.querySelector('.transcript')?.dataset.loadedCount) === n,
      count,
    )
    if (count < 181) await page.locator('.history-more:not([disabled])').waitFor({ state: 'attached' })
  }
  await page.locator('.turn-placeholder').first().waitFor({ state: 'attached' })
  assert.ok((await rows.count()) < 100, 'Long loaded history must not render every message into the DOM')
  await assertLatest()
  const beforeVirtualSearch = transcriptCalls.length
  await page.getByRole('button', { name: '查找消息', exact: true }).click()
  await page.getByLabel('查找已加载消息').fill('Long fixture 0')
  await page
    .locator('.message-match')
    .getByText(/^Long fixture 0/)
    .waitFor()
  assert.equal(transcriptCalls.length, beforeVirtualSearch)
  await page.getByRole('button', { name: '关闭消息查找' }).click()
  await transcript.evaluate((el) => (el.scrollTop = 0))
  await page.getByText(/^Long fixture 0/).waitFor()
  await page.getByRole('button', { name: '↓ 最新消息' }).click()
  await assertLatest()
  await page.getByRole('button', { name: localSettingsLabel, exact: true }).click()
  await appearance.getByLabel('完整渲染已加载消息（辅助阅读）').check()
  await appearance.getByRole('button', { name: '保存设置' }).click()
  await waitRows(181)
  await assertLatest()
  await page.getByRole('button', { name: localSettingsLabel, exact: true }).click()
  await appearance.getByLabel('完整渲染已加载消息（辅助阅读）').uncheck()
  await appearance.getByRole('button', { name: '保存设置' }).click()
  await page.locator('.turn-placeholder').first().waitFor({ state: 'attached' })
  await assertLatest()
  await page.setViewportSize({ width: 320, height: 700 })
  if (await page.locator('.back').isVisible()) await page.locator('.back').click()
  await row('Session one').click()
  await page.locator('.composer textarea').waitFor()
  await waitRows(30)
  await assertLatest()
  const mobileStatusbar = page.getByRole('group', { name: '会话状态栏' })
  await mobileStatusbar.getByRole('button', { name: /^额度/ }).waitFor()
  async function inspectStatusLayout(bar, expectedWrap) {
    assert.ok(
      await bar.evaluate((el, wrap) => {
        const [model, quota, context, permission] = [
          '.model-control',
          '.quota-control',
          '.context-control',
          '.permission-control',
        ].map((selector) => el.querySelector(selector).getBoundingClientRect())
        const bounds = el.getBoundingClientRect()
        return (
          Math.abs(model.top - quota.top) <= 2 &&
          Math.abs(context.top - permission.top) <= 2 &&
          (wrap === null ||
            (wrap ? context.top >= model.bottom - 1 : Math.abs(context.top - model.top) <= 2)) &&
          [model, quota, context, permission].every(
            (cell) => cell.right <= bounds.right + 1 && cell.left >= bounds.left - 1,
          )
        )
      }, expectedWrap),
      'Status groups remain intact and wrap as required by available width',
    )
  }
  async function verifyFold(bar) {
    const expand = bar.getByRole('button', { name: '展开会话状态' })
    await expand.waitFor()
    const secondary = bar.locator('.status-row-secondary')
    await secondary.waitFor({ state: 'hidden' })
    const foldedHeight = (await bar.boundingBox()).height
    assert.equal(await bar.locator('.model-control').isVisible(), true)
    assert.equal(await bar.locator('.quota-control').isVisible(), true)
    assert.equal(await expand.getAttribute('aria-expanded'), 'false')
    await expand.click()
    await secondary.waitFor()
    await inspectStatusLayout(bar, true)
    await assertStatusTextAlignment(bar)
    const reset = bar.locator('.quota-reset-control')
    await reset.waitFor()
    assert.ok(
      await reset.evaluate((cell) => {
        const bounds = cell.closest('.status-strip').getBoundingClientRect()
        const r = cell.getBoundingClientRect()
        return r.left >= bounds.left && r.right <= bounds.right && cell.scrollWidth <= cell.clientWidth + 1
      }),
    )
    assert.ok((await bar.boundingBox()).height > foldedHeight)
    await bar.getByRole('button', { name: '收起会话状态' }).click()
    await secondary.waitFor({ state: 'hidden' })
    assert.ok(Math.abs((await bar.boundingBox()).height - foldedHeight) < 2)
  }
  await verifyFold(mobileStatusbar)
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-status-responsive.png' })
  await page.setViewportSize({ width: 1600, height: 800 })
  await mobileStatusbar.locator('.status-fold').waitFor({ state: 'detached' })
  await inspectStatusLayout(mobileStatusbar, false)
  await assertStatusTextAlignment(mobileStatusbar)
  await page.setViewportSize({ width: 320, height: 700 })
  await verifyFold(mobileStatusbar)
  assert.ok(
    await transcript.evaluate((el) => parseFloat(getComputedStyle(el).paddingLeft) <= 8),
    'Mobile conversation edges should leave most of the width to messages',
  )
  await assertLatest()
  // The inline fallback uses a bounded scroll region above the composer.
  // The fixture also exercises a genuine new automatic popup on mobile.
  async function chooseMobileInteractionMode(label) {
    await page.locator('.back').click()
    await page.getByRole('button', { name: '展开导航侧栏' }).click()
    await page
      .getByRole('dialog', { name: '导航侧栏' })
      .getByRole('button', { name: localSettingsLabel, exact: true })
      .click()
    const settings = page.getByRole('dialog', { name: localSettingsLabel, exact: true })
    await settings.getByLabel('待处理交互', { exact: true }).selectOption({ label })
    await settings.getByRole('button', { name: '保存设置' }).click()
  }
  await chooseMobileInteractionMode('独立交互区（默认）')
  await row('Session one').click()
  const newMobilePending = (key) => ({
    key,
    method: 'item/commandExecution/requestApproval',
    title: '命令执行审批',
    reason: 'Synthetic long context '.repeat(80),
    command: 'printf mobile-fixture',
    options: ['accept', 'acceptForSession', 'decline', 'cancel'],
    submitted: false,
  })
  function triggerMobilePending(key) {
    second.status = 'active'
    second.activeTurnId = 'mobile-interaction-fixture'
    second.flags = ['waitingOnApproval']
    second.needsAttention = true
    second.pendingCount = 1
    second.pending = [newMobilePending(key)]
    invalidate()
  }
  const dockEditor = page.getByLabel('会话消息输入')
  await dockEditor.fill('Draft before request')
  await dockEditor.focus()
  await dockEditor.press('End')
  const mobileChatBounds = await page.locator('.chat').boundingBox()
  const mobileInputBounds = await dockEditor.boundingBox()
  triggerMobilePending('mobile-popup')
  await automaticPopup.locator('.interaction-banner').getByText('命令执行审批', { exact: true }).waitFor()
  assert.equal(await page.locator('.chat-heading h2').innerText(), 'Session one')
  assert.deepEqual(
    await page.locator('.chat').boundingBox(),
    mobileChatBounds,
    'Banner must not resize or reposition the chat',
  )
  assert.deepEqual(await dockEditor.boundingBox(), mobileInputBounds, 'Banner must not move the input')
  assert.equal(await automaticPopup.locator('.request-card').isVisible(), false)
  assert.equal(
    await dockEditor.evaluate((el) => el === document.activeElement),
    true,
    'Automatic request must not steal composer focus',
  )
  await page.keyboard.type(' and after')
  assert.equal(await dockEditor.inputValue(), 'Draft before request and after')
  const dockGeometry = await page.evaluate(() => {
    const dock = document.querySelector('.local-interaction-dock').getBoundingClientRect()
    const input = document.querySelector('.composer textarea').getBoundingClientRect()
    return { below: input.top >= dock.bottom - 1, visible: input.bottom <= innerHeight + 1 }
  })
  assert.ok(dockGeometry.below && dockGeometry.visible, JSON.stringify(dockGeometry))
  await assertDockAbove(page, '.local-interaction-dock', '.composer .composer-input')
  await page.setViewportSize({ width: 1280, height: 800 })
  await assertDockAbove(page, '.local-interaction-dock', '.composer .composer-input')
  await page.setViewportSize({ width: 320, height: 700 })
  await assertDockAbove(page, '.local-interaction-dock', '.composer .composer-input')
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-mobile-dock.png' })

  await page.setViewportSize({ width: 320, height: 430 })
  assert.equal(await dockEditor.evaluate((el) => el === document.activeElement), true)
  await page.waitForFunction(() => {
    const dock = document.querySelector('.local-interaction-dock').getBoundingClientRect()
    const input = document.querySelector('.composer textarea').getBoundingClientRect()
    return input.top >= dock.bottom - 1 && input.bottom <= innerHeight + 1
  })
  await assertDockAbove(page, '.local-interaction-dock', '.composer .composer-input')
  await page.setViewportSize({ width: 320, height: 700 })
  await page.waitForFunction(() => {
    const chat = document.querySelector('.chat')?.getBoundingClientRect()
    return chat && Math.abs(chat.height - 700) <= 1
  })
  await dockEditor.press('Escape')
  assert.equal(await automaticPopup.count(), 1, 'Esc in the editor must not close the independent dock')
  const beforeMobileAnswer = answerCount
  const beforeExpandedBounds = await page.locator('.chat').boundingBox()
  await automaticPopup.getByRole('button', { name: '展开待处理交互' }).click()
  await automaticPopup.locator('.request-card').waitFor()
  await assertDockAbove(page, '.local-interaction-dock', '.composer .composer-input')
  assert.deepEqual(await page.locator('.chat').boundingBox(), beforeExpandedBounds)
  await automaticPopup.getByRole('button', { name: '收起交互面板' }).click()
  await automaticPopup.getByRole('button', { name: '展开待处理交互' }).waitFor()
  assert.equal(await dockEditor.evaluate((el) => el === document.activeElement), true)
  assert.equal(await automaticPopup.locator('.request-card').isVisible(), false)
  assert.equal(await automaticPopup.getByRole('button', { name: '同意本次', exact: true }).isEnabled(), true)
  assert.match(await automaticPopup.getByRole('button', { name: '同意本次', exact: true }).innerText(), /✅/)
  assert.match(await automaticPopup.getByRole('button', { name: '拒绝', exact: true }).innerText(), /❌/)
  await automaticPopup.getByRole('button', { name: '拒绝', exact: true }).click()
  await automaticPopup.locator('.interaction-banner').getByText('已提交，等待确认', { exact: true }).waitFor()
  assert.equal(answerCount, beforeMobileAnswer + 1)
  await dockEditor.focus()
  await dockEditor.press('End')
  resolvePending()
  await automaticPopup.waitFor({ state: 'detached' })
  assert.equal(
    await dockEditor.evaluate((el) => el === document.activeElement),
    true,
    'Automatic close must not change editor focus',
  )
  await page.keyboard.type(' still editing')
  assert.equal(await dockEditor.inputValue(), 'Draft before request and after still editing')
  await dockEditor.fill('')
  // Long file approvals also offer direct explicit acceptance without expanding.
  triggerMobilePending('mobile-banner-accept')
  Object.assign(second.pending[0], {
    method: 'item/fileChange/requestApproval',
    title: '文件修改审批',
    reason: 'Synthetic long context',
    cwd: '/fixture/project',
    command: '',
    fileChanges: 'fixture.txt',
    diff: '+ synthetic diff line\n'.repeat(150),
  })
  invalidate()
  await automaticPopup.locator('.interaction-banner').getByText('文件修改审批', { exact: true }).waitFor()
  assert.equal(await page.locator('.local-interaction-dock').getAttribute('data-tone'), 'permission')
  await automaticPopup
    .locator('.interaction-banner-context')
    .filter({ hasText: '文件：fixture.txt' })
    .waitFor()
  assert.equal(await automaticPopup.locator('.request-card').count(), 0)
  await automaticPopup.getByRole('button', { name: '展开待处理交互' }).click()
  const diff = automaticPopup.locator('.request-diff')
  await diff.waitFor()
  assert.equal(await diff.locator('pre').count(), 0)
  await diff.locator('summary').click()
  await diff.locator('pre').waitFor()
  assert.equal(await diff.locator('pre').textContent(), second.pending[0].diff)
  await dockEditor.focus()
  await automaticPopup.getByRole('button', { name: '展开待处理交互' }).waitFor()
  assert.equal(await automaticPopup.locator('.request-card').count(), 0)
  const quickBefore = answerCount
  await automaticPopup.getByRole('button', { name: '同意本次', exact: true }).click()
  await automaticPopup.locator('.interaction-banner').getByText('已提交，等待确认', { exact: true }).waitFor()
  assert.equal(answerCount, quickBefore + 1)
  assert.equal(submitted.at(-1).choice, 'accept')
  resolvePending()
  await automaticPopup.waitFor({ state: 'detached' })
  triggerMobilePending('mobile-banner-question')
  second.flags = []
  second.blockingAttention = false
  second.pending = [
    {
      key: 'mobile-banner-question',
      title: 'Codex 提问（异步）',
      method: 'agentMessage/asyncQuestion',
      reason: '',
      options: [],
      blocking: false,
      submitted: false,
      questions: [
        {
          id: 'banner-q',
          header: '确认',
          question: '是否继续测试？',
          isOther: true,
          options: [
            { label: '同意', description: '' },
            { label: '拒绝', description: '' },
          ],
        },
      ],
    },
  ]
  invalidate()
  await automaticPopup
    .locator('.interaction-banner')
    .getByText('Codex 提问（异步）', { exact: true })
    .waitFor()
  await automaticPopup.locator('.interaction-banner-context').filter({ hasText: '是否继续测试？' }).waitFor()
  assert.match(await automaticPopup.getByRole('button', { name: '同意', exact: true }).innerText(), /✅/)
  assert.match(await automaticPopup.getByRole('button', { name: '拒绝', exact: true }).innerText(), /❌/)
  assert.equal(await automaticPopup.locator('.request-card').isVisible(), false)
  const beforeQuestionChoice = answerCount
  await automaticPopup.getByRole('button', { name: '同意', exact: true }).click()
  await automaticPopup.locator('.interaction-banner').getByText('已提交，等待确认', { exact: true }).waitFor()
  assert.equal(answerCount, beforeQuestionChoice + 1)
  assert.deepEqual(submitted.at(-1), { answers: { 'banner-q': ['同意'] } })
  resolvePending()
  delete second.blockingAttention
  await automaticPopup.waitFor({ state: 'detached' })
  await chooseMobileInteractionMode('在会话内处理')
  triggerMobilePending('mobile-inline')
  await row('Session two').click()
  const inlinePanel = page.locator('.interaction-panel')
  await inlinePanel.locator('.option-list').waitFor()
  const inlineContent = inlinePanel.locator('.interaction-content')
  await inlineContent.evaluate((el) => (el.scrollTop = el.scrollHeight))
  const geometry = await inlineContent.evaluate((el) => ({
    scrollable: el.scrollHeight > el.clientHeight,
    buttonBottom: el.querySelector('.option-list .option:last-of-type').getBoundingClientRect().bottom,
    contentBottom: el.getBoundingClientRect().bottom,
    panelBottom: el.closest('.interaction-panel').getBoundingClientRect().bottom,
    composerTop: document.querySelector('.composer').getBoundingClientRect().top,
  }))
  assert.ok(
    geometry.scrollable && geometry.buttonBottom <= geometry.contentBottom + 1,
    JSON.stringify(geometry),
  )
  assert.ok(
    geometry.panelBottom <= geometry.composerTop + 1,
    'The composer must never obscure the interaction',
  )
  resolvePending()
  await inlinePanel.waitFor({ state: 'detached' })
  await page.locator('.back').click()
  await row('Session one').click()
  await waitRows(30)
  await assertLatest()
  await transcript.evaluate((el) => (el.scrollTop = 0))
  await waitRows(60)
  await page.locator('.back').click()
  await row('Session one').click()
  await waitRows(30)
  await assertLatest()
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true)
  // Mobile WebKit zooms focused inputs smaller than 16 CSS px.
  const mobileInput = page.getByLabel('会话消息输入')
  assert.ok(await mobileInput.evaluate((el) => parseFloat(getComputedStyle(el).fontSize) >= 16))
  assert.ok(
    await page.evaluate(() => {
      const viewport = document.querySelector('meta[name="viewport"]')?.content ?? ''
      return !/user-scalable\s*=\s*no|maximum-scale\s*=\s*1(?:\.0)?(?:,|$)/i.test(viewport)
    }),
    'User-controlled zoom must remain available',
  )
  async function assertComposerInVisualViewport() {
    await page.waitForFunction(() => {
      const viewport = window.visualViewport
      const top = viewport?.offsetTop ?? 0
      const bottom = top + (viewport?.height ?? window.innerHeight)
      const workspace = document.querySelector('.workspace')?.getBoundingClientRect()
      const input = document.querySelector('.composer textarea')?.getBoundingClientRect()
      const tools = document.querySelector('.composer-bottom')?.getBoundingClientRect()
      const history = document.querySelector('.input-history-buttons')?.getBoundingClientRect()
      return (
        workspace &&
        input &&
        tools &&
        history &&
        history.top >= top - 2 &&
        history.bottom <= bottom + 2 &&
        history.left >= input.right - 1 &&
        Math.abs(workspace.top - top) <= 2 &&
        Math.abs(workspace.bottom - bottom) <= 2 &&
        input.top >= top - 2 &&
        input.bottom <= bottom + 2 &&
        tools.top >= top - 2 &&
        tools.bottom <= bottom + 2
      )
    })
  }
  // Chromium-style layout resize: the empty editor must already be visible
  // before the first input event, not only after the draft auto-resizes.
  await mobileInput.focus()
  await page.setViewportSize({ width: 320, height: 430 })
  await assertComposerInVisualViewport()
  assert.equal(await mobileInput.inputValue(), '')
  await assertStableLongDraft(page, '.transcript')
  await assertComposerInVisualViewport()
  await mobileInput.fill('Mobile input focus fixture')
  await assertComposerInVisualViewport()
  await assertLatest()
  await assertComposerToolbar()
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-compact-composer.png' })
  await auditAccessibility('mobile compact')
  await mobileInput.fill('')
  await mobileInput.blur()
  await page.setViewportSize({ width: 320, height: 700 })
  await assertComposerInVisualViewport()
  // Safari/modern mobile Chrome can keep layout height unchanged while
  // reducing and panning only the visual viewport during keyboard focus.
  async function simulateVisualViewport(height, offsetTop, scale = 1, event = 'resize') {
    await page.evaluate(
      ({ height, offsetTop, scale, event }) => {
        const viewport = window.visualViewport
        if (!viewport) throw new Error('VisualViewport fixture unavailable')
        if (!window.__fixtureViewportDescriptors) {
          window.__fixtureViewportDescriptors = Object.fromEntries(
            ['height', 'offsetTop', 'scale'].map((key) => [
              key,
              Object.getOwnPropertyDescriptor(viewport, key),
            ]),
          )
        }
        for (const [key, value] of Object.entries({ height, offsetTop, scale })) {
          Object.defineProperty(viewport, key, { configurable: true, value })
        }
        if (event) viewport.dispatchEvent(new Event(event))
      },
      { height, offsetTop, scale, event },
    )
  }
  async function restoreVisualViewport() {
    await page.evaluate(() => {
      const viewport = window.visualViewport
      for (const [key, descriptor] of Object.entries(window.__fixtureViewportDescriptors ?? {})) {
        if (descriptor) Object.defineProperty(viewport, key, descriptor)
        else delete viewport[key]
      }
      delete window.__fixtureViewportDescriptors
      viewport.dispatchEvent(new Event('resize'))
      viewport.dispatchEvent(new Event('scroll'))
    })
  }
  await mobileInput.focus()
  await simulateVisualViewport(300, 380)
  await assertComposerInVisualViewport()
  assert.equal(await mobileInput.inputValue(), '')
  // Panning can emit scroll without a resize; this must update the shell too.
  await simulateVisualViewport(300, 350, 1, 'scroll')
  await assertComposerInVisualViewport()
  await assertLatest()
  // A late keyboard metric can appear after focus with no immediate event.
  await mobileInput.blur()
  await mobileInput.focus()
  await simulateVisualViewport(300, 375, 1, null)
  await assertComposerInVisualViewport()
  assert.equal(await mobileInput.inputValue(), '')
  await mobileInput.fill('Long draft '.repeat(100))
  await assertComposerInVisualViewport()
  await mobileInput.fill('')
  await mobileInput.blur()
  await restoreVisualViewport()
  await assertComposerInVisualViewport()
  // Deliberate pinch scaling must not be treated as a keyboard resize.
  await simulateVisualViewport(400, 80, 1.5)
  await page.waitForFunction(
    () =>
      !document.documentElement.classList.contains('rc-mobile-viewport') &&
      !document.documentElement.style.getPropertyValue('--app-height'),
  )
  await restoreVisualViewport()
  await assertComposerInVisualViewport()
  await assertLatest()
  // The teleported prompt picker stays compact and its text field must
  // also avoid automatic mobile browser zoom.
  await promptToggle.click()
  await picker.waitFor()
  assert.ok(await picker.evaluate((el) => el.getBoundingClientRect().width <= window.innerWidth))
  await addPrompt.click()
  assert.ok(await promptEditor.evaluate((el) => parseFloat(getComputedStyle(el).fontSize) >= 16))
  await promptEditor.fill('Mobile reusable prompt')
  await picker.getByRole('button', { name: '添加', exact: true }).click()
  await picker.getByRole('button', { name: 'Mobile reusable prompt', exact: true }).click()
  await picker.waitFor({ state: 'detached' })
  await page.waitForFunction(() => document.querySelectorAll('.outgoing-message').length === 0)
  assert.equal(await mobileInput.inputValue(), '')
  assert.equal(templateSends.at(-1).text, 'Mobile reusable prompt')
  const keyboardSendCount = templateSends.length
  await mobileInput.fill('Mobile keyboard send fixture')
  await mobileInput.focus()
  await mobileInput.evaluate((el) => {
    el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
    el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }))
    el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true }))
    el.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Enter', isComposing: true, bubbles: true, cancelable: true }),
    )
    el.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Enter', keyCode: 229, bubbles: true, cancelable: true }),
    )
  })
  assert.equal(await mobileInput.evaluate((el) => el === document.activeElement), true)
  assert.equal(templateSends.length, keyboardSendCount)
  await mobileInput.press('End')
  await mobileInput.press('Shift+Enter')
  assert.ok((await mobileInput.inputValue()).includes('\n'))
  assert.equal(await mobileInput.evaluate((el) => el === document.activeElement), true)
  await mobileInput.fill('Mobile keyboard send fixture')
  await mobileInput.press('Enter')
  await page.waitForFunction(() => document.activeElement !== document.querySelector('.composer textarea'))
  await page.waitForFunction(() => document.querySelectorAll('.outgoing-message').length === 0)
  assert.equal(templateSends.length, keyboardSendCount + 1)
  assert.equal(templateSends.at(-1).text, 'Mobile keyboard send fixture')
  assert.equal(await mobileInput.inputValue(), '')
  await mobileInput.fill('')
  await mobileInput.blur()
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true)
  await page.locator('.back').click()
  await page.getByRole('button', { name: '搜索会话', exact: true }).click()
  for (const control of [
    page.getByRole('textbox', { name: '搜索会话' }),
    page.getByLabel(localOnly ? '筛选类型' : '按状态筛选', { exact: true }),
    page.getByLabel(localOnly ? '筛选值' : '按工作目录筛选', { exact: true }),
  ]) {
    assert.ok(await control.evaluate((el) => parseFloat(getComputedStyle(el).fontSize) >= 16))
  }
  await page.getByRole('button', { name: '关闭会话搜索', exact: true }).click()
  const primaryMobileNav = page.getByRole('navigation', { name: localOnly ? '会话列表视图' : '移动端导航' })
  await primaryMobileNav.waitFor()
  assert.equal(
    await primaryMobileNav.getByRole('button').count(),
    3,
    'Secondary tools are in the mobile drawer, not repeated in bottom navigation',
  )
  const mobileRail = page.getByRole('dialog', { name: '导航侧栏' })
  const railTrigger = page.getByRole('button', { name: '展开导航侧栏' })
  await railTrigger.click()
  await mobileRail.getByText(localSettingsLabel, { exact: true }).waitFor()
  if (localOnly) {
    const logo = mobileRail.locator('button.rail-toggle')
    assert.equal(await logo.evaluate((node) => node === document.activeElement), true)
    await logo.click()
    await mobileRail.waitFor({ state: 'hidden' })
    assert.equal(await railTrigger.evaluate((node) => node === document.activeElement), true)
    await railTrigger.click()
    await mobileRail.getByText(localSettingsLabel, { exact: true }).waitFor()
  }
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-mobile-rail.png' })
  await auditAccessibility('mobile expanded rail')
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true)
  await page.keyboard.press('Escape')
  await mobileRail.waitFor({ state: 'hidden' })
  assert.equal(await railTrigger.evaluate((el) => document.activeElement === el), true)
  await railTrigger.click()
  await mobileRail.getByRole('button', { name: '会话列表', exact: true }).click()
  await mobileRail.waitFor({ state: 'hidden' })
  assert.equal(await page.locator('.list-header .account-trigger').count(), localOnly ? 1 : 0)
  assert.equal(await page.locator('.account-trigger').count(), 1)
  assert.equal(await page.getByRole('button', { name: '用户账户菜单' }).count(), localOnly ? 1 : 0)
  if (localOnly) {
    assert.ok(
      await page.locator('.list-header').evaluate((el) => {
        const rect = el.getBoundingClientRect()
        const account = el.querySelector('.account-trigger').getBoundingClientRect()
        return (
          account.right > rect.right - 25 &&
          el.querySelector('.mobile-rail-trigger').getBoundingClientRect().right < account.left
        )
      }),
    )
    await accountTrigger.click()
  } else {
    await railTrigger.click()
    await mobileRail.getByRole('button', { name: '用户账户菜单' }).click()
  }
  const mobileAccountMenu = page.getByRole('menu', { name: '用户账户菜单' })
  assert.ok(
    await mobileAccountMenu.evaluate((el) => {
      const r = el.getBoundingClientRect()
      return r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight
    }),
  )
  await mobileAccountMenu.getByRole('menuitem', { name: '用户资料' }).click()
  const mobileProfile = page.getByRole('dialog', { name: '用户资料' })
  await mobileProfile.waitFor()
  assert.equal(await mobileProfile.getByRole('button', { name: '修改密码' }).count(), 0)
  await mobileProfile.getByRole('button', { name: '关闭用户资料' }).click()
  await mobileRail.waitFor({ state: 'hidden' })
  assert.equal(
    await (localOnly ? accountTrigger : railTrigger).evaluate((el) => el === document.activeElement),
    true,
  )
  // The legacy Local workspace uses the same click-only quick row and scoped tag storage.
  const quickEntry = page.locator('[data-thread-id="two"]')
  const quickActions = quickEntry.locator('.row-quick-actions')
  const quickToggle = quickEntry.locator('.row-more')
  const quickStatus = statusFilter
  await quickStatus.selectOption('all')
  await quickToggle.click()
  const todoSync = page.waitForResponse(
    (response) =>
      response.request().method() === 'PATCH' &&
      new URL(response.url()).pathname === '/api/v1/preferences' &&
      response.request().postDataJSON()?.data?.tagAssignments?.two?.includes('rc-system-todo-v1'),
  )
  await quickActions.getByRole('button', { name: '待办', exact: true }).click()
  await quickEntry.locator('.session-mark.todo').waitFor()
  await todoSync
  assert.ok(remotePrefs.tagAssignments.two.includes('rc-system-todo-v1'))
  await quickStatus.selectOption('todo')
  await quickEntry.waitFor()
  await quickStatus.selectOption('all')
  await quickToggle.click()
  await quickActions.getByRole('button', { name: '隐藏', exact: true }).click()
  await quickEntry.waitFor({ state: 'detached' })
  await quickStatus.selectOption('hidden')
  await quickEntry.locator('.session-mark.hidden').waitFor()
  await quickToggle.click()
  await quickActions.getByRole('button', { name: '取消隐藏', exact: true }).click()
  await quickEntry.waitFor({ state: 'detached' })
  await quickStatus.selectOption('all')
  await quickEntry.waitFor()
  await quickToggle.click()
  await quickActions.getByRole('button', { name: '取消待办', exact: true }).click()
  await quickEntry.locator('.session-mark.todo').waitFor({ state: 'detached' })

  if (engine === 'chromium' && process.env.CODEX_RC_PERF === '1') {
    while (threads.length < 50) {
      const i = threads.length
      threads.push({
        ...meta('perf-' + i, 'Performance fixture ' + i, null),
        turns: [],
        pending: [],
        historyCursor: null,
      })
    }
    await page.setViewportSize({ width: 390, height: 800 })
    const client = await page.context().newCDPSession(page)
    await client.send('Network.enable')
    await client.send('Network.emulateNetworkConditions', {
      offline: false,
      latency: 150,
      downloadThroughput: 62500,
      uploadThroughput: 16000,
    })
    await client.send('Emulation.setCPUThrottlingRate', { rate: 4 })
    const start = performance.now()
    await page.reload()
    await row('Session one').waitFor({ timeout: 60000 })
    const listMs = Math.round(performance.now() - start)
    const chatStart = performance.now()
    await row('Session one').click()
    await page.locator('.message.agent .bubble').last().waitFor({ timeout: 60000 })
    console.log(
      'PERF-SYNTHETIC',
      JSON.stringify({
        sessions: threads.length,
        listMs,
        chatMs: Math.round(performance.now() - chatStart),
        throttle: '500/128 kbit/s,150ms,4x CPU; mocked API responses',
      }),
    )
    await client.detach()
  }
  await page.setViewportSize({ width: 1280, height: 800 })
  await tab('全部').click()
  const catalogSearch = await openListSearch()
  await catalogSearch.fill('Saved session beta')
  await row('Saved session beta').waitFor()
  const oldCatalogCalls = catalogCalls.length
  savedTwo.title = 'Renamed cold fixture'
  catalogRevision++
  invalidate()
  await row('Saved session beta').waitFor({ state: 'detached' })
  await page.waitForFunction(() => !document.querySelector('[data-thread-id="saved-two"]'))
  assert.ok(catalogCalls.length >= oldCatalogCalls)
  await catalogSearch.fill('Renamed cold fixture')
  await row('Renamed cold fixture').waitFor()
  await catalogSearch.fill('')
  // Isolated fixture-only batch lifecycle. No real session or command is contacted.
  await page.setViewportSize({ width: 1280, height: 800 })
  await tab('全部').click()
  const batchThread = (id, title, active = false) => ({
    ...meta(id, title, null),
    turns: [],
    pending: [],
    historyCursor: null,
    ...(active
      ? { status: 'active', activeTurnId: 'batch-turn', needsAttention: true, pendingCount: 1 }
      : {}),
  })
  threads.push(
    batchThread('batch-alpha', 'Batch fixture alpha'),
    batchThread('batch-beta', 'Batch fixture beta'),
    batchThread('batch-reject', 'Batch fixture reject'),
    batchThread('batch-active', 'Batch fixture active', true),
  )
  catalogRevision++
  invalidate()
  await row('Batch fixture alpha').waitFor()
  if (await allTab.isVisible()) await allTab.click()

  await page.getByRole('button', { name: '批量管理', exact: true }).click()
  const batch = page.locator('.session-library')
  await batch.getByLabel('批量操作').selectOption('archive')
  assert.equal(await page.getByLabel('选择会话 Batch fixture active', { exact: true }).isEnabled(), false)
  for (const name of ['Batch fixture alpha', 'Batch fixture beta', 'Batch fixture reject'])
    await page.getByLabel('选择会话 ' + name, { exact: true }).check()
  await batch.getByRole('button', { name: '确认归档 3 个会话', exact: true }).click()
  await batch.getByText('已确认 2 / 3 项', { exact: true }).waitFor()
  await batch.getByText('Batch fixture reject · 未执行', { exact: true }).waitFor()
  assert.equal(batchCalls.filter((c) => c.action === 'archive').length, 3)
  assert.ok(!batchCalls.some((c) => c.id === 'batch-active'))
  await page.getByRole('button', { name: '关闭批量管理' }).click()
  await row('Batch fixture alpha').waitFor({ state: 'detached' })
  await row('Batch fixture beta').waitFor({ state: 'detached' })
  await tab('归档').click()
  await page.locator('.saved-entry').filter({ hasText: 'Batch fixture alpha' }).waitFor()
  await page.getByRole('button', { name: '批量管理', exact: true }).click()
  assert.equal(await batch.getByLabel('批量操作').inputValue(), 'delete')
  assert.equal(await page.locator('.batch-row-check input:checked').count(), 0)
  assert.equal(await batch.getByRole('button', { name: '确认删除 0 个会话', exact: true }).isEnabled(), false)
  await page.getByLabel('选择会话 Batch fixture alpha', { exact: true }).check()
  await page.getByLabel('选择会话 Batch fixture beta', { exact: true }).check()
  const batchDelete = batch.getByRole('button', { name: '确认删除 2 个会话', exact: true })
  assert.equal(await batch.getByPlaceholder('删除').count(), 0)
  assert.equal(batchCalls.filter((c) => c.action === 'delete').length, 0)
  assert.equal(await batchDelete.isEnabled(), true)
  await batchDelete.click()
  await batch.getByText('已确认 2 / 2 项', { exact: true }).waitFor()
  assert.equal(batchCalls.filter((c) => c.action === 'delete').length, 2)
  await page.getByRole('button', { name: '关闭批量管理' }).click()
  await page.locator('.saved-entry').filter({ hasText: 'Batch fixture alpha' }).waitFor({ state: 'detached' })
  // Unknown outcome stops remaining writes, even though each uses a separate operation ID.
  archived.push(
    { ...batchThread('batch-unknown', 'Batch uncertain A'), status: 'notLoaded' },
    { ...batchThread('batch-skipped', 'Batch uncertain B'), status: 'notLoaded' },
  )
  // Explicit title order makes the unknown result the first selected operation.
  catalogRevision++
  invalidate()
  await page.locator('.saved-entry').filter({ hasText: 'Batch uncertain A' }).waitFor()
  await timeSort.selectOption('title-asc')
  await page.getByRole('button', { name: '批量管理', exact: true }).click()
  await batch.getByLabel('批量操作').selectOption('delete')
  await page.getByLabel('选择会话 Batch uncertain A', { exact: true }).check()
  await page.getByLabel('选择会话 Batch uncertain B', { exact: true }).check()
  await batch.getByRole('button', { name: '确认删除 2 个会话', exact: true }).click()
  await batch.getByText('Batch uncertain A · 结果未知', { exact: true }).waitFor()
  await batch.getByText('Batch uncertain B · 已跳过', { exact: true }).waitFor()
  assert.ok(!batchCalls.some((c) => c.id === 'batch-skipped'))
  await page.getByRole('button', { name: '关闭批量管理' }).click()
  await timeSort.selectOption('recent')
  await tab('全部').click()
  await tab('全部').click()
  await row('Session one').click()
  await page.locator('.composer textarea').waitFor()
  const expiryPath = localOnly ? '**/api/v1/threads/one/models' : '**/api/v1/threads/one/queue'
  await page.route(expiryPath, (route) =>
    route.fulfill({ status: 401, json: { detail: '登录已过期', code: 'HTTP_401', requestId: 'fixture' } }),
  )
  if (localOnly) await page.locator('.session-statusbar .model-control').click()
  else await page.getByRole('button', { name: '队列', exact: true }).click()
  await page.getByRole('button', { name: '进入工作台' }).waitFor()
  assert.equal(await page.locator('.workspace').count(), 0)
  fixtureAuthMode = 'password'
  fixtureAuthenticated = false
  fixtureMustChange = true
  await page.reload()
  if (localOnly) {
    await page.getByLabel('用户名', { exact: true }).fill('stale-fixture-user')
    await page.getByLabel('密码', { exact: true }).fill('stale-fixture-password')
    await page.getByLabel('用户名', { exact: true }).evaluate((field) => (field.value = 'fixture-admin'))
    await page
      .getByLabel('密码', { exact: true })
      .evaluate((field) => (field.value = 'synthetic-fixture-password'))
  } else {
    await page.getByLabel('用户名', { exact: true }).fill('fixture-admin')
    await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture-password')
  }
  assert.equal(await page.getByRole('button', { name: '使用设备配对码' }).count(), 0)
  await page.getByRole('button', { name: '进入工作台' }).click()
  await page.getByRole('heading', { name: '设置新密码' }).waitFor()
  assert.equal(await page.locator('.workspace').count(), 0)
  await page.getByLabel('当前密码', { exact: true }).fill('synthetic-fixture-password')
  await page.getByLabel('新密码', { exact: true }).fill('synthetic-fixture-replacement')
  await page.getByLabel('确认新密码', { exact: true }).fill('synthetic-fixture-replacement')
  await page.getByRole('button', { name: '修改密码', exact: true }).click()
  await page.locator('.workspace').waitFor()
  await page.getByRole('button', { name: '用户账户菜单' }).click()
  await page.getByRole('menuitem', { name: '用户资料' }).click()
  const localProfile = page.getByRole('dialog', { name: '用户资料' })
  await localProfile.locator('dd').filter({ hasText: 'fixture-admin' }).waitFor()
  await localProfile.locator('dd').filter({ hasText: '所有者' }).waitFor()
  await localProfile.getByRole('button', { name: '修改密码' }).click()
  await page.getByRole('dialog', { name: '修改密码' }).getByRole('button', { name: '取消' }).click()
  await page.getByRole('button', { name: '设备', exact: true }).click()
  await page.getByRole('dialog', { name: '设备授权' }).waitFor()
  assert.equal(await page.getByRole('button', { name: '生成一次性配对码' }).count(), 0)
  await page.getByRole('dialog', { name: '设备授权' }).getByRole('button', { name: '修改密码' }).click()
  await page.getByRole('dialog', { name: '修改密码' }).getByRole('button', { name: '取消' }).click()
  assert.equal(await page.getByRole('dialog', { name: '修改密码' }).count(), 0)
  // SSH-only transport mode initializes its browser device automatically,
  // without a password, one-time code, or uploaded key. The real kernel
  // boundary is tested separately by the Linux Unix/TLS integration test.
  fixtureAuthMode = 'ssh'
  fixtureAuthenticated = false
  await page.reload()
  await page.locator('.workspace').waitFor()
  assert.equal(sshInitializations, 1)
  assert.equal(await page.locator('.login-card').count(), 0)
  await page.getByRole('button', { name: '设备', exact: true }).click()
  const sshDevices = page.getByRole('dialog', { name: '设备授权' })
  await sshDevices.getByText('SSH · Linux fixture (UID 1000)', { exact: true }).waitFor()
  assert.equal(await sshDevices.getByRole('button', { name: '生成一次性配对码' }).count(), 0)
  await sshDevices.getByTitle('关闭').click()
  await page.getByRole('button', { name: '用户账户菜单' }).click()
  await page.getByRole('menuitem', { name: '退出登录' }).click()
  await page.getByRole('button', { name: '重新连接工作台' }).waitFor()
  assert.equal(await page.locator('.login-card input[type=password]').count(), 0)
  assert.equal(await page.getByRole('button', { name: '使用设备配对码' }).count(), 0)
  await page.getByRole('button', { name: '重新连接工作台' }).click()
  await page.locator('.workspace').waitFor()
  assert.equal(sshInitializations, 2)
  if (!process.env.CODEX_RC_LEGACY_DIST) {
    // The same browser and native thread IDs are reused by a different verified identity.
    fixtureDevice = 'fixture-device-b'
    preferenceScope = 'fixture-account-b'
    prefRevision = 0
    remotePrefs = { pins: [], tags: [], tagAssignments: {}, manualOrder: [], seen: {} }
    await page.evaluate(() => {
      localStorage.setItem('codex-rc.ui.v1', JSON.stringify({ pins: ['two'], seen: { privateThread: null } }))
      localStorage.setItem('codex-rc.pref-scope.v1', 'fixture-account-a')
    })
    await page.reload()
    await page.locator('.workspace').waitFor()
    const nextKey = 'codex-rc.ui.v2:"fixture-device-b":' + JSON.stringify(['account', preferenceScope])
    await page.waitForFunction((key) => localStorage.getItem(key), nextKey)
    assert.equal(
      await page.evaluate((key) => JSON.parse(localStorage.getItem(key)).seen.privateThread, nextKey),
      undefined,
    )
    assert.deepEqual(remotePrefs.pins, [])
    assert.deepEqual(remotePrefs.tags, [])
    assert.equal(
      await page.evaluate(() => localStorage.getItem('codex-rc.pref-scope.v1')),
      'fixture-account-a',
    )
    await page.getByRole('button', { name: '用户账户菜单' }).click()
    await page.getByRole('menuitem', { name: '用户资料' }).click()
    page.once('dialog', (d) => d.accept())
    await localProfile.getByRole('button', { name: '清除本设备界面数据' }).click()
    await localProfile.getByRole('status').waitFor()
    assert.equal(await page.evaluate((key) => localStorage.getItem(key), nextKey), null)
    assert.equal(
      await page.evaluate(() =>
        Object.keys(localStorage).some((key) => key.startsWith('codex-rc.ui.v2:"fixture-device":')),
      ),
      true,
    )
    await localProfile.getByRole('button', { name: '关闭用户资料', exact: true }).click()
  }
  if (localOnly) {
    assert.equal(queueReads, 0)
    assert.equal(queueWrites, 0)
    await page.setViewportSize({ width: 390, height: 800 })
    const back = page.getByTitle('返回会话列表', { exact: true })
    if (await back.isVisible()) await back.click()
    await row('Session two').click()
    await page.getByRole('heading', { name: 'Session two', exact: true }).waitFor()
    await page.reload()
    await page.locator('.workspace.mobile-chat').waitFor()
    await page.getByRole('heading', { name: 'Session two', exact: true }).waitFor()
    await back.click()
    await page.reload()
    await row('Session two').waitFor()
    assert.equal(await page.locator('.workspace.mobile-chat').count(), 0)
  } else await archivedCentral(auditAccessibility, assertCompactMore, inspectStatusLayout, verifyFold)
  await publicShell()
} finally {
  await browser?.close()
  await new Promise((r) => server.close(r))
}

async function archivedCentral(auditAccessibility, assertCompactMore, inspectStatusLayout, verifyFold) {
  // M1 independent central Web account flow; no Codex or SSH target is contacted.
  const centralPage = await browser.newPage({
    serviceWorkers: 'block',
    viewport: { width: 1024, height: 768 },
  })
  let centralUser = null
  let centralMustChange = true
  let centralFailure = false
  let centralSelfService = false
  const centralCalls = []
  const peers = ['west', 'east']
  const peerAttached = new Set(),
    peerOperations = { west: [], east: [] },
    peerMessages = { west: [], east: [] }
  const peerTurns = { west: null, east: null }
  const peerStarted = { west: null, east: null }
  const peerPending = { west: [], east: [] }
  const interactionOperations = new Map()
  const centralWrites = []
  const centralLifecycleWrites = []
  const centralAuxWrites = []
  const peerQueue = { west: [], east: [] }
  const peerQueueVersion = { west: 1, east: 1 }
  const peerCreatedMessages = { west: [], east: [] }
  const peerCreated = { west: null, east: null }
  const peerArchived = { west: false, east: false }
  const peerPrefs = Object.fromEntries(
    peers.map((name, index) => [
      name,
      {
        targetId: name,
        epoch: name,
        scope: String(index + 1).repeat(64),
        revision: 0,
        writable: true,
        data: { pins: [], hidden: [], manualOrder: [], seen: {} },
      },
    ]),
  )
  const centralBatchWrites = []
  const peerSharedDeleted = { west: false, east: false }
  let allowCentralHistoryTargets = false

  let centralSocket
  let centralVersion = 1,
    chatVersion = 1,
    olderAttention = false,
    westUnavailable = false
  let centralPageReads = 0
  const sendCentralSnapshot = () =>
    centralSocket?.send(
      JSON.stringify({
        type: 'targets.changed',
        targets: Object.fromEntries(
          peers.map((name) => [
            name,
            { epoch: name, revision: centralVersion, preferencesRevision: peerPrefs[name].revision },
          ]),
        ),
      }),
    )
  const invalidateCentral = () => {
    centralVersion++
    sendCentralSnapshot()
  }
  const summary = (name) => ({
    id: 'shared',
    title: '共享 ID 会话',
    updatedAt: 10,
    lastInputAt: null,
    recencyAt: name === 'west' ? 5 : 10,
    flags: [],
    cwd: '/fixture',
    status: peerAttached.has(name) ? (peerTurns[name] ? 'active' : 'idle') : 'notLoaded',
    activeTurnId: peerTurns[name],
    activeTurnStartedAt: peerStarted[name],
    source: 'cli',
    attached: peerAttached.has(name),
    canSend: peerAttached.has(name),
    attachNote: '',
    pendingCount: peerPending[name].length,
    pendingKeys: peerAttached.has(name)
      ? peerPending[name].filter((p) => !p.submitted).map((p) => p.key)
      : [],
    needsAttention: peerPending[name].length > 0,
    blockingAttention: peerPending[name].some((item) => item.blocking !== false),
    model: 'fixture-model',
    label: name,
  })
  await centralPage.routeWebSocket('**/api/v2/events', (ws) => {
    centralSocket = ws
    sendCentralSnapshot()
  })
  let proposal = null
  let targetConnection = 'offline'
  let savedSshPassword = null
  const savedSshRevision = '12345678-1234-4321-9876-123456789abc'
  let remoteAttempts = 0
  let needsConfirmation = false
  const centralUsers = [
    { id: 'admin-fixture', username: 'fixture-admin', platformRole: 'admin', enabled: true, createdAt: 1 },
    { id: 'member-fixture', username: 'fixture-member', platformRole: 'user', enabled: true, createdAt: 1 },
  ]
  const centralPrompts = new Map()
  await centralPage.route('**/api/**', async (route) => {
    const req = route.request(),
      path = new URL(req.url()).pathname
    centralCalls.push(path)
    let data
    if (centralFailure && path === '/api/v2/auth/session') {
      await route.abort('failed')
      return
    }
    if (path === '/api/v2/prompts' && centralUser) {
      const prior = centralPrompts.get(centralUser.id) ?? { revision: 0, items: [] }
      if (req.method() === 'PUT') {
        const body = req.postDataJSON()
        assert.equal(body.revision, prior.revision)
        data = { revision: prior.revision + 1, items: body.items }
        centralPrompts.set(centralUser.id, data)
      } else data = prior
    } else if (path === '/api/deployment') data = { mode: 'central', apiVersion: 2, stage: 'M4' }
    else if (path === '/api/v2/auth/session')
      data = centralUser
        ? {
            authenticated: true,
            user: centralUser,
            mustChangePassword: centralMustChange && centralUser.platformRole === 'admin',
            needsConfirmation,
            workspace: { id: 'workspace-' + centralUser.id, label: '个人工作区' },
            deviceId: 'device-' + centralUser.id,
          }
        : { authenticated: false }
    else if (path === '/api/v2/auth/login') {
      const body = req.postDataJSON()
      assert.equal(body.password, 'synthetic-central-fixture')
      centralUser = centralUsers.find((u) => u.username === body.username)
      data = { authenticated: !!centralUser }
    } else if (path === '/api/v2/auth/password' && centralUser) {
      assert.deepEqual(req.postDataJSON(), {
        currentPassword: 'synthetic-central-fixture',
        newPassword: 'synthetic-central-replacement',
        remember: true,
      })
      centralMustChange = false
      data = { authenticated: true }
    } else if (path === '/api/v2/auth/confirm' && centralUser) {
      assert.equal(req.postDataJSON().password, 'synthetic-central-fixture')
      needsConfirmation = false
      data = { accepted: true }
    } else if (path === '/api/v2/auth/logout') {
      centralUser = null
      data = { authenticated: false }
    } else if (path === '/api/v2/push' && centralUser)
      data = { available: false, publicKey: null, subscribed: false, paused: false, mutedThreads: [] }
    else if (path === '/api/v2/targets' && centralUser && allowCentralHistoryTargets)
      data = {
        items: peers.map((name) => ({
          id: name,
          label: name,
          kind: 'ssh',
          status: 'unconfigured',
          role: 'owner',
          manageable: true,
        })),
      }
    else if (path === '/api/v2/targets' && centralUser)
      data = {
        items:
          centralUser.platformRole === 'user'
            ? [
                {
                  id: 'fixture-target',
                  label: 'Member environment',
                  connectionState: targetConnection,
                  kind: 'ssh',
                  status: 'unconfigured',
                  role: 'owner',
                  manageable: true,
                },
              ]
            : [],
      }
    else if (path === '/api/v2/threads' && centralUser) {
      data = {
        items: peers.map((name) => ({
          targetId: name,
          label: name,
          available: true,
          page: {
            epoch: name,
            targetId: name,
            loadedComplete: true,
            loadedIds: [
              'shared',
              ...(peerCreated[name] && !peerArchived[name] ? [peerCreated[name].id] : []),
            ],
            threads: [
              ...(new URL(req.url()).searchParams.get('archived') === 'true' || peerSharedDeleted[name]
                ? []
                : [{ ...summary(name), updatedAt: name === 'west' ? 10 + centralVersion * 100 : 10 }]),
              ...(peerCreated[name] &&
              peerArchived[name] === (new URL(req.url()).searchParams.get('archived') === 'true')
                ? [peerCreated[name]]
                : []),
            ],
            nextCursor: name === 'west' ? 'older-catalog' : null,
          },
        })),
      }
    } else if (peers.some((name) => path.startsWith('/api/v2/targets/' + name + '/')) && centralUser) {
      const name = path.split('/')[4]
      const older = new URL(req.url()).searchParams.has('cursor')
      const thread = path.split('/')[6]
      if (path.endsWith('/status')) {
        data = {
          targetId: name,
          state: 'online',
          operationId: null,
          lastVerifiedAt: 1,
          errorCode: null,
          binding: {
            id: 'binding-' + name,
            label: name,
            targetId: name,
            address: '192.0.2.10',
            linuxUser: 'fixture',
            port: 22,
            hostFingerprint: 'SHA256:fixture',
            socketPath: '/fixture/' + name + ' socket.sock',
          },
        }
      } else if (path.endsWith('/preferences')) {
        if (req.method() === 'PATCH') {
          const body = req.postDataJSON()
          assert.equal(body.connectionEpoch, name)
          assert.equal(body.scope, peerPrefs[name].scope)
          assert.equal(body.revision, peerPrefs[name].revision)
          peerPrefs[name].data = body.data
          peerPrefs[name].revision++
          invalidateCentral()
        }
        data = peerPrefs[name]
      } else if (path.endsWith('/batch') && req.method() === 'POST') {
        const body = req.postDataJSON()
        assert.equal(body.connectionEpoch, name)
        assert.equal(body.confirmed, true)
        centralBatchWrites.push({ target: name, ...body })
        const items = body.items.map((item) => {
          peerOperations[name].unshift({
            targetId: name,
            threadId: item.threadId,
            operationId: item.operationId,
            action: body.action,
            state: 'confirmed',
            updatedAt: Date.now() / 1000,
            reviewed: false,
          })
          if (item.threadId === 'shared') peerSharedDeleted[name] = true
          return { threadId: item.threadId, operationId: item.operationId, state: 'confirmed' }
        })
        data = { targetId: name, epoch: name, items }
        invalidateCentral()
      } else if (path.endsWith('/operation-history')) {
        const state = new URL(req.url()).searchParams.get('state')
        data = { items: peerOperations[name].filter((op) => !state || op.state === state), nextCursor: null }
      } else if (path.endsWith('/scan') && req.method() === 'POST') {
        data = { targetId: name, epoch: name, total: 1, added: 0, removed: 0, unreadable: 0 }
      } else if (path.endsWith('/history-search') && req.method() === 'POST') {
        const body = req.postDataJSON()
        assert.equal(body.archived, false)
        data = {
          matches: [
            {
              turnId: 'now',
              itemId: 'new',
              role: 'agent',
              excerpt: name + ' latest fixture',
              startedAtMs: 1000,
            },
          ],
          scanned: 1,
          partialCount: 0,
          limitReached: false,
          nextCursor: null,
        }
      } else if (path.endsWith('/items/new')) {
        data = { text: name + ' latest fixture', nextOffset: null, totalLength: 19 }
      } else if (path.endsWith('/directories')) {
        data = {
          targetId: name,
          epoch: name,
          paths: older ? ['/fixture/project'] : ['/fixture'],
          nextCursor: older ? null : 'more-dirs',
        }
      } else if (path.endsWith('/threads') && req.method() === 'POST') {
        const body = req.postDataJSON()
        assert.equal(body.connectionEpoch, name)
        assert.equal(body.cwd, '/fixture/project')
        assert.ok(body.operationId)
        centralLifecycleWrites.push({ ...body, target: name, action: 'create' })
        peerCreated[name] = {
          ...summary(name),
          id: 'created-central',
          title: 'Central new fixture',
          cwd: body.cwd,
          status: 'idle',
          attached: true,
          canSend: true,
          updatedAt: Date.now() / 1000,
          recencyAt: Date.now() / 1000,
          needsAttention: false,
          pendingKeys: [],
        }
        data = {
          targetId: name,
          threadId: peerCreated[name].id,
          action: 'create',
          operationId: body.operationId,
          state: 'confirmed',
          updatedAt: Date.now() / 1000,
          reviewed: false,
        }
        peerOperations[name].unshift(data)
        invalidateCentral()
      } else if (path.endsWith('/limits')) {
        data = {
          available: true,
          items: [
            {
              id: 'quota-main',
              label: 'Codex fixture',
              windows: [{ kind: 'primary', usedPercent: 25, durationMinutes: 90 }],
            },
            {
              id: 'quota-extra',
              label: 'Additional fixture',
              windows: [{ kind: 'primary', usedPercent: 40, durationMinutes: 1440 }],
            },
          ],
          updatedAt: 2000000000,
        }
      } else if (path.endsWith('/models')) {
        data = {
          items: [
            {
              model: 'fixture-model',
              displayName: 'Fixture model',
              defaultReasoningEffort: 'medium',
              supportedReasoningEfforts: [{ reasoningEffort: 'medium' }],
              serviceTiers: [{ id: 'priority', name: 'Fast' }],
              inputModalities: ['text', 'image'],
            },
          ],
        }
      } else if (path.endsWith('/permission-profiles')) {
        data = {
          current: peerCreated[name]?.permissionProfile ?? null,
          items: [
            { id: 'fixture-safe', allowed: true },
            { id: 'fixture-denied', allowed: false },
          ],
        }
      } else if (path.endsWith('/settings') && thread === 'created-central' && req.method() === 'PATCH') {
        const body = req.postDataJSON(),
          action = body.permissions ? 'permissions' : 'settings'
        assert.equal(body.connectionEpoch, name)
        centralAuxWrites.push({ ...body, target: name, action })
        if (body.permissions) peerCreated[name].permissionProfile = body.permissions
        else
          Object.assign(peerCreated[name], {
            model: body.model,
            reasoningEffort: body.effort,
            serviceTier: body.serviceTier,
          })
        data = {
          targetId: name,
          threadId: thread,
          operationId: body.operationId,
          state: 'confirmed',
          action,
          updatedAt: Date.now() / 1000,
          reviewed: false,
        }
        peerOperations[name].unshift(data)
        invalidateCentral()
      } else if (path.includes('/queue') && thread === 'created-central') {
        const snapshot = peerQueueVersion[name].toString(16).padStart(32, '0')
        if (req.method() === 'GET') data = { available: true, items: peerQueue[name], snapshot }
        else {
          const body = req.postDataJSON()
          assert.equal(body.connectionEpoch, name)
          assert.equal(body.expectedSnapshot, snapshot)
          const action =
            req.method() === 'PATCH'
              ? 'queue_update'
              : req.method() === 'DELETE'
                ? 'queue_delete'
                : 'queue_add'
          centralAuxWrites.push({ ...body, target: name, action })
          if (action === 'queue_add')
            peerQueue[name].push({ id: 'queued-central', text: body.text, editable: true, truncated: false })
          else if (action === 'queue_update') peerQueue[name][0].text = body.text
          else peerQueue[name] = []
          peerQueueVersion[name]++
          data = {
            targetId: name,
            threadId: thread,
            operationId: body.operationId,
            state: 'confirmed',
            action,
            updatedAt: Date.now() / 1000,
            reviewed: false,
          }
          peerOperations[name].unshift(data)
          invalidateCentral()
        }
      } else if (path.endsWith('/details') && thread === 'created-central') {
        data = {
          targetId: name,
          threadId: thread,
          epoch: name,
          thread: peerCreated[name],
          children: { items: [], more: false },
          goal: { goal: { objective: 'Fixture central goal', status: 'active' } },
        }
      } else if (path.endsWith('/messages') && thread === 'created-central' && req.method() === 'POST') {
        const body = req.postDataJSON()
        assert.equal(body.connectionEpoch, name)
        assert.equal(body.expectedTurnId, null)
        assert.equal(body.images.length, 1)
        assert.ok(body.images[0].startsWith('data:image/png;base64,'))
        centralAuxWrites.push({ target: name, action: 'image message', text: body.text })
        peerCreatedMessages[name].push({
          id: 'created-message',
          type: 'userMessage',
          text: body.text,
          clientId: body.operationId,
          startedAtMs: Date.now(),
        })
        data = {
          targetId: name,
          threadId: thread,
          operationId: body.operationId,
          state: 'confirmed',
          action: 'message',
          updatedAt: Date.now() / 1000,
          reviewed: false,
        }
        peerOperations[name].unshift(data)
        invalidateCentral()
      } else if (
        thread === 'created-central' &&
        (['rename', 'archive', 'unarchive'].includes(path.split('/').at(-1)) || req.method() === 'DELETE')
      ) {
        const body = req.postDataJSON(),
          action = req.method() === 'DELETE' ? 'delete' : path.split('/').at(-1)
        assert.equal(body.connectionEpoch, name)
        centralLifecycleWrites.push({ ...body, target: name, action })
        if (action === 'rename') peerCreated[name].title = body.name
        else if (action === 'archive') peerArchived[name] = true
        else if (action === 'unarchive') peerArchived[name] = false
        else {
          assert.equal(body.confirmId, thread)
          peerCreated[name] = null
        }
        data = {
          targetId: name,
          threadId: thread,
          action,
          operationId: body.operationId,
          state: 'confirmed',
          updatedAt: Date.now() / 1000,
          reviewed: false,
        }
        peerOperations[name].unshift(data)
        invalidateCentral()
      } else if (path.endsWith('/control') && thread === 'created-central') {
        data = { targetId: name, epoch: name, thread: peerCreated[name] }
      } else if (path.endsWith('/transcript') && thread === 'created-central') {
        data = {
          targetId: name,
          epoch: name,
          threadId: thread,
          turns: peerCreatedMessages[name].length
            ? [{ id: 'created-turn', items: peerCreatedMessages[name] }]
            : [],
          nextCursor: null,
        }
      } else if (path.endsWith('/control')) {
        data = {
          targetId: name,
          epoch: name,
          thread: {
            ...summary(name),
            attached: peerAttached.has(name),
            canSend: peerAttached.has(name),
            status: peerAttached.has(name) ? (peerTurns[name] ? 'active' : 'idle') : 'notLoaded',
            activeTurnId: peerTurns[name],
          },
        }
      } else if (path.endsWith('/interactions')) {
        data = {
          targetId: name,
          threadId: 'shared',
          epoch: name,
          attached: peerAttached.has(name),
          pendingUncertain: false,
          needsAttention: peerPending[name].length > 0,
          pending: peerAttached.has(name) ? peerPending[name] : [],
        }
      } else if (path.endsWith('/responses') && req.method() === 'POST') {
        const body = req.postDataJSON()
        const key = path.split('/').at(-2)
        const pending = peerPending[name].find((p) => p.key === key)
        assert.ok(pending && !pending.submitted)
        assert.equal(body.connectionEpoch, name)
        assert.ok(body.operationId)
        centralWrites.push({ name, action: 'interaction', ...body })
        pending.submitted = true
        data = {
          targetId: name,
          threadId: 'shared',
          operationId: body.operationId,
          action: 'interaction',
          state: 'awaiting_confirmation',
          updatedAt: Date.now() / 1000,
          reviewed: false,
        }
        peerOperations[name].unshift(data)
        interactionOperations.set(JSON.stringify([name, key]), data)
        invalidateCentral()
      } else if (path.endsWith('/operations')) {
        data = {
          items: peerOperations[name].filter((op) =>
            new URL(req.url()).searchParams.get('threadId')
              ? op.threadId === new URL(req.url()).searchParams.get('threadId')
              : op.action === 'create',
          ),
        }
      } else if (path.endsWith('/review')) {
        const op = peerOperations[name].find((o) => o.operationId === path.split('/').at(-2))
        assert.equal(op.state, 'unknown')
        op.reviewed = true
        data = op
      } else if (
        ['resume', 'messages', 'interrupt'].includes(path.split('/').at(-1)) &&
        req.method() === 'POST'
      ) {
        const body = req.postDataJSON()
        assert.equal(body.connectionEpoch, name)
        assert.ok(body.operationId)
        const endpoint = path.split('/').at(-1)
        const action = endpoint === 'messages' ? 'message' : endpoint
        centralWrites.push({ name, action, ...body })
        if (action === 'resume') peerAttached.add(name)
        if (action === 'message') assert.equal(body.expectedTurnId, peerTurns[name])
        if (action === 'interrupt') {
          assert.equal(body.expectedTurnId, peerTurns[name])
          peerTurns[name] = null
          peerStarted[name] = null
        }
        const state = body.text === 'central unknown fixture' ? 'unknown' : 'confirmed'
        if (action === 'message' && state === 'confirmed') {
          peerStarted[name] ??= Math.floor(Date.now() / 1000) - 195
          peerTurns[name] = 'fixture-turn'
          peerMessages[name].push({
            id: 'echo-' + body.operationId,
            type: 'userMessage',
            clientId: body.operationId,
            text: body.text,
            startedAtMs: Date.now(),
          })
        }
        data = {
          targetId: name,
          threadId: 'shared',
          operationId: body.operationId,
          action,
          state,
          updatedAt: Date.now() / 1000,
          reviewed: false,
        }
        peerOperations[name].unshift(data)
        invalidateCentral()
      } else if (path.endsWith('/threads')) {
        centralPageReads++
        if (westUnavailable && name === 'west') {
          await route.fulfill({
            status: 503,
            json: { code: 'TARGET_READ_UNAVAILABLE', detail: '目标暂时不可用', requestId: 'fixture' },
          })
          return
        }
        data = {
          targetId: name,
          epoch: name,
          loadedComplete: true,
          loadedIds: [],
          threads: [
            {
              ...summary(name),
              id: 'older-thread',
              title: '较早会话',
              recencyAt: 1,
              needsAttention: olderAttention,
              blockingAttention: olderAttention,
              attached: false,
              pendingCount: 0,
              pendingKeys: [],
            },
          ],
          nextCursor: null,
        }
      } else if (path.endsWith('/transcript'))
        data = {
          targetId: name,
          threadId: 'shared',
          epoch: name,
          nextCursor: older ? null : 'older',
          turns: [
            {
              id: older ? 'past' : 'now',
              hasActivity: true,
              items: [
                {
                  type: 'agentMessage',
                  id: older ? 'old' : 'new',
                  text: name + (older ? ' older fixture' : ' latest fixture'),
                  startedAtMs: 1000,
                },
                ...(!older && name === 'west' && chatVersion > 1
                  ? [{ id: 'new2', type: 'agentMessage', text: 'west updated fixture', startedAtMs: 2000 }]
                  : []),
                ...(!older ? peerMessages[name] : []),
              ],
            },
          ],
        }
      else if (path.endsWith('/activity'))
        data = {
          items: [{ id: 'tool', type: 'commandExecution', text: name + ' tool', output: name + ' output' }],
          nextCursor: null,
        }
      else data = { available: false, items: [], updatedAt: 1 }
    } else if (path.startsWith('/api/v2/targets/fixture-target/') && centralUser?.platformRole === 'user') {
      if (path.endsWith('/connect')) {
        const body = req.postDataJSON()
        if (body.method === 'saved_password') {
          assert.equal(body.revision, savedSshRevision)
          assert.ok(!('password' in body))
        } else {
          assert.equal(body.password, 'synthetic-ssh-password')
          assert.equal(body.method, 'password')
        }
        assert.ok(body.operationId)
        remoteAttempts++
        targetConnection = 'online'
      }
      if (path.endsWith('/disconnect')) targetConnection = 'offline'
      if (path.endsWith('/saved-password') && req.method() === 'DELETE') {
        assert.equal(new URL(req.url()).searchParams.get('revision'), savedSshRevision)
        savedSshPassword = null
        await route.fulfill({ json: { accepted: true } })
        return
      }
      data = path.endsWith('/credentials')
        ? { active: null, candidate: null, savedPassword: savedSshPassword, canRememberPassword: true }
        : {
            binding: {
              address: '192.0.2.20',
              linuxUser: 'fixture',
              port: 22,
              hostFingerprint: 'SHA256:fixture',
            },
            targetId: 'fixture-target',
            state: targetConnection,
            operationId: null,
            lastVerifiedAt: null,
            errorCode: null,
          }
    } else if (path === '/api/v2/enrollment-policy' && centralUser)
      data = { selfService: centralSelfService, canRememberPassword: true }
    else if (path === '/api/v2/enroll-ssh' && centralUser) {
      if (needsConfirmation) {
        await route.fulfill({
          status: 403,
          json: { code: 'RECENT_AUTH_REQUIRED', detail: '请确认 Web 账号身份' },
        })
        return
      }
      const body = req.postDataJSON()
      assert.equal(body.address, '192.0.2.20')
      assert.equal(body.port, 22)
      assert.equal(body.linuxUser, 'fixture')
      assert.equal(body.credential.method, 'password')
      assert.equal(body.credential.password, 'synthetic-enrollment-password')
      assert.equal(body.credential.remember, true)
      savedSshPassword = { revision: savedSshRevision, updatedAt: 1 }
      assert.ok(body.credential.operationId)
      assert.ok(!('socketPath' in body))
      targetConnection = 'online'
      data = { targetId: 'fixture-target', state: 'online', operationId: body.credential.operationId }
    } else if (path === '/api/v2/approved-bindings' && centralUser) data = { items: [] }
    else if (path === '/api/v2/environment-requests' && centralUser) {
      if (req.method() === 'POST') {
        proposal = { id: 'fixture-proposal', ...req.postDataJSON() }
        data = { requestId: proposal.id, approvalId: null }
      } else data = { items: proposal ? [proposal] : [] }
    } else if (path === '/api/v2/environment-requests/fixture-proposal' && req.method() === 'DELETE') {
      proposal = null
      data = { accepted: true }
    } else if (path === '/api/v2/admin/users' && centralUser?.platformRole === 'admin') {
      if (req.method() === 'POST') {
        const body = req.postDataJSON()
        assert.equal(body.password, 'synthetic-new-fixture')
        data = {
          id: 'created-member',
          username: body.username,
          platformRole: 'user',
          createdAt: 1,
          enabled: true,
        }
        centralUsers.push(data)
      } else data = { items: centralUsers }
    } else if (path === '/api/v2/devices' && centralUser)
      data = {
        currentDeviceId: 'device-' + centralUser.id,
        items: [{ id: 'device-' + centralUser.id, createdAt: 1, active: true }],
      }
    else {
      await route.fulfill({ status: 404, json: { detail: 'fixture unavailable' } })
      return
    }
    await route.fulfill({ json: data })
  })
  await centralPage.goto(origin)
  await centralPage.getByRole('heading', { name: '登录中心服务' }).waitFor()
  await centralPage.getByLabel('用户名', { exact: true }).fill('fixture-admin')
  await centralPage.getByLabel('密码', { exact: true }).fill('synthetic-central-fixture')
  await centralPage.getByRole('button', { name: '进入工作台' }).click()
  await centralPage.getByRole('heading', { name: '设置新密码' }).waitFor()
  assert.equal(await centralPage.locator('.central-shell').count(), 0)
  await centralPage.getByLabel('当前密码', { exact: true }).fill('synthetic-central-fixture')
  await centralPage.getByLabel('新密码', { exact: true }).fill('synthetic-central-replacement')
  await centralPage.getByLabel('确认新密码', { exact: true }).fill('synthetic-central-replacement')
  await centralPage.getByRole('button', { name: '修改密码', exact: true }).click()
  await centralPage.getByRole('button', { name: '用户管理' }).waitFor()
  const centralNav = centralPage.getByRole('navigation', { name: '中心工作台' })
  const centralFold = centralNav.locator('.central-rail-toggle')
  assert.ok(
    await centralFold.evaluate(
      (el) => el.getBoundingClientRect().bottom >= el.parentElement.getBoundingClientRect().bottom - 20,
    ),
  )
  const centralExpanded = await centralFold.getAttribute('aria-expanded')
  await centralFold.click()
  assert.notEqual(await centralFold.getAttribute('aria-expanded'), centralExpanded)
  await centralFold.click()
  await centralPage.getByRole('button', { name: '用户账户菜单' }).click()
  await centralPage.getByRole('menuitem', { name: '用户资料' }).click()
  const centralProfile = centralPage.getByRole('dialog', { name: '用户资料' })
  await centralProfile.locator('dd').filter({ hasText: 'fixture-admin' }).waitFor()
  await centralProfile.locator('dd').filter({ hasText: '平台管理员' }).waitFor()
  await centralProfile.getByRole('button', { name: '修改密码' }).click()
  await centralPage.getByRole('dialog', { name: '修改密码' }).getByRole('button', { name: '取消' }).click()
  assert.equal(await centralPage.getByRole('dialog', { name: '修改密码' }).count(), 0)
  await centralPage.getByRole('button', { name: '用户管理' }).click()
  await centralPage.getByLabel('用户名', { exact: true }).fill('fixture-created')
  await centralPage.getByLabel('初始密码').fill('synthetic-new-fixture')
  await centralPage.getByRole('button', { name: '创建用户' }).click()
  await centralPage.getByText('fixture-created', { exact: true }).waitFor()
  await centralPage.getByRole('button', { name: '用户账户菜单' }).click()
  await centralPage.getByRole('menuitem', { name: '退出登录' }).click()
  await centralPage.getByRole('heading', { name: '登录中心服务' }).waitFor()
  await centralPage.getByLabel('用户名', { exact: true }).fill('fixture-member')
  await centralPage.getByLabel('密码', { exact: true }).fill('synthetic-central-fixture')
  await centralPage.getByRole('button', { name: '进入工作台' }).click()
  await centralPage.getByText('Member environment', { exact: true }).waitFor()
  const themeToggle = centralPage.getByRole('button', { name: '切换界面主题' })
  await themeToggle.click()
  await centralPage.waitForFunction(() => document.documentElement.dataset.theme === 'light')
  await themeToggle.click()
  await centralPage.waitForFunction(() => document.documentElement.dataset.theme === 'dark')
  await auditAccessibility('central dark environment', centralPage)
  await themeToggle.click()

  assert.equal(await centralPage.getByRole('button', { name: '用户管理' }).count(), 0)
  await centralPage.setViewportSize({ width: 320, height: 700 })
  assert.equal(await centralPage.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
  await centralPage.getByRole('button', { name: '添加运行环境' }).click()
  await centralPage.getByLabel('主机 IP').fill('192.0.2.20')
  await centralPage.getByLabel('Linux 用户').fill('fixture')
  assert.equal(await centralPage.getByLabel('环境名称').inputValue(), 'fixture@192.0.2.20')
  assert.equal(
    await centralPage.getByLabel('Codex Socket 绝对路径').inputValue(),
    '/home/fixture/.codex/app-server-control/app-server-control.sock',
  )
  await centralPage.getByLabel('Linux 用户').fill('fixture-next')
  assert.equal(await centralPage.getByLabel('环境名称').inputValue(), 'fixture-next@192.0.2.20')
  assert.equal(
    await centralPage.getByLabel('Codex Socket 绝对路径').inputValue(),
    '/home/fixture-next/.codex/app-server-control/app-server-control.sock',
  )
  await centralPage.getByLabel('环境名称').fill('custom-fixture')
  await centralPage.getByLabel('Codex Socket 绝对路径').fill('/fixture/control.sock')
  await centralPage.getByLabel('Linux 用户').fill('fixture')
  assert.equal(await centralPage.getByLabel('环境名称').inputValue(), 'custom-fixture')
  assert.equal(await centralPage.getByLabel('Codex Socket 绝对路径').inputValue(), '/fixture/control.sock')
  await centralPage.getByRole('button', { name: '使用默认名称' }).click()
  await centralPage.getByRole('button', { name: '使用默认路径' }).click()
  await centralPage.getByRole('button', { name: '提交登记' }).click()
  await centralPage.getByText('fixture@192.0.2.20', { exact: true }).waitFor()
  await centralPage.getByRole('button', { name: '取消登记' }).click()
  await centralPage.getByText('fixture@192.0.2.20', { exact: true }).waitFor({ state: 'detached' })
  assert.ok(!centralCalls.some((path) => path.endsWith('/connect')), 'Enrollment never starts SSH')
  centralSelfService = true
  needsConfirmation = true
  await centralPage.getByRole('button', { name: '添加运行环境' }).click()
  await centralPage.getByRole('button', { name: '刷新登记状态' }).click()
  await centralPage.getByLabel('SSH 密码', { exact: true }).fill('synthetic-enrollment-password')
  await centralPage.getByLabel('记住 SSH 密码（加密保存）').check()
  assert.equal(await centralPage.getByLabel('Codex Socket 绝对路径').getAttribute('readonly'), '')
  await centralPage.getByRole('button', { name: '验证并连接' }).click()
  const identityDialog = centralPage.getByRole('dialog', { name: '确认 Web 账号身份' })
  await identityDialog.waitFor()
  await identityDialog.getByRole('button', { name: '取消', exact: true }).click()
  await identityDialog.waitFor({ state: 'detached' })
  assert.equal(targetConnection, 'offline')
  await centralPage.getByLabel('SSH 密码', { exact: true }).fill('synthetic-enrollment-password')
  await centralPage.getByRole('button', { name: '验证并连接' }).click()
  await identityDialog.getByLabel('Web 账号密码').fill('synthetic-central-fixture')
  await identityDialog.getByRole('button', { name: '验证并继续' }).click()
  await identityDialog.waitFor({ state: 'detached' })
  await centralPage.getByText('SSH 验证成功，环境已连接。').waitFor()
  assert.ok(centralCalls.includes('/api/v2/enroll-ssh'))
  targetConnection = 'offline'
  await centralPage.getByRole('button', { name: '管理连接' }).click()
  await centralPage.getByLabel('SSH 认证方式').waitFor()
  assert.equal(await centralPage.getByLabel('SSH 认证方式').inputValue(), 'saved_password')
  assert.equal(await centralPage.getByLabel('SSH 密码', { exact: true }).count(), 0)
  await centralPage.getByRole('button', { name: '验证并连接' }).click()
  await centralPage.getByRole('button', { name: '断开连接' }).click()
  await centralPage.getByRole('button', { name: '验证并连接' }).waitFor()
  assert.equal(await centralPage.getByLabel('SSH 认证方式').inputValue(), 'saved_password')
  centralPage.once('dialog', (dialog) => dialog.accept())
  await centralPage.getByRole('button', { name: '忘记密码' }).click()
  await centralPage.getByLabel('SSH 密码', { exact: true }).waitFor()
  assert.equal(await centralPage.getByLabel('SSH 密码', { exact: true }).inputValue(), '')
  assert.equal(remoteAttempts, 1)
  needsConfirmation = true
  assert.equal(await identityDialog.count(), 0)
  await centralPage.getByRole('button', { name: '会话列表', exact: true }).click()
  await centralPage.getByRole('button', { name: /共享 ID 会话.*west/ }).waitFor()
  await auditAccessibility('central mobile catalog', centralPage)
  await assertCompactMore(centralPage.locator('.central-row-more').first())
  assert.equal(await centralPage.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
  await centralPage.getByLabel('显示方式', { exact: true }).selectOption('directory')
  const centralDirectories = centralPage.locator('.central-directory')
  await centralDirectories.nth(1).waitFor()
  assert.match(await centralDirectories.nth(0).innerText(), /\/fixture/)
  assert.match(await centralDirectories.nth(1).innerText(), /\/fixture/)
  assert.notEqual(await centralDirectories.nth(0).innerText(), await centralDirectories.nth(1).innerText())
  await centralDirectories.nth(0).click()
  assert.equal(await centralDirectories.nth(0).getAttribute('aria-expanded'), 'false')
  await centralDirectories.nth(0).click()
  const centralSort = centralPage.getByLabel('排序', { exact: true })
  for (const mode of [
    'title-asc',
    'title-desc',
    'message-recent',
    'message-oldest',
    'oldest',
    'directory',
    'recent',
  ]) {
    await centralSort.selectOption(mode)
    assert.equal(await centralSort.inputValue(), mode)
    assert.equal(await centralDirectories.count(), 2)
  }

  await centralPage.getByLabel('显示方式', { exact: true }).selectOption('flat')
  await centralPage.setViewportSize({ width: 1024, height: 768 })
  const centralCreate = centralPage
    .getByRole('navigation', { name: '中心工作台' })
    .getByRole('button', { name: '新建会话', exact: true })
  await centralCreate.waitFor()
  assert.equal(await centralPage.getByRole('button', { name: '新建会话', exact: true }).count(), 1)
  assert.equal(await centralCreate.isEnabled(), true)
  await centralCreate.click()
  const centralCreateDialog = centralPage.getByRole('dialog', { name: '新建会话', exact: true })
  await centralCreateDialog.waitFor()
  await centralCreateDialog.getByRole('button', { name: '关闭会话管理', exact: true }).click()
  await centralCreateDialog.waitFor({ state: 'detached' })
  assert.equal(centralLifecycleWrites.length, 0)
  await assertCompactMore(centralPage.locator('.central-row-more').first())
  await centralPage.evaluate(() => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        writeText: async (text) => {
          window.fixtureCopiedCommand = text
        },
      },
    })
  })
  await centralPage.getByRole('button', { name: '管理 west · 共享 ID 会话', exact: true }).click()
  const centralManage = centralPage.getByRole('dialog', { name: '会话管理', exact: true })
  await centralManage.getByRole('button', { name: '复制终端恢复命令', exact: true }).click()
  await centralManage.waitFor({ state: 'detached' })
  assert.equal(
    await centralPage.evaluate(() => window.fixtureCopiedCommand),
    "codex resume --remote 'unix:///fixture/west socket.sock' shared",
  )
  assert.equal(centralLifecycleWrites.length, 0)
  await centralPage.evaluate(() => delete navigator.clipboard)

  const centralSearch = centralPage.getByRole('searchbox', { name: '搜索会话' })
  assert.equal(await centralSearch.count(), 0)
  await centralPage.getByRole('button', { name: '搜索会话', exact: true }).click()
  await centralSearch.waitFor()
  assert.equal(await centralSearch.evaluate((el) => document.activeElement === el), true)
  await centralSearch.fill('共享')
  await Promise.all([
    centralPage.waitForRequest(
      (req) =>
        new URL(req.url()).pathname === '/api/v2/threads' &&
        new URL(req.url()).searchParams.get('search') === '共享',
    ),
    centralSearch.press('Enter'),
  ])
  await centralPage.getByRole('button', { name: /共享 ID 会话.*west/ }).waitFor()
  await Promise.all([
    centralPage.waitForRequest(
      (req) =>
        new URL(req.url()).pathname === '/api/v2/threads' &&
        new URL(req.url()).searchParams.get('search') === '',
    ),
    centralSearch.press('Escape'),
  ])
  await centralSearch.waitFor({ state: 'detached' })
  await centralPage.getByRole('button', { name: '加载更多 · west' }).click()
  await centralPage.getByRole('button', { name: /较早会话.*west/ }).waitFor()
  const reads = centralPageReads
  olderAttention = true
  invalidateCentral()
  await centralPage.getByRole('button', { name: /较早会话.*待处理/ }).waitFor()
  assert.ok(centralPageReads > reads, 'Loaded pages are refreshed after events')
  assert.match(await centralPage.locator('.catalog-row').nth(1).innerText(), /east · 已加载/)
  olderAttention = false
  westUnavailable = true
  invalidateCentral()
  await centralPage.getByText('west · 目标暂时不可用', { exact: true }).waitFor()
  assert.equal(await centralPage.getByRole('button', { name: /共享 ID 会话.*east/ }).count(), 1)
  assert.equal(await centralPage.getByText('连接异常，正在自动重连…', { exact: true }).count(), 0)
  westUnavailable = false
  invalidateCentral()
  await centralPage.getByRole('button', { name: /较早会话.*west/ }).waitFor()
  await centralPage.getByRole('button', { name: /共享 ID 会话.*west/ }).click()
  const centralStatusFooter = centralPage.locator('.central-status-footer')
  await centralStatusFooter.waitFor()
  await centralStatusFooter.getByRole('button', { name: /额度.*75%/ }).click()
  const centralQuota = centralPage.getByRole('dialog', { name: '账户额度' })
  await centralQuota.getByText('Additional fixture', { exact: true }).waitFor()
  await centralQuota.getByText('1 天 · 剩余 60%', { exact: true }).waitFor()
  await centralQuota.getByRole('button', { name: '关闭额度详情' }).click()

  await centralPage.setViewportSize({ width: 1600, height: 800 })
  await inspectStatusLayout(centralStatusFooter, false)
  await centralStatusFooter.evaluate((el) => (el.style.width = '200px'))
  await verifyFold(centralStatusFooter)
  await centralStatusFooter.evaluate((el) => el.style.removeProperty('width'))
  await centralStatusFooter.locator('.status-fold').waitFor({ state: 'detached' })
  await inspectStatusLayout(centralStatusFooter, false)
  await centralPage.setViewportSize({ width: 1024, height: 768 })

  await centralPage.getByText('west latest fixture', { exact: true }).waitFor()
  await auditAccessibility('central desktop chat', centralPage)
  await centralPage.setViewportSize({ width: 320, height: 700 })
  assert.equal(await centralPage.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
  assert.equal(await centralPage.locator('.central-session-toolbar').isVisible(), false)
  await centralPage.setViewportSize({ width: 1024, height: 768 })
  await centralPage.getByRole('button', { name: '扫描会话', exact: true }).click()
  await centralPage.getByRole('button', { name: '查找历史消息', exact: true }).click()
  const scopedSearch = centralPage.getByRole('dialog', { name: '搜索会话历史' })
  await scopedSearch.getByLabel('历史搜索词').fill('fixture')
  await scopedSearch.getByRole('button', { name: '开始搜索' }).click()
  await scopedSearch.getByText('west latest fixture', { exact: true }).waitFor()
  await scopedSearch.getByRole('button', { name: '查看原消息' }).click()
  await scopedSearch.getByRole('button', { name: '定位已加载消息' }).click()
  await scopedSearch.waitFor({ state: 'detached' })

  await centralPage.getByRole('button', { name: '较早消息' }).click()
  await centralPage.getByText('west older fixture', { exact: true }).waitFor()
  // After reading earlier history, live messages must still append when back at bottom.
  await centralPage.locator('.catalog-messages').evaluate((el) => {
    el.scrollTop = el.scrollHeight
  })
  chatVersion = 2
  invalidateCentral()
  await centralPage.getByText('west updated fixture', { exact: true }).waitFor({ timeout: 12000 })
  assert.equal(await centralPage.getByText('west older fixture', { exact: true }).count(), 1)

  assert.equal(centralCalls.filter((path) => path.endsWith('/activity')).length, 0)
  await centralPage
    .getByRole('button', { name: /查看本轮执行记录/ })
    .last()
    .click()
  await centralPage.locator('.tool-item summary').click()
  await centralPage.getByText('west output', { exact: true }).waitFor()
  await centralPage.getByRole('button', { name: '返回列表' }).click()
  await centralPage.getByRole('button', { name: /共享 ID 会话.*east/ }).click()
  await centralPage.getByText('east latest fixture', { exact: true }).waitFor()
  await centralSocket.close({ code: 1011, reason: 'fixture disconnect' })
  await centralPage.getByText('会话连接断开，正在自动恢复…', { exact: true }).waitFor()
  assert.equal(await centralPage.getByText('east latest fixture', { exact: true }).count(), 0)
  await centralPage.getByText('east latest fixture', { exact: true }).waitFor({ timeout: 15000 })
  await centralPage.getByText('会话连接断开，正在自动恢复…', { exact: true }).waitFor({ state: 'detached' })

  const controls = centralPage.getByRole('region', { name: '会话操作' })
  await controls.getByRole('button', { name: '接入会话' }).click()
  const centralComposer = centralPage.getByLabel('会话消息输入')
  await assertStableLongDraft(centralPage, '.catalog-messages')
  await centralComposer.fill('central saved draft')
  await centralSocket.close({ code: 1011, reason: 'fixture draft disconnect' })
  await centralPage.getByText('会话连接断开，正在自动恢复…', { exact: true }).waitFor()
  await centralComposer.waitFor({ timeout: 15000 })
  assert.equal(await centralComposer.inputValue(), 'central saved draft')
  await centralPage.getByRole('button', { name: '常用提示词', exact: true }).click()
  const centralPicker = centralPage.getByRole('dialog', { name: '常用提示词' })
  await centralPicker.getByRole('button', { name: /添加常用提示词/ }).click()
  await centralPicker.getByLabel('新的常用提示词').fill('central reusable prompt')
  await centralPicker.getByRole('button', { name: '添加', exact: true }).click()
  await centralPicker.getByRole('button', { name: 'central reusable prompt', exact: true }).click()
  await centralPage.getByText('central reusable prompt', { exact: true }).waitFor()
  await centralPage.locator('.catalog-messages .outgoing-message').waitFor({ state: 'detached' })
  assert.equal(await centralComposer.inputValue(), 'central saved draft')
  assert.equal(await centralPage.getByText('central reusable prompt', { exact: true }).count(), 1)
  await centralComposer.fill('central manual fixture')
  await controls.getByRole('button', { name: '停止当前任务', exact: true }).waitFor()
  await controls.getByRole('button', { name: '发送', exact: true }).click()
  await centralPage.getByText('central manual fixture', { exact: true }).waitFor()
  const centralTimer = centralPage.locator('.working-elapsed')
  await centralTimer.waitFor()
  assert.match(await centralTimer.innerText(), /^\d+m \d+s$/)
  assert.doesNotMatch(await centralPage.locator('.working').innerText(), /Esc 停止/)

  await centralPage.locator('.catalog-messages .outgoing-message').waitFor({ state: 'detached' })
  assert.equal(await centralComposer.inputValue(), '')
  const writesBeforeRecall = centralWrites.length
  await centralComposer.fill('central history draft')
  await centralComposer.press('ArrowUp')
  assert.equal(await centralComposer.inputValue(), 'central manual fixture')
  await centralComposer.press('ArrowUp')
  assert.equal(await centralComposer.inputValue(), 'central reusable prompt')
  await centralComposer.press('ArrowDown')
  assert.equal(await centralComposer.inputValue(), 'central manual fixture')
  await centralComposer.press('ArrowDown')
  assert.equal(await centralComposer.inputValue(), 'central history draft')
  assert.equal(centralWrites.length, writesBeforeRecall)
  const centralDesktopViewport = centralPage.viewportSize()
  await centralPage.setViewportSize({ width: 320, height: 700 })
  assert.ok(
    await controls.getByRole('button', { name: '停止当前任务', exact: true }).evaluate((el) => {
      const stop = el.getBoundingClientRect()
      const send = el.parentElement.querySelector('.send').getBoundingClientRect()
      return (
        Math.abs(stop.top - send.top) < 1 &&
        stop.right <= send.left + 1 &&
        send.right <= innerWidth &&
        el.closest('.composer-bottom').scrollWidth <= el.closest('.composer-bottom').clientWidth + 1
      )
    }),
  )
  await assertStableLongDraft(centralPage, '.catalog-messages')
  const centralPrevious = centralPage.getByRole('button', { name: '上一条历史输入', exact: true })
  const centralNext = centralPage.getByRole('button', { name: '下一条历史输入', exact: true })
  await centralPrevious.waitFor()
  assert.equal(await centralNext.isDisabled(), true)
  await centralPrevious.click()
  assert.equal(await centralComposer.inputValue(), 'central manual fixture')
  await centralPrevious.click()
  assert.equal(await centralComposer.inputValue(), 'central reusable prompt')
  await centralNext.click()
  assert.equal(await centralComposer.inputValue(), 'central manual fixture')
  await centralNext.click()
  assert.equal(await centralComposer.inputValue(), 'central history draft')
  assert.equal(await centralNext.isDisabled(), true)
  assert.equal(centralWrites.length, writesBeforeRecall)
  await centralComposer.fill('central keyboard send fixture')
  await centralComposer.press('Enter')
  await centralPage.waitForFunction(
    () => document.activeElement !== document.querySelector('[aria-label="会话消息输入"]'),
  )
  await centralPage.getByText('central keyboard send fixture', { exact: true }).waitFor()
  await centralPage.locator('.catalog-messages .outgoing-message').waitFor({ state: 'detached' })
  assert.equal(centralWrites.length, writesBeforeRecall + 1)
  assert.equal(await centralComposer.inputValue(), '')
  assert.equal(await centralPage.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
  await centralPage.setViewportSize(centralDesktopViewport)
  assert.equal(await centralPrevious.isVisible(), false)

  await controls.getByRole('button', { name: '停止当前任务', exact: true }).waitFor()
  await centralComposer.fill('central unknown fixture')
  await controls.getByRole('button', { name: '发送', exact: true }).click()
  await controls.getByText('操作结果尚未确认，请核对原终端。', { exact: true }).waitFor()
  await controls.getByRole('button', { name: '已核对', exact: true }).waitFor()
  centralPage.once('dialog', (dialog) => dialog.accept())
  await controls.getByRole('button', { name: '已核对', exact: true }).click()
  await controls.getByText('已人工核对', { exact: true }).waitFor()
  centralPage.once('dialog', (dialog) => dialog.accept())
  const centralStop = controls.getByRole('button', { name: '停止当前任务', exact: true })
  await centralStop.waitFor()
  assert.ok(
    await centralStop.evaluate((el) => {
      const stop = el.getBoundingClientRect()
      const send = el.parentElement.querySelector('.send').getBoundingClientRect()
      return (
        Math.abs(stop.top - send.top) < 1 &&
        Math.abs(stop.height - send.height) < 1 &&
        stop.right <= send.left + 1
      )
    }),
  )
  await centralStop.click()
  await centralStop.waitFor({ state: 'detached' })
  await controls.getByRole('button', { name: '发送', exact: true }).waitFor()
  assert.deepEqual(
    centralWrites.map((w) => [w.name, w.action]),
    [
      ['east', 'resume'],
      ['east', 'message'],
      ['east', 'message'],
      ['east', 'message'],
      ['east', 'message'],
      ['east', 'interrupt'],
    ],
  )
  assert.equal(await centralPage.getByText('west latest fixture', { exact: true }).count(), 0)
  // M5-02: identical thread IDs in independent environments. Opening a
  // request is read-only; attaching and submitting are explicit human actions.
  const approvalFixture = (key) => ({
    key,
    title: '命令执行审批',
    method: 'item/commandExecution/requestApproval',
    reason: 'Synthetic fixture',
    command: 'printf fixture',
    cwd: '/fixture/project',
    options: ['accept', 'decline'],
    submitted: false,
  })
  function resolveCentral(name, key) {
    peerPending[name] = peerPending[name].filter((item) => item.key !== key)
    const operation = interactionOperations.get(JSON.stringify([name, key]))
    if (operation) operation.state = 'confirmed'
    invalidateCentral()
  }
  await centralPage.setViewportSize({ width: 1024, height: 768 })
  const initialInteractionWrites = centralWrites.length
  peerPending.west = [approvalFixture('west-approval')]
  invalidateCentral()
  const centralPopup = centralPage.getByRole('region', { name: '待处理交互', exact: true })
  const westQuick = centralPage.getByRole('button', { name: /快捷处理 west · 共享 ID 会话/ })
  await westQuick.waitFor()
  assert.equal(await centralPopup.count(), 0, 'An unattached thread is not resumed automatically')
  await westQuick.click()
  await centralPopup.getByRole('button', { name: '接入/恢复会话' }).waitFor()
  assert.equal(centralWrites.length, initialInteractionWrites)
  await centralPopup.getByRole('button', { name: '接入/恢复会话' }).click()
  await centralPopup.getByText('命令执行审批', { exact: true }).waitFor()
  assert.equal(centralWrites.at(-1).name, 'west')
  await centralPopup.getByRole('button', { name: '拒绝', exact: true }).click()
  await centralPopup.getByText('已提交，等待确认', { exact: true }).waitFor()
  assert.equal(centralWrites.at(-1).action, 'interaction')
  assert.equal(centralWrites.at(-1).choice, 'decline')
  assert.ok((await centralPage.locator('.catalog-chat header small').innerText()).includes('east'))
  resolveCentral('west', 'west-approval')
  await centralPopup.waitFor({ state: 'detached' })
  await westQuick.waitFor({ state: 'detached' })
  peerMessages.west.push({
    id: 'west-history-prompt',
    type: 'userMessage',
    text: 'west terminal input',
    startedAtMs: Date.now(),
  })
  invalidateCentral()
  await centralPage.getByRole('button', { name: /共享 ID 会话.*west/ }).click()
  await centralPage.getByText('west terminal input', { exact: true }).waitFor()
  await centralComposer.waitFor()
  await centralComposer.press('ArrowUp')
  assert.equal(await centralComposer.inputValue(), 'west terminal input')
  await centralComposer.press('ArrowDown')
  assert.equal(await centralComposer.inputValue(), '')
  await centralPage.getByRole('button', { name: /共享 ID 会话.*east/ }).click()
  await centralPage.getByText('east latest fixture', { exact: true }).waitFor()
  // An arriving request uses its own dock while the editor retains focus.
  await centralPage.setViewportSize({ width: 320, height: 700 })
  await centralComposer.fill('Central draft')
  await centralComposer.focus()
  await centralComposer.press('End')
  const beforePopup = centralWrites.length
  const beforeCentralChat = await centralPage.locator('.catalog-chat').boundingBox()
  const beforeCentralInput = await centralComposer.boundingBox()
  peerPending.east = [approvalFixture('east-popup')]
  invalidateCentral()
  await centralPopup.locator('.interaction-banner').getByText('命令执行审批', { exact: true }).waitFor()
  assert.deepEqual(await centralPage.locator('.catalog-chat').boundingBox(), beforeCentralChat)
  assert.deepEqual(await centralComposer.boundingBox(), beforeCentralInput)
  assert.equal(await centralPopup.locator('.request-card').isVisible(), false)
  assert.equal(await centralComposer.evaluate((el) => el === document.activeElement), true)
  await centralPage.keyboard.type(' continues')
  assert.equal(await centralComposer.inputValue(), 'Central draft continues')
  assert.equal(await centralPage.locator('.catalog-layout[inert]').count(), 0)
  assert.ok(
    await centralPage.evaluate(() => {
      const dock = document.querySelector('.central-interaction-dock').getBoundingClientRect()
      const editor = document.querySelector('.catalog-chat textarea').getBoundingClientRect()
      return editor.top >= dock.bottom - 1 && editor.bottom <= innerHeight + 1
    }),
    'Central mobile request dock must not cover the editor',
  )
  await assertDockAbove(centralPage, '.central-interaction-dock', '.catalog-chat .composer-input')
  const centralDockViewport = centralPage.viewportSize()
  await centralPage.setViewportSize({ width: 1280, height: 800 })
  await assertDockAbove(centralPage, '.central-interaction-dock', '.catalog-chat .composer-input')
  await centralPage.setViewportSize(centralDockViewport)
  assert.equal(centralWrites.length, beforePopup)
  await centralPopup.getByRole('button', { name: '关闭待处理交互' }).click()
  await centralPopup.waitFor({ state: 'detached' })
  invalidateCentral()
  await new Promise((r) => setTimeout(r, 1800))
  assert.equal(await centralPopup.count(), 0)
  peerPending.east = [approvalFixture('east-popup-replaced')]
  invalidateCentral()
  await centralPopup.locator('.interaction-banner').getByText('命令执行审批', { exact: true }).waitFor()
  await centralPopup.getByRole('button', { name: '展开待处理交互' }).click()
  await centralPopup.locator('.request-card').getByText('命令执行审批', { exact: true }).waitFor()
  // Explicit focus inside the dock enables the existing keyboard confirmation.
  await centralPopup.locator('.option-list button.chosen').focus()
  await centralPage.keyboard.press('Enter')
  await centralPopup.getByText('已提交，等待确认', { exact: true }).waitFor()
  assert.equal(centralWrites.at(-1).choice, 'accept')
  await centralComposer.focus()
  resolveCentral('east', 'east-popup-replaced')
  await centralPopup.waitFor({ state: 'detached' })
  assert.equal(await centralComposer.evaluate((el) => el === document.activeElement), true)
  assert.equal(await centralComposer.inputValue(), 'Central draft continues')
  await centralComposer.fill('')
  const beforeCustomQuestion = centralWrites.length
  peerPending.east = [
    {
      key: 'east-question-custom',
      title: 'Codex 提问（异步）',
      method: 'agentMessage/asyncQuestion',
      blocking: false,
      reason: '',
      options: [],
      submitted: false,
      questions: [
        {
          id: 'q-other',
          header: '操作',
          question: 'Choose or specify',
          isOther: true,
          options: [{ label: 'Continue fixture', description: 'Synthetic' }],
        },
      ],
    },
  ]
  invalidateCentral()
  await centralPopup.locator('.interaction-banner').getByText('Codex 提问（异步）', { exact: true }).waitFor()
  assert.equal(await centralPage.locator('.central-interaction-dock').getAttribute('data-tone'), 'ordinary')
  await centralPopup.getByRole('button', { name: 'Continue fixture', exact: true }).waitFor()
  assert.equal(await centralPopup.getByRole('button', { name: '同意本次', exact: true }).count(), 0)
  assert.equal(await centralComposer.evaluate((el) => el === document.activeElement), true)
  await centralPopup.getByRole('button', { name: '展开待处理交互' }).click()
  await centralPopup.locator('.request-card').getByText('Codex 提问（异步）', { exact: true }).waitFor()
  const centralOrigin = centralPopup.locator('.request-origin')
  assert.match(await centralOrigin.innerText(), /来源会话：共享 ID 会话\s*· east/)
  assert.ok(
    await centralPopup
      .locator('.request-card')
      .evaluate(
        (el) =>
          el.querySelector('.request-origin').getBoundingClientRect().top >=
          el.querySelector('.request-heading').getBoundingClientRect().bottom - 1,
      ),
  )
  assert.equal(centralWrites.length, beforeCustomQuestion)
  await centralPopup.getByRole('textbox', { name: '操作：其他操作或答案' }).fill('Central custom fixture')
  await centralPopup.getByRole('button', { name: '提交答案' }).click()
  await centralPopup.getByText('已提交，等待确认', { exact: true }).waitFor()
  assert.equal(centralWrites.length, beforeCustomQuestion + 1)
  assert.deepEqual(centralWrites.at(-1).answers, { 'q-other': ['Central custom fixture'] })
  resolveCentral('east', 'east-question-custom')
  await centralPopup.waitFor({ state: 'detached' })
  const beforeBinary = centralWrites.length
  peerPending.east = [
    {
      key: 'east-question-binary',
      title: 'Codex 提问（异步）',
      method: 'agentMessage/asyncQuestion',
      reason: '',
      options: [],
      blocking: false,
      submitted: false,
      questions: [
        {
          id: 'binary',
          header: '确认',
          question: '是否继续？',
          isOther: true,
          options: [
            { label: '同意', description: '' },
            { label: '拒绝', description: '' },
          ],
        },
      ],
    },
  ]
  invalidateCentral()
  await centralPopup.locator('.interaction-banner').getByText('Codex 提问（异步）', { exact: true }).waitFor()
  assert.match(await centralPopup.getByRole('button', { name: '同意', exact: true }).innerText(), /✅/)
  assert.match(await centralPopup.getByRole('button', { name: '拒绝', exact: true }).innerText(), /❌/)
  await centralPopup.getByRole('button', { name: '拒绝', exact: true }).click()
  await centralPopup.locator('.interaction-banner').getByText('已提交，等待确认', { exact: true }).waitFor()
  assert.equal(centralWrites.length, beforeBinary + 1)
  assert.deepEqual(centralWrites.at(-1).answers, { binary: ['拒绝'] })
  resolveCentral('east', 'east-question-binary')
  await centralPopup.waitFor({ state: 'detached' })
  const beforeBannerApproval = centralWrites.length
  peerPending.east = [
    {
      ...approvalFixture('east-banner-accept'),
      method: 'item/permissions/requestApproval',
      title: '权限申请',
      command: '',
      permissions: {
        fileSystem: { entries: [{ access: 'write', path: { type: 'special', value: { kind: 'root' } } }] },
      },
    },
  ]
  invalidateCentral()
  await centralPopup.locator('.interaction-banner').getByText('权限申请', { exact: true }).waitFor()
  assert.equal(await centralPage.locator('.central-interaction-dock').getAttribute('data-tone'), 'danger')
  await centralPopup.locator('.interaction-banner-context').filter({ hasText: '权限：' }).waitFor()
  assert.equal(await centralPopup.locator('.request-card').isVisible(), false)
  await centralPopup.getByRole('button', { name: '同意本次', exact: true }).click()
  await centralPopup.locator('.interaction-banner').getByText('已提交，等待确认', { exact: true }).waitFor()
  assert.equal(centralWrites.length, beforeBannerApproval + 1)
  assert.equal(centralWrites.at(-1).choice, 'accept')
  resolveCentral('east', 'east-banner-accept')
  await centralPopup.waitFor({ state: 'detached' })
  await centralPage.getByRole('button', { name: '会话设置', exact: true }).click()
  await centralPage.getByText('交互设置', { exact: true }).click()
  await centralPage.getByLabel('待处理交互方式').selectOption({ label: '在会话内处理' })
  await centralPage.getByRole('button', { name: '会话设置', exact: true }).click()
  peerPending.east = [
    {
      key: 'east-question',
      title: 'Codex 提问',
      method: 'item/tool/requestUserInput',
      reason: '',
      options: [],
      questions: [
        {
          id: 'q',
          header: 'Fixture',
          question: 'Choose one',
          options: [{ label: 'Fixture option', description: 'Synthetic' }],
        },
      ],
      submitted: false,
    },
  ]
  invalidateCentral()
  const inlineInteraction = centralPage.getByRole('group', { name: '待处理交互' })
  await inlineInteraction.getByText('Codex 提问', { exact: true }).waitFor()
  assert.equal(await centralPopup.count(), 0)
  assert.equal(await centralPage.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
  assert.equal(await inlineInteraction.locator('.question input').count(), 0)
  await inlineInteraction.getByRole('button', { name: /Fixture option/ }).click()
  await inlineInteraction.getByText('已提交，等待确认', { exact: true }).waitFor()
  assert.equal(centralWrites.at(-1).name, 'east')
  assert.deepEqual(centralWrites.at(-1).answers, { q: ['Fixture option'] })
  resolveCentral('east', 'east-question')
  await inlineInteraction.waitFor({ state: 'detached' })
  // Explicit target-scoped creation and lifecycle on a synthetic remote environment.
  await centralPage.getByRole('button', { name: /新建会话/ }).click()
  const newCentral = centralPage.getByRole('dialog', { name: '新建会话', exact: true })
  await newCentral.getByLabel('运行环境').selectOption('east')
  await newCentral.getByRole('button', { name: '加载更多目录' }).click()
  await newCentral.getByLabel('工作目录').selectOption('/fixture/project')
  assert.equal(centralLifecycleWrites.length, 0)
  assert.equal(await centralPage.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
  await newCentral.getByRole('button', { name: '创建会话', exact: true }).click()
  await newCentral.waitFor({ state: 'detached' })
  await centralPage.getByRole('heading', { name: 'Central new fixture', exact: true }).waitFor()
  // The new target's controls and all data stay within the original target/thread.
  await centralPage.getByRole('button', { name: '模型与权限', exact: true }).click()
  const targetSettings = centralPage.getByRole('dialog', { name: '模型与权限设置', exact: true })
  await targetSettings.getByLabel('推理强度').selectOption('medium')
  await targetSettings.getByRole('switch', { name: 'Fast' }).click()
  await targetSettings.getByRole('button', { name: '应用模型', exact: true }).click()
  await targetSettings.waitFor({ state: 'detached' })
  await centralPage.getByRole('button', { name: '模型与权限', exact: true }).click()
  assert.ok(await targetSettings.getByRole('option', { name: /fixture-denied/ }).isDisabled())
  await targetSettings.getByLabel('后续轮次权限模式').selectOption('fixture-safe')
  await targetSettings.getByRole('button', { name: '应用权限模式', exact: true }).click()
  await targetSettings.waitFor({ state: 'detached' })
  await centralPage.getByRole('button', { name: '会话详情', exact: true }).click()
  await centralPage.getByText(/Fixture central goal/).waitFor()
  await centralPage.getByRole('button', { name: '会话详情', exact: true }).click()
  await centralPage.getByRole('button', { name: /队列 ↑/ }).click()
  const targetQueue = centralPage.getByRole('dialog', { name: '原生消息队列' })
  await targetQueue.locator('textarea').fill('Target queue fixture')
  await targetQueue.getByRole('button', { name: '加入队列' }).click()
  await targetQueue.getByText('Target queue fixture', { exact: true }).waitFor()
  await targetQueue.getByRole('button', { name: '编辑' }).click()
  await targetQueue.locator('textarea').fill('Target queue updated')
  await targetQueue.getByRole('button', { name: '保存修改' }).click()
  await targetQueue.getByText('Target queue updated', { exact: true }).waitFor()
  await targetQueue.getByRole('button', { name: '关闭队列' }).click()
  await centralPage
    .locator('.central-control input[type=file]')
    .setInputFiles(fileURLToPath(new URL('../public/icons/icon-192.png', import.meta.url)))
  await centralPage.locator('.central-control .attachment-preview img').waitFor()
  await centralPage.getByLabel('会话消息输入').fill('Target image fixture')
  await centralPage.getByRole('button', { name: '发送', exact: true }).click()
  await centralPage.locator('.central-control .attachment-preview img').waitFor({ state: 'detached' })
  assert.deepEqual(
    centralAuxWrites.map((op) => [op.target, op.action]),
    [
      ['east', 'settings'],
      ['east', 'permissions'],
      ['east', 'queue_add'],
      ['east', 'queue_update'],
      ['east', 'image message'],
    ],
  )
  assert.equal(centralAuxWrites[0].serviceTier, 'priority')
  assert.equal(centralAuxWrites[1].permissions, 'fixture-safe')
  await centralPage.getByRole('button', { name: '返回列表', exact: true }).click()
  await centralPage.getByRole('button', { name: '管理 east · Central new fixture', exact: true }).click()
  const manageCentral = centralPage.getByRole('dialog', { name: '会话管理', exact: true })
  await manageCentral.getByRole('button', { name: '置顶', exact: true }).click()
  await manageCentral.waitFor({ state: 'detached' })
  assert.deepEqual(peerPrefs.east.data.pins, ['created-central'])
  assert.deepEqual(peerPrefs.west.data.pins, [])
  await centralPage.getByRole('button', { name: '管理 east · Central new fixture', exact: true }).click()
  await manageCentral.getByRole('button', { name: '编辑标签', exact: true }).click()
  const centralTags = centralPage.getByRole('dialog', { name: '管理会话标签' })
  await centralTags.getByLabel('标签名称').fill('中心项目')
  await centralTags.getByLabel('标签颜色').selectOption('purple')
  await centralTags.getByRole('button', { name: '添加标签', exact: true }).click()
  await centralTags.getByRole('button', { name: '保存', exact: true }).click()
  await centralTags.waitFor({ state: 'detached' })
  assert.equal(peerPrefs.east.data.tags[0].label, '中心项目')
  assert.deepEqual(peerPrefs.east.data.tagAssignments['created-central'], [peerPrefs.east.data.tags[0].id])
  assert.equal(peerPrefs.west.data.tags?.length ?? 0, 0)
  const centralTagFilter = centralPage.getByLabel('按标签筛选')
  await centralTagFilter.selectOption(JSON.stringify(['east', peerPrefs.east.data.tags[0].id]))
  await centralPage.getByRole('button', { name: '管理 east · Central new fixture', exact: true }).waitFor()
  await centralTagFilter.selectOption('')
  await centralPage.getByRole('button', { name: '管理 east · Central new fixture', exact: true }).click()
  await manageCentral.getByRole('button', { name: '重命名', exact: true }).click()
  await manageCentral.getByLabel('新名称').fill('Central renamed fixture')
  await manageCentral.getByRole('button', { name: '确认重命名', exact: true }).click()
  await manageCentral.waitFor({ state: 'detached' })
  await centralPage.getByRole('button', { name: '管理 east · Central renamed fixture', exact: true }).click()
  await manageCentral.getByRole('button', { name: '归档', exact: true }).click()
  assert.equal(centralLifecycleWrites.length, 2)
  await manageCentral.getByRole('button', { name: '确认归档', exact: true }).click()
  await manageCentral.waitFor({ state: 'detached' })
  await centralPage.getByLabel('会话状态').selectOption('archived')
  await centralPage.getByRole('button', { name: '管理 east · Central renamed fixture', exact: true }).click()
  await manageCentral.getByRole('button', { name: '恢复归档', exact: true }).click()
  await manageCentral.getByRole('button', { name: '确认恢复归档', exact: true }).click()
  await manageCentral.waitFor({ state: 'detached' })
  await centralPage.getByLabel('会话状态').selectOption('all')
  await centralPage.getByRole('button', { name: '管理 east · Central renamed fixture', exact: true }).click()
  await manageCentral.getByRole('button', { name: '永久删除', exact: true }).click()
  assert.equal(centralLifecycleWrites.length, 4)
  await manageCentral.getByRole('button', { name: '确认永久删除', exact: true }).click()
  await manageCentral.waitFor({ state: 'detached' })
  assert.deepEqual(
    centralLifecycleWrites.map((op) => [op.target, op.action]),
    [
      ['east', 'create'],
      ['east', 'rename'],
      ['east', 'archive'],
      ['east', 'unarchive'],
      ['east', 'delete'],
    ],
  )
  // Target-scoped batch selection and explicit confirmation; all deletes are fixture-only.
  await centralPage.locator('.catalog-tools select').first().selectOption('')
  await centralPage.getByRole('button', { name: /共享 ID 会话.*west/ }).waitFor()
  await centralPage.getByRole('button', { name: '批量管理', exact: true }).click()
  const batchPanel = centralPage.getByRole('region', { name: '批量管理', exact: true })
  assert.equal(await batchPanel.getByLabel('批量操作', { exact: true }).inputValue(), 'delete')
  assert.equal(await batchPanel.getByRole('button', { name: '确认永久删除 0 项' }).isEnabled(), false)
  await batchPanel.getByLabel('批量运行环境').selectOption('east')
  assert.equal(
    await centralPage.getByLabel('选择会话 west · 共享 ID 会话', { exact: true }).isEnabled(),
    false,
  )

  assert.equal(await centralPage.locator('.batch-row-check input:checked').count(), 0)
  // Selecting another action and switching back must preserve eligible selections.
  await batchPanel.getByLabel('批量操作', { exact: true }).selectOption('archive')
  await centralPage.getByLabel('选择会话 east · 共享 ID 会话', { exact: true }).check()
  await batchPanel.getByLabel('批量操作', { exact: true }).selectOption('delete')
  assert.equal(
    await centralPage.getByLabel('选择会话 east · 共享 ID 会话', { exact: true }).isChecked(),
    true,
  )
  assert.equal(await batchPanel.locator('.batch-action-row button').innerText(), '确认')
  assert.ok(
    await batchPanel.evaluate((panel) => {
      const env = panel.querySelector('select[aria-label="批量运行环境"]').getBoundingClientRect()
      const op = panel.querySelector('.batch-action-row select').getBoundingClientRect()
      const confirm = panel.querySelector('.batch-action-row button').getBoundingClientRect()
      return (
        Math.abs(env.left - op.left) <= 2 &&
        Math.abs(env.right - confirm.right) <= 2 &&
        op.top > env.bottom &&
        confirm.width < 100
      )
    }),
  )
  assert.equal(centralBatchWrites.length, 0)
  await batchPanel.getByRole('button', { name: '确认永久删除 1 项' }).click()
  await batchPanel.getByText('已确认', { exact: true }).waitFor()
  assert.equal(centralBatchWrites.length, 1)
  assert.equal(centralBatchWrites[0].target, 'east')
  assert.deepEqual(
    centralBatchWrites[0].items.map((i) => i.threadId),
    ['shared'],
  )
  allowCentralHistoryTargets = true
  await batchPanel.getByRole('button', { name: '查看操作记录' }).click()
  const historyPanel = centralPage.getByRole('dialog', { name: '目标操作记录' })
  await historyPanel.getByText('删除 · 已确认', { exact: true }).first().waitFor()
  await historyPanel.getByRole('button', { name: '关闭操作查询' }).click()
  await centralPage.locator('.catalog-tools select').first().selectOption('')
  await centralPage.getByRole('button', { name: /共享 ID 会话.*west/ }).waitFor()
  await centralPage.getByRole('button', { name: '管理 west · 共享 ID 会话', exact: true }).click()
  await manageCentral.getByRole('button', { name: '编辑标签', exact: true }).click()
  await centralTags.getByLabel('标签名称').fill('West project')
  await centralTags.getByRole('button', { name: '添加标签', exact: true }).click()
  // Create the definition without assigning the row; batch below assigns it.
  await centralTags.getByLabel('选择标签 West project').uncheck()
  await centralTags.getByRole('button', { name: '保存', exact: true }).click()
  await centralTags.waitFor({ state: 'detached' })
  await centralPage.getByRole('button', { name: '批量管理', exact: true }).click()
  await batchPanel.getByLabel('批量操作', { exact: true }).selectOption('tag-add')
  await centralPage.getByLabel('选择会话 west · 共享 ID 会话', { exact: true }).check()
  assert.equal(await batchPanel.getByLabel('批量运行环境').inputValue(), 'west')
  assert.equal(
    await centralPage.getByLabel('选择会话 west · 共享 ID 会话', { exact: true }).isChecked(),
    true,
  )
  await batchPanel.getByLabel('批量标签').selectOption({ label: 'West project' })
  await batchPanel.getByRole('button', { name: '确认添加标签 1 项' }).click()
  try {
    await batchPanel.getByText('已确认', { exact: true }).waitFor()
  } catch (error) {
    console.error('Fixture central tag batch state:', (await batchPanel.innerText()).slice(0, 600))
    throw error
  }
  assert.equal(centralBatchWrites.length, 1, 'Preference change never invokes native batch')
  assert.deepEqual(peerPrefs.west.data.tagAssignments.shared, [peerPrefs.west.data.tags[0].id])
  await centralPage.getByRole('button', { name: '关闭批量管理', exact: true }).click()
  await centralPage.getByRole('button', { name: '通知设置', exact: true }).click()
  const notificationPanel = centralPage.getByRole('dialog', { name: '中心通知设置' })
  await notificationPanel.waitFor()
  assert.equal(await notificationPanel.getByRole('button', { name: '启用后台通知' }).count(), 0)
  await notificationPanel.getByRole('button', { name: '关闭通知设置' }).click()
  await centralPage.getByRole('button', { name: '可信设备' }).click()
  await centralPage.getByRole('button', { name: '撤销' }).waitFor()
  centralFailure = true
  await centralPage.getByText('连接异常，正在自动重连…', { exact: true }).waitFor({ timeout: 9000 })
  centralFailure = false
  await centralPage
    .getByText('连接异常，正在自动重连…', { exact: true })
    .waitFor({ state: 'detached', timeout: 10000 })
  await centralPage.getByRole('button', { name: '撤销' }).waitFor()
  centralUser = null
  await centralPage.getByRole('heading', { name: '登录中心服务' }).waitFor({ timeout: 8000 })
  assert.ok(
    centralCalls.every((path) => !path.startsWith('/api/v1/')),
    'Central UI never calls local API',
  )
  await centralPage.close()
  const entryTest = await browser.newPage({ serviceWorkers: 'block' })
  let brokenEntry = 0
  await entryTest.route('**/assets/index-*.js', async (route) => {
    brokenEntry++
    if (brokenEntry <= 2) await route.fulfill({ status: 502, body: 'Gateway temporarily unavailable' })
    else await route.continue()
  })
  await entryTest.route('**/api/**', (route) =>
    route.fulfill({
      json:
        new URL(route.request().url()).pathname === '/api/deployment'
          ? { mode: 'central', apiVersion: 2, stage: 'M4' }
          : { authenticated: false },
    }),
  )
  await entryTest.goto(origin)
  await entryTest.getByText('工作台入口加载失败，请重新加载。', { exact: true }).waitFor()
  assert.equal(brokenEntry, 2, 'Entry module failure has one automatic retry')
  await entryTest.getByRole('link', { name: '重新加载' }).click()
  await entryTest.getByRole('heading', { name: '登录中心服务' }).waitFor()
  await entryTest.close()
}
async function publicShell() {
  const pwa = await browser.newPage()
  await pwa.goto(origin)
  const manifest = await pwa.evaluate(async () => await fetch('/manifest.webmanifest').then((r) => r.json()))
  assert.equal(manifest.display, 'standalone')
  const pwaCheck = await pwa.evaluate(async () => {
    await Promise.race([
      navigator.serviceWorker.ready,
      new Promise((_, reject) => setTimeout(() => reject(new Error('service worker timeout')), 10000)),
    ])
    const keys = await caches.keys()
    const cache = await caches.open(keys.find((k) => k.startsWith('codex-rc-static-')))
    return {
      cachedShell: Boolean(await cache.match('/')),
      cachedApi: Boolean(await cache.match('/api/v1/auth/session')),
    }
  })
  assert.deepEqual(pwaCheck, { cachedShell: true, cachedApi: false })
  await pwa.waitForFunction(() => !!navigator.serviceWorker.controller)
  const probe = await pwa.evaluate(async () => {
    const path = '/assets/frp-recovery-test.js'
    const first = await fetch(path)
    const cache = await caches.open((await caches.keys()).find((k) => k.startsWith('codex-rc-static-')))
    const poisoned = !!(await cache.match(path))
    const next = await fetch(path)
    return { status: first.status, poisoned, recovered: await next.text() }
  })
  assert.deepEqual(probe, { status: 502, poisoned: false, recovered: '/* recovered */' })
  invalidShell = true
  try {
    await pwa.reload()
    assert.equal(await pwa.title(), 'Codex RC', 'An empty 200 from a gateway keeps the last valid shell')
  } finally {
    invalidShell = false
  }
  await pwa.close()
  console.log(
    'PASS: scanning, safe Markdown/code, history, saved thread paging/search/restore with same ID, copy thread ID and floating menu on desktop/mobile, directory groups, tags/migration/inline batch selection, nonmodal interaction dock, quick keyboard approval without switching and automatic close, unread/read, question controls, pin persistence, mobile, model, quota, archive, explicit deletion, shared preferences, appearance, queue, workspace, attachments, child/goal, theme contrast, latest-message position, PWA shell',
  )
}
