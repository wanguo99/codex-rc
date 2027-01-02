import { engine, launchFixtureBrowser } from '../fixture-browser.mjs'
import { fixtureDeployment } from '../fixture-deployment.mjs'
import { createHash } from 'node:crypto'
import { EventEmitter, once } from 'node:events'
import assert from 'node:assert/strict'
import { allSessionActions } from '../session-inspection.mjs'
import { sessionFilter } from '../session-filter.mjs'
import { fileURLToPath } from 'node:url'
import { createFixtureAssetServer } from './fixture-assets.mjs'

// A filtered reorder reuses the participating rows' slots. IDs are local to a target.
function applySessionOrder({ targets, pinned }, preferences, versions) {
  assert.equal(typeof pinned, 'boolean')
  assert.equal(new Set(targets.map((t) => t.targetId)).size, targets.length)
  const rows = []
  for (const item of targets) {
    assert.deepEqual(Object.keys(item).sort(), [
      'connectionEpoch',
      'positions',
      'revision',
      'scope',
      'targetId',
    ])
    const { targetId, connectionEpoch, revision, scope, positions } = item
    const current = preferences[targetId]
    assert.ok(current?.writable && current.scope)
    if (
      connectionEpoch !== versions[targetId].epoch ||
      scope !== current.scope ||
      revision !== current.revision
    )
      return false
    assert.ok(Object.keys(positions).length)
    for (const [id, index] of Object.entries(positions)) {
      assert.equal(current.data.pins.includes(id), pinned)
      rows.push({ current, id, index })
    }
  }
  rows.sort((a, b) => a.index - b.index)
  assert.ok(rows.length >= 2)
  assert.deepEqual(
    rows.map((row) => row.index),
    rows.map((_, i) => i),
  )
  let next =
    1 + Math.max(-1, ...Object.values(preferences).flatMap((p) => Object.values(p.manualRanks ?? {})))
  const slots = [
    ...new Set(rows.map(({ current, id }) => current.manualRanks?.[id]).filter(Number.isInteger)),
  ]
  slots.sort((a, b) => a - b)
  while (slots.length < rows.length) slots.push(next++)
  for (const [i, { current, id }] of rows.entries()) {
    current.manualRanks ??= {}
    current.manualRanks[id] = slots[i]
  }
  for (const { targetId, positions } of targets) {
    const current = preferences[targetId]
    const ids = Object.keys(positions).sort((a, b) => positions[a] - positions[b])
    let index = 0
    current.data.manualOrder = [...new Set(current.data.manualOrder)].map((id) =>
      Object.hasOwn(positions, id) ? ids[index++] : id,
    )
    current.data.manualOrder.push(...ids.slice(index))
    current.revision++
  }
  return true
}

// Scroll only the actual list. A locator click can move the last row out from
// under a fixed notification, masking a broken touch target on mobile.
export async function lastSessionTap(page, inset = 0, lift = 0) {
  await page.waitForFunction(
    ({ inset, lift }) => {
      const list = document.querySelector('.thread-list')
      const dock = document.querySelector('.interaction-window-stack').getBoundingClientRect()
      return (
        list.scrollHeight > list.clientHeight &&
        Math.abs(innerHeight - dock.bottom - Math.max(inset, 8) - lift) < 2 &&
        parseFloat(getComputedStyle(list).paddingBottom) >= dock.height + inset + lift
      )
    },
    { inset, lift },
    { timeout: 5000 },
  )
  await page.locator('.thread-list').evaluate((list) => (list.scrollTop = list.scrollHeight))
  const target = await page
    .locator('.thread-entry .thread-row')
    .last()
    .evaluate((row) => {
      const rect = row.getBoundingClientRect()
      const dock = document.querySelector('.interaction-window-stack').getBoundingClientRect()
      const x = rect.left + 36
      const y = rect.bottom - 5
      const visible = rect.bottom <= dock.top && row.contains(document.elementFromPoint(x, y))
      return { x, y, visible, title: row.querySelector('.session-title-text').innerText }
    })
  assert.ok(target.visible, 'The last session must be reachable above the notification stack')
  return target
}

