// The shared workspace is exercised entirely against synthetic wire fixtures.
import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { resolve } from 'node:path'
import { engine, launchFixtureBrowser } from './fixture-browser.mjs'
import { assertStableLongDraft } from './composer-geometry.mjs'
import { assertStatusTextAlignment } from './status-geometry.mjs'
import { assertClipboardImageDraft } from './clipboard-images.mjs'
import { sessionFilter } from './session-filter.mjs'

const root = fileURLToPath(new URL('../dist/', import.meta.url))
const server = createServer(async (req, res) => {
  const path = new URL(req.url, 'http://localhost').pathname
  const file = resolve(root, path === '/' || path === '/central/' ? 'index.html' : path.slice(1))
  if (!file.startsWith(root)) return res.writeHead(404).end()
  try {
    const bytes = await readFile(file)
    res.setHeader(
      'Content-Type',
      file.endsWith('.js') ? 'application/javascript' : file.endsWith('.css') ? 'text/css' : 'text/html',
    )
    res.end(bytes)
  } catch {
    res.writeHead(404).end()
  }
})
await new Promise((r) => server.listen(0, '127.0.0.1', r))
const origin = 'http://127.0.0.1:' + server.address().port
let browser
try {
  browser = await launchFixtureBrowser()
  for (const mode of ['central']) {
    const page = await browser.newPage({
      serviceWorkers: 'block',
      ...(engine === 'chromium' ? { permissions: ['clipboard-read', 'clipboard-write'] } : {}),
      viewport: { width: 1280, height: 800 },
      colorScheme: 'light',
    })
    const legacyOperation = '00000000-0000-4000-8000-000000000078'
    await page.addInitScript(
      ({ mode, legacyOperation }) => {
        localStorage.setItem(
          'codex-rc.appearance.v1',
          JSON.stringify({ theme: 'light', themePaletteVersion: 2, width: 372 }),
        )
        if (mode === 'local' && !sessionStorage.getItem('codex-rc.operations.v1.fixture-device'))
          sessionStorage.setItem(
            'codex-rc.operations.v1.fixture-device',
            JSON.stringify([['/api/threads/legacy-only/message', { id: legacyOperation }]]),
          )
      },
      { mode, legacyOperation },
    )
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
    let enrolledLocal
    const localEnvironmentWrites = []
    let recentCentralIdentity = false
    let centralUserCreated = false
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
    const promptLibraries = [
      { revision: 0, items: ['账号收藏'] },
      { revision: 0, items: ['另一账号收藏'] },
    ]
    const api = mode === 'local' ? '/api/v1' : '/api/v2'
    const writes = []
    const scanWrites = []
    const liveSockets = new Set()
    let mostSockets = 0
    const preferenceWrites = []
    let conflict = false
    const commandRecords = [
      {
        threadId: 'legacy-only',
        operationId: legacyOperation,
        state: 'unknown',
        targetId: mode === 'central' ? 'east' : 'local',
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
    let windowFixtures = null
    let incompletePending = false
    const windowWrites = []
    const queueWrites = []
    let queueVersion = 1
    let queueItems = [{ id: 'queue-first', text: '合成原生队列', editable: true, truncated: false }]
    const queueSnapshot = () => queueVersion.toString(16).padStart(32, '0')
    const preferences = Object.fromEntries(
      (mode === 'local' ? ['local'] : ['east', 'west']).map((target) => [
        target,
        {
          scope: target === 'west' ? 'b'.repeat(64) : 'a'.repeat(64),
          revision: 0,
          writable: true,
          data: { pins: [], hidden: [], manualOrder: [], seen: {}, tags: [], tagAssignments: {} },
        },
      ]),
    )

    const reads = []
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
    const a = row(mode === 'local' ? 'a' : 'shared', '项目 A')
    a.lastInputAt = 30
    a.model = 'fixture-model'
    a.contextRemainingPercent = 64
    a.permissionProfile = 'fixture-profile'
    const a2 = { ...row('auxiliary-id', '辅助项目'), lastInputAt: 10 }
    const b = row(mode === 'local' ? 'b' : 'shared', '项目 B', true)
    const older = {
      ...row('older-id', '历史项目'),
      cwd: '/fixture/archive',
      status: 'notLoaded',
      attached: false,
    }
    const state = {
      connected: true,
      revision: 1,
      epoch: 'local-epoch',
      restricted: false,
      threads: [a, b, a2],
    }
    const targets = ['east', 'west'].map((id) => ({
      id,
      label: id,
      kind: 'ssh',
      status: 'unconfigured',
      role: 'owner',
      manageable: true,
      connectionState: 'online',
    }))
    const versions = {
      east: { epoch: 'east-epoch', revision: 1 },
      west: { epoch: 'west-epoch', revision: 1 },
    }
    const epochOf = (target) => (target === 'local' ? state.epoch : versions[target].epoch)
    const generatedRows = (target, archived = false) =>
      created
        .filter((item) => item.target === target && !!item.archived === archived)
        .map((item) => item.thread)
    const surfaceCreated = ({ target, thread, record }) => {
      record.state = 'confirmed'
      record.threadId = record.resourceId = thread.id
      created.push({ target, thread })
      if (mode === 'local') state.threads = [...state.threads, thread]
      else versions[target].revision++
    }
    let eventSocket
    function publish() {
      eventSocket?.send(
        JSON.stringify(
          mode === 'local'
            ? {
                type: 'state.snapshot',
                schemaVersion: 1,
                epoch: state.epoch,
                revision: state.revision,
                data: state,
              }
            : { type: 'targets.changed', targets: versions },
        ),
      )
    }
    function updateAttention(active, key = 'same-request', notify = true) {
      b.needsAttention = active
      b.blockingAttention = active
      b.pendingCount = active ? 1 : 0
      b.pendingKeys = active ? [key] : []
      state.revision++
      versions.west.revision++
      if (notify) publish()
    }
    await page.routeWebSocket('**' + api + '/events', (socket) => {
      eventSocket = socket
      liveSockets.add(socket)
      mostSockets = Math.max(mostSockets, liveSockets.size)
      socket.onClose(() => liveSockets.delete(socket))
      publish()
    })
    await page.route('**/api/**', async (route) => {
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
      if (interruptRead && path === api + '/auth/session') {
        await route.fulfill({ status: 502, body: 'Synthetic gateway interruption' })
        return
      }
      if (
        denyTranscript &&
        req.method() === 'GET' &&
        path ===
          (mode === 'local' ? api + '/threads/b/transcript' : api + '/targets/west/threads/shared/transcript')
      ) {
        await route.fulfill({ status: 403, json: { detail: 'Fixture thread authorization removed' } })
        return
      }
      let json
      if (path === '/api/deployment') json = { mode, apiVersion: mode === 'local' ? 1 : 2, stage: 'fixture' }
      else if (path === api + '/auth/session') {
        if (new URL(req.url()).searchParams.get('capabilities') === 'tab-sessions') {
          return route.fulfill({ json: { authenticated: false, tabSessions: false } })
        }
        if (mode === 'local')
          json = {
            authenticated,
            authMode: 'password',
            ...(authenticated
              ? {
                  deviceId: secondAccount ? 'other-device' : 'fixture-device',
                  username: 'fixture',
                  mustChangePassword,
                  permissions: ['read', 'message', 'manage', 'delete', 'approve', 'model', 'devices'],
                  role: 'owner',
                }
              : {}),
          }
        else
          json = {
            authenticated,
            accountTickets: true,
            accountRecovery: true,
            publicRegistration: true,
            canOffboard: secondAccount,
            canUseLocal: secondAccount,
            ...(authenticated
              ? {
                  deviceId: secondAccount ? 'other-device' : 'fixture-device',
                  mustChangePassword,
                  user: {
                    id: secondAccount ? 'other-user' : 'fixture-user',
                    username: 'fixture',
                    platformRole: secondAccount ? 'admin' : 'user',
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
          remember: true,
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
      } else if (mode === 'central' && path === api + '/auth/account-tickets/consume') {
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
      } else if (mode === 'central' && path === api + '/auth/register') {
        assert.deepEqual(req.postDataJSON(), {
          username: 'fixture-public',
          password: 'synthetic-public-password',
        })
        json = { method: 'code', code: recoveryCode }
      } else if (mode === 'central' && path === api + '/auth/recover') {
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
      } else if (mode === 'local' && path === api + '/devices') {
        json = { currentDeviceId: 'fixture-device', items: [] }
      } else if (path.endsWith('/scan') && req.method() === 'POST') {
        assert.deepEqual(req.postDataJSON(), {})
        scanWrites.push(path)
        const target = path.split('/')[4]
        json = {
          total: 2,
          added: 0,
          removed: 0,
          unreadable: 0,
          ...(mode === 'central' ? { targetId: target, epoch: versions[target].epoch } : {}),
        }
      } else if (mode === 'central' && secondAccount && path === api + '/auth/confirm') {
        assert.deepEqual(req.postDataJSON(), { password: 'synthetic-fixture' })
        recentCentralIdentity = true
        json = { confirmed: true }
      } else if (mode === 'central' && secondAccount && path === api + '/enrollment-policy') {
        json = {
          selfService: true,
          canRememberPassword: true,
          localAvailable: true,
          directOnly: true,
          windowsAvailable: true,
        }
      } else if (mode === 'central' && secondAccount && path === api + '/local-target/connect') {
        assert.deepEqual(Object.keys(req.postDataJSON()), ['operationId'])
        localEnvironmentWrites.push('connect')
        enrolledLocal = {
          id: 'local-fixture',
          label: '本机（Local）',
          kind: 'local',
          status: 'unconfigured',
          role: 'owner',
          manageable: true,
          connectionState: 'online',
        }
        json = enrolledLocal
      } else if (mode === 'central' && secondAccount && path === api + '/local-target/disconnect') {
        localEnvironmentWrites.push('disconnect')
        enrolledLocal.connectionState = 'offline'
        json = { accepted: true }
      } else if (mode === 'central' && secondAccount && path === api + '/targets/local-fixture') {
        if (req.method() === 'DELETE') {
          localEnvironmentWrites.push('remove')
          enrolledLocal = undefined
          json = { accepted: true }
        } else json = enrolledLocal
      } else if (
        mode === 'central' &&
        secondAccount &&
        ['/approved-bindings', '/environment-requests'].some((suffix) => path === api + suffix)
      ) {
        assert.equal(req.method(), 'GET')
        json = { items: [] }
      } else if (mode === 'central' && secondAccount && path === api + '/enroll-ssh') {
        const body = req.postDataJSON()
        enrollmentAttempts.push(body)
        assert.deepEqual(
          [body.address, body.linuxUser, body.credential.password, body.credential.remember],
          ['192.0.2.42', 'fixture-user', 'synthetic-ssh-secret', true],
        )
        if (!recentCentralIdentity) {
          await route.fulfill({
            status: 403,
            json: { code: 'RECENT_AUTH_REQUIRED', detail: 'Confirm identity' },
          })
          return
        }
        enrolledTarget = {
          id: 'explicit-environment',
          label: '授权环境夹具',
          kind: 'ssh',
          status: 'unconfigured',
          role: 'owner',
          manageable: true,
          connectionState: 'online',
        }
        json = { targetId: enrolledTarget.id, state: 'online', epoch: 'initial-epoch' }
      } else if (mode === 'central' && secondAccount && path === api + '/enroll-windows-ssh') {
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
        json = { targetId: enrolledWindows.id, state: 'online' }
      } else if (mode === 'central' && secondAccount && path === api + '/targets/windows-fixture/status') {
        json = {
          targetId: enrolledWindows.id,
          state: 'online',
          binding: { ...binding, sshPlatform: 'windows' },
        }
      } else if (
        mode === 'central' &&
        secondAccount &&
        path === api + '/targets/windows-fixture/credentials'
      ) {
        json = { candidate: null, active: null, canRememberPassword: true }
      } else if (
        mode === 'central' &&
        secondAccount &&
        path.startsWith(api + '/targets/explicit-environment/')
      ) {
        assert.ok(enrolledTarget)
        if (path.endsWith('/credentials')) {
          json = {
            candidate: null,
            active: null,
            canRememberPassword: true,
            savedPassword: { revision: savedPasswordRevision, updatedAt: 1 },
          }
        } else if (path.endsWith('/status')) {
          json = { targetId: enrolledTarget.id, state: enrolledTarget.connectionState, binding }
        } else if (path.endsWith('/disconnect')) {
          environmentWrites.push('disconnect')
          enrolledTarget.connectionState = 'offline'
          json = { targetId: enrolledTarget.id, state: 'offline', binding }
        } else if (path.endsWith('/connect')) {
          const body = req.postDataJSON()
          assert.deepEqual(Object.keys(body).sort(), ['method', 'operationId', 'revision'])
          assert.equal(body.method, 'saved_password')
          assert.equal(body.revision, savedPasswordRevision)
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
      } else if (mode === 'central' && secondAccount && path === api + '/devices') {
        json = {
          currentDeviceId: 'other-device',
          items: [{ id: 'other-device', active: true, createdAt: 1 }],
        }
      } else if (mode === 'central' && secondAccount && path === api + '/admin/open-invitations') {
        if (req.method() === 'POST') {
          assert.deepEqual(req.postDataJSON(), { expiresInSeconds: 3600 })
          pendingOpenInvitation = { id: 'fixture-open-ticket', expiresAt: 2e9 }
          json = { ...pendingOpenInvitation, code: openCode }
        } else json = { items: pendingOpenInvitation ? [pendingOpenInvitation] : [] }
      } else if (
        mode === 'central' &&
        secondAccount &&
        path === api + '/admin/account-tickets/fixture-open-ticket' &&
        req.method() === 'DELETE'
      ) {
        pendingOpenInvitation = undefined
        json = { accepted: true }
      } else if (mode === 'central' && secondAccount && path === api + '/admin/account-tickets') {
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
      } else if (mode === 'central' && path === api + '/auth/recovery-settings') {
        if (req.method() === 'POST') {
          assert.deepEqual(req.postDataJSON(), {
            method: 'both',
            question: 'imaginary-place',
            answer: 'synthetic memorable answer for testing',
          })
          recoveryMethod = { method: 'both', question: 'imaginary-place' }
          json = { ...recoveryMethod, code: recoveryCode }
        } else json = recoveryMethod ?? { method: null, question: null }
      } else if (
        mode === 'central' &&
        secondAccount &&
        path === api + '/admin/users/new-admin' &&
        req.method() === 'PATCH'
      ) {
        newAdminEnabled = req.postDataJSON().enabled
        json = {
          id: 'new-admin',
          username: 'new-admin-fixture',
          platformRole: 'admin',
          enabled: newAdminEnabled,
          mustChangePassword: true,
          createdAt: 1,
        }
      } else if (
        mode === 'central' &&
        secondAccount &&
        path === api + '/admin/users/new-admin/temporary-password'
      ) {
        assert.deepEqual(req.postDataJSON(), { password: 'synthetic-admin-temporary-password' })
        newAdminReset = true
        json = { accepted: true }
      } else if (mode === 'central' && secondAccount && path === api + '/admin/users/new-admin/offboard') {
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
      } else if (
        mode === 'central' &&
        secondAccount &&
        path === api + '/admin/users/new-user/temporary-password'
      ) {
        assert.deepEqual(req.postDataJSON(), { password: 'synthetic-temporary-password' })
        temporaryPassword = true
        json = { accepted: true }
      } else if (
        mode === 'central' &&
        secondAccount &&
        path === api + '/admin/account-tickets/fixture-ticket' &&
        req.method() === 'DELETE'
      ) {
        pendingTicket = undefined
        json = { accepted: true }
      } else if (
        mode === 'central' &&
        secondAccount &&
        path === api + '/admin/users/new-user/offboard' &&
        req.method() === 'POST'
      ) {
        departed = true
        json = { id: 'new-user', username: 'new-fixture', platformRole: 'user', enabled: false, departed }
      } else if (mode === 'central' && secondAccount && path === api + '/admin/users/new-user/role') {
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
      } else if (mode === 'central' && secondAccount && path === api + '/admin/users') {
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
            centralUserCreated = true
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
              ...(centralUserCreated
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
      } else if (path === api + '/push') {
        assert.equal(req.method(), 'GET')
        json = {
          available: false,
          publicKey: null,
          mutedThreads: [],
          paused: false,
          subscribed: false,
        }
      } else if (path === api + '/workspaces') {
        json = {
          items: [{ id: 'allowed-dir', name: 'local-project', cwd: '/fixture/local-project' }],
          complete: true,
        }
      } else if (path.endsWith('/directories')) {
        const target = path.split('/')[4]
        const cursor = url.searchParams.get('cursor')
        if (cursor) assert.equal(cursor, target + '-next')
        json = {
          targetId: target,
          epoch: epochOf(target),
          paths: [cursor ? '/fixture/' + target + '-page-two' : '/fixture/' + target + '-project'],
          nextCursor: cursor ? null : target + '-next',
        }
      } else if (mode === 'central' && path.endsWith('/status')) {
        const target = path.split('/')[4]
        json = {
          targetId: target,
          binding: { targetId: target, socketPath: '/fixture/runtime/remote socket.sock' },
        }
      } else if (mode === 'central' && path.endsWith('/batch') && req.method() === 'POST') {
        const target = path.split('/')[4]
        const body = req.postDataJSON()
        assert.equal(target, 'west')
        assert.equal(body.connectionEpoch, epochOf(target))
        assert.equal(body.confirmed, true)
        assert.equal(new Set(body.items.map((item) => item.operationId)).size, body.items.length)
        lifecycleWrites.push({ path, body, action: body.action, target })
        const items = body.items.map(({ threadId, operationId, archived }) => {
          assert.ok(operationId)
          assert.equal(archived, body.action === 'unarchive')
          const item = created.find((entry) => entry.target === target && entry.thread.id === threadId)
          assert.ok(item)
          const operationState = threadId.split('-').at(-1)
          const state = operationState === 'accepted' ? 'confirmed' : operationState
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
          return { threadId, operationId, state }
        })
        versions.west.revision++
        json = { targetId: target, epoch: epochOf(target), items }
      } else if (
        /\/threads\/(?:created-\d+|batch-[a-z]+|delete-blocked)(?:\/(rename|archive|unarchive))?$/.test(
          path,
        ) &&
        req.method() !== 'GET'
      ) {
        const target = mode === 'local' ? 'local' : path.split('/')[4]
        const id = mode === 'local' ? path.split('/')[4] : path.split('/')[6]
        const item = created.find((entry) => entry.target === target && entry.thread.id === id)
        assert.ok(item)
        const action =
          req.method() === 'DELETE' ? 'delete' : req.method() === 'PATCH' ? 'rename' : path.split('/').at(-1)
        const body = req.postDataJSON()
        assert.equal(body.connectionEpoch, epochOf(target))
        assert.ok(body.operationId)
        lifecycleWrites.push({ path, body, action, target })
        if (id === 'delete-blocked') {
          assert.equal(action, 'delete')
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
          preferences[target].revision++
        } else item.archived = action === 'archive'
        if (mode === 'local') {
          state.threads = state.threads.filter((thread) => thread.id !== id)
          if (action === 'rename') state.threads.push(item.thread)
          state.revision++
        } else versions[target].revision++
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
        const target = mode === 'local' ? 'local' : path.split('/')[4]
        assert.equal(target, mode === 'local' ? 'local' : 'west')
        const body = req.postDataJSON()
        const expectedDirectory =
          mode === 'local' ? { workspaceId: 'allowed-dir' } : { cwd: '/fixture/west-page-two' }
        assert.deepEqual(body, {
          ...expectedDirectory,
          connectionEpoch: epochOf(target),
          operationId: body.operationId,
        })
        assert.ok(body.operationId)
        const thread = row('created-' + (created.length + 1), '空白会话 ' + (created.length + 1))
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
        const target = mode === 'local' ? 'local' : path.split('/')[4]
        const thread = [a2, older].find((row) => path.endsWith('/threads/' + row.id + '/resume'))
        assert.ok(thread)
        assert.equal(target, mode === 'local' ? 'local' : thread === a2 ? 'east' : 'west')
        const body = req.postDataJSON()
        assert.deepEqual(body, { connectionEpoch: epochOf(target), operationId: body.operationId })
        lifecycleWrites.push({ path, body })
        thread.status = 'idle'
        thread.attached = true
        thread.canSend = true
        if (mode === 'local') state.threads = [...state.threads, thread]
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
        const target = mode === 'local' ? 'local' : path.split('/')[4]
        const id = mode === 'local' ? path.split('/')[4] : path.split('/')[6]
        const body = req.postDataJSON()
        assert.equal(target, mode === 'local' ? 'local' : 'east')
        assert.equal(id, a.id)
        assert.equal(body.connectionEpoch, mode === 'local' ? state.epoch : versions.east.epoch)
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
        const target = mode === 'local' ? 'local' : path.split('/')[4]
        const id = mode === 'local' ? path.split('/')[4] : path.split('/')[6]
        const isB = mode === 'local' ? id === b.id : target === 'west'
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
                            isOther: true,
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
          pending: requests,
          needsAttention: requests.length > 0,
          attached: true,
          pendingUncertain: false,
          ...(mode === 'central' ? { targetId: target, threadId: id, epoch: versions[target].epoch } : {}),
        }
      } else if (/\/interactions\/[^/]+\/responses$/.test(path)) {
        const target = mode === 'local' ? 'local' : path.split('/')[4]
        const id = mode === 'local' ? path.split('/')[4] : path.split('/')[6]
        const body = req.postDataJSON()
        if (windowFixtures) {
          const key = path.split('/').at(-2)
          assert.ok(windowFixtures[target].some((request) => request.key === key))
          assert.equal(body.connectionEpoch, versions[target].epoch)
          assert.equal(id, 'shared')
          windowWrites.push({ target, key, body })
          windowFixtures[target] = windowFixtures[target].filter((request) => request.key !== key)
          versions[target].revision++
          publish()
        } else {
          assert.equal(target, mode === 'local' ? 'local' : 'west')
          assert.equal(id, b.id)
          assert.equal(body.connectionEpoch, mode === 'local' ? state.epoch : versions.west.epoch)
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
        json = {
          targetId: target,
          epoch: versions[target].epoch,
          thread: [older, ...(target === 'east' ? [a, a2] : [b]), ...generatedRows(target)].find(
            (thread) => thread.id === id,
          ),
        }
      } else if (mode === 'central' && path.endsWith('/operation-history')) {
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
            (op) => op.targetId === path.split('/')[4] && op.threadId === url.searchParams.get('threadId'),
          ),
        }
      } else if (/\/operations\/[^/]+\/review$/.test(path) && req.method() === 'POST') {
        const id = path.split('/').at(-2)
        const op = commandRecords.find(
          (item) => item.operationId === id && (mode === 'local' || item.targetId === path.split('/')[4]),
        )
        assert.equal(op.state, 'unknown')
        assert.equal(op.targetId, path.split('/')[4])
        op.reviewed = true
        json = op
      } else if (/\/operations\/[^/]+$/.test(path)) {
        const id = path.split('/').at(-1)
        const op = commandRecords.find((item) => item.operationId === id)
        if (!op) {
          await route.fulfill({ status: 404, json: { detail: 'Fixture unknown' } })
          return
        }
        json = op
      } else if (/\/queue(?:\/[^/]+)?$/.test(path)) {
        const target = mode === 'local' ? 'local' : path.split('/')[4]
        const id = mode === 'local' ? path.split('/')[4] : path.split('/')[6]
        assert.equal(target, mode === 'local' ? 'local' : 'east')
        assert.equal(id, a.id)
        if (req.method() === 'GET') {
          json = { available: true, items: queueItems, snapshot: queueSnapshot() }
        } else {
          const body = req.postDataJSON()
          assert.equal(body.connectionEpoch, mode === 'local' ? state.epoch : versions.east.epoch)
          assert.equal(body.expectedSnapshot, queueSnapshot())
          assert.ok(body.operationId)
          let action
          if (path.endsWith('/reorder')) {
            action = 'queue_reorder'
            queueItems = body.order.map((itemId) => queueItems.find((item) => item.id === itemId))
          } else if (path.endsWith('/start')) {
            action = 'queue_start'
            queueItems = queueItems.filter((item) => item.id !== body.itemId)
          } else if (req.method() === 'PATCH') {
            action = 'queue_update'
            queueItems.find((item) => item.id === path.split('/').at(-1)).text = body.text
          } else if (req.method() === 'DELETE') {
            action = 'queue_delete'
            queueItems = queueItems.filter((item) => item.id !== path.split('/').at(-1))
          } else {
            action = 'queue_add'
            queueItems.push({ id: 'queue-second', text: body.text, editable: true, truncated: false })
          }
          queueVersion++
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
          commandRecords.push(op)
          queueWrites.push({ action, body })
          json = op
        }
      } else if (req.method() === 'POST' && /\/(messages|interrupt)$/.test(path)) {
        const target = mode === 'local' ? 'local' : path.split('/')[4]
        const id = mode === 'local' ? path.split('/')[4] : path.split('/')[6]
        const action = path.endsWith('/messages') ? 'message' : 'interrupt'
        const body = req.postDataJSON()
        assert.equal(target, mode === 'local' ? 'local' : 'east')
        assert.equal(id, a.id)
        assert.equal(body.connectionEpoch, mode === 'local' ? state.epoch : versions.east.epoch)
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
          await route.fulfill({ status: 409, json: { detail: 'Fixture rejected' } })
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
            text: body.text + '\n[image]'.repeat(body.images?.length ?? 0),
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
      } else if (path === api + '/prompts') {
        const current = promptLibraries[secondAccount ? 1 : 0]
        if (req.method() === 'PUT') {
          const body = req.postDataJSON()
          assert.equal(body.revision, current.revision)
          current.revision++
          current.items = body.items
        }
        json = current
      } else if (path.endsWith('/preferences')) {
        const target = mode === 'local' ? 'local' : path.split('/')[4]
        const current = preferences[target]
        assert.ok(current)
        if (req.method() === 'PATCH') {
          const body = req.postDataJSON()
          preferenceWrites.push({ target, body })
          assert.equal(body.scope, current.scope)
          assert.equal(body.connectionEpoch, mode === 'local' ? state.epoch : versions[target].epoch)
          if (conflict || body.revision !== current.revision) {
            conflict = false
            current.revision++
            await route.fulfill({ status: 409, json: { detail: 'Fixture CAS conflict' } })
            return
          }
          current.revision++
          current.data = body.data
        }
        json = {
          ...current,
          ...(mode === 'central' ? { targetId: target, epoch: versions[target].epoch } : {}),
        }
      } else if (mode === 'local' && path === api + '/state') json = state
      else if (mode === 'local' && path === api + '/threads')
        json = {
          threads: (url.searchParams.get('kind') === 'archived'
            ? generatedRows('local', true)
            : url.searchParams.get('cursor') === 'older'
              ? [older]
              : [a, b, a2, ...generatedRows('local')]
          ).filter(
            (r) => !url.searchParams.get('search') || r.title.includes(url.searchParams.get('search')),
          ),
          nextCursor: !url.searchParams.get('cursor') && !url.searchParams.get('search') ? 'older' : null,
        }
      else if (mode === 'central' && path === api + '/targets')
        json = {
          items: secondAccount ? [enrolledTarget, enrolledLocal, enrolledWindows].filter(Boolean) : targets,
        }
      else if (
        mode === 'central' &&
        (path === api + '/threads' ||
          (!url.searchParams.has('cursor') &&
            (path === api + '/targets/west/threads' || path === api + '/targets/east/threads')))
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
                  ? ['shared', a2.id]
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
                    ? [a, a2]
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
      } else if (mode === 'central' && path === api + '/targets/west/threads') {
        assert.equal(url.searchParams.get('cursor'), 'older')
        json = {
          targetId: 'west',
          epoch: versions.west.epoch,
          loadedIds: [],
          loadedComplete: true,
          nextCursor: null,
          threads: [older],
        }
      } else if (mode === 'central' && /\/pending$/.test(path)) {
        const target = path.split('/')[4]
        const requests = windowFixtures?.[target]
        const pendingKeys = requests
          ? requests.map((request) => request.key)
          : target === 'west' && b.needsAttention
            ? b.pendingKeys
            : []
        json = {
          targetId: target,
          epoch: versions[target].epoch,
          revision: versions[target].revision,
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
        assert.equal(req.postDataJSON().archived, mode === 'central' ? false : undefined)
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
          epoch: epochOf(target),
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
      } else if (path.endsWith('/items/command')) {
        assert.equal(url.searchParams.get('turnId'), 'turn')
        assert.equal(url.searchParams.get('field'), 'output')
        json = { text: '完整合成输出', nextOffset: null }
      } else if (path.endsWith('/transcript')) {
        const target = mode === 'local' ? null : path.split('/')[4]
        const id = mode === 'local' ? path.split('/')[4] : path.split('/')[6]
        if (id.startsWith('created-')) {
          await route.fulfill({ json: { turns: [], nextCursor: null } })
          return
        }
        const name = mode === 'local' ? (id === 'a' ? 'A' : 'B') : target === 'east' ? 'A' : 'B'
        const earlier = url.searchParams.get('cursor') === 'older-messages'
        json = {
          turns: [
            {
              id: earlier ? 'earlier-turn' : 'turn',
              status: 'completed',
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
          ...(target ? { targetId: target, epoch: versions[target].epoch, threadId: id } : {}),
        }
      } else {
        await route.fulfill({ status: 404, json: { detail: 'Fixture endpoint unavailable' } })
        return
      }
      await route.fulfill({ json })
    })
    const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
    const managementRow = (title, target = 'west') =>
      page
        .locator(`.thread-entry[data-session-key^='["${mode === 'local' ? 'local' : target}",']`)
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
        await menu.getByRole('button', { name: action, exact: true }).click()
      }
    }
    async function showSessionList() {
      const back = page.getByTitle('返回会话列表', { exact: true })
      if (await back.isVisible()) await back.click()
      await page.getByRole('complementary', { name: '会话列表', exact: true }).waitFor()
    }
    const sessionRow = (title) =>
      page.locator('.thread-entry').filter({ has: page.getByText(title, { exact: true }) })
    const deviceFilter = sessionFilter(page, 'device')
    const statusFilter = sessionFilter(page, 'status')
    const directoryFilter = sessionFilter(page, 'directory')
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
      assert.deepEqual(
        layout.names,
        mode === 'central' ? ['设备', '状态', '目录', '标签'] : ['状态', '目录', '标签'],
      )
      assert.equal(layout.defaultValue, '全部')
      assert.ok(layout.row && layout.fits && layout.nonzero, JSON.stringify(layout))
      assert.equal(await page.locator('.group-toolbar .session-view-toggle').count(), 0)
      const tabs = page.getByRole('navigation', { name: '会话列表视图', exact: true })
      assert.equal(await tabs.getByRole('button').count(), 3)
      assert.ok(
        await tabs.evaluate((el) => {
          const bounds = el.getBoundingClientRect()
          return [...el.querySelectorAll('button')].every((button) => {
            const r = button.getBoundingClientRect()
            return (
              r.left >= bounds.left && r.right <= bounds.right && button.scrollWidth <= button.clientWidth + 1
            )
          })
        }),
      )
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true)
      if (process.env.CODEX_RC_SCREENSHOT_DIR)
        await group.screenshot({
          path:
            process.env.CODEX_RC_SCREENSHOT_DIR + '/workspace-filters-' + page.viewportSize().width + '.png',
        })
    }
    await page.goto(origin)
    await page.getByLabel('用户名', { exact: true }).fill('fixture')
    await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.getByRole('heading', { name: '设置新密码', exact: true }).waitFor()
    assert.ok(!reads.some((path) => path === api + '/threads' || path === api + '/targets'))
    await page.getByLabel('当前密码', { exact: true }).fill('synthetic-fixture')
    await page.getByLabel('新密码', { exact: true }).fill('synthetic-replacement')
    await page.getByLabel('确认新密码', { exact: true }).fill('synthetic-replacement')
    await page.getByRole('radio', { name: '仅本次浏览器会话' }).check()
    await page.getByRole('button', { name: '修改密码', exact: true }).click()
    await page.locator('.thread-row').filter({ hasText: '项目 A' }).waitFor()
    assert.equal(await page.locator('.workspace > aside.sessions').count(), 1)
    assert.equal(await page.locator('.workspace > main.chat > .chat-header').count(), 1)
    assert.equal(await page.locator('.thread-row .avatar-status').count(), 3)
    await assertCompactFilters()
    const initialBanner = page.getByRole('region', { name: '待处理交互', exact: true })
    await initialBanner.getByRole('button', { name: '同意本次', exact: true }).waitFor()
    await initialBanner.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
    await initialBanner.waitFor({ state: 'detached' })
    const eastPreferences = preferences.east
    preferences.east = { ...eastPreferences, scope: null, writable: false }
    versions.east.preferencesRevision = 1
    publish()
    await openFullManagement('项目 A', 'east')
    const temporaryPreferenceNotice = '会话偏好仅在本次连接中保留。'
    await menu.getByText(temporaryPreferenceNotice, { exact: true }).waitFor()
    assert.equal(
      await page
        .locator('.thread-list')
        .getByText(/仅在本次连接中保留/)
        .count(),
      0,
    )
    await menu.getByRole('button', { name: '编辑标签', exact: true }).click()
    const temporaryTagEditor = page.getByRole('dialog', { name: '管理会话标签', exact: true })
    await temporaryTagEditor.getByText(temporaryPreferenceNotice, { exact: true }).waitFor()
    assert.equal(await temporaryTagEditor.getByRole('alert').count(), 0)
    await temporaryTagEditor.getByRole('button', { name: '取消', exact: true }).click()
    await deviceFilter.selectOption('east')
    await sessionRow('项目 B').waitFor({ state: 'detached' })
    await page.getByLabel('筛选类型', { exact: true }).selectOption('status')
    assert.equal(await page.getByLabel('筛选值', { exact: true }).inputValue(), 'all')
    await sessionRow('项目 B').waitFor()
    await deviceFilter.selectOption('east')
    const batchToggle = page.locator('.group-toolbar .group-add')
    async function assertListActionRow() {
      assert.equal(
        await page.locator('.list-header .list-search-toggle, .list-header .scan-button').count(),
        0,
      )
      assert.ok(
        await page.locator('.group-toolbar').evaluate((toolbar) => {
          const batch = toolbar.querySelector('.group-add').getBoundingClientRect()
          const search = toolbar.querySelector('.list-search-toggle').getBoundingClientRect()
          const scan = toolbar.querySelector('.scan-button').getBoundingClientRect()
          const create = toolbar.querySelector('.list-create-toggle')?.getBoundingClientRect()
          const center = (box) => box.top + box.height / 2
          return (
            Math.abs(center(batch) - center(search)) <= 2 &&
            Math.abs(center(batch) - center(scan)) <= 2 &&
            (!create ||
              (Math.abs(center(create) - center(search)) <= 2 &&
                create.right <= search.left &&
                Math.abs(create.height - search.height) <= 1)) &&
            search.right <= scan.left &&
            scan.right <= toolbar.getBoundingClientRect().right + 1 &&
            toolbar.scrollWidth <= toolbar.clientWidth + 1
          )
        }),
      )
    }
    await assertListActionRow()
    assert.equal(await page.locator('.rail .rail-create').count(), 0)
    assert.equal(await page.locator('.group-toolbar .list-create-toggle').count(), 1)
    await page.mouse.move(0, 0)
    const batchStyle = await batchToggle.evaluate((button) => {
      const own = getComputedStyle(button)
      const sort = getComputedStyle(button.closest('.group-toolbar').querySelector('.session-sort'))
      return {
        background: own.backgroundColor,
        sortBackground: sort.backgroundColor,
        border: own.borderTopWidth,
      }
    })
    assert.notEqual(batchStyle.background, 'rgba(0, 0, 0, 0)')
    assert.equal(batchStyle.background, batchStyle.sortBackground)
    assert.equal(batchStyle.border, '1px')
    await page.getByRole('button', { name: '批量管理', exact: true }).click()
    assert.equal(await batchToggle.getAttribute('aria-pressed'), 'true')
    assert.notEqual(
      await batchToggle.evaluate((button) => getComputedStyle(button).backgroundColor),
      batchStyle.background,
    )
    await page.getByText(temporaryPreferenceNotice, { exact: true }).waitFor()
    await page.getByRole('button', { name: '关闭批量管理', exact: true }).click()
    assert.equal(await batchToggle.getAttribute('aria-pressed'), 'false')
    const sessionSort = page.getByLabel('会话排序', { exact: true })
    const initialSort = await sessionSort.inputValue()
    if (mode === 'central') {
      await deviceFilter.selectOption('')
      const source = sessionRow('项目 A').locator('.thread-row')
      await sessionRow('项目 B').waitFor()
      const selectedBefore = await page.locator('.thread-entry.selected').getAttribute('data-session-key')
      await source.dragTo(sessionRow('项目 B'), { targetPosition: { x: 30, y: 45 } })
      assert.equal(preferenceWrites.length, 0)
      assert.equal(
        await page.locator('.thread-entry.selected').getAttribute('data-session-key'),
        selectedBefore,
      )
    }
    await sessionRow('项目 A').locator('.thread-row').press('ArrowDown')
    await page.getByText('手动排序仅在本次连接中保留。', { exact: true }).waitFor()
    assert.equal(await sessionSort.inputValue(), 'manual')
    assert.equal(preferenceWrites.length, 0)
    await sessionSort.selectOption(initialSort)
    preferences.east = eastPreferences
    const refreshedPreferences = page.waitForResponse((response) =>
      response.url().endsWith('/api/v2/targets/east/preferences'),
    )
    versions.east.preferencesRevision = 2
    publish()
    await refreshedPreferences
    await openFullManagement('项目 A', 'east')
    await menu.getByRole('button', { name: '编辑标签', exact: true }).waitFor()
    assert.equal(await menu.getByText(temporaryPreferenceNotice, { exact: true }).count(), 0)
    await page.keyboard.press('Escape')
    await deviceFilter.selectOption('')
    const accountMenu = page.getByRole('button', { name: '用户账户菜单', exact: true })
    const profile = page.getByRole('dialog', { name: '用户资料', exact: true })
    const rail = page.getByLabel('工作台工具', { exact: true })
    async function assertAccountPlacement(sidebar, mobile = false) {
      assert.equal(await page.locator('.account-trigger').count(), 1)
      assert.equal(await sidebar.locator('.account-trigger, .rail-connection').count(), 0)
      const header = page.locator(mobile ? '.list-header' : '.chat-header')
      const account = header.locator('.account-trigger')
      await account.locator('.account-connection-dot[data-state="online"]').waitFor()
      assert.match(await account.getAttribute('title'), /后台已连接/)
      assert.ok(
        await header.evaluate((el, mobile) => {
          const bounds = el.getBoundingClientRect()
          const account = el.querySelector('.account-trigger').getBoundingClientRect()
          const avatar = el.querySelector('.account-avatar').getBoundingClientRect()
          const status = el.querySelector('.account-connection-dot').getBoundingClientRect()
          const nav = el.querySelector('.mobile-rail-trigger')?.getBoundingClientRect()
          return (
            account.top >= bounds.top &&
            account.bottom <= bounds.bottom &&
            (mobile
              ? account.right > bounds.right - 25 &&
                nav &&
                nav.left < bounds.left + 25 &&
                nav.right < account.left
              : account.right > bounds.right - 30) &&
            Math.abs(status.right - avatar.right) <= 2 &&
            Math.abs(status.bottom - avatar.bottom) <= 2 &&
            status.width === 12
          )
        }, mobile),
      )
    }
    await assertAccountPlacement(rail)
    const connections = rail
      .getByRole('navigation', { name: '会话导航', exact: true })
      .getByRole('button', { name: '连接管理', exact: true })
    const logoToggle = rail.locator('.rail-footer button.rail-toggle')
    assert.equal(await rail.locator('button.rail-head').count(), 0)
    assert.ok(
      await logoToggle.evaluate(
        (node) =>
          node.getBoundingClientRect().bottom > node.closest('.rail').getBoundingClientRect().bottom - 30,
      ),
    )
    assert.equal(await logoToggle.getAttribute('aria-expanded'), 'false')
    await logoToggle.press('Enter')
    assert.equal(await logoToggle.getAttribute('aria-expanded'), 'true')
    await assertAccountPlacement(rail)
    assert.equal(await connections.count(), 1)
    assert.equal(await page.getByRole('button', { name: '连接管理', exact: true }).count(), 1)
    assert.equal(await rail.getByRole('button', { name: '活跃会话', exact: true }).count(), 0)
    assert.equal(await rail.getByRole('button', { name: '用户管理', exact: true }).count(), 0)
    assert.ok(!reads.some((path) => path === api + '/admin/users'))
    const listViews = page.getByRole('navigation', { name: '会话列表视图', exact: true })
    assert.deepEqual(
      await listViews
        .getByRole('button')
        .evaluateAll((buttons) =>
          buttons.map((button) => button.getAttribute('aria-label') || button.textContent.trim()),
        ),
      ['全部会话', '活跃会话', '目录列表'],
    )
    await listViews.getByRole('button', { name: '活跃会话', exact: true }).click()
    assert.equal(await statusFilter.inputValue(), 'loaded')
    await page.locator('.thread-row').filter({ hasText: '项目 A' }).first().waitFor()
    await page.locator('.thread-row').filter({ hasText: '项目 B' }).waitFor()
    assert.equal(
      await listViews.getByRole('button', { name: '活跃会话', exact: true }).getAttribute('aria-pressed'),
      'true',
    )
    await listViews.getByRole('button', { name: '全部会话', exact: true }).click()
    await page.locator('.thread-row').filter({ hasText: '项目 A' }).waitFor()
    assert.equal(await rail.getByRole('button', { name: '通知设置', exact: true }).count(), 0)
    assert.equal(await rail.getByRole('button', { name: '界面设置', exact: true }).count(), 0)
    await accountMenu.click()
    await page.getByRole('menuitem', { name: '用户资料', exact: true }).click()
    await profile.getByText(mode === 'central' ? '中心服务' : '本机直连', { exact: true }).waitFor()
    await profile.getByRole('button', { name: '修改密码', exact: true }).click()
    const changePassword = page.getByRole('dialog', { name: '修改密码', exact: true })
    await changePassword.getByRole('button', { name: '取消', exact: true }).click()
    if (mode === 'local') {
      await rail.getByRole('button', { name: '设备', exact: true }).click()
      await page.getByRole('dialog', { name: '设备授权', exact: true }).getByTitle('关闭').click()
    }
    assert.equal(await rail.getByRole('button', { name: '操作记录', exact: true }).count(), 0)
    await logoToggle.click()
    assert.equal(await logoToggle.getAttribute('aria-expanded'), 'false')
    assert.equal(await rail.getByRole('button', { name: '操作记录', exact: true }).count(), 0)
    await openFullManagement('项目 A', 'east')
    await menu.getByRole('button', { name: '查看操作记录', exact: true }).click()
    const legacyHistory = page.getByRole('dialog', { name: '会话操作记录', exact: true })
    await legacyHistory.getByLabel('仅当前会话', { exact: true }).uncheck()
    await legacyHistory
      .locator('.operation-history-item')
      .filter({ hasText: legacyOperation })
      .getByText('结果未知', { exact: true })
      .waitFor()
    await legacyHistory.getByRole('button', { name: '关闭操作记录', exact: true }).click()
    assert.equal(await page.locator('html').getAttribute('data-theme'), 'light')
    assert.equal(await page.locator('.sessions').evaluate((node) => node.offsetWidth), 372)
    const appearance = page.getByRole('dialog', { name: '系统设置', exact: true })
    const editAppearance = () => rail.getByRole('button', { name: '系统设置', exact: true }).click()
    const saveAppearance = () => appearance.getByRole('button', { name: '保存设置', exact: true }).click()
    await editAppearance()
    await appearance.waitFor()
    const settingsEntry = rail.getByRole('button', { name: '系统设置', exact: true })
    assert.equal(await settingsEntry.getAttribute('aria-expanded'), 'true')
    const railBounds = await rail.boundingBox()
    const panelBounds = await appearance.boundingBox()
    assert.ok(panelBounds.x > railBounds.x + railBounds.width && panelBounds.width > 750)
    await appearance.getByLabel('主题', { exact: true }).selectOption('dark')
    await appearance.getByLabel('默认阅读模式', { exact: true }).selectOption('summary')
    await appearance.getByLabel('待处理交互', { exact: true }).selectOption('false')
    await saveAppearance()
    await page.waitForFunction(() => document.documentElement.dataset.theme === 'dark')
    assert.equal(await initialBanner.count(), 0)
    await page.locator('.thread-row').filter({ hasText: '项目 B' }).click()
    const inlineRequest = page.getByRole('group', { name: '待处理交互', exact: true })
    await inlineRequest.getByText('合成审批', { exact: true }).waitFor()
    assert.equal(interactionWrites.length, 0)
    await editAppearance()
    await appearance.getByLabel('待处理交互', { exact: true }).selectOption('true')
    await saveAppearance()
    await inlineRequest.waitFor({ state: 'detached' })
    await initialBanner.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
    await editAppearance()
    await appearance.getByLabel('主题', { exact: true }).selectOption('light')
    await appearance.getByRole('tab', { name: '界面设置', exact: true }).press('ArrowRight')
    assert.equal(
      await appearance.getByRole('tab', { name: '通知设置', exact: true }).getAttribute('aria-selected'),
      'true',
    )
    await appearance.getByText(/尚未配置/).waitFor()
    assert.equal(await appearance.getByRole('button', { name: '启用后台通知' }).count(), 0)
    assert.equal(await appearance.getByLabel('主题', { exact: true }).isVisible(), false)
    await appearance.getByRole('tab', { name: '界面设置', exact: true }).click()
    assert.equal(await appearance.getByLabel('主题', { exact: true }).inputValue(), 'light')
    assert.equal(
      await appearance.getByLabel('主题', { exact: true }).locator('option[value=dark]').textContent(),
      '深色（默认）',
    )
    assert.equal(await appearance.locator('.theme-preview-dark strong').textContent(), '深色（默认）')
    if (process.env.CODEX_RC_SCREENSHOT_DIR)
      await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/workspace-settings.png' })
    await connections.click()
    const desktopConnections = page.getByRole('dialog', { name: '连接管理', exact: true })
    await desktopConnections.waitFor()
    await appearance.waitFor({ state: 'detached' })
    assert.equal(await connections.getAttribute('aria-expanded'), 'true')
    const tutorialTab = desktopConnections.getByRole('tab', { name: '使用教程', exact: true })
    const writeCountBeforeTutorial = writes.length
    await tutorialTab.click()
    await desktopConnections.getByRole('heading', { name: /安装与启动 SSH/ }).waitFor()
    const tutorial = desktopConnections.locator('.connection-tutorial')
    const platformTabs = tutorial.getByRole('tablist', { name: '教程平台' })
    assert.equal(
      await platformTabs.getByRole('tab', { name: 'Linux 平台' }).getAttribute('aria-selected'),
      'true',
    )
    assert.ok((await tutorial.innerText()).includes('sudo apt install openssh-server'))
    assert.ok((await tutorial.innerText()).includes('codex app-server daemon start'))
    assert.ok((await tutorial.innerText()).includes('ssh_known_hosts'))
    const installCommand = tutorial.locator('.tutorial-command').filter({ hasText: 'Ubuntu / Debian' })
    assert.equal(
      await installCommand.locator('pre').textContent(),
      'sudo apt update\nsudo apt install openssh-server\nsudo systemctl enable --now ssh\nsystemctl status ssh',
    )
    // Clipboard uses a synthetic browser stub, never executes the command.
    await page.evaluate(() => {
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: {
          writeText: async (text) => {
            window.__tutorialCopied = text
          },
        },
      })
    })
    await installCommand.getByRole('button', { name: '复制Ubuntu / Debian命令' }).click()
    assert.equal(
      await page.evaluate(() => window.__tutorialCopied),
      await installCommand.locator('pre').textContent(),
    )
    await page.evaluate(() => {
      delete navigator.clipboard
      delete window.__tutorialCopied
    })
    await platformTabs.getByRole('tab', { name: 'Linux 平台' }).press('ArrowRight')
    await tutorial.getByText('管理员 PowerShell', { exact: true }).waitFor()
    assert.ok((await tutorial.innerText()).includes('OpenSSH.Server~~~~0.0.1.0'))
    assert.ok((await tutorial.innerText()).includes('windows_ssh_known_hosts'))
    assert.ok((await tutorial.innerText()).includes('cmd.exe /d /c codex --version'))
    assert.equal(
      await desktopConnections.getByRole('button', { name: '添加运行环境', exact: true }).count(),
      0,
    )
    assert.equal(writes.length, writeCountBeforeTutorial)
    await desktopConnections.getByRole('tab', { name: '运行环境', exact: true }).click()
    await desktopConnections.getByRole('button', { name: '添加运行环境', exact: true }).waitFor()
    if (process.env.CODEX_RC_SCREENSHOT_DIR)
      await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/workspace-connections.png' })
    await editAppearance()
    await desktopConnections.waitFor({ state: 'detached' })
    await page.keyboard.press('Escape')
    await appearance.waitFor({ state: 'detached' })
    assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark')
    await page.setViewportSize({ width: 390, height: 800 })
    await page.getByTitle('返回会话列表', { exact: true }).click()
    await page.mouse.move(0, 0)
    assert.ok(
      await batchToggle.evaluate((button) => {
        const background = getComputedStyle(button).backgroundColor
        return (
          background !== 'rgba(0, 0, 0, 0)' &&
          background ===
            getComputedStyle(button.closest('.group-toolbar').querySelector('.session-sort')).backgroundColor
        )
      }),
    )
    await assertCompactFilters()
    await page.setViewportSize({ width: 320, height: 800 })
    await assertCompactFilters()
    await assertListActionRow()
    await page.getByRole('button', { name: '目录列表', exact: true }).click()
    await assertListActionRow()
    await page.getByRole('button', { name: '全部会话', exact: true }).click()
    await page.setViewportSize({ width: 390, height: 800 })
    await assertListActionRow()
    const mobileCreate = page.locator('.group-toolbar').getByRole('button', { name: '新建会话', exact: true })
    await mobileCreate.click()
    const mobileCreationDialog = page.getByRole('dialog', { name: '新建会话', exact: true })
    await mobileCreationDialog.getByRole('button', { name: '关闭新建会话', exact: true }).click()
    await mobileCreationDialog.waitFor({ state: 'detached' })
    assert.equal(await mobileCreate.evaluate((el) => el === document.activeElement), true)
    assert.equal(await page.locator('.rail-drawer').count(), 0)
    assert.equal(await page.locator('.list-header').getByRole('button', { name: '连接管理' }).count(), 0)
    assert.equal(await page.locator('.list-header .account-trigger').count(), 1)
    assert.equal(await page.locator('.account-trigger').count(), 1)
    assert.equal(await accountMenu.count(), 1)
    await page.getByRole('button', { name: '展开导航侧栏' }).click()
    const mobileRail = page.getByRole('dialog', { name: '导航侧栏' })
    await assertAccountPlacement(mobileRail, true)
    const mobileLogo = mobileRail.locator('button.rail-toggle')
    assert.equal(await mobileLogo.evaluate((node) => node === document.activeElement), true)
    await mobileLogo.click()
    await mobileRail.waitFor({ state: 'hidden' })
    assert.equal(
      await page
        .getByRole('button', { name: '展开导航侧栏' })
        .evaluate((node) => node === document.activeElement),
      true,
    )
    await page.getByRole('button', { name: '展开导航侧栏' }).click()
    assert.equal(await mobileRail.getByRole('button', { name: '操作记录', exact: true }).count(), 0)
    await mobileRail.getByRole('button', { name: '连接管理', exact: true }).click()
    const mobileConnections = page.getByRole('dialog', { name: '连接管理', exact: true })
    await mobileConnections.getByRole('tab', { name: '使用教程', exact: true }).click()
    await mobileConnections.getByRole('tab', { name: 'Windows 平台', exact: true }).click()
    await mobileConnections.getByText('管理员 PowerShell', { exact: true }).waitFor()
    await page.setViewportSize({ width: 320, height: 720 })
    assert.ok(
      await mobileConnections
        .locator('.connection-tutorial')
        .evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
    )
    await page.setViewportSize({ width: 390, height: 800 })
    await mobileConnections.getByRole('button', { name: '关闭管理面板' }).click()
    await page.getByRole('button', { name: '展开导航侧栏' }).click()
    await mobileRail.getByRole('button', { name: '系统设置', exact: true }).click()
    await appearance.getByRole('tab', { name: '通知设置', exact: true }).click()
    await appearance.getByText(/尚未配置/).waitFor()
    assert.equal(await appearance.getAttribute('aria-modal'), 'true')
    assert.equal(await listViews.evaluate((el) => !!el.closest('[inert]')), true)
    if (process.env.CODEX_RC_SCREENSHOT_DIR)
      await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/workspace-settings-mobile.png' })
    await appearance.getByRole('button', { name: '关闭设置', exact: true }).click()
    await page.setViewportSize({ width: 1280, height: 800 })
    await page.getByRole('button', { name: '扫描会话', exact: true }).click()
    await page.getByText('扫描完成', { exact: true }).waitFor()
    assert.deepEqual(
      scanWrites.sort(),
      mode === 'central' ? [api + '/targets/east/scan', api + '/targets/west/scan'] : [api + '/threads/scan'],
    )
    await page.locator('.thread-row').filter({ hasText: '项目 A' }).click()
    await page.getByRole('heading', { name: '项目 A', exact: true }).waitFor()
    await page.evaluate(
      (link) => navigator.serviceWorker.dispatchEvent(new MessageEvent('message', { data: link })),
      {
        type: 'open-thread',
        threadId: b.id,
        targetId: mode === 'central' ? 'west' : null,
      },
    )
    await page.getByRole('heading', { name: '项目 B', exact: true }).waitFor()
    if (mode === 'central') {
      await page.waitForFunction(
        () =>
          document.querySelector('select[aria-label="筛选类型"]').value === 'device' &&
          document.querySelector('select[aria-label="筛选值"]').value === 'west',
      )
      await deviceFilter.selectOption('')
    }

    assert.equal(
      await page.locator('.thread-row').first().locator('.session-title-text').innerText(),
      '项目 B',
    )
    await statusFilter.selectOption('attention')
    await page.locator('.thread-row').filter({ hasText: '项目 A' }).waitFor({ state: 'detached' })
    await statusFilter.selectOption('all')
    await page.getByRole('button', { name: '目录列表', exact: true }).click()
    await page.locator('.folder-header').first().waitFor()
    assert.equal(await page.locator('.folder-header').count(), mode === 'central' ? 2 : 1)
    await page.locator('.folder-header button').first().click()
    await page.locator('.thread-row').filter({ hasText: '项目 B' }).waitFor({ state: 'detached' })
    await page.locator('.folder-header button').first().click()
    await page.getByRole('button', { name: '折叠全部目录', exact: true }).click()
    await page.locator('.thread-entry .thread-row').first().waitFor({ state: 'detached' })
    await page.getByRole('button', { name: '展开全部目录', exact: true }).click()
    await page.getByRole('button', { name: '全部会话', exact: true }).click()
    await page.getByRole('button', { name: /加载更多会话/ }).click()
    await page.locator('.thread-row').filter({ hasText: '历史项目' }).waitFor()
    await listViews.getByRole('button', { name: '活跃会话', exact: true }).click()
    await page.locator('.thread-row').filter({ hasText: '历史项目' }).waitFor({ state: 'detached' })
    await page.locator('.thread-row').filter({ hasText: '项目 A' }).first().waitFor()
    await page.locator('.thread-row').filter({ hasText: '项目 B' }).waitFor()
    await listViews.getByRole('button', { name: '全部会话', exact: true }).click()
    await page.locator('.thread-row').filter({ hasText: '历史项目' }).waitFor()
    await directoryFilter.selectOption('/fixture/archive')
    await page.locator('.thread-row').filter({ hasText: '项目 A' }).waitFor({ state: 'detached' })
    await directoryFilter.selectOption('')
    await statusFilter.selectOption('unloaded')
    await page.locator('.thread-row').filter({ hasText: '项目 A' }).waitFor({ state: 'detached' })
    await page.locator('.thread-row').filter({ hasText: '历史项目' }).waitFor()
    await statusFilter.selectOption('all')
    await sessionRow('历史项目').locator('.thread-row').click()
    await page.getByRole('heading', { name: '历史项目', exact: true }).waitFor()
    await page.reload()
    await page.getByRole('heading', { name: '历史项目', exact: true }).waitFor()
    await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
    assert.equal(await sessionRow('历史项目').count(), 0)
    assert.equal(lifecycleWrites.length, 0)
    await page.setViewportSize({ width: 390, height: 800 })
    await showSessionList()
    const bHeading = page.getByRole('heading', { name: '项目 B', exact: true })
    const bMessage = page.getByText('项目 B 最近消息', { exact: true })
    await sessionRow('项目 B').locator('.thread-row').click()
    await bMessage.waitFor()
    await page.reload()
    await page.locator('.workspace.mobile-chat').waitFor()
    await bHeading.waitFor()
    await bMessage.waitFor()
    await showSessionList()
    await page.reload()
    await sessionRow('项目 A').waitFor()
    assert.equal(await page.locator('.workspace.mobile-chat').count(), 0)
    await sessionRow('项目 B').locator('.thread-row').click()
    await bMessage.waitFor()
    assert.equal(await page.locator('.chat-header .account-trigger').count(), 1)
    assert.equal(await page.locator('.account-trigger').count(), 1)
    assert.ok(await page.locator('.chat-header').evaluate((el) => el.scrollWidth <= el.clientWidth + 1))
    versions.west.epoch = 'west-replaced-epoch'
    await page.reload()
    await sessionRow('项目 B').waitFor()
    await page.waitForFunction(() => !history.state?.codexRcOpenSession)
    assert.equal(await page.locator('.workspace.mobile-chat').count(), 0)
    await initialBanner.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
    await initialBanner.waitFor({ state: 'detached' })
    await accountMenu.click()
    const mobileAccount = page.getByRole('menu', { name: '用户账户菜单', exact: true })
    assert.ok(
      await mobileAccount.evaluate((el) => {
        const rect = el.getBoundingClientRect()
        return rect.left >= 0 && rect.right <= innerWidth && rect.top >= 0 && rect.bottom <= innerHeight
      }),
    )
    await mobileAccount.getByRole('menuitem', { name: '用户资料', exact: true }).click()
    await mobileRail.waitFor({ state: 'hidden' })
    await profile.getByRole('button', { name: '关闭用户资料', exact: true }).click()
    assert.equal(await accountMenu.evaluate((el) => el === document.activeElement), true)
    await page.getByRole('button', { name: '目录列表', exact: true }).click()
    await page.locator('.folder-header').first().waitFor()
    await page.getByRole('button', { name: '全部会话', exact: true }).click()
    await page.setViewportSize({ width: 1280, height: 800 })
    const aLimitPath = mode === 'local' ? api + '/account/limits' : api + '/targets/east/limits'
    const priorLimitReads = reads.filter((path) => path === aLimitPath).length
    await page.locator('.thread-row').filter({ hasText: '项目 A' }).click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    if (process.env.CODEX_RC_SCREENSHOT_DIR)
      await page.screenshot({ path: resolve(process.env.CODEX_RC_SCREENSHOT_DIR, 'central-desktop.png') })
    await page.getByRole('button', { name: '当前会话更多操作', exact: true }).click()
    await menu.getByRole('button', { name: '快捷动作', exact: true }).click()
    const shortcuts = page.getByRole('dialog', { name: '会话快捷动作', exact: true })
    await shortcuts.getByLabel('筛选快捷动作').fill('最新消息')
    await shortcuts.getByRole('button', { name: /回到最新消息/ }).click()
    await shortcuts.waitFor({ state: 'detached' })
    const status = page.getByRole('group', { name: '会话状态栏', exact: true })
    await status.getByText('fixture-model', { exact: false }).waitFor()
    await status.getByRole('button', { name: /额度 75% · 60%/ }).waitFor()
    const reset = status.locator('.quota-reset-control')
    await reset.filter({ hasText: /重置 5h .* · 7d / }).waitFor({ state: 'attached' })
    await assertStatusTextAlignment(status)
    const eastReset = await reset.getAttribute('title')
    assert.match(eastReset, /5h \d{4}\/\d{2}\/\d{2} \d{2}:\d{2} · 7d /)
    await status.getByRole('button', { name: /额度 75% · 60%/ }).click()
    const quotaDetails = page.getByRole('dialog', { name: '账户额度', exact: true })
    await quotaDetails.getByText('合成额度', { exact: true }).waitFor()
    await quotaDetails.getByRole('button', { name: '关闭额度详情', exact: true }).click()
    const initialLimitCount = reads.filter((path) => path === aLimitPath).length
    assert.equal(initialLimitCount - priorLimitReads, 1)
    assert.equal(await page.getByText('历史消息 A 0', { exact: true }).count(), 0)
    assert.ok(!reads.some((path) => path.endsWith('/activity')))
    await page.getByRole('button', { name: /查看本轮执行记录/ }).click()
    await page.getByText('合成执行记录', { exact: true }).first().waitFor()
    const moreOutput = page.getByRole('button', { name: '加载更多输出', exact: true })
    await moreOutput.evaluate((button) => button.scrollIntoView({ block: 'center' }))
    await moreOutput.click()
    await page.locator('.tool-item summary').click()
    await page.getByText('完整合成输出', { exact: true }).waitFor()
    await page.getByRole('button', { name: /收起执行记录/ }).click()
    await page
      .getByText(/缓存执行项|有执行活动，详情按需读取/)
      .first()
      .waitFor()
    await page.locator('.transcript').evaluate((element) => {
      element.scrollTop = element.scrollHeight
    })
    const latest = page.locator('.transcript .bubble').filter({ hasText: '项目 A 最近消息' })
    const anchorBefore = (await latest.boundingBox()).y
    await page
      .getByRole('button', { name: '加载更早消息', exact: true })
      .evaluate((element) => element.click())
    await page.getByText('历史消息 A 0', { exact: true }).waitFor()
    await page.waitForFunction(
      (y) =>
        Math.abs(
          [...document.querySelectorAll('.transcript .bubble')]
            .find((node) => node.textContent.trim() === '项目 A 最近消息')
            ?.getBoundingClientRect().y - y,
        ) < 8,
      anchorBefore,
    )
    assert.equal(await latest.count(), 1)
    const composer = page.getByLabel('会话消息输入')
    await composer.fill('测试草稿 A')
    await composer.press('Home')
    await composer.press('ArrowUp')
    assert.equal(await composer.inputValue(), '历史输入 A')
    await composer.press('ArrowDown')
    assert.equal(await composer.inputValue(), '测试草稿 A')
    await page.getByRole('button', { name: '当前会话更多操作', exact: true }).click()
    await menu.getByRole('button', { name: '快捷动作', exact: true }).click()
    await shortcuts.getByLabel('筛选快捷动作').fill('最新消息')
    await shortcuts.getByRole('button', { name: /回到最新消息/ }).click()
    await shortcuts.waitFor({ state: 'detached' })
    await page.setViewportSize({ width: 390, height: 800 })
    await page.waitForFunction(() => {
      const pane = document.querySelector('.transcript')
      return pane && pane.scrollHeight - pane.clientHeight - pane.scrollTop < 40
    })
    if (process.env.CODEX_RC_SCREENSHOT_DIR)
      await page.screenshot({ path: resolve(process.env.CODEX_RC_SCREENSHOT_DIR, 'central-mobile.png') })
    await page.getByRole('button', { name: '上一条历史输入', exact: true }).click()
    assert.equal(await composer.inputValue(), '历史输入 A')
    await page.getByRole('button', { name: '下一条历史输入', exact: true }).click()
    assert.equal(await composer.inputValue(), '测试草稿 A')
    await page.setViewportSize({ width: 320, height: 460 })
    await page.waitForFunction(
      () => Math.abs(document.querySelector('.unified-reader').clientHeight - 460) < 2,
    )
    if (process.env.CODEX_RC_SCREENSHOT_DIR)
      await page.screenshot({ path: resolve(process.env.CODEX_RC_SCREENSHOT_DIR, mode + '-320.png') })
    const editorBounds = await composer.boundingBox()
    assert.ok(
      editorBounds &&
        editorBounds.x >= 0 &&
        editorBounds.x + editorBounds.width <= 320 &&
        editorBounds.y + editorBounds.height <= 460,
    )
    await assertStableLongDraft(page, '.transcript')
    assert.equal(await composer.inputValue(), '测试草稿 A')
    const unfoldStatus = status.getByRole('button', { name: '展开会话状态', exact: true })
    await unfoldStatus.click()
    await reset.waitFor()
    await assertStatusTextAlignment(status)
    assert.ok(
      await reset.evaluate((cell) => {
        const r = cell.getBoundingClientRect()
        return r.left >= 0 && r.right <= innerWidth && cell.scrollWidth <= cell.clientWidth + 1
      }),
    )
    await status.getByRole('button', { name: '收起会话状态', exact: true }).click()
    await page.setViewportSize({ width: 1280, height: 800 })
    await page.locator('.thread-row').filter({ hasText: '项目 B' }).click()
    await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
    assert.equal(await composer.inputValue(), '')
    await status
      .getByRole('button', { name: mode === 'central' ? /额度 30% · 60%/ : /额度 75% · 60%/ })
      .waitFor()
    assert.notEqual(await reset.getAttribute('title'), eastReset)
    await composer.fill('测试草稿 B')
    await page.locator('.thread-row').filter({ hasText: '项目 A' }).click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    assert.equal(await composer.inputValue(), '测试草稿 A')
    await status.getByRole('button', { name: /额度 75% · 60%/ }).waitFor()
    assert.equal(await reset.getAttribute('title'), eastReset)
    assert.equal(reads.filter((path) => path === aLimitPath).length, initialLimitCount)
    denyTranscript = true
    await page.locator('.thread-row').filter({ hasText: '项目 B' }).click()
    await page.getByText('你的远程工作台', { exact: true }).waitFor()
    await accountMenu.waitFor()
    assert.equal(await page.getByRole('heading', { name: '登录工作台' }).count(), 0)
    denyTranscript = false
    await page.locator('.thread-row').filter({ hasText: '项目 A' }).click()
    await composer.waitFor()
    assert.equal(await composer.inputValue(), '测试草稿 A')
    assert.equal(await page.getByText('历史消息 A 0', { exact: true }).count(), 0)
    await page.getByRole('button', { name: '搜索会话', exact: true }).click()
    await page.getByRole('textbox', { name: '搜索会话', exact: true }).fill('项目 A')
    await page.getByRole('textbox', { name: '搜索会话', exact: true }).press('Enter')
    await page.locator('.thread-row').filter({ hasText: '项目 B' }).waitFor({ state: 'detached' })
    await page
      .getByRole('region', { name: '待处理交互列表' })
      .getByText(/项目 B/)
      .waitFor()
    assert.deepEqual(writes, [api + '/auth/login', api + '/auth/password'])
    if (mode === 'local') assert.ok(!reads.some((path) => path.includes('/targets/')))
    else {
      assert.ok(reads.includes('/api/v2/targets/east/threads/shared/transcript'))
      assert.ok(reads.includes('/api/v2/targets/west/threads/shared/transcript'))
      assert.ok(reads.includes('/api/v2/targets/west/pending'))
      omitWestPage = true
      await page.getByRole('textbox', { name: '搜索会话', exact: true }).fill('')
      const reloaded = page.waitForResponse((response) => {
        const url = new URL(response.url())
        return url.pathname === '/api/v2/threads' && url.searchParams.get('search') === ''
      })
      await page.getByRole('textbox', { name: '搜索会话', exact: true }).press('Enter')
      await reloaded
      await page
        .getByRole('region', { name: '待处理交互列表' })
        .getByText(/项目 B/)
        .waitFor()
      assert.equal(await page.locator('.thread-row').filter({ hasText: '项目 B' }).count(), 0)
    }
    await page.getByRole('textbox', { name: '搜索会话', exact: true }).fill('')
    await page.getByRole('textbox', { name: '搜索会话', exact: true }).press('Enter')
    await page.getByRole('button', { name: '常用提示词', exact: true }).click()
    const promptDialog = page.getByRole('dialog', { name: '常用提示词', exact: true })
    await promptDialog.getByRole('button', { name: '账号收藏', exact: true }).waitFor()
    await promptDialog.getByRole('button', { name: /添加常用提示词/ }).click()
    await promptDialog.getByLabel('新的常用提示词').fill('新账号收藏')
    await promptDialog.getByRole('button', { name: '添加', exact: true }).click()
    await promptDialog.getByRole('button', { name: '新账号收藏', exact: true }).waitFor()
    assert.ok(promptLibraries[0].items.includes('新账号收藏'))
    await promptDialog.getByRole('button', { name: '关闭常用提示词' }).click()
    const target = mode === 'local' ? 'local' : 'east'
    await managePreference('项目 A', 'east', '置顶会话')
    await sessionRow('项目 A').getByTitle('已置顶').waitFor()
    assert.deepEqual(preferences[target].data.pins, [a.id])
    if (mode === 'central') assert.deepEqual(preferences.west.data.pins, [])
    await managePreference('项目 A', 'east', '编辑标签')
    await page.locator('.tag-editor-form input').first().fill('测试标签')
    await page.getByRole('button', { name: '保存', exact: true }).click()
    await page.getByRole('dialog').waitFor({ state: 'detached' })
    assert.equal(preferences[target].data.tags[0].label, '测试标签')
    await page.reload()
    await page.waitForFunction(() => document.documentElement.dataset.theme === 'dark')
    await sessionRow('项目 A').getByTitle('已置顶').waitFor()
    await page.getByRole('button', { name: '常用提示词', exact: true }).click()
    await promptDialog.getByRole('button', { name: '新账号收藏', exact: true }).waitFor()
    await promptDialog.getByRole('button', { name: '关闭常用提示词' }).click()
    await initialBanner.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
    await initialBanner.waitFor({ state: 'detached' })

    await page
      .locator('.thread-entry')
      .filter({ hasText: '项目 A' })
      .getByRole('img', { name: '测试标签' })
      .waitFor()
    conflict = true
    const count = preferenceWrites.length
    await managePreference('项目 A', 'east', '取消置顶')
    await page.getByText('east · 其他设备已更新偏好，已刷新，请重新应用本次修改。', { exact: true }).waitFor()
    assert.equal(preferenceWrites.length, count + 1)
    assert.deepEqual(preferences[target].data.pins, [a.id])
    await page.getByRole('button', { name: '批量管理', exact: true }).click()
    await page.getByLabel('选择会话 项目 A', { exact: true }).check()
    await page.getByLabel('批量操作').selectOption('unpin')
    await page.getByRole('button', { name: '确认（1）' }).click()
    await page.getByRole('button', { name: '确认（0）' }).waitFor()
    assert.deepEqual(preferences[target].data.pins, [])
    await page.getByLabel('选择会话 辅助项目', { exact: true }).check()
    await page.getByLabel('批量操作').selectOption('tag-add')
    const tag = preferences[target].data.tags[0]
    await page.getByLabel('批量标签').selectOption(tag.id)
    await page.getByRole('button', { name: '确认（1）' }).click()
    await page.getByRole('button', { name: '确认（0）' }).waitFor()
    assert.deepEqual(preferences[target].data.tagAssignments[a2.id], [tag.id])
    await page.getByLabel('选择会话 辅助项目', { exact: true }).check()
    await page.getByLabel('批量操作').selectOption('tag-remove')
    await page.getByLabel('批量标签').selectOption(tag.id)
    await page.getByRole('button', { name: '确认（1）' }).click()
    await page.getByRole('button', { name: '确认（0）' }).waitFor()
    assert.equal(preferences[target].data.tagAssignments[a2.id], undefined)
    await page.getByRole('button', { name: '关闭批量管理', exact: true }).click()
    // Reorder in the default multi-device view, without requiring a device filter.
    if (mode === 'central') await deviceFilter.selectOption('')
    const dragHandle = sessionRow('项目 A').locator('.thread-row')
    assert.equal(await dragHandle.locator('.reorder-avatar').count(), 1)
    assert.equal(await page.locator('.session-drag-handle').count(), 0)
    await dragHandle.dragTo(sessionRow('辅助项目'), { targetPosition: { x: 30, y: 45 } })
    await page.getByLabel('会话排序').waitFor()
    await page.waitForFunction(
      () => document.querySelector('select[aria-label="会话排序"]').value === 'manual',
    )
    assert.ok(
      preferences[target].data.manualOrder.indexOf(a2.id) <
        preferences[target].data.manualOrder.indexOf(a.id),
    )
    await dragHandle.press('ArrowUp')
    await page.waitForFunction(() => {
      const rows = [...document.querySelectorAll('.thread-entry')].map((item) => item.textContent)
      return (
        rows.findIndex((text) => text.includes('项目 A')) <
        rows.findIndex((text) => text.includes('辅助项目'))
      )
    })
    await sessionRow('辅助项目').locator('.avatar').click()
    await page.getByRole('heading', { name: '辅助项目', exact: true }).waitFor()
    a.lastAgentVersion = 'f'.repeat(24)
    await page.reload()
    await initialBanner.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
    await initialBanner.waitFor({ state: 'detached' })
    await sessionRow('项目 A').waitFor()
    await sessionRow('项目 A').getByTitle('已置顶').waitFor({ state: 'detached' })
    await statusFilter.selectOption('unread')
    const unreadA = page.locator('.thread-row').filter({ hasText: '项目 A' })
    await unreadA.click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await unreadA.waitFor({ state: 'detached' })
    assert.equal(preferences[target].data.seen[a.id], a.lastAgentVersion)
    await page
      .getByRole('region', { name: '待处理交互列表' })
      .getByText(/项目 B/)
      .waitFor()
    if (mode === 'central') {
      westUnavailable = true
      await statusFilter.selectOption('all')
      const refresh = page.waitForResponse(
        (response) => new URL(response.url()).pathname === '/api/v2/threads',
      )
      await page.getByRole('button', { name: '扫描会话', exact: true }).click()
      await refresh
      await page.getByText('会话暂不可用', { exact: true }).waitFor()
      await page.locator('.thread-row').filter({ hasText: '项目 A' }).waitFor()
    }
    assert.ok(
      writes.every(
        (path) =>
          [api + '/auth/login', api + '/auth/password', api + '/prompts'].includes(path) ||
          path.endsWith('/preferences'),
      ),
    )
    await statusFilter.selectOption('all')
    await page.locator('.thread-row').filter({ hasText: '项目 A' }).click()
    const sendButton = page.getByRole('button', { name: '发送', exact: true })
    await page.getByLabel('会话消息输入').fill('合成发送测试')
    await sendButton.click()
    await page.getByText('合成发送测试', { exact: true }).waitFor()
    assert.equal(commandWrites.length, 1)
    assert.equal(commandWrites[0].body.expectedTurnId, null)
    await page.getByRole('button', { name: '■ 停止', exact: true }).waitFor()
    await page.getByLabel('已运行时长', { exact: true }).waitFor()
    assert.match(await page.getByLabel('已运行时长', { exact: true }).innerText(), /^3m \d+s$/)
    const originalViewport = page.viewportSize()
    for (const width of [1280, 1600, 390]) {
      await page.setViewportSize({ width, height: 800 })
      await page.waitForFunction(() => {
        const indicator = document.querySelector('.working .processing-dot')?.getBoundingClientRect()
        const transcript = document.querySelector('.transcript-content')?.getBoundingClientRect()
        return !!indicator?.width && !!transcript?.width && Math.abs(indicator.left - transcript.left) < 1
      })
    }
    await page.setViewportSize(originalViewport)
    page.once('dialog', (dialog) => dialog.accept())
    await page.getByRole('button', { name: '■ 停止', exact: true }).click()
    await page.getByRole('button', { name: '■ 停止', exact: true }).waitFor({ state: 'detached' })
    assert.equal(commandWrites.length, 2)
    assert.equal(commandWrites[1].body.expectedTurnId, 'fixture-active')
    loseNext = true
    await page.getByLabel('会话消息输入').fill('合成未知结果')
    await sendButton.click()
    await page.getByRole('button', { name: '核对操作', exact: true }).waitFor()
    assert.equal(commandWrites.length, 3)
    assert.ok(await sendButton.isDisabled())
    await page.getByRole('button', { name: '核对操作', exact: true }).click()
    assert.equal(commandWrites.length, 3)
    commandRecords.at(-1).state = 'confirmed'
    await page.getByRole('button', { name: '核对操作', exact: true }).waitFor({ state: 'detached' })
    assert.equal(commandWrites.length, 3)
    assert.equal(await page.getByText('合成发送测试', { exact: true }).count(), 1)
    rejectNext = true
    await page.getByLabel('会话消息输入').fill('合成拒绝恢复草稿')
    const denied = page.waitForResponse(
      (response) => new URL(response.url()).pathname.endsWith('/messages') && response.status() === 409,
    )
    await sendButton.click()
    await denied
    await page.waitForFunction(
      () => document.querySelector('textarea[aria-label="会话消息输入"]').value === '合成拒绝恢复草稿',
    )
    assert.equal(commandWrites.length, 4)
    assert.equal(await page.getByText('合成拒绝恢复草稿', { exact: true }).count(), 0)

    assert.equal(await page.locator('.composer .queue-button').count(), 0)
    await page.getByRole('button', { name: '当前会话更多操作', exact: true }).click()
    await menu.getByRole('button', { name: '快捷动作', exact: true }).click()
    await shortcuts.getByLabel('筛选快捷动作').fill('队列')
    await shortcuts.getByText('无匹配的可用内置动作。').waitFor()
    await shortcuts.getByRole('button', { name: '关闭快捷动作', exact: true }).click()
    assert.equal(queueWrites.length, 0)
    assert.ok(!reads.some((path) => /\/queue(?:\/[^/]+)?$/.test(path)))
    assert.equal(queueItems.length, 1, 'The existing native queue must remain untouched')
    const picker = page.waitForEvent('filechooser')
    await page.getByRole('button', { name: '添加图片', exact: true }).click()
    await (
      await picker
    ).setFiles({
      name: 'fixture.png',
      mimeType: 'image/png',
      buffer: Buffer.from(
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMB/6X5xMsAAAAASUVORK5CYII=',
        'base64',
      ),
    })
    await page.getByRole('button', { name: '预览图片 1', exact: true }).waitFor()
    await page.locator('.attachment-preview').getByRole('button', { name: '移除', exact: true }).click()
    await page.getByRole('button', { name: '预览图片 1', exact: true }).waitFor({ state: 'detached' })
    await assertClipboardImageDraft(page)
    assert.equal(commandWrites.length, 4, 'Pasting images must not send')
    await page.getByLabel('会话消息输入').fill('合成图片发送')
    const sentImage = page.waitForResponse(
      (response) => new URL(response.url()).pathname.endsWith('/messages') && response.status() === 200,
    )
    await sendButton.click()
    await sentImage
    await page.getByRole('button', { name: '预览图片 1', exact: true }).waitFor({ state: 'detached' })
    assert.equal(commandWrites.at(-1).body.text, '合成图片发送')
    assert.equal(commandWrites.at(-1).body.images.length, 1)
    assert.ok(commandWrites.at(-1).body.images[0].startsWith('data:image/png;base64,'))
    loseNext = true
    page.once('dialog', (dialog) => dialog.accept())
    await page.getByRole('button', { name: '■ 停止', exact: true }).click()
    await page.getByRole('button', { name: '核对操作', exact: true }).waitFor()
    const unknown = commandRecords.at(-1)
    assert.equal(unknown.state, 'unknown')
    const sentCount = commandWrites.length
    assert.equal(await page.getByRole('button', { name: '会话操作记录', exact: true }).count(), 0)
    await page.getByRole('button', { name: '当前会话更多操作', exact: true }).click()
    await menu.getByRole('button', { name: '查看操作记录', exact: true }).click()
    const records = page.getByRole('dialog', { name: '会话操作记录' })
    const unknownRecord = records.locator('.operation-history-item').filter({ hasText: unknown.operationId })
    await unknownRecord.getByText('结果未知', { exact: true }).waitFor()
    page.once('dialog', (dialog) => dialog.accept())
    await unknownRecord.getByRole('button', { name: '已在原终端核对', exact: true }).click()
    await unknownRecord.getByText('结果未知 · 已人工核对', { exact: true }).waitFor()
    assert.equal(unknown.state, 'unknown')
    if (mode === 'central') assert.equal(unknown.reviewed, true)
    assert.equal(commandWrites.length, sentCount)
    await records.getByRole('button', { name: '关闭操作记录', exact: true }).click()
    await page.getByRole('button', { name: '核对操作', exact: true }).waitFor({ state: 'detached' })
    await page.getByLabel('会话消息输入').fill('保留原草稿')
    await page.getByRole('button', { name: '常用提示词', exact: true }).click()
    const templateSent = page.waitForResponse(
      (response) => new URL(response.url()).pathname.endsWith('/messages') && response.status() === 200,
    )
    await promptDialog.getByRole('button', { name: '账号收藏', exact: true }).click()
    await templateSent
    assert.equal(commandWrites.at(-1).body.text, '账号收藏')
    assert.equal(await page.getByLabel('会话消息输入').inputValue(), '保留原草稿')
    assert.equal(commandWrites.at(-1).body.images, undefined)
    // A's editor stays focused while the independently indexed B request arrives.
    updateAttention(false)
    const banner = page.getByRole('region', { name: '待处理交互', exact: true })
    await banner.waitFor({ state: 'detached' })
    const activeEditor = page.getByLabel('会话消息输入')
    await activeEditor.fill('跨会话草稿')
    await activeEditor.focus()
    updateAttention(true, 'cross-session-request')
    const accept = banner.getByRole('button', { name: '同意本次', exact: true })
    await accept.waitFor()
    assert.equal(await activeEditor.evaluate((node) => node === document.activeElement), true)
    assert.equal(
      await banner.locator('.request-card').count(),
      0,
      'Collapsed banners must not mount approval forms',
    )
    const detailReads = () => reads.filter((path) => path.endsWith('/interactions')).length
    const beforeBurst = detailReads()
    // Simulate unrelated transcript revisions while the same request remains pending.
    for (let i = 0; i < 12; i++) {
      if (mode === 'central') versions.west.revision++
      else state.revision++
      publish()
      await page.waitForTimeout(100)
    }
    await page.waitForTimeout(350)
    assert.ok(detailReads() - beforeBurst <= 2, 'Revision burst must not repeatedly reload the same approval')
    await banner
      .locator('.interaction-banner-main')
      .getByText(/项目 B/)
      .waitFor()
    await accept.click()
    await banner.waitFor({ state: 'detached' })
    assert.equal(interactionWrites.length, 1)
    assert.equal(interactionWrites[0].id, b.id)
    assert.equal(await activeEditor.inputValue(), '跨会话草稿')
    updateAttention(true, 'terminal-first-request')
    await accept.waitFor()
    const terminalFirstButton = await accept.elementHandle()
    // Upstream resolves before the old visible option is clicked. No write may follow.
    updateAttention(false, 'terminal-first-request', false)
    await terminalFirstButton.evaluate((node) => node.click())
    await banner.waitFor({ state: 'detached' })
    assert.equal(interactionWrites.length, 1)
    assert.equal(await activeEditor.inputValue(), '跨会话草稿')
    if (mode === 'central') {
      updateAttention(true, 'reused-request')
      await accept.waitFor()
      const oldButton = await accept.elementHandle()
      versions.west.epoch = 'west-next-epoch'
      updateAttention(true, 'reused-request')
      await oldButton.waitForElementState('hidden')
      await oldButton.evaluate((node) => node.click())
      assert.equal(interactionWrites.length, 1)
      await accept.waitFor()
      await accept.click()
      await banner.waitFor({ state: 'detached' })
      assert.equal(interactionWrites.length, 2)
      assert.equal(interactionWrites.at(-1).body.connectionEpoch, 'west-next-epoch')
      assert.equal(await activeEditor.inputValue(), '跨会话草稿')
    }
    questionMode = true
    updateAttention(true, 'question-fixture')
    await banner.getByRole('button', { name: '继续测试', exact: true }).click()
    await banner.waitFor({ state: 'detached' })
    assert.deepEqual(interactionWrites.at(-1).body.answers, { q1: ['继续测试'] })
    assert.equal(await activeEditor.inputValue(), '跨会话草稿')
    const requestKey = 'shared-window-key'
    windowFixtures = {
      east: [
        {
          key: requestKey,
          method: 'item/tool/requestUserInput',
          title: '东区独立问答',
          reason: '',
          submitted: false,
          options: [],
          questions: [{ id: 'shared-q', header: '说明', question: '填写东区说明', isOther: true }],
        },
      ],
      west: [
        {
          key: requestKey,
          method: 'item/commandExecution/requestApproval',
          title: '西区独立审批',
          reason: '',
          submitted: false,
          options: ['accept', 'decline'],
        },
      ],
    }
    a.needsAttention = b.needsAttention = true
    a.pendingKeys = b.pendingKeys = [requestKey]
    a.pendingCount = b.pendingCount = 1
    await activeEditor.focus()
    versions.east.revision++
    versions.west.revision++
    publish()
    const eastWindow = page.getByRole('region', { name: '东区独立问答 · 项目 A · east', exact: true })
    const westWindow = page.getByRole('region', { name: '西区独立审批 · 项目 B · west', exact: true })
    const draft = eastWindow.getByRole('textbox', { name: '说明：其他操作或答案' })
    await draft.waitFor({ state: 'visible' })
    await westWindow.getByRole('button', { name: '允许本次', exact: true }).waitFor()
    assert.equal(await activeEditor.evaluate((node) => node === document.activeElement), true)
    assert.equal(windowWrites.length, 0)
    await draft.fill('东区待处理草稿')
    await eastWindow.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
    await eastWindow.waitFor({ state: 'detached' })
    await sessionRow('项目 A').locator('.red-dot.big').waitFor()
    await page.getByRole('button', { name: '快捷处理 项目 A', exact: true }).click()
    assert.equal(await draft.inputValue(), '东区待处理草稿')

    incompletePending = true
    versions.east.revision++
    versions.west.revision++
    publish()
    await eastWindow.getByText('连接恢复后将重新核对请求。').waitFor()
    assert.ok(await draft.isDisabled())
    assert.equal(await draft.inputValue(), '东区待处理草稿')
    incompletePending = false
    versions.east.revision++
    versions.west.revision++
    publish()
    await eastWindow.getByRole('button', { name: '提交答案', exact: true }).waitFor()
    for (const width of [390, 320]) {
      await page.setViewportSize({ width, height: 690 })
      await page.waitForFunction((expectedWidth) => {
        const stack = document.querySelector('.interaction-window-stack')?.getBoundingClientRect()
        const input = document.querySelector('.composer textarea')?.getBoundingClientRect()
        return (
          stack &&
          input &&
          stack.left >= 0 &&
          stack.right <= expectedWidth + 1 &&
          stack.bottom <= input.top + 1
        )
      }, width)
    }
    await page.setViewportSize({ width: 1280, height: 800 })
    await westWindow.getByRole('button', { name: '允许本次', exact: true }).click()
    await page.getByText('西区独立审批', { exact: true }).waitFor({ state: 'detached' })
    assert.equal(windowWrites.length, 1)
    assert.equal(windowWrites[0].target, 'west')
    assert.equal(windowWrites[0].key, requestKey)
    const remaining = page.locator('.interaction-window-stack .request-card')
    await remaining.getByText('东区独立问答').waitFor()
    assert.equal(await remaining.getByLabel('说明：其他操作或答案').inputValue(), '东区待处理草稿')
    windowFixtures.east = []
    a.needsAttention = b.needsAttention = false
    a.pendingKeys = b.pendingKeys = []
    a.pendingCount = b.pendingCount = 0
    versions.east.revision++
    versions.west.revision++
    publish()
    await remaining.waitFor({ state: 'detached' })
    assert.equal(windowWrites.length, 1)
    windowFixtures = null
    await status.getByRole('button', { name: '模型与权限', exact: true }).click()
    const settings = page.getByRole('dialog', { name: '模型与权限设置', exact: true })
    await settings.waitFor()
    await settings.locator('select').first().selectOption('fixture-next')
    await settings.getByRole('switch', { name: 'Fast', exact: true }).click()
    assert.equal(settingsWrites.length, 0)
    await settings.getByRole('button', { name: '应用模型', exact: true }).click()
    await settings.waitFor({ state: 'detached' })
    assert.equal(settingsWrites.length, 1)
    assert.equal(settingsWrites[0].model, 'fixture-next')
    assert.equal(settingsWrites[0].effort, 'high')
    assert.equal(settingsWrites[0].serviceTier, 'fast')
    await status.getByText('fixture-next', { exact: false }).waitFor()
    await status.getByRole('button', { name: '模型与权限', exact: true }).click()
    const permissions = settings.getByLabel('后续轮次权限模式')
    await permissions.locator('option[value="restricted-fixture"]').waitFor({ state: 'attached' })
    assert.ok(await permissions.locator('option[value="restricted-fixture"]').isDisabled())
    await permissions.selectOption('fixture-narrow')
    assert.equal(settingsWrites.length, 1)
    await settings.getByRole('button', { name: '应用权限模式', exact: true }).click()
    await settings.waitFor({ state: 'detached' })
    assert.equal(settingsWrites.length, 2)
    assert.equal(settingsWrites[1].permissions, 'fixture-narrow')
    assert.equal(await activeEditor.inputValue(), '跨会话草稿')

    if (mode === 'central') {
      westUnavailable = omitWestPage = false
      versions.west.revision++
      publish()
      await page.locator('.thread-entry .thread-row').filter({ hasText: '项目 B' }).waitFor()
    }
    const createControl = page.getByRole('button', { name: '新建会话', exact: true })
    const directoryDialog = page.getByRole('dialog', { name: '新建会话', exact: true })
    const createBlank = directoryDialog.getByRole('button', { name: '创建空白会话', exact: true })
    const directoryTarget = directoryDialog.getByLabel('新建会话运行环境')
    const chosenDirectory = directoryDialog.getByRole('radio', {
      name: mode === 'local' ? /local-project/ : /west-page-two/,
    })
    async function pickDirectory() {
      await createControl.click()
      if (mode === 'central') {
        await directoryTarget.selectOption('west')
        await directoryDialog.getByRole('button', { name: '加载更多目录', exact: true }).click()
      }
      await chosenDirectory.check()
    }
    await pickDirectory()
    assert.equal(lifecycleWrites.length, 0)
    if (mode === 'central') {
      await directoryTarget.selectOption('east')
      await directoryDialog.getByRole('radio', { name: /east-project/ }).waitFor()
      assert.equal(await chosenDirectory.count(), 0)
      assert.equal(await createBlank.isEnabled(), false)
      await directoryTarget.selectOption('west')
      await directoryDialog.getByRole('radio', { name: /west-project/ }).check()
      versions.west = { ...versions.west, epoch: 'west-creation-epoch' }
      publish()
      await directoryDialog.getByRole('radio', { name: /west-project/ }).waitFor()
      await page.waitForFunction(() => !document.querySelector('.workspace-picker input[type=radio]:checked'))
      assert.equal(await createBlank.isEnabled(), false)
      await directoryDialog.getByRole('button', { name: '加载更多目录', exact: true }).click()
      await chosenDirectory.check()
    }
    await createBlank.click()
    await directoryDialog.waitFor({ state: 'detached' })
    await page.getByRole('heading', { name: '空白会话 1', exact: true }).waitFor()
    assert.equal(lifecycleWrites.length, 1)

    loseCreation = true
    await pickDirectory()
    await createBlank.click()
    await directoryDialog.getByText('操作结果待核对', { exact: true }).waitFor()
    await directoryDialog.getByRole('button', { name: '查看操作记录', exact: true }).waitFor()
    assert.equal(await createBlank.isEnabled(), false)
    assert.equal(lifecycleWrites.length, 2)
    const unknownId = lifecycleWrites[1].body.operationId
    await directoryDialog.getByRole('button', { name: '查看操作记录', exact: true }).click()
    const creationHistory = page.getByRole('dialog', { name: '操作记录', exact: true })
    await creationHistory.locator('.operation-history-item').filter({ hasText: unknownId }).waitFor()
    assert.equal(lifecycleWrites.length, 2)
    await creationHistory.getByRole('button', { name: '关闭操作记录', exact: true }).click()
    await page.reload()
    await createControl.click()
    if (mode === 'central') await directoryTarget.selectOption('west')
    await directoryDialog.getByText(unknownId, { exact: true }).waitFor()
    assert.equal(await createBlank.isEnabled(), false)
    const checkCreation = directoryDialog.getByRole('button', { name: '核对新建操作', exact: true })
    await checkCreation.click()
    await page.waitForFunction(() =>
      Array.from(document.querySelectorAll('.workspace-picker button')).some(
        (button) => button.textContent.trim() === '核对新建操作' && !button.disabled,
      ),
    )
    assert.equal(lifecycleWrites.length, 2)
    surfaceCreated(pendingCreation)
    await checkCreation.click()
    await page.getByRole('heading', { name: '空白会话 2', exact: true }).waitFor()
    assert.equal(lifecycleWrites.length, 2)

    await page
      .getByRole('button', { name: mode === 'local' ? '加载更多会话' : '加载更多会话 · west', exact: true })
      .click()
    await page.locator('.thread-entry .thread-row').filter({ hasText: '历史项目' }).click()
    const restore = page.getByRole('button', { name: '恢复会话', exact: true })
    await restore.waitFor()
    assert.equal(lifecycleWrites.length, 2)
    await restore.click()
    await restore.waitFor({ state: 'detached' })
    await page.getByRole('heading', { name: '历史项目', exact: true }).waitFor()
    assert.equal(lifecycleWrites.length, 3)
    assert.ok(lifecycleWrites[2].path.endsWith('/older-id/resume'))

    await page.getByRole('button', { name: '详情', exact: true }).click()
    const details = page.getByRole('dialog', { name: '会话详情', exact: true })
    await details.getByText('合成任务目标', { exact: true }).waitFor()
    await details.getByText(/合成子会话/).waitFor()
    const exportEvent = page.waitForEvent('download')
    page.once('dialog', (dialog) => dialog.accept())
    await details.getByRole('button', { name: '导出已加载消息', exact: true }).click()
    const file = await exportEvent
    assert.equal(file.suggestedFilename(), 'codex-rc-older-id.json')
    const exportData = JSON.parse(await readFile(await file.path(), 'utf8'))
    assert.equal(exportData.threadId, 'older-id')
    assert.equal(exportData.scope, 'loaded-view')
    await details.getByRole('button', { name: '关闭会话详情', exact: true }).click()
    await page.getByRole('button', { name: '查找消息', exact: true }).click()
    await page.getByLabel('查找已加载消息', { exact: true }).fill('最近消息')
    await page
      .getByRole('region', { name: '会话内查找', exact: true })
      .getByText('1 / 1', { exact: true })
      .waitFor()
    await page.getByRole('button', { name: '搜索更早历史', exact: true }).click()
    const historyDialog = page.getByRole('dialog', { name: '搜索会话历史', exact: true })
    await historyDialog.getByRole('button', { name: '开始搜索', exact: true }).click()
    await historyDialog.getByText('合成历史匹配', { exact: true }).waitFor()
    await historyDialog.getByRole('button', { name: '查看原消息', exact: true }).click()
    await historyDialog.getByText('合成历史原文', { exact: true }).waitFor()
    await historyDialog.getByRole('button', { name: '定位已加载消息', exact: true }).click()
    await historyDialog.waitFor({ state: 'detached' })
    await page.getByRole('button', { name: '关闭消息查找', exact: true }).click()

    await managePreference('空白会话 1', 'west', '置顶会话')
    await sessionRow('空白会话 1').getByTitle('已置顶').waitFor()
    await page.setViewportSize({ width: 390, height: 760 })
    await showSessionList()
    await openFullManagement('空白会话 1')
    const bounds = await menu.boundingBox()
    assert.ok(bounds && bounds.x >= 0 && bounds.x + bounds.width <= 390)
    if (engine !== 'chromium') {
      await page.evaluate(() => {
        let text = ''
        Object.defineProperty(navigator, 'clipboard', {
          configurable: true,
          value: {
            writeText: async (value) => (text = value),
            readText: async () => text,
          },
        })
      })
    }
    await menu.getByRole('button', { name: '复制会话 ID', exact: true }).click()
    await menu.getByText('已复制会话 ID', { exact: true }).waitFor()
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), 'created-1')
    await menu.getByRole('button', { name: '复制终端恢复命令', exact: true }).click()
    await menu.getByText('已复制终端恢复命令', { exact: true }).waitFor()
    assert.equal(
      await page.evaluate(() => navigator.clipboard.readText()),
      mode === 'local'
        ? 'codex resume --remote unix:// created-1'
        : "codex resume --remote 'unix:///fixture/runtime/remote socket.sock' created-1",
    )
    if (engine !== 'chromium') await page.evaluate(() => delete navigator.clipboard)
    assert.equal(lifecycleWrites.length, 3)
    await menu.getByRole('button', { name: '重命名', exact: true }).click()
    const rename = page.getByRole('dialog', { name: '重命名会话', exact: true })
    await rename.getByLabel('新名称').fill('合成重命名')
    await rename.getByRole('button', { name: '重命名会话', exact: true }).click()
    await openFullManagement('合成重命名')
    await menu.getByRole('button', { name: '归档', exact: true }).click()
    const archive = page.getByRole('dialog', { name: '归档会话', exact: true })
    await archive.getByRole('button', { name: '归档会话', exact: true }).click()
    await managementRow('合成重命名').waitFor({ state: 'detached' })
    await sessionRow('历史项目').locator('.thread-row').click()
    await page.getByRole('heading', { name: '历史项目', exact: true }).waitFor()
    await showSessionList()
    await statusFilter.selectOption('archived')
    await sessionRow('合成重命名').locator('.thread-row').click()
    await page.reload()
    await page.getByRole('heading', { name: '合成重命名', exact: true }).waitFor()
    await showSessionList()
    assert.equal(await statusFilter.inputValue(), 'archived')
    await openFullManagement('合成重命名')
    assert.equal(await menu.getByRole('button', { name: '复制终端恢复命令', exact: true }).count(), 0)
    await menu.getByRole('button', { name: '恢复归档', exact: true }).click()
    const unarchive = page.getByRole('dialog', { name: '恢复归档', exact: true })
    await unarchive.getByRole('button', { name: '恢复归档', exact: true }).click()
    await managementRow('合成重命名').waitFor({ state: 'detached' })
    await statusFilter.selectOption('all')
    await sessionRow('合成重命名').getByTitle('已置顶').waitFor()
    await page.locator('.thread-entry .thread-row').filter({ hasText: '合成重命名' }).click()
    await page.getByRole('button', { name: '当前会话更多操作', exact: true }).click()
    await menu.getByRole('button', { name: '永久删除', exact: true }).click()
    const remove = page.getByRole('dialog', { name: '永久删除会话', exact: true })
    await remove.getByRole('button', { name: '确认删除', exact: true }).waitFor()
    assert.deepEqual(
      lifecycleWrites.slice(3).map((item) => item.action),
      ['rename', 'archive', 'unarchive'],
    )
    await remove.getByRole('button', { name: '取消', exact: true }).click()
    await menu.getByRole('button', { name: '永久删除', exact: true }).click()
    await remove.getByRole('button', { name: '确认删除', exact: true }).click()
    await managementRow('合成重命名').waitFor({ state: 'detached' })
    await page.locator('.workspace.mobile-chat').waitFor({ state: 'detached' })
    await page.getByRole('complementary', { name: '会话列表', exact: true }).waitFor()
    assert.deepEqual(
      lifecycleWrites.slice(3).map((item) => item.action),
      ['rename', 'archive', 'unarchive', 'delete'],
    )
    assert.ok(!preferences[mode === 'local' ? 'local' : 'west'].data.pins.includes('created-1'))
    await page.setViewportSize({ width: 1280, height: 800 })

    const fixtureTarget = mode === 'local' ? 'local' : 'west'
    const fixtures = [
      ['accepted', '批量成功'],
      ['rejected', '批量拒绝'],
      ['unknown', '批量未知'],
      ['skipped', '批量跳过'],
    ]
    for (const [id, title] of fixtures) {
      const thread = row('batch-' + id, title)
      created.push({ target: fixtureTarget, thread })
      if (mode === 'local') state.threads.push(thread)
    }
    state.revision++
    versions.west.revision++
    publish()
    await page.locator('.thread-entry .thread-row').filter({ hasText: '批量成功' }).waitFor()
    await page.getByRole('button', { name: '批量管理', exact: true }).click()
    const batchAction = page.getByLabel('批量操作', { exact: true })
    await batchAction.selectOption('archive')
    const resultRegion = page.getByRole('region', { name: '批量操作结果', exact: true })
    assert.equal(await page.locator('.thread-entry input:checked').count(), 0)
    for (const [, title] of fixtures) await page.getByLabel('选择会话 ' + title, { exact: true }).check()
    if (mode === 'central')
      assert.equal(await page.getByLabel('选择会话 项目 A', { exact: true }).isEnabled(), false)
    assert.equal(lifecycleWrites.length, 7)
    await page.getByRole('button', { name: '确认归档 4 项', exact: true }).click()
    await resultRegion.getByText(/批量成功 · 已确认/).waitFor()
    await resultRegion.getByText(/批量拒绝 · 已拒绝/).waitFor()
    await resultRegion.getByText(/批量未知 · 结果未知/).waitFor()
    await resultRegion.getByText(/批量跳过 · 已跳过/).waitFor()
    assert.equal(lifecycleWrites.length, mode === 'central' ? 8 : 10)
    assert.equal(await page.getByLabel('选择会话 批量未知', { exact: true }).isEnabled(), false)
    await statusFilter.selectOption('archived')
    assert.equal(await batchAction.inputValue(), 'unarchive')
    await page.getByLabel('选择会话 批量成功', { exact: true }).check()
    await page.getByRole('button', { name: '确认恢复归档 1 项', exact: true }).click()
    await resultRegion.getByText(/批量成功 · 已确认/).waitFor()
    await statusFilter.selectOption('all')
    await batchAction.selectOption('delete')
    await page.getByLabel('选择会话 批量成功', { exact: true }).check()
    const batchDelete = page.getByRole('button', { name: '确认永久删除 1 项', exact: true })
    assert.equal(lifecycleWrites.length, mode === 'central' ? 9 : 11)
    await batchDelete.click()
    await resultRegion.getByText(/批量成功 · 已确认/).waitFor()
    assert.equal(lifecycleWrites.length, mode === 'central' ? 10 : 12)
    const closeBatch = page.getByRole('button', { name: '关闭批量管理', exact: true })
    if (await closeBatch.count()) await closeBatch.click()
    await openFullManagement('批量未知')
    await menu.getByRole('button', { name: '查看操作记录', exact: true }).click()
    const scopedRecords = page.getByRole('dialog', { name: '会话操作记录', exact: true })
    const unknownIdFromBatch = commandRecords.find((item) => item.threadId === 'batch-unknown').operationId
    await scopedRecords.locator('.operation-history-item').filter({ hasText: unknownIdFromBatch }).waitFor()
    assert.equal(lifecycleWrites.length, mode === 'central' ? 10 : 12)
    await scopedRecords.getByLabel('仅当前会话', { exact: true }).uncheck()
    const globalOperations = scopedRecords
    const batchUnknown = commandRecords.find((item) => item.threadId === 'batch-unknown')
    const pendingRecord = globalOperations
      .locator('.operation-history-item')
      .filter({ hasText: batchUnknown.operationId })
    await pendingRecord.getByText('结果未知', { exact: true }).waitFor()
    page.once('dialog', (dialog) => dialog.accept())
    await pendingRecord.getByRole('button', { name: '已在原终端核对', exact: true }).click()
    await pendingRecord.getByText('结果未知 · 已人工核对', { exact: true }).waitFor()
    assert.equal(lifecycleWrites.length, mode === 'central' ? 10 : 12)
    if (mode === 'central') {
      const legacy = {
        targetId: 'west',
        threadId: null,
        operationId: 'b6a53df7-f935-44c8-a2d6-944da03201cd',
        action: 'interaction',
        state: 'unknown',
        reviewed: false,
        updatedAt: 123,
        lookupOnly: true,
      }
      commandRecords.push(legacy)
      const row = globalOperations.locator('.operation-history-item').filter({ hasText: legacy.operationId })
      assert.equal(await row.count(), 0)
      await globalOperations.getByLabel('操作 ID', { exact: true }).fill(legacy.operationId)
      await globalOperations.getByRole('button', { name: '按 ID 查询', exact: true }).click()
      await row.getByText('结果未知', { exact: true }).waitFor()
      page.once('dialog', (dialog) => dialog.accept())
      await row.getByRole('button', { name: '已在原终端核对', exact: true }).click()
      await row.getByText('结果未知 · 已人工核对', { exact: true }).waitFor()
      await globalOperations.getByRole('button', { name: '返回列表', exact: true }).click()
      await row.waitFor({ state: 'detached' })
    }
    await globalOperations.getByRole('button', { name: '关闭操作记录', exact: true }).click()
    if (!(await closeBatch.count())) await page.getByRole('button', { name: '批量管理', exact: true }).click()
    interruptRead = true
    state.revision++
    versions.west.revision++
    publish()
    const recovery = page.getByText('连接异常，正在自动重连…', { exact: true })
    await recovery.waitFor()
    await page.locator('.account-connection-dot[data-state="reconnecting"]').waitFor()
    interruptRead = false
    await recovery.waitFor({ state: 'detached' })
    await page.locator('.account-connection-dot[data-state="online"]').waitFor()
    await page.getByRole('button', { name: '关闭批量管理', exact: true }).click()
    a2.attached = a2.canSend = false
    await sessionRow('辅助项目').locator('.thread-row').click()
    const attach = page.getByRole('button', { name: '接入会话', exact: true })
    await attach.waitFor()
    assert.equal(await page.getByRole('button', { name: '恢复会话', exact: true }).count(), 0)
    const modelOptions = status.getByRole('button', { name: '模型与权限', exact: true })
    assert.equal(await modelOptions.isEnabled(), false)
    assert.equal(lifecycleWrites.length, 10)
    await attach.click()
    await attach.waitFor({ state: 'detached' })
    assert.equal(lifecycleWrites.length, 11)
    assert.equal(lifecycleWrites.at(-1).path, api + '/targets/east/threads/' + a2.id + '/resume')
    await modelOptions.click()
    await page.getByRole('dialog', { name: '模型与权限设置' }).waitFor()
    await page.getByRole('button', { name: '关闭模型与权限设置', exact: true }).click()
    created.push({ target: 'west', thread: row('delete-blocked', '占用测试会话') })
    versions.west.revision++
    publish()
    await openFullManagement('占用测试会话')
    await menu.getByRole('button', { name: '永久删除', exact: true }).click()
    const occupiedDelete = page.getByRole('dialog', { name: '永久删除会话', exact: true })
    await occupiedDelete.getByRole('button', { name: '确认删除', exact: true }).click()
    await occupiedDelete
      .getByText('该会话仍在其他地方使用，暂不能删除。已核验活跃引用：2 个。', { exact: true })
      .waitFor()
    assert.equal(lifecycleWrites.length, 12)
    await occupiedDelete.getByRole('button', { name: '取消', exact: true }).click()
    assert.equal(await menu.getByText('操作结果待核对', { exact: true }).count(), 0)
    await menu.getByTitle('关闭会话管理').click()
    await managementRow('占用测试会话').waitFor()
    // A previous browser's unknown deletion is persisted server-side, not in this tab.
    const oldDelete = {
      targetId: 'west',
      threadId: 'delete-blocked',
      operationId: '72c653a1-1fb0-466f-ad9e-d104dce19203',
      action: 'delete',
      state: 'unknown',
      reviewed: false,
      updatedAt: 123,
    }
    commandRecords.push(oldDelete)
    await openFullManagement('占用测试会话')
    await menu.getByRole('button', { name: '永久删除', exact: true }).click()
    await occupiedDelete.getByRole('button', { name: '确认删除', exact: true }).click()
    await occupiedDelete.getByText('请先核对上次会话操作。', { exact: true }).waitFor()
    assert.equal(
      await occupiedDelete.getByRole('button', { name: '确认删除', exact: true }).isEnabled(),
      false,
    )
    assert.equal(lifecycleWrites.length, 12)
    await occupiedDelete.getByRole('button', { name: '核对上次操作', exact: true }).click()
    const deletionHistory = page.getByRole('dialog', { name: '会话操作记录' })
    const previousDelete = deletionHistory
      .locator('.operation-history-item')
      .filter({ hasText: oldDelete.operationId })
    await previousDelete.getByText('结果未知', { exact: true }).waitFor()
    page.once('dialog', (dialog) => dialog.dismiss())
    await previousDelete.getByRole('button', { name: '已在原终端核对', exact: true }).click()
    assert.equal(oldDelete.reviewed, false)
    page.once('dialog', (dialog) => dialog.accept())
    await previousDelete.getByRole('button', { name: '已在原终端核对', exact: true }).click()
    await previousDelete.getByText('结果未知 · 已人工核对', { exact: true }).waitFor()
    assert.equal(oldDelete.reviewed, true)
    assert.equal(lifecycleWrites.length, 12)
    await deletionHistory.getByRole('button', { name: '关闭操作记录', exact: true }).click()
    await openFullManagement('占用测试会话')
    await menu.getByRole('button', { name: '永久删除', exact: true }).click()
    await occupiedDelete.getByRole('button', { name: '确认删除', exact: true }).click()
    await occupiedDelete
      .getByText('该会话仍在其他地方使用，暂不能删除。已核验活跃引用：2 个。', { exact: true })
      .waitFor()
    assert.equal(lifecycleWrites.length, 13)
    await occupiedDelete.getByRole('button', { name: '取消', exact: true }).click()
    await menu.getByTitle('关闭会话管理').click()
    // The list ellipsis reveals personal markers and a confirmed deletion shortcut; no touch gesture.
    await page.setViewportSize({ width: 390, height: 800 })
    await showSessionList()
    const quickFilter = statusFilter
    await quickFilter.selectOption('all')
    const quickEntry = sessionRow('占用测试会话')
    const quickRow = quickEntry.locator('.thread-row')
    const quickActions = quickEntry.locator('.row-quick-actions')
    const quickToggle = quickEntry.locator('.row-more')
    assert.equal(await quickActions.count(), 0)
    // A horizontal touch pointer gesture must not open the action panel.
    await quickRow.dispatchEvent('pointerdown', {
      pointerType: 'touch',
      pointerId: 41,
      isPrimary: true,
      clientX: 160,
      clientY: 100,
    })
    await quickRow.dispatchEvent('pointermove', {
      pointerType: 'touch',
      pointerId: 41,
      isPrimary: true,
      clientX: 30,
      clientY: 100,
    })
    await quickRow.dispatchEvent('pointerup', {
      pointerType: 'touch',
      pointerId: 41,
      isPrimary: true,
      clientX: 30,
      clientY: 100,
    })
    assert.equal(await quickActions.count(), 0)
    await quickToggle.click()
    assert.deepEqual(await quickActions.getByRole('button').allTextContents(), [
      '待办',
      '置顶',
      '隐藏',
      '删除',
    ])
    await page.setViewportSize({ width: 320, height: 800 })
    assert.ok(
      await quickActions.evaluate((el) => {
        const row = el.closest('.thread-entry').getBoundingClientRect()
        const panel = el.getBoundingClientRect()
        return (
          panel.left >= row.left &&
          panel.right <= row.right &&
          [...el.querySelectorAll('button')].every((button) => {
            const r = button.getBoundingClientRect()
            return r.width > 0 && r.left >= row.left && r.right <= row.right
          })
        )
      }),
    )
    await page.setViewportSize({ width: 390, height: 800 })
    assert.equal(await menu.count(), 0)
    assert.equal(await page.locator('.workspace.mobile-chat').count(), 0)
    await quickToggle.click()
    await quickActions.waitFor({ state: 'detached' })
    await quickToggle.click()
    await quickActions.getByRole('button', { name: '待办', exact: true }).click()
    await quickEntry.locator('.session-mark.todo').waitFor()
    assert.ok(preferences.west.data.tagAssignments['delete-blocked'].includes('rc-system-todo-v1'))
    await quickFilter.selectOption('todo')
    await quickEntry.waitFor()
    await quickFilter.selectOption('all')
    await page.reload()
    await showSessionList()
    await quickEntry.locator('.session-mark.todo').waitFor()
    // Custom label editing must not expose or remove built-in markers.
    await openFullManagement('占用测试会话')
    await menu.getByRole('button', { name: '编辑标签', exact: true }).click()
    const markerEditor = page.getByRole('dialog', { name: '管理会话标签' })
    assert.equal(await markerEditor.getByRole('checkbox', { name: '选择标签 待办' }).count(), 0)
    await markerEditor.getByRole('button', { name: '保存', exact: true }).click()
    await markerEditor.waitFor({ state: 'detached' })
    await showSessionList()
    await quickEntry.locator('.session-mark.todo').waitFor()
    await quickToggle.click()
    await quickActions.getByRole('button', { name: '置顶', exact: true }).click()
    await quickEntry.getByTitle('已置顶').waitFor()
    await quickToggle.click()
    await quickActions.getByRole('button', { name: '取消置顶', exact: true }).click()
    await quickEntry.getByTitle('已置顶').waitFor({ state: 'detached' })
    await quickToggle.click()
    await quickActions.getByRole('button', { name: '隐藏', exact: true }).click()
    await quickEntry.waitFor({ state: 'detached' })
    assert.ok(preferences.west.data.tagAssignments['delete-blocked'].includes('rc-system-hidden-v1'))
    const markedThread = created.find((item) => item.thread.id === 'delete-blocked').thread
    markedThread.needsAttention = true
    versions.west.revision++
    publish()
    await quickEntry.locator('.red-dot').waitFor()
    await quickToggle.click()
    assert.equal(await quickActions.locator('.quick-delete').isDisabled(), true)
    await quickToggle.click()
    markedThread.needsAttention = false
    versions.west.revision++
    publish()
    await quickEntry.waitFor({ state: 'detached' })
    await quickFilter.selectOption('hidden')
    await quickEntry.locator('.session-mark.hidden').waitFor()
    await quickToggle.click()
    await quickActions.getByRole('button', { name: '取消隐藏', exact: true }).click()
    await quickEntry.waitFor({ state: 'detached' })
    await quickFilter.selectOption('all')
    await quickEntry.waitFor()
    await quickToggle.click()
    await quickActions.getByRole('button', { name: '取消待办', exact: true }).click()
    await quickEntry.locator('.session-mark.todo').waitFor({ state: 'detached' })
    assert.equal(preferences.west.data.tagAssignments['delete-blocked'], undefined)
    assert.equal(lifecycleWrites.length, 13)
    await quickToggle.click()
    await quickActions.locator('.quick-delete').click()
    await occupiedDelete.getByText('delete-blocked', { exact: true }).waitFor()
    assert.equal(lifecycleWrites.length, 13, 'Opening shortcut must not submit deletion')
    assert.equal(await page.locator('.workspace.mobile-chat').count(), 0)
    await occupiedDelete.getByRole('button', { name: '取消', exact: true }).click()
    await occupiedDelete.waitFor({ state: 'detached' })
    assert.equal(await menu.count(), 0)
    await quickEntry.waitFor()
    assert.equal(lifecycleWrites.length, 13)
    await quickToggle.click()
    await quickActions.locator('.quick-delete').click()
    await occupiedDelete.getByRole('button', { name: '确认删除', exact: true }).click()
    await occupiedDelete
      .getByText('该会话仍在其他地方使用，暂不能删除。已核验活跃引用：2 个。', { exact: true })
      .waitFor()
    assert.equal(lifecycleWrites.length, 14)
    await occupiedDelete.getByRole('button', { name: '取消', exact: true }).click()
    await quickEntry.waitFor()
    assert.equal(await menu.count(), 0)
    await page.setViewportSize({ width: 1280, height: 800 })
    await accountMenu.click()
    await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
    await page.getByRole('heading', { name: '登录工作台' }).waitFor()
    assert.deepEqual(
      writes.filter(
        (path) =>
          !path.endsWith('/preferences') &&
          path !== api + '/prompts' &&
          !path.endsWith('/history-search') &&
          !/\/(messages|interrupt|settings)$/.test(path) &&
          !/\/queue(?:\/[^/]+)?$/.test(path) &&
          !/\/operations\/[^/]+\/review$/.test(path) &&
          !lifecycleWrites.some((item) => item.path === path) &&
          !/\/interactions\/[^/]+\/responses$/.test(path),
      ),
      [api + '/auth/login', api + '/auth/password', api + '/auth/logout'],
    )
    assert.equal(queueWrites.length, 0)
    assert.ok(!reads.some((path) => /\/queue(?:\/[^/]+)?$/.test(path)))
    secondAccount = true
    if (mode === 'local') {
      state.epoch = 'other-local-epoch'
      preferences.local = {
        scope: 'c'.repeat(64),
        revision: 0,
        writable: true,
        data: { pins: [], hidden: [], manualOrder: [], seen: {}, tags: [], tagAssignments: {} },
      }
    }
    await page.getByLabel('用户名', { exact: true }).fill('fixture')
    await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.waitForFunction(() => document.documentElement.dataset.theme === 'dark')
    if (mode === 'central') {
      await page.getByText('尚未登记运行环境', { exact: true }).waitFor()
      assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark')
      await page.locator('.account-connection-dot[data-state="offline"]').waitFor()
      assert.equal(await page.locator('.thread-entry').count(), 0)
    } else {
      await page.getByRole('button', { name: '编辑标签 项目 A', exact: true }).waitFor()
      assert.equal(await page.getByRole('img', { name: '测试标签' }).count(), 0)
      assert.equal(await page.getByRole('button', { name: '取消置顶 项目 A', exact: true }).count(), 0)
    }
    await page.getByRole('button', { name: '常用提示词', exact: true }).click()
    await promptDialog.getByRole('button', { name: '另一账号收藏', exact: true }).waitFor()
    assert.equal(await promptDialog.getByRole('button', { name: '新账号收藏', exact: true }).count(), 0)
    await promptDialog.getByRole('button', { name: '关闭常用提示词' }).click()
    if (mode === 'central') {
      const adminUsers = rail.getByRole('button', { name: '用户管理', exact: true })
      const adminPanel = page.getByRole('dialog', { name: '用户管理', exact: true })
      const settingsNav = rail.getByRole('button', { name: '系统设置', exact: true })
      await adminUsers.click()
      await adminPanel.waitFor()
      assert.equal(await adminUsers.getAttribute('aria-current'), 'page')
      assert.equal(await adminPanel.getByRole('tab').count(), 2)
      await settingsNav.click()
      await adminPanel.waitFor({ state: 'detached' })
      await appearance.waitFor()
      await adminUsers.click()
      await adminPanel.waitFor()
      await appearance.waitFor({ state: 'detached' })
      await adminUsers.click()
      await adminPanel.waitFor({ state: 'detached' })
      await page.setViewportSize({ width: 390, height: 800 })
      await showSessionList()
      await page.getByRole('button', { name: '展开导航侧栏' }).click()
      const adminMobileRail = page.getByRole('dialog', { name: '导航侧栏' })
      assert.equal(await adminMobileRail.getByRole('button', { name: '操作记录', exact: true }).count(), 0)
      await adminMobileRail.getByRole('button', { name: '用户管理', exact: true }).click()
      await adminPanel.waitFor()
      assert.equal(await adminPanel.getAttribute('aria-modal'), 'true')
      await adminPanel.getByRole('button', { name: '关闭管理面板' }).click()
      await page.setViewportSize({ width: 1280, height: 800 })
      assert.equal(enrollmentAttempts.length, 0)
      await connections.click()
      const environments = page.getByRole('dialog', { name: '连接管理', exact: true })
      await environments.getByRole('button', { name: '连接本机', exact: true }).waitFor()
      await environments.getByRole('tab', { name: '远程（SSH）', exact: true }).click()
      await environments.getByText('还没有远程环境', { exact: true }).waitFor()
      await environments.getByRole('button', { name: '添加运行环境', exact: true }).click()
      await environments.getByLabel('主机 IP', { exact: true }).fill('192.0.2.42')
      await environments.getByLabel('Linux 用户', { exact: true }).fill('fixture-user')
      await environments.getByLabel('SSH 密码', { exact: true }).fill('synthetic-ssh-secret')
      await environments.getByLabel('记住 SSH 密码（加密保存）', { exact: true }).check()
      await environments.getByRole('button', { name: '验证并连接', exact: true }).click()
      const confirmIdentity = page.getByRole('dialog', { name: '确认 Web 账号身份', exact: true })
      await confirmIdentity.getByLabel('Web 账号密码', { exact: true }).fill('synthetic-fixture')
      assert.equal(enrollmentAttempts.length, 1)
      assert.equal(enrolledTarget, undefined)
      await confirmIdentity.getByRole('button', { name: '验证并继续', exact: true }).click()
      await environments.getByText('授权环境夹具', { exact: true }).waitFor()
      assert.equal(enrollmentAttempts.length, 2)
      assert.equal(enrollmentAttempts[0].credential.operationId, enrollmentAttempts[1].credential.operationId)
      await environments.getByRole('button', { name: '管理连接', exact: true }).click()
      const connection = environments.getByRole('region', { name: '授权环境夹具 SSH 连接' })
      await connection.getByRole('button', { name: '断开连接', exact: true }).click()
      await connection.getByText('使用服务端已加密保存的密码，无需重新输入。', { exact: true }).waitFor()
      assert.equal(await connection.getByLabel('SSH 密码', { exact: true }).count(), 0)
      await connection.getByRole('button', { name: '验证并连接', exact: true }).click()
      await connection.getByRole('button', { name: '断开连接', exact: true }).waitFor()
      assert.deepEqual(environmentWrites, ['disconnect', 'connect'])
      await environments.getByRole('button', { name: '添加运行环境', exact: true }).click()
      await environments.getByLabel('运行环境类型', { exact: true }).selectOption('windows')
      assert.equal(await environments.getByLabel('Codex Socket 绝对路径', { exact: true }).count(), 0)
      await environments.getByLabel('主机 IP', { exact: true }).fill('192.0.2.79')
      await environments.getByLabel('Windows 用户', { exact: true }).fill('WindowsFixture')
      await environments.getByLabel('环境名称', { exact: true }).fill('Windows 夹具')
      await environments.getByLabel('SSH 密码', { exact: true }).fill('synthetic-windows-secret')
      await environments.getByRole('button', { name: '验证并连接', exact: true }).click()
      const windowsRow = environments.locator('article').filter({ hasText: 'Windows 夹具' })
      await windowsRow.getByRole('button', { name: '管理连接', exact: true }).click()
      await windowsRow.getByText(/· Windows 原生/).waitFor()
      await environments.getByRole('tab', { name: '本机（Local）', exact: true }).click()
      assert.equal(await environments.getByLabel('SSH 密码', { exact: true }).count(), 0)
      await environments.getByRole('button', { name: '连接本机', exact: true }).click()
      const localRow = environments.locator('article').filter({ hasText: '本机（Local）' })
      await localRow.getByRole('button', { name: '查看会话' }).waitFor()
      await localRow.getByRole('button', { name: '断开本机' }).click()
      await localRow.getByRole('button', { name: '连接本机', exact: true }).click()
      await localRow.getByRole('button', { name: '断开本机' }).waitFor()
      page.once('dialog', (dialog) => dialog.accept())
      await localRow.getByRole('button', { name: '移除', exact: true }).click()
      await localRow.waitFor({ state: 'detached' })
      assert.deepEqual(localEnvironmentWrites, ['connect', 'disconnect', 'connect', 'remove'])
      await environments.getByRole('button', { name: '关闭管理面板', exact: true }).click()
      assert.equal(await rail.getByRole('button', { name: '本机（Local）', exact: true }).count(), 0)
      await connections.click()
      await environments.getByRole('button', { name: '连接本机', exact: true }).click()
      await localRow.getByRole('button', { name: '查看会话' }).waitFor()
      assert.equal(localEnvironmentWrites.at(-1), 'connect')
      assert.equal(await environments.getByRole('tab', { name: '用户管理', exact: true }).count(), 0)
      await adminUsers.click()
      const platform = page.getByRole('dialog', { name: '用户管理', exact: true })
      assert.equal(
        await platform.getByRole('tab', { name: '用户列表' }).getAttribute('aria-selected'),
        'true',
      )
      assert.equal(await platform.getByLabel('用户名', { exact: true }).count(), 0)
      await platform.getByRole('tab', { name: '创建用户' }).click()
      assert.equal(
        await platform.getByRole('tab', { name: '创建用户' }).getAttribute('aria-selected'),
        'true',
      )
      await platform.getByLabel('用户名', { exact: true }).fill('new-fixture')
      await platform.getByLabel('初始密码', { exact: true }).fill('synthetic-new-user')
      await platform.getByRole('button', { name: '创建用户', exact: true }).click()
      await platform.getByRole('tab', { name: '用户列表' }).click()
      await platform.getByText('new-fixture', { exact: true }).waitFor()
      const userTable = platform.getByRole('table')
      assert.deepEqual(await userTable.getByRole('columnheader').allTextContents(), [
        '用户名',
        '权限',
        '操作',
      ])
      const newUserRow = userTable
        .getByRole('row')
        .filter({ has: page.getByText('new-fixture', { exact: true }) })
      const roleSelect = newUserRow.getByRole('combobox', { name: 'new-fixture 的权限' })
      assert.equal(await roleSelect.inputValue(), 'user')
      const beforeRoleRequests = roleRequests
      page.once('dialog', (dialog) => dialog.dismiss())
      await roleSelect.selectOption('admin')
      assert.equal(await roleSelect.inputValue(), 'user')
      assert.equal(roleRequests, beforeRoleRequests)
      rejectRoleChange = true
      page.once('dialog', (dialog) => dialog.accept())
      await roleSelect.selectOption('admin')
      await platform.getByText('角色变更未完成。', { exact: true }).waitFor()
      assert.equal(await roleSelect.inputValue(), 'user')
      assert.equal(newUserRole, 'user')
      page.once('dialog', (dialog) => dialog.accept())
      await roleSelect.selectOption('admin')
      await roleSelect.locator('option[value="admin"]:checked').waitFor({ state: 'attached' })
      assert.equal(await roleSelect.inputValue(), 'admin')
      const actionSelect = newUserRow.getByRole('combobox', { name: 'new-fixture 的操作', exact: true })
      assert.equal(await actionSelect.inputValue(), '')
      assert.equal((await actionSelect.locator('option[value="delete"]').textContent()).trim(), '删除账号')
      assert.equal(await actionSelect.locator('option[value="recovery"]').isDisabled(), true)
      assert.equal(await actionSelect.locator('option[value="reset"]').isDisabled(), false)
      page.once('dialog', (dialog) => dialog.accept())
      await roleSelect.selectOption('user')
      await roleSelect.locator('option[value="user"]:checked').waitFor({ state: 'attached' })
      assert.equal(await roleSelect.inputValue(), 'user')
      assert.equal(await actionSelect.locator('option[value="recovery"]').isDisabled(), false)
      assert.equal(
        await userTable.getByRole('combobox', { name: 'fixture 的权限', exact: true }).isDisabled(),
        true,
      )
      const desktopViewport = page.viewportSize()
      await page.setViewportSize({ width: 320, height: 700 })
      await userTable.waitFor()
      assert.equal(await userTable.evaluate((table) => table.scrollWidth <= table.clientWidth + 1), true)
      await page.setViewportSize(desktopViewport)
      await platform.getByRole('tab', { name: '创建用户' }).click()
      await platform.getByLabel('用户角色').selectOption('admin')
      await platform.getByLabel('用户名', { exact: true }).fill('new-admin-fixture')
      await platform.getByLabel('初始密码', { exact: true }).fill('synthetic-admin-user')
      page.once('dialog', (dialog) => dialog.accept())
      await platform.getByRole('button', { name: '创建用户', exact: true }).click()
      await platform.getByRole('tab', { name: '用户列表' }).click()
      await platform.getByText('new-admin-fixture', { exact: true }).waitFor()
      const protectedActions = userTable.getByRole('combobox', { name: 'fixture 的操作', exact: true })
      for (const action of ['toggle', 'delete', 'reset'])
        assert.equal(await protectedActions.locator('option[value="' + action + '"]').isDisabled(), true)
      const adminRow = userTable
        .getByRole('row')
        .filter({ has: page.getByText('new-admin-fixture', { exact: true }) })
      const adminActions = adminRow.getByRole('combobox', { name: 'new-admin-fixture 的操作', exact: true })
      for (const action of ['toggle', 'delete', 'reset'])
        assert.equal(await adminActions.locator('option[value="' + action + '"]').isDisabled(), false)
      page.once('dialog', (dialog) => dialog.accept())
      await adminActions.selectOption('toggle')
      await adminRow.getByText('已禁用', { exact: true }).waitFor()
      assert.equal(await adminActions.inputValue(), '')
      page.once('dialog', (dialog) => dialog.accept())
      await adminActions.selectOption('toggle')
      await adminRow.getByText(/已启用/).waitFor()
      await adminActions.selectOption('reset')
      await platform.getByLabel('新临时密码', { exact: true }).fill('synthetic-admin-temporary-password')
      page.once('dialog', (dialog) => dialog.accept())
      await platform.getByRole('button', { name: '重设密码', exact: true }).click()
      await platform.getByLabel('新临时密码', { exact: true }).waitFor({ state: 'detached' })
      assert.equal(newAdminReset, true)
      page.once('dialog', (dialog) => dialog.accept('new-admin-fixture'))
      await adminActions.selectOption('delete')
      await adminRow.getByText('已离职', { exact: true }).waitFor()
      assert.equal(await adminActions.isDisabled(), true)
      await actionSelect.selectOption('reset')
      await platform.getByLabel('新临时密码', { exact: true }).fill('synthetic-temporary-password')
      page.once('dialog', (dialog) => dialog.accept())
      await platform.getByRole('button', { name: '重设密码', exact: true }).click()
      await newUserRow.getByText(/下次登录须改密/).waitFor()
      await platform.getByRole('tab', { name: '创建用户' }).click()
      await platform.getByLabel('开户方式').selectOption('invite')
      await platform.getByLabel('邀请有效时长').selectOption('3600')
      await platform.getByLabel('用户名', { exact: true }).fill('fixture-invited')
      await platform.getByRole('button', { name: '创建邀请' }).click()
      await platform.locator('input[readonly]').waitFor()
      const inviteLink = new URL(await platform.locator('input[readonly]').inputValue())
      assert.equal(inviteLink.pathname, '/central/')
      assert.equal(inviteLink.search, '')
      assert.deepEqual(Object.fromEntries(new URLSearchParams(inviteLink.hash.slice(1))), {
        account: 'invite',
        username: 'fixture-invited',
        code: ticketCode,
      })
      await platform.getByRole('button', { name: '撤销凭据' }).click()
      await platform.locator('input[readonly]').waitFor({ state: 'hidden' })
      await platform.getByLabel('用户名', { exact: true }).fill('')
      await platform.getByRole('button', { name: '创建邀请' }).click()
      await platform.locator('input[readonly]').waitFor()
      const openLink = new URL(await platform.locator('input[readonly]').inputValue())
      assert.deepEqual(Object.fromEntries(new URLSearchParams(openLink.hash.slice(1))), {
        account: 'invite',
        code: openCode,
      })
      await platform.getByText(/由受邀者设置用户名/).waitFor()
      await platform.getByRole('button', { name: '撤销凭据' }).click()
      await platform.locator('input[readonly]').waitFor({ state: 'hidden' })
      await platform.getByRole('tab', { name: '用户列表' }).click()
      page.once('dialog', (d) => d.accept('wrong'))
      await actionSelect.selectOption('delete')
      assert.equal(departed, false)
      page.once('dialog', (d) => d.accept('new-fixture'))
      await actionSelect.selectOption('delete')
      await newUserRow.getByText(/已离职/).waitFor()
      assert.equal(await actionSelect.isDisabled(), true)
      await platform.getByRole('button', { name: '关闭管理面板', exact: true }).click()
      await accountMenu.click()
      await page.getByRole('menuitem', { name: '用户资料', exact: true }).click()
      page.once('dialog', (d) => d.accept())
      await profile.getByRole('button', { name: '清除本设备界面数据' }).click()
      await profile.getByRole('status').waitFor()
      const folds = await page.evaluate(() =>
        Object.keys(localStorage).filter((key) => key.startsWith('codex-rc.workspace.folded.v1:')),
      )
      assert.deepEqual(folds, [
        'codex-rc.workspace.folded.v1:' + JSON.stringify(['central', 'fixture-user', 'fixture-workspace']),
      ])
      await profile.getByRole('button', { name: '找回设置', exact: true }).click()
      const recovery = page.getByRole('dialog', { name: '找回设置', exact: true })
      assert.equal(await recovery.getByRole('option', { name: '仅辅助问题' }).count(), 0)
      await recovery.getByLabel('找回方式', { exact: true }).selectOption('both')
      await recovery.getByLabel('辅助问题', { exact: true }).selectOption('imaginary-place')
      await recovery.getByLabel('找回答案', { exact: true }).fill('synthetic memorable answer for testing')
      await recovery.getByRole('button', { name: '保存找回设置', exact: true }).click()
      await recovery.getByRole('status').waitFor()
      assert.equal(await recovery.locator('input[readonly]').inputValue(), recoveryCode)
      await recovery.getByRole('button', { name: '关闭找回设置', exact: true }).click()
      await accountMenu.click()
      await page.getByRole('menuitem', { name: '用户资料', exact: true }).click()
      await profile.getByRole('button', { name: '设备管理', exact: true }).click()
      const devices = page.getByRole('dialog', { name: '可信设备', exact: true })
      await devices.getByText(/当前设备 ·/).waitFor()
      assert.ok([...reads, ...writes].every((path) => !path.startsWith('/api/v1/')))
      expireOnRead = api + '/admin/users'
      assert.equal(await devices.getByRole('tab', { name: '用户管理', exact: true }).count(), 0)
      await adminUsers.click()
    } else {
      assert.equal(await page.getByRole('button', { name: '连接管理', exact: true }).count(), 0)
      assert.ok([...reads, ...writes].every((path) => !path.startsWith('/api/v2/')))
      expireOnRead = api + '/devices'
      await rail.getByRole('button', { name: '设备', exact: true }).click()
    }
    await page.getByRole('heading', { name: '登录工作台', exact: true }).waitFor()
    if (mode === 'central') {
      assert.equal(await page.getByText('使用邀请或恢复码', { exact: true }).count(), 0)
      const publicRegistrationLink = page.getByRole('link', { name: '注册账号', exact: true })
      assert.equal(await publicRegistrationLink.getAttribute('href'), '/central/?register=1')
      await page.goto(origin + '/central/?register=1')
      await page.getByRole('heading', { name: '注册普通账号', exact: true }).waitFor()
      await page.getByLabel('用户名', { exact: true }).fill('fixture-public')
      await page.getByLabel('新密码', { exact: true }).fill('synthetic-public-password')
      await page.getByLabel('确认新密码', { exact: true }).fill('synthetic-public-password')
      await page.getByRole('button', { name: '创建账号', exact: true }).click()
      await page.getByText('账号已创建。请保存这组单次恢复码，它只显示这一次。').waitFor()
      assert.equal(await page.getByLabel('恢复码', { exact: true }).inputValue(), recoveryCode)
      await page.getByRole('button', { name: '返回登录', exact: true }).click()
      await page.getByRole('button', { name: '忘记密码', exact: true }).click()
      await page.getByRole('button', { name: '使用管理员恢复码', exact: true }).click()
      await page.getByRole('heading', { name: '管理员恢复码', exact: true }).waitFor()
      await page.getByLabel('用户名', { exact: true }).fill('fixture-public')
      await page.getByLabel('管理员恢复码', { exact: true }).fill(adminRecoveryCode)
      await page.getByLabel('新密码', { exact: true }).fill('synthetic-admin-recovered-password')
      await page.getByLabel('确认新密码', { exact: true }).fill('synthetic-admin-recovered-password')
      await page.getByRole('button', { name: '设置密码', exact: true }).click()
      await page.getByText('密码已设置，请登录。').waitFor()
      await page.getByRole('button', { name: '忘记密码', exact: true }).click()
      await page.getByLabel('恢复方式', { exact: true }).selectOption('both')
      await page.getByLabel('恢复码', { exact: true }).fill(recoveryCode)
      await page.getByLabel('辅助问题', { exact: true }).selectOption('imaginary-place')
      await page.getByLabel('找回答案', { exact: true }).fill('synthetic memorable answer for testing')
      await page.getByLabel('新密码', { exact: true }).fill('synthetic-reset-password')
      await page.getByLabel('确认新密码', { exact: true }).fill('synthetic-reset-password')
      await page.getByRole('button', { name: '设置密码', exact: true }).click()
      await page.getByText('密码已设置，请登录。').waitFor()
      await page.goto(
        origin +
          '/central/#' +
          new URLSearchParams({ account: 'invite', username: 'fixture-invited', code: ticketCode }),
      )
      await page.getByRole('heading', { name: '接受注册邀请', exact: true }).waitFor()
      assert.equal(new URL(page.url()).hash, '')
      assert.equal(await page.getByLabel('用户名', { exact: true }).inputValue(), 'fixture-invited')
      assert.equal(await page.getByLabel('一次性凭据', { exact: true }).inputValue(), ticketCode)
      await page.getByLabel('新密码', { exact: true }).fill('synthetic-user-password')
      await page.getByLabel('确认新密码', { exact: true }).fill('synthetic-user-password')
      await page.getByRole('button', { name: '设置密码', exact: true }).click()
      await page.getByText('密码已设置，请登录。').waitFor()
      assert.equal(await page.getByLabel('用户名', { exact: true }).inputValue(), 'fixture-invited')
      await page.goto(origin + '/central/#' + new URLSearchParams({ account: 'invite', code: openCode }))
      await page.getByRole('heading', { name: '接受注册邀请', exact: true }).waitFor()
      assert.equal(new URL(page.url()).hash, '')
      assert.equal(await page.getByLabel('用户名', { exact: true }).inputValue(), '')
      await page.getByLabel('用户名', { exact: true }).fill('fixture-open-user')
      await page.getByLabel('新密码', { exact: true }).fill('synthetic-user-password')
      await page.getByLabel('确认新密码', { exact: true }).fill('synthetic-user-password')
      await page.getByRole('button', { name: '设置密码', exact: true }).click()
      await page.getByText('密码已设置，请登录。').waitFor()
      assert.equal(await page.getByLabel('用户名', { exact: true }).inputValue(), 'fixture-open-user')
    }
    assert.equal(expireOnRead, '')
    assert.equal(mostSockets, 1, 'Only one event subscription is held by the active workspace')
    await page.close()
    console.log('PASS shared reader: ' + mode + ' (' + engine + ')')
  }
} finally {
  await browser?.close()
  server.close()
}