export async function withWorkspaceFixture(run, options = {}) {
  const root = options.assets ?? fileURLToPath(new URL('../../dist/', import.meta.url))
  const server = await createFixtureAssetServer(root)
  const { origin } = server

  let browser
  try {
    browser = await launchFixtureBrowser()
    const browserContext = await browser.newContext({
      serviceWorkers: options.serviceWorkers ? 'allow' : 'block',
      ...(engine === 'chromium' ? { permissions: ['clipboard-read', 'clipboard-write'] } : {}),
      viewport: options.viewport ?? { width: 1280, height: 800 },
      hasTouch: options.hasTouch ?? false,
      colorScheme: 'light',
    })
    const page = await browserContext.newPage()
    const legacyOperation = '00000000-0000-4000-8000-000000000078'
    await page.addInitScript(() => {
      localStorage.setItem(
        'codex-rc.appearance.v1',
        JSON.stringify({ theme: 'light', themePaletteVersion: 2, width: 372 }),
      )
    })
    let authenticated = false
    let expireOnRead = ''
    let interruptRead = false
    let denyTranscript = false
    let mustChangePassword = true
    let omitWestPage = false
    let westUnavailable = false
    let secondAccount = false
    let enrolledTarget
    let enrolledWindows
    let userCreated = false
    let newUserRole = 'user'
    let roleRequests = 0
    let rejectRoleChange = false
    let newAdminCreated = false
    let newAdminEnabled = true
    let newAdminDeparted = false
    let newAdminReset = false
    let departed = false
    let temporaryPassword = false
    let pendingTicket
    let pendingOpenInvitation
    const openCode = 'synthetic-open-invitation-code-000000000001'
    const ticketCode = 'synthetic-onboarding-code-000000000001'
    const recoveryCode = 'synthetic-personal-recovery-00000000001'
    const adminRecoveryCode = 'synthetic-admin-recovery-code-00000000001'
    let recoveryMethod = null
    const enrollmentAttempts = []
    const environmentWrites = []
    const savedPasswordRevision = '00000000-0000-4000-8000-000000000051'
    const binding = { linuxUser: 'fixture-user', address: '192.0.2.42', port: 22, hostFingerprint: 'fixture' }
    const personal = [options.personal ?? { revision: 0, settings: null }, { revision: 0, settings: null }]
    const promptLibraries = [
      { revision: 0, items: ['账号收藏'] },
      { revision: 0, items: ['另一账号收藏'] },
    ]
    const api = '/api/v2'
    const writes = []
    const scanWrites = []
    const liveSockets = new Set()
    let mostSockets = 0
    const preferenceWrites = []
    const sessionOrderWrites = []
    let conflict = false
    const batches = new Map()
    const contextVersions = new Map()
    const commandRecords = [
      {
        threadId: 'legacy-only',
        operationId: legacyOperation,
        state: 'unknown',
        targetId: 'east',
        action: 'message',
        reviewed: false,
      },
    ]
    const lifecycleWrites = []
    const created = []
    let loseCreation = false
    let pendingCreation
    let loseNext = false
    let rejectNext = false
    const echoed = []
    const commandWrites = []
    const interactionWrites = []
    const settingsWrites = []
    let questionMode = false
    let finishedTiming = false
    let windowFixtures = null
    let incompletePending = false
    const windowWrites = []
    const reading = new Map()
    const preferences = Object.fromEntries(
      ['east', 'west'].map((target) => [
        target,
        {
          scope: target === 'west' ? 'b'.repeat(64) : 'a'.repeat(64),
          revision: 0,
          writable: true,
          data: { pins: [], manualOrder: [], seen: {} },
        },
      ]),
    )
    const reads = []
    let historyContinuationHook
    let controlStatusOverride
    let windowsDirectory
    const row = (id, title, needsAttention = false) => ({
      id,
      title,
      cwd: '/fixture/project',
      source: 'cli',
      model: null,
      updatedAt: 10,
      status: 'idle',
      flags: [],
      pendingCount: needsAttention ? 1 : 0,
      pendingKeys: needsAttention ? ['same-request'] : [],
      needsAttention,
      blockingAttention: needsAttention,
      pendingUncertain: false,
      attached: true,
      attachNote: '',
      canSend: true,
      activeTurnId: null,
    })
    const a = row('shared', '项目 A')
    a.lastInputAt = 30
    a.model = 'fixture-model'
    a.contextRemainingPercent = 64
    a.permissionProfile = 'fixture-profile'
    const a2 = { ...row('auxiliary-id', '辅助项目'), lastInputAt: 10 }
    const b = row('shared', '项目 B', true)
    const older = {
      ...row('older-id', '历史项目'),
      cwd: '/fixture/archive',
      status: 'notLoaded',
      attached: false,
    }
    const targets = ['east', 'west'].map((id) => ({
      id,
      label: id,
      terminalRestricted: id === options.controlOnly,
      kind: 'ssh',
      status: 'unconfigured',
      role: 'owner',
      manageable: true,
      configRevision: 1,
      connectionState: 'online',
    }))
    const versions = {
      east: { epoch: 'east-epoch', revision: 1 },
      west: { epoch: 'west-epoch', revision: 1 },
    }
    const preferenceView = (targetId) => ({
      ...preferences[targetId],
      targetId,
      epoch: versions[targetId].epoch,
    })
    const generatedRows = (target, archived = false) =>
      created
        .filter((item) => item.target === target && !!item.archived === archived)
        .map((item) => item.thread)
    const surfaceCreated = ({ target, thread, record }) => {
      record.state = 'confirmed'
      record.threadId = record.resourceId = thread.id
      created.push({ target, thread })
      versions[target].revision++
    }
    let eventSocket
    let liveSelection = null
    const selections = new EventEmitter()
    function publish() {
      eventSocket?.send(JSON.stringify({ type: 'targets.changed', targets: versions }))
    }
    function updateAttention(active, key = 'same-request', notify = true) {
      b.needsAttention = active
      b.blockingAttention = active
      b.pendingCount = active ? 1 : 0
      b.pendingKeys = active ? [key] : []
      versions.west.revision++
      if (notify) publish()
    }
    await page.routeWebSocket('**' + api + '/events', (socket) => {
      eventSocket = socket
      liveSockets.add(socket)
      mostSockets = Math.max(mostSockets, liveSockets.size)
      socket.onClose(() => liveSockets.delete(socket))
      socket.onMessage((raw) => {
        const value = JSON.parse(raw)
        if (value.type === 'workbench.visibility') return assert.equal(typeof value.visible, 'boolean')
        if (value.type === 'workbench.ping') {
          assert.deepEqual(Object.keys(value).sort(), ['sequence', 'type'])
          const { sequence } = value
          if (options.onProbe) return options.onProbe(socket, sequence)
          return socket.send(JSON.stringify({ type: 'workbench.pong', schemaVersion: 2, sequence }))
        }
        assert.equal(value.type, 'transcript.subscribe')
        liveSelection = value
        selections.emit('change')
      })
      if (!options.holdVersions?.()) publish()
    })
    async function handleApi(route) {
      const req = route.request(),
        url = new URL(req.url()),
        path = url.pathname
      if (req.method() !== 'GET' && !path.endsWith('/scan')) writes.push(path)
      else reads.push(path)
      if (req.method() === 'GET' && path === expireOnRead) {
        expireOnRead = ''
        authenticated = false
        await route.fulfill({ status: 401, json: { detail: 'Fixture device expired' } })
        return
      }
      if (interruptRead && path === api + '/targets') {
        await route.fulfill({ status: 502, body: 'Synthetic gateway interruption' })
        return
      }
      if (
        denyTranscript &&
        req.method() === 'GET' &&
        path === api + '/targets/west/threads/shared/transcript'
      ) {
        await route.fulfill({ status: 403, json: { detail: 'Fixture thread authorization removed' } })
        return
      }
      let json
      if (path === '/api/v2/deployment')
        json = options.deployment?.() ?? fixtureDeployment({ sshTerminal: !!options.terminal })
      else if (path === api + '/auth/session') {
        if (new URL(req.url()).searchParams.get('capabilities') === 'browser-login') {
          return route.fulfill({ json: { authenticated: false, sharedLogin: true } })
        }
        json = {
          authenticated,
          accountTickets: true,
          accountRecovery: true,
          publicRegistration: true,
          manageUpdates: !!options.updates,
          canOffboard: secondAccount,
          ...(authenticated
            ? {
                deviceId: secondAccount ? 'other-device' : (options.deviceId ?? 'fixture-device'),
                mustChangePassword,
                user: {
                  id: secondAccount ? 'other-user' : 'fixture-user',
                  username: 'fixture',
                  platformRole: secondAccount || options.updates ? 'admin' : 'user',
                },
                workspace: {
                  id: secondAccount ? 'other-workspace' : 'fixture-workspace',
                  label: 'Fixture',
                },
              }
            : {}),
        }
      } else if (path === api + '/auth/login' && req.method() === 'POST') {
        assert.deepEqual(req.postDataJSON(), {
          username: 'fixture',
          password: 'synthetic-fixture',
          remember: false,
        })
        authenticated = true
        json = { authenticated: true }
      } else if (path === api + '/auth/password' && req.method() === 'POST') {
        assert.deepEqual(req.postDataJSON(), {
          currentPassword: 'synthetic-fixture',
          newPassword: 'synthetic-replacement',
          remember: false,
        })
        assert.ok(authenticated && mustChangePassword)
        mustChangePassword = false
        json = { authenticated: true }
      } else if (path === api + '/auth/logout' && req.method() === 'POST') {
        authenticated = false
        json = { authenticated: false }
      } else if (path === api + '/auth/account-tickets/consume') {
        const body = req.postDataJSON()
        if (body.purpose === 'recovery') {
          assert.deepEqual(body, {
            purpose: 'recovery',
            username: 'fixture-public',
            code: adminRecoveryCode,
            password: 'synthetic-admin-recovered-password',
          })
        } else
          assert.deepEqual(body, {
            purpose: 'invite',
            username: body.code === openCode ? 'fixture-open-user' : 'fixture-invited',
            code: body.code === openCode ? openCode : ticketCode,
            password: 'synthetic-user-password',
          })
        json = { accepted: true }
      } else if (path === api + '/auth/register') {
        assert.deepEqual(req.postDataJSON(), {
          username: 'fixture-public',
          password: 'synthetic-public-password',
        })
        json = { method: 'code', code: recoveryCode }
      } else if (path === api + '/auth/recover') {
        assert.deepEqual(req.postDataJSON(), {
          username: 'fixture-public',
          password: 'synthetic-reset-password',
          code: recoveryCode,
          question: 'imaginary-place',
          answer: 'synthetic memorable answer for testing',
        })
        json = { accepted: true }
      } else if (!authenticated) {
        await route.fulfill({ status: 401, json: { detail: 'Not authenticated' } })
        return
      } else if (mustChangePassword) {
        await route.fulfill({ status: 403, json: { detail: 'Change password first' } })
        return
      } else if (path.endsWith('/scan') && req.method() === 'POST') {
        assert.deepEqual(req.postDataJSON(), {})
        scanWrites.push(path)
        const target = path.split('/')[4]
        json = {
          total: 2,
          added: 0,
          removed: 0,
          unreadable: 0,
          ...{ targetId: target, epoch: versions[target].epoch },
        }
      } else if (authenticated && path === api + '/enrollment-policy') {
        json = {
          selfService: true,
          canRememberPassword: true,
          directOnly: true,
          windowsAvailable: true,
        }
      } else if (
        authenticated &&
        ['/approved-bindings', '/environment-requests'].some((suffix) => path === api + suffix)
      ) {
        assert.equal(req.method(), 'GET')
        json = { items: [] }
      } else if (secondAccount && path === api + '/ssh-host-check') {
        const body = req.postDataJSON()
        assert.deepEqual(Object.keys(body).sort(), ['address', 'linuxUser', 'port'])
        json = { sshPlatform: body.address === '192.0.2.79' ? 'windows' : 'linux' }
      } else if (secondAccount && path === api + '/enroll-ssh') {
        const body = req.postDataJSON()
        enrollmentAttempts.push(body)
        assert.deepEqual(
          [body.address, body.linuxUser, body.credential.password, body.credential.remember],
          ['192.0.2.42', 'fixture-user', 'synthetic-ssh-secret', true],
        )
        enrolledTarget = {
          id: 'explicit-environment',
          label: '授权环境夹具',
          kind: 'ssh',
          status: 'unconfigured',
          role: 'owner',
          manageable: true,
          connectionState: 'online',
        }
        json = { ...enrolled(body, enrolledTarget.id), epoch: 'initial-epoch' }
      } else if (secondAccount && path === api + '/enroll-windows-ssh') {
        const body = req.postDataJSON()
        assert.deepEqual(Object.keys(body).sort(), ['address', 'credential', 'label', 'port', 'windowsUser'])
        assert.deepEqual(
          [body.windowsUser, body.address, body.credential.password],
          ['WindowsFixture', '192.0.2.79', 'synthetic-windows-secret'],
        )
        assert.equal(body.credential.remember, false)
        enrolledWindows = {
          id: 'windows-fixture',
          label: 'Windows 夹具',
          kind: 'ssh',
          status: 'unconfigured',
          role: 'owner',
          manageable: true,
          connectionState: 'online',
        }
        json = enrolled(body, enrolledWindows.id)
      } else if (secondAccount && path === api + '/targets/windows-fixture/status') {
        json = {
          targetId: enrolledWindows.id,
          state: 'online',
          binding: { ...binding, sshPlatform: 'windows' },
        }
      } else if (secondAccount && path === api + '/targets/windows-fixture/credentials') {
        json = { candidate: null, active: null, canRememberPassword: true }
      } else if (secondAccount && path.startsWith(api + '/targets/explicit-environment/')) {
        assert.ok(enrolledTarget)
        if (path.endsWith('/credentials')) {
          json = {
            candidate: null,
            active: null,
            canRememberPassword: true,
            savedPassword: { revision: savedPasswordRevision, updatedAt: 1 },
          }
        } else if (path.endsWith('/status')) {
          json = {
            targetId: enrolledTarget.id,
            state: enrolledTarget.connectionState,
            binding,
            connectionEpoch: 'fixture-epoch',
          }
        } else if (path.endsWith('/disconnect')) {
          assert.deepEqual(req.postDataJSON(), { connectionEpoch: 'fixture-epoch' })
          environmentWrites.push('disconnect')
          enrolledTarget.connectionState = 'offline'
          json = { targetId: enrolledTarget.id, state: 'offline', binding }
        } else if (path.endsWith('/reconnect')) {
          const body = req.postDataJSON()
          assert.deepEqual(Object.keys(body), ['operationId'])
          assert.ok(body.operationId)
          environmentWrites.push('connect')
          enrolledTarget.connectionState = 'online'
          json = { targetId: enrolledTarget.id, state: 'online', binding }
        } else {
          json = {
            targetId: enrolledTarget.id,
            epoch: 'reconnected-epoch',
            revision: 1,
            items: [],
            complete: true,
          }
        }
      } else if (options.updates && path === api + '/admin/updates') {
        if (req.method() === 'POST') options.updates.push(req.postDataJSON())
        json = {
          channel: 'stable',
          currentCommit: 'a'.repeat(40),
          source: options.localSource ? 'local' : 'github',
          localAvailable: !!options.localSource,
          localCommit: options.localSource ? 'b'.repeat(40) : null,
          latest: '0.1.0',
          checkedAt: 1700000000,
          managed: options.managed ?? true,
          configurable: true,
          period: 'daily',
          strategy: 'notify',
          revision: null,
          ...options.updates.findLast((x) => x.action === 'configure')?.settings,
          installable: options.managed ?? true,
          state:
            options.updates.at(-1)?.action !== 'install'
              ? 'idle'
              : req.method() === 'POST'
                ? 'queued'
                : (options.updateOutcome ?? 'queued'),
          operationId: options.updates.at(-1)?.operationId ?? null,
          error: null,
        }
      } else if (secondAccount && path === api + '/admin/open-invitations') {
        if (req.method() === 'POST') {
          assert.deepEqual(req.postDataJSON(), { expiresInSeconds: 3600 })
          pendingOpenInvitation = { id: 'fixture-open-ticket', expiresAt: 2e9 }
          json = { ...pendingOpenInvitation, code: openCode }
        } else json = { items: pendingOpenInvitation ? [pendingOpenInvitation] : [] }
      } else if (
        secondAccount &&
        path === api + '/admin/account-tickets/fixture-open-ticket' &&
        req.method() === 'DELETE'
      ) {
        pendingOpenInvitation = undefined
        json = { accepted: true }
      } else if (secondAccount && path === api + '/admin/account-tickets') {
        if (req.method() === 'POST') {
          assert.deepEqual(req.postDataJSON(), {
            purpose: 'invite',
            username: 'fixture-invited',
            expiresInSeconds: 3600,
          })
          pendingTicket = {
            id: 'fixture-ticket',
            purpose: 'invite',
            username: 'fixture-invited',
            expiresAt: 2e9,
          }
          json = { ...pendingTicket, code: ticketCode }
        } else json = { items: pendingTicket ? [pendingTicket] : [] }
      } else if (path === api + '/auth/recovery-settings') {
        if (req.method() === 'POST') {
          assert.deepEqual(req.postDataJSON(), {
            method: 'both',
            question: 'imaginary-place',
            answer: 'synthetic memorable answer for testing',
          })
          recoveryMethod = { method: 'both', question: 'imaginary-place' }
          json = { ...recoveryMethod, code: recoveryCode }
        } else json = recoveryMethod ?? { method: null, question: null }
      } else if (secondAccount && path === api + '/admin/users/new-admin' && req.method() === 'PATCH') {
        newAdminEnabled = req.postDataJSON().enabled
        json = {
          id: 'new-admin',
          username: 'new-admin-fixture',
          platformRole: 'admin',
          enabled: newAdminEnabled,
          mustChangePassword: true,
          createdAt: 1,
        }
      } else if (secondAccount && path === api + '/admin/users/new-admin/temporary-password') {
        assert.deepEqual(req.postDataJSON(), { password: 'synthetic-admin-temporary-password' })
        newAdminReset = true
        json = { accepted: true }
      } else if (secondAccount && path === api + '/admin/users/new-admin/offboard') {
        newAdminDeparted = true
        newAdminEnabled = false
        json = {
          id: 'new-admin',
          username: 'new-admin-fixture',
          platformRole: 'user',
          enabled: false,
          departed: true,
          createdAt: 1,
        }
      } else if (secondAccount && path === api + '/admin/users/new-user/temporary-password') {
        assert.deepEqual(req.postDataJSON(), { password: 'synthetic-temporary-password' })
        temporaryPassword = true
        json = { accepted: true }
      } else if (
        secondAccount &&
        path === api + '/admin/account-tickets/fixture-ticket' &&
        req.method() === 'DELETE'
      ) {
        pendingTicket = undefined
        json = { accepted: true }
      } else if (
        secondAccount &&
        path === api + '/admin/users/new-user/offboard' &&
        req.method() === 'POST'
      ) {
        departed = true
        json = { id: 'new-user', username: 'new-fixture', platformRole: 'user', enabled: false, departed }
      } else if (secondAccount && path === api + '/admin/users/new-user/role') {
        assert.equal(req.method(), 'PATCH')
        roleRequests++
        if (rejectRoleChange) {
          rejectRoleChange = false
          await route.fulfill({ status: 409, json: { detail: '角色变更未完成。' } })
          return
        }
        newUserRole = req.postDataJSON().platformRole
        assert.ok(['user', 'admin'].includes(newUserRole))
        json = {
          id: 'new-user',
          username: 'new-fixture',
          platformRole: newUserRole,
          enabled: true,
          createdAt: 1,
        }
      } else if (secondAccount && path === api + '/admin/users') {
        if (req.method() === 'POST') {
          const body = req.postDataJSON()
          if (body.username === 'new-admin-fixture') {
            assert.deepEqual(body, {
              username: 'new-admin-fixture',
              password: 'synthetic-admin-user',
              platformRole: 'admin',
            })
            newAdminCreated = true
            json = {
              id: 'new-admin',
              username: body.username,
              platformRole: 'admin',
              enabled: true,
              mustChangePassword: true,
              createdAt: 1,
            }
          } else {
            assert.deepEqual(body, {
              username: 'new-fixture',
              password: 'synthetic-new-user',
              platformRole: 'user',
            })
            userCreated = true
            json = {
              id: 'new-user',
              username: body.username,
              platformRole: 'user',
              enabled: true,
              createdAt: 1,
            }
          }
        } else
          json = {
            items: [
              { id: 'other-user', username: 'fixture', platformRole: 'admin', enabled: true, createdAt: 1 },
              ...(userCreated
                ? [
                    {
                      id: 'new-user',
                      username: 'new-fixture',
                      platformRole: newUserRole,
                      enabled: !departed,
                      mustChangePassword: temporaryPassword,
                      departed,
                      createdAt: 1,
                    },
                  ]
                : []),
              ...(newAdminCreated
                ? [
                    {
                      id: 'new-admin',
                      username: 'new-admin-fixture',
                      platformRole: newAdminDeparted ? 'user' : 'admin',
                      enabled: newAdminEnabled,
                      departed: newAdminDeparted,
                      mustChangePassword: true,
                      createdAt: 1,
                    },
                  ]
                : []),
            ],
          }
      } else if (path.endsWith('/directories')) {
        const target = path.split('/')[4]
        const cursor = url.searchParams.get('cursor')
        if (cursor) assert.equal(cursor, target + '-next')
        json = {
          targetId: target,
          epoch: versions[target].epoch,
          paths: [
            target === 'west' && windowsDirectory
              ? cursor
                ? windowsDirectory
                : 'D:\\'
              : cursor
                ? '/fixture/' + target + '-page-two'
                : '/fixture/' + target + '-project',
          ],
          nextCursor: cursor ? null : target + '-next',
        }
      } else if (path.endsWith('/status')) {
        const target = path.split('/')[4]
        json = {
          targetId: target,
          binding:
            target === 'west' && windowsDirectory
              ? { targetId: target, sshPlatform: 'windows', socketPath: 'windows-default' }
              : { targetId: target, socketPath: '/fixture/runtime/remote socket.sock' },
        }
      } else if (path.endsWith('/batch') && req.method() === 'POST') {
        const target = path.split('/')[4]
        const body = req.postDataJSON()
        assert.equal(target, 'west')
        assert.equal(body.connectionEpoch, versions[target].epoch)
        assert.equal(body.confirmed, true)
        assert.match(body.batchId, /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i)
        assert.ok(!batches.has(body.batchId), 'Never resend a batch to reconcile it')
        assert.equal(new Set(body.items.map((item) => item.operationId)).size, body.items.length)
        lifecycleWrites.push({ path, body, action: body.action, target })
        const items = body.items.map(({ threadId, operationId, archived }) => {
          assert.ok(operationId)
          assert.equal(archived, body.action === 'unarchive')
          const item = created.find((entry) => entry.target === target && entry.thread.id === threadId)
          assert.ok(item)
          const operationState = threadId.split('-').at(-1)
          const state =
            threadId.startsWith('created-') || operationState === 'accepted' ? 'confirmed' : operationState
          if (state === 'confirmed') {
            if (body.action === 'delete') created.splice(created.indexOf(item), 1)
            else item.archived = body.action === 'archive'
          }
          if (state !== 'skipped')
            commandRecords.push({
              threadId,
              operationId,
              state,
              targetId: target,
              action: body.action,
              reviewed: false,
            })
          return { threadId, operationId, state, reviewed: false, deleteBlock: null }
        })
        versions.west.revision++
        json = {
          targetId: target,
          epoch: versions[target].epoch,
          batchId: body.batchId,
          action: body.action,
          items,
        }
        batches.set(body.batchId, json)
      } else if (/\/batches\/[^/]+$/.test(path) && req.method() === 'GET') {
        json = batches.get(path.split('/').at(-1))
        if (!json || json.targetId !== path.split('/')[4]) {
          await route.fulfill({ status: 404, json: { detail: 'Fixture batch unknown' } })
          return
        }
      } else if (
        /\/threads\/(?:created-\d+|batch-[a-z]+|delete-blocked)(?:\/(rename|archive|unarchive))?$/.test(
          path,
        ) &&
        req.method() !== 'GET'
      ) {
        const target = path.split('/')[4]
        const id = path.split('/')[6]
        const item = created.find((entry) => entry.target === target && entry.thread.id === id)
        assert.ok(item)
        const action =
          req.method() === 'DELETE' ? 'delete' : req.method() === 'PATCH' ? 'rename' : path.split('/').at(-1)
        const body = req.postDataJSON()
        assert.equal(body.connectionEpoch, versions[target].epoch)
        assert.ok(body.operationId)
        lifecycleWrites.push({ path, body, action, target })
        if (id === 'delete-blocked' && action === 'delete') {
          assert.equal(body.confirmId, id)
          const result = {
            targetId: target,
            threadId: id,
            operationId: body.operationId,
            action,
            state: 'rejected',
            reviewed: false,
            deleteBlock: { reason: 'active_references', activeReferenceCount: 2 },
          }
          commandRecords.push(result)
          await route.fulfill({ json: result })
          return
        }
        if (id === 'batch-rejected') {
          await route.fulfill({ status: 422, json: { detail: 'Fixture rejection' } })
          return
        }
        if (id === 'batch-unknown') {
          commandRecords.push({
            threadId: id,
            targetId: target,
            operationId: body.operationId,
            action,
            state: 'unknown',
            reviewed: false,
          })
          await route.fulfill({ status: 503, json: { detail: 'Fixture result lost' } })
          return
        }
        assert.notEqual(id, 'batch-skipped')
        if (action === 'rename') {
          assert.equal(body.archived, false)
          item.thread.title = body.name
        } else if (action === 'delete') {
          assert.equal(body.confirmId, id)
          assert.equal(body.archived, false)
          created.splice(created.indexOf(item), 1)
          preferences[target].data.pins = preferences[target].data.pins.filter((pin) => pin !== id)
          delete preferences[target].manualRanks?.[id]
          preferences[target].revision++
        } else item.archived = action === 'archive'
        versions[target].revision++
        json = {
          accepted: true,
          targetId: target,
          threadId: id,
          operationId: body.operationId,
          action,
          state: 'confirmed',
          reviewed: false,
        }
        commandRecords.push(json)
      } else if (path.endsWith('/threads') && req.method() === 'POST') {
        const target = path.split('/')[4]
        assert.equal(target, 'west')
        const body = req.postDataJSON()
        const expectedDirectory = options.creationDirectory ?? {
          cwd: windowsDirectory || '/fixture/west-page-two',
        }
        assert.deepEqual(body, {
          ...expectedDirectory,
          connectionEpoch: versions[target].epoch,
          operationId: body.operationId,
        })
        assert.ok(body.operationId)
        const thread = row('created-' + (created.length + 1), '空白会话 ' + (created.length + 1))
        thread.cwd = body.cwd
        const record = {
          accepted: true,
          targetId: target,
          threadId: null,
          operationId: body.operationId,
          action: 'create',
          state: 'unknown',
          reviewed: false,
          updatedAt: 1,
        }
        lifecycleWrites.push({ path, body })
        commandRecords.push(record)
        if (loseCreation) {
          pendingCreation = { target, thread, record }
          await route.fulfill({ status: 503, json: { detail: 'Fixture response lost' } })
          return
        }
        surfaceCreated({ target, thread, record })
        json = record
      } else if (path.endsWith('/resume') && req.method() === 'POST') {
        const target = path.split('/')[4]
        const thread = [a, a2, older].find((row) => path.endsWith('/threads/' + row.id + '/resume'))
        assert.ok(thread)
        assert.equal(target, thread === older ? 'west' : 'east')
        const body = req.postDataJSON()
        assert.deepEqual(body, { connectionEpoch: versions[target].epoch, operationId: body.operationId })
        lifecycleWrites.push({ path, body })
        thread.status = 'idle'
        thread.attached = true
        thread.canSend = true
        json = {
          accepted: true,
          targetId: target,
          threadId: thread.id,
          resourceId: thread.id,
          operationId: body.operationId,
          action: 'resume',
          state: 'confirmed',
          reviewed: false,
          thread,
        }
        commandRecords.push(json)
      } else if (path.endsWith('/models')) {
        json = {
          available: true,
          provider: 'fixture',
          items: [
            {
              model: 'fixture-model',
              displayName: '合成模型',
              supportedReasoningEfforts: [{ reasoningEffort: 'medium' }],
            },
            {
              model: 'fixture-next',
              displayName: '第二模型',
              defaultReasoningEffort: 'high',
              supportedReasoningEfforts: [{ reasoningEffort: 'high' }],
              serviceTiers: [{ id: 'fast', name: 'Fast' }],
            },
          ],
        }
      } else if (path.endsWith('/permission-profiles')) {
        json = {
          current: a.permissionProfile,
          items: [
            { id: 'fixture-profile', allowed: true },
            { id: 'fixture-narrow', allowed: true },
            { id: 'restricted-fixture', allowed: false },
          ],
        }
      } else if (path.endsWith('/settings') && req.method() === 'PATCH') {
        const target = path.split('/')[4]
        const id = path.split('/')[6]
        const body = req.postDataJSON()
        assert.equal(target, 'east')
        assert.equal(id, a.id)
        assert.equal(body.connectionEpoch, versions.east.epoch)
        const action = 'permissions' in body ? 'permissions' : 'settings'
        const op = {
          targetId: target,
          threadId: id,
          operationId: body.operationId,
          action,
          state: 'confirmed',
          reviewed: false,
          updatedAt: 1,
          accepted: true,
        }
        assert.ok(body.operationId)
        if (action === 'settings') {
          a.model = body.model
          a.reasoningEffort = body.effort
          a.serviceTier = body.serviceTier
        } else a.permissionProfile = body.permissions
        commandRecords.push(op)
        settingsWrites.push(body)
        json = op
      } else if (path.endsWith('/limits')) {
        json = {
          available: true,
          updatedAt: Math.floor(Date.now() / 1000),
          items: [
            {
              id: 'fixture-quota',
              label: '合成额度',
              windows: [
                {
                  kind: 'primary',
                  durationMinutes: 300,
                  usedPercent: path.includes('/west/') ? 70 : 25,
                  resetsAt: path.includes('/west/') ? 2000003600 : 2000000000,
                },
                { kind: 'secondary', durationMinutes: 10080, usedPercent: 40, resetsAt: 2000600000 },
              ],
            },
          ],
        }
      } else if (path.endsWith('/interactions')) {
        const target = path.split('/')[4]
        const id = path.split('/')[6]
        const isB = target === 'west'
        const requests = windowFixtures
          ? windowFixtures[target]
          : isB && b.needsAttention
            ? [
                {
                  key: b.pendingKeys[0],
                  method: questionMode
                    ? 'item/tool/requestUserInput'
                    : 'item/commandExecution/requestApproval',
                  title: questionMode ? '合成问答' : '合成审批',
                  reason: '模拟交互',
                  submitted: false,
                  options: questionMode ? [] : ['accept', 'decline'],
                  ...(questionMode
                    ? {
                        questions: [
                          {
                            id: 'q1',
                            header: '测试问题',
                            question: '请选择合成选项',
                            isOther: false,
                            options: [
                              { label: '继续测试', description: 'fixture' },
                              { label: '结束测试', description: 'fixture' },
                            ],
                          },
                        ],
                      }
                    : {}),
                  command: 'echo fixture',
                  cwd: '/fixture/project',
                  contextIncomplete: false,
                },
              ]
            : []
        json = {
          pending: requests.map((request) => {
            const scope = [target, versions[target].epoch, id, request.key]
            const signed =
              request.method === 'agentMessage/asyncQuestion'
                ? {
                    ...request,
                    dismissVersion: undefined,
                    responseDisabled: false,
                    activeTurnId: (target === 'east' ? a : b).activeTurnId,
                  }
                : request
            const contextVersion =
              'contextVersion' in request
                ? request.contextVersion
                : createHash('sha256')
                    .update(JSON.stringify([scope, signed]))
                    .digest('hex')
            contextVersions.set(JSON.stringify(scope), contextVersion)
            return { ...request, contextVersion }
          }),
          needsAttention: requests.length > 0,
          attached: true,
          pendingUncertain: false,
          ...{ targetId: target, threadId: id, epoch: versions[target].epoch },
        }
      } else if (/\/interactions\/[^/]+\/responses$/.test(path)) {
        const target = path.split('/')[4]
        const id = path.split('/')[6]
        const body = req.postDataJSON()
        const key = path.split('/').at(-2)
        const versionKey = JSON.stringify([target, versions[target].epoch, id, key])
        const submitted = windowFixtures?.[target].find((request) => request.key === key)
        assert.match(body.contextVersion, /^[0-9a-f]{64}$/)
        if (body.dismiss === true) {
          assert.equal(req.method(), 'POST')
          assert.deepEqual(Object.keys(body).sort(), [
            'connectionEpoch',
            'contextVersion',
            'dismiss',
            'operationId',
          ])
          assert.equal(submitted?.method, 'agentMessage/asyncQuestion')
          assert.equal(submitted.blocking, false)
          assert.equal(submitted.questions.length, 1)
          assert.equal(body.contextVersion, submitted.dismissVersion)
        } else {
          assert.equal(body.contextVersion, contextVersions.get(versionKey))
          assert.ok(!submitted?.responseDisabled)
        }
        if (windowFixtures) {
          assert.ok(submitted)
          assert.equal(body.connectionEpoch, versions[target].epoch)
          assert.equal(id, 'shared')
          windowWrites.push({ target, key, body })
          windowFixtures[target] = windowFixtures[target].filter((request) => request.key !== key)
          if (body.dismiss === true) {
            const remaining = windowFixtures[target]
            Object.assign(target === 'east' ? a : b, {
              needsAttention: remaining.length > 0,
              blockingAttention: remaining.some((request) => request.blocking !== false),
              pendingKeys: remaining.map((request) => request.key),
              pendingCount: remaining.length,
            })
          }
          versions[target].revision++
          publish()
        } else {
          assert.equal(target, 'west')
          assert.equal(id, b.id)
          assert.equal(body.connectionEpoch, versions.west.epoch)
          assert.equal(path.split('/').at(-2), b.pendingKeys[0])
          if (questionMode) assert.deepEqual(body.answers, { q1: ['继续测试'] })
          else assert.equal(body.choice, 'accept')
          interactionWrites.push({ target, id, body })
          updateAttention(false)
        }
        assert.ok(body.operationId)
        const op = {
          targetId: target,
          threadId: id,
          operationId: body.operationId,
          action: 'interaction',
          state: 'confirmed',
          reviewed: false,
          updatedAt: 1,
          accepted: true,
        }
        commandRecords.push(op)
        json = op
      } else if (path.endsWith('/control')) {
        const target = path.split('/')[4]
        const id = path.split('/')[6]
        // Explicit undefined omits the top-level version from the JSON response.
        const {
          attachmentPending = false,
          quotaRecovery = null,
          inputVersion,
          serialMessages,
          projectDirectoryVersion,
          ...overrides
        } = { projectDirectoryVersion: 'a'.repeat(64), ...controlStatusOverride }
        const thread = [older, ...(target === 'east' ? [a, a2] : [b]), ...generatedRows(target)].find(
          (thread) => thread.id === id,
        )
        json = {
          targetId: target,
          epoch: versions[target].epoch,
          attachmentPending,
          inputVersion,
          serialMessages,
          projectDirectoryVersion,
          quotaRecovery,
          thread: thread && { ...thread, ...overrides },
        }
      } else if (path.endsWith('/operation-history')) {
        const target = path.split('/')[4]
        const filterThread = url.searchParams.get('threadId')
        const filterState = url.searchParams.get('state')
        json = {
          items: commandRecords.filter(
            (item) =>
              item.targetId === target &&
              !item.lookupOnly &&
              (!filterThread || filterThread === item.threadId) &&
              (!filterState || filterState === item.state),
          ),
          nextCursor: null,
        }
      } else if (path.endsWith('/operations')) {
        json = {
          items: commandRecords.filter(
            (op) =>
              op.targetId === path.split('/')[4] &&
              (url.searchParams.has('threadId')
                ? op.threadId === url.searchParams.get('threadId')
                : op.action === 'create'),
          ),
        }
      } else if (/\/operations\/[^/]+\/review$/.test(path) && req.method() === 'POST') {
        const id = path.split('/').at(-2)
        const op = commandRecords.find(
          (item) => item.operationId === id && item.targetId === path.split('/')[4],
        )
        assert.equal(op.state, 'unknown')
        assert.equal(op.targetId, path.split('/')[4])
        op.reviewed = true
        json = op
      } else if (/\/operations\/[^/]+$/.test(path)) {
        const id = path.split('/').at(-1)
        const op = commandRecords.find(
          (item) => item.operationId === id && item.targetId === path.split('/')[4],
        )
        if (!op) {
          await route.fulfill({ status: 404, json: { detail: 'Fixture unknown' } })
          return
        }
        json = op
      } else if (req.method() === 'POST' && /\/(messages|interrupt)$/.test(path)) {
        const target = path.split('/')[4]
        const id = path.split('/')[6]
        const action = path.endsWith('/messages') ? 'message' : 'interrupt'
        const body = req.postDataJSON()
        assert.equal(target, 'east')
        assert.equal(id, a.id)
        assert.equal(body.connectionEpoch, versions.east.epoch)
        assert.equal(body.expectedTurnId, a.activeTurnId)
        assert.ok(body.operationId)
        const op = {
          targetId: target,
          threadId: id,
          operationId: body.operationId,
          action,
          state: loseNext ? 'unknown' : rejectNext ? 'rejected' : 'confirmed',
          reviewed: false,
          updatedAt: 1,
          accepted: true,
        }
        commandRecords.push(op)
        commandWrites.push({ action, body })
        if (rejectNext) {
          rejectNext = false
          await route.fulfill({
            status: 409,
            json: {
              detail: 'Fixture rejected',
              code: 'WRITE_REJECTED',
              phase: 'before_dispatch',
              nextAction: 'correct',
            },
          })
          return
        }
        if (loseNext) {
          loseNext = false
          await route.fulfill({ status: 503, json: { detail: 'Fixture response lost' } })
          return
        }
        if (action === 'message') {
          echoed.push({
            id: 'sent-' + body.operationId,
            type: 'userMessage',
            text: [
              body.text,
              ...(body.files ?? []).map((file) => '文件附件 ' + file.name + '\n' + file.content),
              ...(body.images ?? []).map(() => '[image]'),
            ]
              .filter(Boolean)
              .join('\n'),
            imageLines: body.images?.map(
              (_, i) =>
                [body.text, ...(body.files ?? []).map((file) => file.name + '\n' + file.content)]
                  .filter(Boolean)
                  .flatMap((t) => t.split('\n')).length + i,
            ),
            clientId: body.operationId,
            startedAtMs: Date.now(),
          })
          a.status = 'active'
          a.activeTurnId = 'fixture-active'
          a.activeTurnStartedAt = Math.floor(Date.now() / 1000) - 195
        } else {
          a.status = 'idle'
          a.activeTurnId = null
          a.activeTurnStartedAt = null
        }
        json = op
      } else if (path === api + '/appearance') {
        const current = personal[secondAccount ? 1 : 0]
        if (req.method() === 'PUT') {
          const body = req.postDataJSON()
          if (body.revision !== current.revision)
            return route.fulfill({ status: 409, json: { detail: '设置已变更' } })
          current.revision++
          current.settings = body.settings
        }
        json = current
      } else if (path === api + '/notifications') {
        json = { enabled: false, bark: false, publicKey: 'BAAA' }
      } else if (path === api + '/prompts') {
        const current = promptLibraries[secondAccount ? 1 : 0]
        if (req.method() === 'PUT') {
          const body = req.postDataJSON()
          assert.equal(body.revision, current.revision)
          current.revision++
          current.items = body.items
        }
        json = current
      } else if (path.endsWith('/reading')) {
        const current = reading.get(path) ?? { revision: 0, mark: null }
        if (req.method() === 'PATCH') {
          const body = req.postDataJSON()
          assert.equal(body.revision, current.revision)
          current.mark = body.mark
          current.revision++
          reading.set(path, current)
        }
        json = current
      } else if (path === api + '/session-order') {
        assert.equal(req.method(), 'PATCH')
        const body = req.postDataJSON()
        sessionOrderWrites.push(body)
        assert.deepEqual(Object.keys(body).sort(), ['pinned', 'targets'])
        if (!applySessionOrder(body, preferences, versions))
          return route.fulfill({ status: 409, json: { detail: 'Fixture CAS conflict' } })
        json = body.targets.map(({ targetId }) => preferenceView(targetId))
      } else if (path.endsWith('/preferences')) {
        const target = path.split('/')[4]
        const current = preferences[target]
        assert.ok(current)
        if (req.method() === 'PATCH') {
          const body = req.postDataJSON()
          preferenceWrites.push({ target, body })
          assert.deepEqual(Object.keys(body.data).sort(), ['manualOrder', 'pins', 'seen'])
          assert.equal(body.scope, current.scope)
          assert.equal(body.connectionEpoch, versions[target].epoch)
          if (conflict || body.revision !== current.revision) {
            conflict = false
            current.revision++
            await route.fulfill({ status: 409, json: { detail: 'Fixture CAS conflict' } })
            return
          }
          for (const id of Object.keys(current.manualRanks ?? {}))
            if (current.data.pins.includes(id) !== body.data.pins.includes(id)) delete current.manualRanks[id]
          current.revision++
          current.data = body.data
        }
        json = preferenceView(target)
      } else if (path === api + '/targets')
        json = {
          items: secondAccount ? [enrolledTarget, enrolledWindows].filter(Boolean) : targets,
        }
      else if (/\/active-threads$/.test(path)) {
        const target = path.split('/')[4]
        if (secondAccount || !versions[target]) {
          await route.fulfill({ status: 404, json: { detail: 'Fixture unavailable' } })
          return
        }
        const rows =
          target === 'east'
            ? a.status === 'notLoaded'
              ? [a2]
              : [a, a2]
            : omitWestPage
              ? []
              : [b, ...generatedRows(target), ...(older.attached ? [older] : [])]
        json = {
          targetId: target,
          epoch: versions[target].epoch,
          loadedIds: rows.map((item) => item.id),
          loadedComplete: true,
          nextCursor: null,
          threads: rows,
        }
      } else if (
        path === api + '/threads' ||
        (!url.searchParams.has('cursor') &&
          (path === api + '/targets/west/threads' || path === api + '/targets/east/threads'))
      ) {
        json = {
          items: (secondAccount ? [] : targets).map((t) => ({
            targetId: t.id,
            label: t.label,
            available: !(westUnavailable && t.id === 'west'),
            page: {
              targetId: t.id,
              epoch: versions[t.id].epoch,
              loadedIds:
                t.id === 'east'
                  ? a.status === 'notLoaded'
                    ? [a2.id]
                    : ['shared', a2.id]
                  : [
                      'shared',
                      ...generatedRows(t.id).map((thread) => thread.id),
                      ...(older.attached ? [older.id] : []),
                    ],
              loadedComplete: true,
              nextCursor: t.id === 'west' ? 'older' : null,
              threads: (url.searchParams.get('archived') === 'true'
                ? generatedRows(t.id, true)
                : t.id === 'west' && omitWestPage
                  ? []
                  : t.id === 'east'
                    ? a.status === 'notLoaded' && !url.searchParams.get('search')
                      ? [a2]
                      : [a, a2]
                    : [
                        b,
                        ...generatedRows(t.id),
                        ...(url.searchParams.get('search') === older.id ? [older] : []),
                      ]
              ).filter(
                (r) =>
                  !url.searchParams.get('search') ||
                  r.id === url.searchParams.get('search') ||
                  r.title.includes(url.searchParams.get('search')),
              ),
            },
          })),
        }
        if (path !== api + '/threads') {
          const group = json.items.find((item) => item.targetId === path.split('/')[4])
          if (!group?.available) {
            await route.fulfill({
              status: 503,
              json: { code: 'TARGET_READ_UNAVAILABLE', detail: 'Fixture target offline' },
            })
            return
          }
          json = group.page
        }
      } else if (path === api + '/targets/west/threads') {
        assert.equal(url.searchParams.get('cursor'), 'older')
        if (historyContinuationHook && !(await historyContinuationHook())) {
          await route.abort('aborted').catch(() => {})
          return
        }
        json = {
          targetId: 'west',
          epoch: versions.west.epoch,
          loadedIds: [],
          loadedComplete: true,
          nextCursor: null,
          threads: [older],
        }
      } else if (/\/message-time$/.test(path)) {
        const [, , , , target, , threadId] = path.split('/')
        json = { targetId: target, threadId, epoch: versions[target].epoch, lastMessageAt: 1700000000 }
      } else if (/\/pending$/.test(path)) {
        const target = path.split('/')[4]
        const version = versions[target]
        // A pending read can reach the fixture after its target was revoked.
        if (!version) return route.fulfill({ status: 404, json: { detail: 'Fixture unavailable' } })
        const requests = windowFixtures?.[target]
        const pendingKeys = requests
          ? requests.map((request) => request.key)
          : target === 'west' && b.needsAttention
            ? b.pendingKeys
            : []
        json = {
          targetId: target,
          epoch: version.epoch,
          revision: version.revision,
          complete: !incompletePending,
          items: pendingKeys.length
            ? [
                {
                  threadId: 'shared',
                  title: target === 'east' ? a.title : b.title,
                  pendingKeys,
                  pendingCount: pendingKeys.length,
                  pendingUncertain: false,
                  attached: true,
                  blockingAttention: true,
                },
              ]
            : [],
        }
      } else if (path.endsWith('/threads/older-id/history-search') && req.method() === 'POST') {
        assert.equal(req.postDataJSON().query, '最近消息')
        assert.equal(req.postDataJSON().archived, false)
        assert.equal(req.postDataJSON().cursor, null)
        json = {
          matches: [{ turnId: 'turn', itemId: 'reply', role: 'assistant', excerpt: '合成历史匹配' }],
          scanned: 12,
          partialCount: 0,
          nextCursor: null,
          limitReached: false,
        }
      } else if (path.endsWith('/threads/older-id/items/reply')) {
        assert.equal(url.searchParams.get('offset'), '0')
        assert.equal(url.searchParams.get('turnId'), 'turn')
        assert.equal(url.searchParams.get('field'), 'text')
        json = { text: '合成历史原文', nextOffset: null }
      } else if (path.endsWith('/threads/older-id/details')) {
        const target = path.split('/')[4]
        assert.equal(target, 'west')
        json = {
          targetId: target,
          epoch: versions[target].epoch,
          threadId: older.id,
          thread: older,
          children: {
            items: [{ id: 'fixture-child', title: '合成子会话', role: 'worker', status: 'idle' }],
            more: false,
          },
          goal: { goal: { objective: '合成任务目标', status: 'active' } },
        }
      } else if (path.endsWith('/threads/older-id/children')) {
        json = {
          items: [{ id: 'fixture-child', title: '合成子会话', role: 'worker', status: 'idle' }],
          more: false,
        }
      } else if (path.endsWith('/threads/older-id/goal')) {
        json = { goal: { objective: '合成任务目标', status: 'active' } }
      } else if (path.endsWith('/turns/next-turn/activity')) {
        json = { items: [], nextCursor: null }
      } else if (path.endsWith('/activity')) {
        json = {
          items: [
            {
              id: 'command',
              type: 'commandExecution',
              text: '合成执行记录',
              output: 'fixture output',
              status: 'completed',
              truncatedOutput: true,
            },
          ],
          nextCursor: null,
        }
      } else if (path.includes('/items/sent-')) {
        assert.equal(url.searchParams.get('images'), 'true')
        const item = echoed.find((row) => path.endsWith('/' + row.id))
        json = {
          text: '',
          nextOffset: null,
          totalLength: 0,
          images: item.imageLines.map(
            () =>
              'data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAEAAgDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAf/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFAEBAAAAAAAAAAAAAAAAAAAAAP/EABQRAQAAAAAAAAAAAAAAAAAAAAD/2gAMAwEAAhEDEQA/AL+AD//Z',
          ),
        }
      } else if (path.endsWith('/items/command')) {
        assert.equal(url.searchParams.get('turnId'), 'turn')
        assert.equal(url.searchParams.get('field'), 'output')
        const offset = Number(url.searchParams.get('offset'))
        assert.ok(offset === 0 || offset === 4)
        json = offset === 0 ? { text: '完整合成', nextOffset: 4 } : { text: '输出', nextOffset: null }
      } else if (path.endsWith('/transcript')) {
        const target = path.split('/')[4]
        const id = path.split('/')[6]
        if (id.startsWith('created-')) {
          await route.fulfill({ json: { turns: [], nextCursor: null } })
          return
        }
        const name = target === 'east' ? 'A' : 'B'
        const earlier = url.searchParams.get('cursor') === 'older-messages'
        json = {
          turns: [
            {
              id: earlier ? 'earlier-turn' : 'turn',
              status: earlier || name !== 'A' || finishedTiming ? 'completed' : 'inProgress',
              ...(name === 'A' && !earlier && finishedTiming
                ? { startedAt: 1765100000, completedAt: 1765100330, durationMs: 330000 }
                : {}),
              hasActivity: !earlier,
              items: earlier
                ? Array.from({ length: 10 }, (_, i) => ({
                    id: 'old-' + i,
                    type: 'agentMessage',
                    text: '历史消息 ' + name + ' ' + i,
                  }))
                : [
                    { id: 'input', type: 'userMessage', text: '历史输入 ' + name },
                    ...Array.from({ length: 10 }, (_, i) => ({
                      id: 'recent-' + i,
                      type: 'agentMessage',
                      text: '最新片段 ' + name + ' ' + i + '。'.repeat(100),
                    })),
                    { id: 'reply', type: 'agentMessage', text: '项目 ' + name + ' 最近消息' },
                    ...(name === 'A' ? echoed : []),
                  ],
            },
          ],
          nextCursor: earlier ? null : 'older-messages',
          targetId: target,
          epoch: versions[target].epoch,
          threadId: id,
        }
      } else {
        await route.fulfill({ status: 404, json: { detail: 'Fixture endpoint unavailable' } })
        return
      }
      if (path.endsWith('/pending')) await options.beforePendingResponse?.(json)
      await route.fulfill({ json })
    }
    if (options.serviceWorkers) server.serveApi(handleApi)
    else await page.route('**/api/**', handleApi)
    const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
    const managementRow = (title, target = 'west') =>
      page
        .locator(`.thread-entry[data-session-key^='["${target}",']`)
        .filter({ has: page.getByText(title, { exact: true }) })
    async function openFullManagement(title, target = 'west') {
      const thread = managementRow(title, target).locator('.thread-row')
      const header = page.getByRole('button', { name: '当前会话更多操作', exact: true })
      if (!(await header.isVisible()) || (await thread.getAttribute('aria-current')) !== 'true') {
        await showSessionList()
        await thread.click()
      }
      await header.click()
    }
    async function managePreference(title, target, action) {
      if (action === '置顶会话' || action === '取消置顶') {
        await showSessionList()
        const row = managementRow(title, target)
        await row.locator('.row-more').click()
        await row
          .locator('.row-quick-actions')
          .getByRole('button', { name: action === '置顶会话' ? '置顶' : action, exact: true })
          .click()
      } else {
        await openFullManagement(title, target)
        const actions = await allSessionActions(menu)
        await actions.getByRole('button', { name: action, exact: true }).click()
      }
    }
    async function showSessionList() {
      // Viewport resize can resolve before the matchMedia handler switches the workspace.
      if (page.viewportSize().width <= 760) await page.locator('.workspace.mobile-layout').waitFor()
      const back = page.getByTitle('返回会话列表', { exact: true })
      if (await back.isVisible()) await back.click()
      await page.getByRole('complementary', { name: '会话列表', exact: true }).waitFor()
    }
    const sessionRow = (title) =>
      page.locator('.thread-entry').filter({ has: page.getByText(title, { exact: true }) })
    const deviceFilter = sessionFilter(page, 'device')
    const statusFilter = sessionFilter(page, 'status')
    async function assertCompactFilters() {
      const group = page.getByRole('group', { name: '会话筛选', exact: true })
      await group.waitFor()
      const layout = await group.evaluate((element) => {
        const selects = [...element.querySelectorAll('select')]
        const bounds = selects.map((select) => select.getBoundingClientRect())
        const rect = element.getBoundingClientRect()
        return {
          count: selects.length,
          names: [...selects[0].options].map((option) => option.textContent.trim()),
          defaultValue: selects[1].options[0].textContent.trim(),
          row: bounds.every(
            (r) => Math.abs(r.top - bounds[0].top) < 1 && Math.abs(r.height - bounds[0].height) < 1,
          ),
          fits: bounds.every((r) => r.left >= rect.left && r.right <= rect.right + 1),
          nonzero: bounds.every((r) => r.width > 35 && r.height <= 38),
        }
      })
      assert.equal(layout.count, 2)
      assert.deepEqual(layout.names, ['设备', '状态'])
      assert.equal(layout.defaultValue, '全部')
      assert.ok(layout.row && layout.fits && layout.nonzero, JSON.stringify(layout))
      assert.equal(await page.locator('.session-view-toggle, .session-view-tabs').count(), 0)
      assert.equal(await page.getByRole('button', { name: /^(全部会话|活跃会话|目录列表)$/ }).count(), 0)
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true)
      if (process.env.CODEX_RC_SCREENSHOT_DIR)
        await group.screenshot({
          path:
            process.env.CODEX_RC_SCREENSHOT_DIR + '/workspace-filters-' + page.viewportSize().width + '.png',
        })
    }
    const controls = {
      set windowsDirectory(value) {
        windowsDirectory = value
      },
      setTargetConnection(targetId, connectionState) {
        const target = targets.find((item) => item.id === targetId)
        assert.ok(target)
        target.connectionState = connectionState
        versions[targetId].revision++
        publish()
      },
      set controlStatusOverride(value) {
        controlStatusOverride = value
      },
      set historyContinuationHook(value) {
        historyContinuationHook = value
      },

      get expireOnRead() {
        return expireOnRead
      },
      set expireOnRead(value) {
        expireOnRead = value
      },
      get interruptRead() {
        return interruptRead
      },
      set interruptRead(value) {
        interruptRead = value
      },
      get denyTranscript() {
        return denyTranscript
      },
      set denyTranscript(value) {
        denyTranscript = value
      },
      get omitWestPage() {
        return omitWestPage
      },
      set omitWestPage(value) {
        omitWestPage = value
      },
      get westUnavailable() {
        return westUnavailable
      },
      set westUnavailable(value) {
        westUnavailable = value
      },
      get secondAccount() {
        return secondAccount
      },
      set secondAccount(value) {
        secondAccount = value
      },
      get enrolledTarget() {
        return enrolledTarget
      },
      set enrolledTarget(value) {
        enrolledTarget = value
      },
      get newUserRole() {
        return newUserRole
      },
      set newUserRole(value) {
        newUserRole = value
      },
      get roleRequests() {
        return roleRequests
      },
      set roleRequests(value) {
        roleRequests = value
      },
      get rejectRoleChange() {
        return rejectRoleChange
      },
      set rejectRoleChange(value) {
        rejectRoleChange = value
      },
      get newAdminReset() {
        return newAdminReset
      },
      set newAdminReset(value) {
        newAdminReset = value
      },
      get departed() {
        return departed
      },
      set departed(value) {
        departed = value
      },
      get mostSockets() {
        return mostSockets
      },
      set mostSockets(value) {
        mostSockets = value
      },
      get conflict() {
        return conflict
      },
      set conflict(value) {
        conflict = value
      },
      get loseCreation() {
        return loseCreation
      },
      set loseCreation(value) {
        loseCreation = value
      },
      get pendingCreation() {
        return pendingCreation
      },
      set pendingCreation(value) {
        pendingCreation = value
      },
      get loseNext() {
        return loseNext
      },
      set loseNext(value) {
        loseNext = value
      },
      get rejectNext() {
        return rejectNext
      },
      set rejectNext(value) {
        rejectNext = value
      },
      get questionMode() {
        return questionMode
      },
      set questionMode(value) {
        questionMode = value
      },
      get finishedTiming() {
        return finishedTiming
      },
      set finishedTiming(value) {
        finishedTiming = value
      },
      get windowFixtures() {
        return windowFixtures
      },
      set windowFixtures(value) {
        windowFixtures = value
      },
      get incompletePending() {
        return incompletePending
      },
      set incompletePending(value) {
        incompletePending = value
      },
      get eventSocket() {
        return eventSocket
      },
      set eventSocket(value) {
        eventSocket = value
      },
      get liveSelection() {
        return liveSelection
      },
      async waitForLiveSelection(target, threadId) {
        // HTTP history and the subscribed WebSocket can arrive in either order.
        const signal = AbortSignal.timeout(5000)
        while (liveSelection?.scope?.target !== target || liveSelection?.scope?.threadId !== threadId)
          await once(selections, 'change', { signal })
      },
      set liveSelection(value) {
        liveSelection = value
      },
    }
    await run({
      page,
      targets,
      assetServer: server,
      legacyOperation,
      openCode,
      ticketCode,
      recoveryCode,
      adminRecoveryCode,
      enrollmentAttempts,
      environmentWrites,
      promptLibraries,
      api,
      writes,
      scanWrites,
      preferenceWrites,
      sessionOrderWrites,
      commandRecords,
      lifecycleWrites,
      created,
      commandWrites,
      interactionWrites,
      settingsWrites,
      windowWrites,
      preferences,
      reads,
      row,
      a,
      a2,
      b,
      versions,
      surfaceCreated,
      publish,
      updateAttention,
      menu,
      managementRow,
      openFullManagement,
      managePreference,
      showSessionList,
      sessionRow,
      deviceFilter,
      statusFilter,
      assertCompactFilters,
      origin,
      controls,
    })
  } finally {
    try {
      await browser?.close()
    } finally {
      await server.close()
    }
  }
}

export function enrolled(body, targetId, catalogEmpty = false, hostFingerprint = 'synthetic-pin') {
  return {
    state: 'online',
    targetId,
    catalogEmpty,
    operationId: body.credential.operationId,
    binding: {
      id: 'test-binding',
      label: body.label,
      targetId,
      address: body.address,
      port: body.port,
      linuxUser: body.windowsUser ?? body.linuxUser,
      sshPlatform: body.windowsUser ? 'windows' : 'linux',
      socketPath: '/synthetic/control.sock',
      hostFingerprint,
    },
  }
}
