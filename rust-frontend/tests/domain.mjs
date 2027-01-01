import assert from 'node:assert/strict'
import test from 'node:test'
import { deleteRange } from '../src/domain/deleteDiagnostics.ts'
import { applyBatch } from '../src/domain/sessionSelection.ts'
import {
  scopeKey,
  scopeTarget,
  sessionKey,
  sessionRefKey,
  interactionKey,
  identityKey,
  currentScope,
} from '../src/domain/scope.ts'
import {
  appearanceKeys,
  historyOwner,
  operationStorageKey,
  logoutKey,
  logoutRecord,
  logoutDevice,
} from '../src/browserStorage.ts'
import { sessionStatusTone } from '../src/domain/sessionStatus.ts'
import {
  mergeActiveCatalog,
  mergeCatalogPage,
  summarizeDeviceConnections,
} from '../src/domain/environment.ts'
import { operationBlocked, confirmedCreation } from '../src/domain/operation.ts'
import { reuseInteractionSnapshot, sameRequestKeys } from '../src/domain/interactionWindows.ts'
import { useSessionFilters } from '../src/features/catalog/sessionFilters.ts'
import { applyScopedManualOrder, moveManualRow } from '../src/domain/manualOrder.ts'
import { quotaPercentSummary, quotaResetSummary, quotaTimestamp } from '../src/domain/usage.ts'
import { completedTiming, formatDuration } from '../src/turnTiming.ts'
import { createTranscriptBlocks, transcriptBlocks } from '../src/transcript.ts'
import { createTimelineBudget } from '../src/workspace/timelineBudget.ts'
import { createTimelineCache } from '../src/workspace/timelineCache.ts'
import {
  applyLivePatch,
  mergeLive,
  retainLive,
  reconcileTail,
  reconcileOpen,
  prependSegment,
  mergePages,
  overlayLiveTurns,
} from '../src/domain/liveTranscript.ts'
import { parseLiveTranscript } from '../src/adapters/events/frames.ts'
import {
  lifecycleEligible,
  lifecyclePermission,
  lifecycleSubject,
  deleteBlockMessage,
} from '../src/domain/lifecycle.ts'

test('account device summary prioritizes a verified failed device over online peers', () => {
  const device = (connection, manageable = true) => ({ connection, manageable })
  assert.equal(summarizeDeviceConnections([]), 'offline')
  assert.equal(
    summarizeDeviceConnections([device('offline'), device('connecting'), device('unknown')]),
    'offline',
  )
  assert.equal(summarizeDeviceConnections([device('online'), device('offline')]), 'online')
  assert.equal(summarizeDeviceConnections([device('online'), device('connecting')]), 'online')
  assert.equal(summarizeDeviceConnections([device('failed')]), 'failed')
  assert.equal(summarizeDeviceConnections([device('online'), device('failed')]), 'failed')
  assert.equal(summarizeDeviceConnections([device('failed', false), device('online')]), 'online')
  assert.equal(summarizeDeviceConnections([device('online', false)]), 'offline')
})

test('same thread and request IDs stay distinct across environments and epochs', () => {
  const east = { target: 'east', epoch: 'first', threadId: 'shared' }
  const west = { ...east, target: 'west' }
  const reconnected = { ...east, epoch: 'second' }
  const refs = [east, west, reconnected]
  assert.equal(new Set(refs.map(sessionRefKey)).size, 3)
  for (const r of refs) assert.equal(sessionRefKey(r), sessionKey(r.target, r.epoch, r.threadId))
  assert.equal(new Set(refs.map((r) => interactionKey(r, 'same-request'))).size, 3)
  assert.notEqual(scopeKey(east), scopeKey(west))
  const versions = { east: { epoch: 'second', revision: 1 }, west: { epoch: 'first', revision: 3 } }
  assert.equal(currentScope(east, versions), false)
  assert.equal(currentScope(west, versions), true)
  assert.equal(currentScope(reconnected, versions), true)
})

test('target-scoped cache retirement uses the complete first field even with quoted separators', () => {
  const scope = { target: 'a","b', epoch: 'two', threadId: 'same' }
  for (const key of [scopeKey(scope), sessionRefKey(scope), JSON.stringify([scope.target, 'user', 0, false])])
    assert.equal(scopeTarget(key), scope.target)
})

test('identity key changes across users, workspaces, devices and reauthentication', () => {
  const identity = {
    principalId: 'synthetic',
    workspaceId: 'workspace',
    deviceId: 'browser',
    generation: 0,
  }
  const keys = [
    identity,
    { ...identity, principalId: 'other' },
    { ...identity, workspaceId: 'another' },
    { ...identity, deviceId: 'new' },
    { ...identity, generation: 1 },
  ].map(identityKey)
  assert.equal(new Set(keys).size, keys.length)
})

test('browser v1 keys retain their namespace, field order and device isolation', () => {
  const identity = { principalId: 'user', workspaceId: 'space', deviceId: 'device' }
  const another = { ...identity, deviceId: 'replacement' }
  assert.deepEqual(appearanceKeys(identity), {
    key: 'codex-rc.workspace.appearance.v1:["central","user","space"]',
    claimedKey: 'codex-rc.workspace.appearance-migrated.v1:central',
  })
  assert.deepEqual(appearanceKeys(identity), appearanceKeys(another))
  assert.equal(historyOwner(identity), '["central","device","user","space"]')
  assert.notEqual(historyOwner(identity), historyOwner(another))
  for (const [kind, prefix] of [
    ['command', 'codex-rc.unified.operations.'],
    ['lifecycle', 'codex-rc.lifecycle.'],
  ]) {
    assert.equal(operationStorageKey(identity, kind), prefix + '["central","user","space","device"]')
    assert.notEqual(operationStorageKey(identity, kind), operationStorageKey(another, kind))
  }
  assert.equal(logoutKey, 'codex-rc.logout.v1.central')
  const saved = { mode: 'central', device: identity.deviceId }
  assert.equal(logoutRecord(identity.deviceId), JSON.stringify(saved))
  assert.equal(logoutDevice(saved), identity.deviceId)
  assert.equal(logoutDevice({ ...saved, mode: 'local' }), null)
  assert.equal(logoutDevice({ ...saved, device: '' }), null)
  assert.equal(logoutDevice({ device: identity.deviceId }), null)
})

test('unknown and unconfirmed operations continue blocking until explicitly resolved or reviewed', () => {
  assert.equal(operationBlocked([{ state: 'unknown' }], null), true)
  assert.equal(operationBlocked([{ state: 'unknown', reviewed: true }], null), false)
  assert.equal(operationBlocked([{ state: 'awaiting_confirmation' }], null), true)
  assert.equal(operationBlocked([{ state: 'confirmed' }], null), false)
  assert.equal(operationBlocked([], 'lost-operation'), true)
})

test('lifecycle actions preserve visibility and refuse removal in unsafe session states', () => {
  const idle = { status: 'idle', activeTurnId: null, needsAttention: false, pendingCount: 0, flags: [] }
  for (const action of ['archive', 'delete']) {
    assert.equal(lifecycleEligible(idle, action, false), true)
    for (const unsafe of [
      { status: 'active' },
      { status: 'unknown' },
      { activeTurnId: 'turn' },
      { planReleasePending: true },
      { needsAttention: true },
      { pendingCount: 1 },
      { pendingUncertain: true },
      { flags: ['waitingOnApproval'] },
    ])
      assert.equal(lifecycleEligible({ ...idle, ...unsafe }, action, false), false)
  }
  assert.equal(lifecycleEligible(idle, 'archive', true), false)
  assert.equal(lifecycleEligible(idle, 'unarchive', true), true)
  assert.equal(lifecycleEligible(idle, 'unarchive', false), false)
  assert.equal(lifecycleEligible(idle, 'resume', false), false)
  assert.equal(lifecycleEligible({ ...idle, status: 'notLoaded' }, 'resume', false), true)
  assert.equal(lifecycleEligible({ ...idle, status: 'notLoaded' }, 'resume', true), false)
  assert.equal(lifecycleEligible({ ...idle, status: 'active' }, 'rename', false), true)
  assert.equal(lifecycleEligible({ ...idle, planReleasePending: true }, 'rename', false), false)
  assert.equal(
    lifecycleEligible({ ...idle, status: 'notLoaded', planReleasePending: true }, 'resume', false),
    false,
  )
})

test('lifecycle subjects retain the target of a duplicate native ID and creation starts without a thread ID', () => {
  const east = { target: 'east', epoch: 'shared', threadId: 'thread' }
  assert.deepEqual(lifecycleSubject({ kind: 'resume', scope: east }), { target: 'east', threadId: 'thread' })
  assert.deepEqual(lifecycleSubject({ kind: 'resume', scope: { ...east, target: 'west' } }), {
    target: 'west',
    threadId: 'thread',
  })
  assert.deepEqual(lifecycleSubject({ kind: 'create', scope: east, directoryId: 'project' }), {
    target: 'east',
    threadId: null,
  })
  assert.equal(lifecyclePermission('resume'), 'manage')
  assert.equal(lifecyclePermission('create'), 'create')
  assert.equal(lifecyclePermission('delete'), 'delete')
})

test('deployment discovery accepts API v2 and refuses retired modes', async (t) => {
  const { discoverDeployment, DeploymentIncompatible, supportsSharedLogin } =
    await import('../src/adapters/deployment.ts')
  const calls = []
  let replies = {}
  const mock = t.mock.method(globalThis, 'fetch', async (path, options) => {
    calls.push([path, options.credentials])
    const value = replies[path]
    return value === undefined
      ? new Response(null, { status: 404 })
      : value instanceof Response
        ? value
        : Response.json(value)
  })
  const signal = new AbortController().signal
  replies = { '/api/v2/deployment': { apiVersion: 2, messageLimits: { imageCount: 5 } } }
  assert.deepEqual(await discoverDeployment(signal), { messageLimits: { imageCount: 5 }, sshTerminal: false })
  for (const invalid of [
    { apiVersion: 1 },
    { apiVersion: '2' },
    { apiVersion: 2, mode: 'local' },
    { apiVersion: 2, modes: ['local'] },
    { apiVersion: 2, sshTerminal: 'true' },
  ]) {
    replies = { '/api/v2/deployment': invalid }
    await assert.rejects(discoverDeployment(signal), DeploymentIncompatible)
  }
  replies = { '/api/v2/deployment': { mode: 'local', apiVersion: 1 } }
  await assert.rejects(discoverDeployment(signal), DeploymentIncompatible)
  replies = { '/api/v2/deployment': { mode: 'local', apiVersion: 1, modes: ['local', 'central'] } }
  await assert.rejects(discoverDeployment(signal), DeploymentIncompatible)
  replies = { '/api/v2/deployment': { mode: 'central', apiVersion: 1 } }
  await assert.rejects(discoverDeployment(signal), DeploymentIncompatible)
  replies = {}
  await assert.rejects(discoverDeployment(signal), DeploymentIncompatible)
  const capability = '/api/v2/auth/session?capabilities=browser-login'
  replies = { [capability]: { authenticated: false, sharedLogin: true } }
  assert.equal(await supportsSharedLogin(signal), true)
  assert.deepEqual(calls.at(-1), [capability, 'omit'])
  replies = { [capability]: { authenticated: false } }
  assert.equal(await supportsSharedLogin(signal), false)
  replies = { [capability]: { authenticated: true, sharedLogin: true } }
  await assert.rejects(supportsSharedLogin(signal), DeploymentIncompatible)
  replies = { [capability]: { authenticated: true } }
  await assert.rejects(supportsSharedLogin(signal), DeploymentIncompatible)
  replies = { [capability]: { authenticated: false, sharedLogin: 'unverified' } }
  await assert.rejects(supportsSharedLogin(signal), DeploymentIncompatible)
  replies = {}
  await assert.rejects(supportsSharedLogin(signal), DeploymentIncompatible)
  mock.mock.restore()
})

test('delete blocker distinguishes verified active references from unknown count and inactive dependencies', () => {
  assert.match(
    deleteBlockMessage({ reason: 'active_references', activeReferenceCount: 2 }),
    /其他地方使用.*2 个/,
  )
  assert.match(
    deleteBlockMessage({ reason: 'occupied_elsewhere', activeReferenceCount: null }),
    /其他地方使用/,
  )
  assert.doesNotMatch(
    deleteBlockMessage({ reason: 'occupied_elsewhere', activeReferenceCount: null }),
    /0 个/,
  )
  assert.match(deleteBlockMessage({ reason: 'attached_dependency', activeReferenceCount: 0 }), /关联会话依赖/)
  assert.equal(deleteBlockMessage(undefined), undefined)
})

test('quota reset display preserves separate windows, local dates and unavailable values', () => {
  const now = new Date(2026, 11, 6, 10, 30)
  const seconds = (date) => date.getTime() / 1000
  const windows = [
    {
      kind: 'primary',
      usedPercent: 25,
      durationMinutes: 300,
      resetsAt: seconds(new Date(2026, 11, 6, 15, 5)),
    },
    {
      kind: 'secondary',
      usedPercent: 45,
      durationMinutes: 10080,
      resetsAt: seconds(new Date(2026, 11, 9, 8, 9)),
    },
  ]
  const limits = {
    available: true,
    updatedAt: seconds(now),
    items: [{ id: 'fixture', label: 'fixture', windows }],
  }
  assert.deepEqual(quotaResetSummary(limits, now), {
    compact: '5h 15:05（剩余4h 35m） · 7d 12/09 (周三) 08:09（剩余2d 21h）',
    detail: '5h 2026/12/06 (周日) 15:05 · 7d 2026/12/09 (周三) 08:09',
  })
  assert.equal(quotaResetSummary(limits, now, 'resetTime').compact, '5h 15:05 · 7d 12/09 (周三) 08:09')
  assert.equal(quotaTimestamp(windows[0].resetsAt), '2026/12/06 15:05:00')
  assert.equal(quotaTimestamp(seconds(new Date(2026, 11, 7, 0, 3, 5)), true), '00:03:05')
  assert.equal(quotaResetSummary(limits, now, 'resetCountdown').compact, '5h 剩余4h 35m · 7d 剩余2d 21h')
  windows[0].resetsAt = seconds(new Date(2027, 0, 2, 1, 2))
  windows[1].resetsAt = seconds(new Date(2026, 11, 6, 11, 30))
  assert.ok(quotaResetSummary(limits, now).compact.endsWith('7d 12/06 (周日) 11:30（剩余1h 00m）'))
  windows[1].resetsAt = null
  assert.equal(quotaResetSummary(limits, now).compact, '5h 2027/01/02 (周六) 01:02（剩余26d 14h） · 7d —')
  for (const [delta, label] of [
    [86400, '剩余1d 00h'],
    [86399, '剩余23h 59m'],
    [3600, '剩余1h 00m'],
    [60, '剩余1m'],
    [59, '剩余<1m'],
    [0, '待更新'],
    [-60, '待更新'],
  ]) {
    windows[0].resetsAt = seconds(now) + delta
    assert.ok(quotaResetSummary(limits, now).compact.includes('（' + label + '）'))
  }
  for (const invalid of [0, -1, NaN, Infinity, 1e100, undefined]) {
    assert.equal(quotaTimestamp(invalid), '未知')
    windows[0].resetsAt = invalid
    assert.equal(quotaResetSummary(limits, now).compact, '5h — · 7d —')
  }
  assert.deepEqual(quotaResetSummary({ ...limits, available: false }, now), { compact: '—', detail: '未知' })
  assert.deepEqual(quotaResetSummary(null, now), { compact: '—', detail: '未知' })
})

test('compact quotas show only remaining percentages in window order', () => {
  const limits = {
    available: true,
    updatedAt: 1,
    items: [
      {
        id: 'fixture',
        label: 'fixture',
        windows: [
          { kind: 'primary', usedPercent: 25, durationMinutes: 300 },
          { kind: 'secondary', usedPercent: 40, durationMinutes: 10080 },
        ],
      },
    ],
  }
  assert.equal(quotaPercentSummary(limits), '75% · 60%')
  assert.equal(quotaPercentSummary({ ...limits, available: false }), '—')
  assert.equal(quotaPercentSummary(null), '—')
})

test('home starts at all devices and explicit status choices remain available', () => {
  const filters = useSessionFilters('all', 'all')
  assert.deepEqual(filters.selection.value, { kind: 'device', value: '' })
  filters.chooseKind('status')
  assert.deepEqual(filters.selection.value, { kind: 'status', value: 'all' })
  filters.chooseValue('unread')
  filters.showDevices('east')
  assert.equal(filters.status.value, 'all')
  assert.equal(filters.device.value, 'east')
  filters.showDevices()
  assert.deepEqual(filters.selection.value, { kind: 'device', value: '' })
})

test('two-stage session filters expose exactly one active dimension', () => {
  const filters = useSessionFilters('archived', 'all')
  assert.equal(filters.status.value, 'archived')
  filters.chooseKind('device')
  assert.equal(filters.status.value, 'all')
  assert.deepEqual(filters.selection.value, { kind: 'device', value: '' })
  filters.chooseValue('fixture-device')
  assert.equal(filters.device.value, 'fixture-device')
  filters.chooseKind('status')
  assert.equal(filters.device.value, '')
  filters.status.value = 'attention'
  filters.device.value = ''
  assert.deepEqual(filters.selection.value, { kind: 'status', value: 'attention' })
  assert.equal(filters.status.value, 'attention')
})

test('manual order permutes only the slots of the same target, epoch and priority tier', () => {
  const rows = [
    { id: 'west-pin', scope: 'west/pin', rank: 0 },
    { id: 'pending', scope: null, rank: 99 },
    { id: 'east-a', scope: 'east/epoch1/normal', rank: 1 },
    { id: 'west-a', scope: 'west/epoch1/normal', rank: 0 },
    { id: 'east-b', scope: 'east/epoch1/normal', rank: 0 },
    { id: 'east-old', scope: 'east/epoch0/normal', rank: 0 },
    { id: 'west-b', scope: 'west/epoch1/normal', rank: 1 },
  ]
  const sorted = applyScopedManualOrder(
    rows,
    (row) => row.scope,
    (row) => row.rank,
  )
  assert.deepEqual(
    sorted.map((row) => row.id),
    ['west-pin', 'pending', 'east-b', 'west-a', 'east-a', 'east-old', 'west-b'],
  )
  assert.equal(rows[2].id, 'east-a')
})

test('unchanged interaction snapshots keep card identity but never reuse changed approval fields', () => {
  const request = {
    key: 'fixture',
    contextVersion: 'a'.repeat(64),
    method: 'item/commandExecution/requestApproval',
    title: 'Fixture',
    reason: '',
    submitted: false,
    options: ['accept', 'decline'],
    command: 'echo fixture',
    diff: 'x'.repeat(80000),
  }
  const first = {
    pending: [request],
    needsAttention: true,
    permitted: true,
    messagePermitted: true,
    complete: true,
    blocked: false,
  }
  const identical = structuredClone(first)
  assert.equal(reuseInteractionSnapshot(first, identical), first)
  const changed = structuredClone(first)
  changed.pending[0].contextVersion = 'b'.repeat(64)
  assert.notEqual(reuseInteractionSnapshot(first, changed).pending[0], request)
  changed.pending[0].contextVersion = request.contextVersion
  changed.pending[0].contextIncomplete = true
  assert.notEqual(reuseInteractionSnapshot(first, changed).pending[0], request)
  const blocked = reuseInteractionSnapshot(first, { ...identical, blocked: true })
  assert.notEqual(blocked, first)
  assert.equal(blocked.pending[0], request)
  assert.equal(blocked.blocked, true)
  assert.equal(sameRequestKeys(['a', 'b'], ['a', 'b']), true)
  assert.equal(sameRequestKeys(['a', 'b'], ['a', 'c']), false)
})

test('completed turn retains native duration through transcript updates and pagination', () => {
  const turn = {
    id: 'turn',
    status: 'inProgress',
    startedAt: 1000,
    items: [{ id: 'reply', type: 'agentMessage' }],
  }
  const done = { ...turn, status: 'completed', completedAt: 1330, durationMs: 330250 }
  assert.equal(completedTiming(turn), null)
  assert.equal(completedTiming(done).duration, '5m 30s')
  assert.equal(completedTiming(done).date.getTime(), 1330000)
  assert.equal(completedTiming({ ...done, status: 'interrupted' }), null)
  assert.equal(completedTiming({ ...done, durationMs: null }), null)
  assert.equal(formatDuration(3630), '1h 0m 30s')
  const merged = mergeLive([turn], [done])
  assert.equal(completedTiming(merged[0]).duration, '5m 30s')
  const corrected = mergeLive([{ ...done, completedAt: 1053, durationMs: 53000 }], [done])
  assert.equal(completedTiming(corrected[0]).duration, '5m 30s')
  assert.equal(completedTiming(corrected[0]).date.getTime(), 1330000)
  const incomplete = { ...done, status: 'unknown', durationMs: null, completedAt: null }
  assert.equal(completedTiming(mergeLive(merged, [incomplete])[0]).duration, '5m 30s')
  assert.equal(completedTiming(mergePages([done], [incomplete])[0]).duration, '5m 30s')
  assert.notEqual(transcriptBlocks([turn])[0].signature, transcriptBlocks([done])[0].signature)
})

test('live collaboration validates mode and revision independently of chat text', () => {
  const scope = { target: 'east', epoch: 'current', threadId: 'shared' }
  const frame = {
    type: 'transcript.live',
    schemaVersion: 2,
    subscription: 7,
    targetId: scope.target,
    epoch: scope.epoch,
    threadId: scope.threadId,
    reset: false,
    turns: [{ id: 'a', status: 'inProgress', items: [{ id: 'b', type: 'agentMessage', delta: 'text' }] }],
  }
  const parse = (collaboration) => parseLiveTranscript({ ...frame, collaboration }, 7, scope)
  const revision = 'a1'.repeat(16)
  for (const mode of ['default', 'plan', null]) {
    for (const value of [revision, null]) {
      const hint = { mode, revision: value }
      assert.deepEqual(parse(hint).collaboration, hint)
    }
  }
  for (const invalid of [
    null,
    undefined,
    { mode: 'plan' },
    { mode: 'other', revision },
    { mode: 'default', revision: 'bad' },
    { mode: 'plan', revision: [revision] },
  ]) {
    const parsed = parse(invalid)
    assert.equal(parsed.collaboration, undefined)
    assert.deepEqual(parsed.turns, frame.turns)
  }
})

test('selected live transcript appends only native suffixes and preserves older history', () => {
  const scope = { target: 'east', epoch: 'first', threadId: 'shared' }
  const turn = {
    id: 'active',
    status: 'inProgress',
    startedAt: 2,
    items: [{ id: 'reply', type: 'agentMessage', status: 'inProgress', text: '第一行' }],
  }
  const wire = {
    type: 'transcript.live',
    schemaVersion: 2,
    subscription: 7,
    targetId: 'east',
    epoch: 'first',
    threadId: 'shared',
    reset: true,
    turns: [turn],
  }
  assert.equal(parseLiveTranscript(wire, 6, scope), null)
  assert.equal(parseLiveTranscript(wire, 7, { ...scope, target: 'west' }), null)
  const initial = applyLivePatch([], parseLiveTranscript(wire, 7, scope))
  const patch = {
    reset: false,
    turns: [
      { ...turn, items: [{ id: 'reply', type: 'agentMessage', status: 'inProgress', delta: '\n第二行' }] },
    ],
  }
  assert.equal(applyLivePatch([], patch), null)
  const updated = applyLivePatch(initial, patch)
  assert.equal(updated[0].items[0].text, '第一行\n第二行')
  const past = {
    id: 'past',
    status: 'completed',
    startedAt: 1,
    items: [{ id: 'q', type: 'userMessage', text: '旧消息' }],
  }
  const history = [past, { ...turn, items: [] }]
  const displayed = overlayLiveTurns(history, updated)
  assert.equal(displayed[0], past)
  assert.equal(displayed[1].items.length, 1)
  assert.equal(displayed[1].items[0].text, '第一行\n第二行')
  const final = { ...turn, status: 'completed', items: [{ ...turn.items[0], text: '第一行\n第二行\n完成' }] }
  assert.equal(overlayLiveTurns([past, final], updated)[1], final)
  assert.deepEqual(applyLivePatch(updated, { reset: true, turns: [] }), [])
})

test('transcript merges a late user item before an already loaded reply', () => {
  const oldMessage = { id: 'older', type: 'userMessage', text: '较早输入' }
  const input = { id: 'input', type: 'userMessage', text: '延迟出现的输入', clientId: 'operation' }
  const reply = { id: 'reply', type: 'agentMessage', text: '原有输出' }
  const tail = { id: 'turn', status: 'inProgress', items: [oldMessage, reply] }
  const recent = { ...tail, items: [input, { ...reply, text: '原有输出和后续内容' }] }
  for (const merge of [mergeLive, overlayLiveTurns]) {
    const [turn] = merge([tail], [recent])
    assert.deepEqual(
      turn.items.map((item) => item.id),
      ['older', 'input', 'reply'],
    )
    assert.equal(turn.items[1].clientId, 'operation')
    assert.equal(turn.items[2].text, recent.items[1].text)
    assert.equal(merge([turn], [recent])[0].items.length, 3)
  }
})

test('active projection merges only within the same target epoch and retains history cursor', () => {
  const active = {
    target: 'east',
    epoch: 'one',
    rows: [{ id: 'live' }, { id: 'overlap', status: 'active' }],
    loadedIds: ['live', 'overlap'],
    loadedComplete: true,
    nextCursor: null,
  }
  const history = {
    target: 'east',
    epoch: 'one',
    rows: [{ id: 'overlap', status: 'notLoaded' }, { id: 'cold' }],
    loadedIds: [],
    loadedComplete: true,
    nextCursor: 'next',
  }
  const merged = mergeActiveCatalog(active, history)
  assert.deepEqual(
    merged.rows.map((r) => r.id),
    ['live', 'overlap', 'cold'],
  )
  assert.deepEqual(merged.loadedIds, ['live'])
  assert.equal(merged.rows[1].status, 'notLoaded')
  assert.equal(merged.nextCursor, 'next')
  assert.throws(() => mergeActiveCatalog(active, { ...history, epoch: 'two' }))
  assert.throws(() => mergeActiveCatalog(active, { ...history, target: 'west' }))
})

test('session avatar presence prioritizes pending and requires verified loaded state', () => {
  const idle = { status: 'idle', needsAttention: false, pendingCount: 0 }
  const running = { ...idle, status: 'active' }
  assert.equal(sessionStatusTone(idle, true), 'idle')
  assert.equal(sessionStatusTone({ ...idle, planReleasePending: true }, true), 'cold')
  assert.equal(sessionStatusTone({ ...running, planReleasePending: true }, true), 'running')
  assert.equal(sessionStatusTone({ ...idle, planReleasePending: true, pendingCount: 1 }, true), 'waiting')
  assert.equal(sessionStatusTone(running, true), 'running')
  assert.equal(sessionStatusTone({ ...running, needsAttention: true }, true), 'waiting')
  assert.equal(sessionStatusTone({ ...running, needsAttention: true }, true, true), 'running')
  assert.equal(sessionStatusTone({ ...idle, pendingCount: 1 }, true, true), 'idle')
  assert.equal(sessionStatusTone({ ...idle, pendingCount: 1 }, null), 'waiting')
  for (const loaded of [false, null]) {
    assert.equal(sessionStatusTone(idle, loaded), 'cold')
    assert.equal(sessionStatusTone(running, loaded), 'cold')
  }
  assert.equal(sessionStatusTone({ ...idle, status: 'notLoaded' }, true), 'cold')
  assert.equal(sessionStatusTone({ ...idle, status: 'unknown' }, true), 'cold')
})

test('catalog continuation keeps prior row values and rejects mismatched or repeated cursors', () => {
  const first = {
    target: 'east',
    epoch: 'one',
    rows: [{ id: 'same', status: 'active' }],
    loadedIds: ['same'],
    loadedComplete: true,
    nextCursor: 'second',
  }
  const next = {
    ...first,
    rows: [{ id: 'same', status: 'idle' }, { id: 'cold' }],
    loadedIds: [],
    loadedComplete: false,
    nextCursor: null,
  }
  const merged = mergeCatalogPage(first, next)
  assert.deepEqual(merged.rows, [first.rows[0], next.rows[1]])
  assert.deepEqual(merged.loadedIds, ['same'])
  assert.equal(merged.loadedComplete, false)
  assert.equal(merged.nextCursor, null)
  assert.throws(() => mergeCatalogPage(first, { ...next, target: 'west' }))
  assert.throws(() => mergeCatalogPage(first, { ...next, epoch: 'two' }))
  assert.throws(() => mergeCatalogPage(first, { ...next, nextCursor: 'second' }))
  assert.throws(() => mergeCatalogPage(merged, next))
})

test('NS recovery opens only the requested confirmed create receipt', () => {
  const expected = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
  const receipt = {
    id: expected.replaceAll('-', '').toUpperCase(),
    state: 'confirmed',
    resourceId: 'new-thread',
    action: 'create',
  }
  const other = { ...receipt, id: 'different', resourceId: 'other-thread' }
  assert.equal(confirmedCreation([other, receipt], expected), receipt)
  for (const invalid of [
    other,
    { ...receipt, state: 'unknown', reviewed: true },
    { ...receipt, action: 'rename' },
    { ...receipt, resourceId: '' },
  ]) {
    assert.equal(confirmedCreation([invalid], expected), undefined)
  }
})

test('live transcript accepts one nullable text or delta field without coercing malformed input', () => {
  const scope = { target: 'east', epoch: 'first', threadId: 'shared' }
  const frame = (payload, reset = false) =>
    parseLiveTranscript(
      {
        type: 'transcript.live',
        schemaVersion: 2,
        subscription: 7,
        targetId: scope.target,
        epoch: scope.epoch,
        threadId: scope.threadId,
        reset,
        turns: [
          { id: 'turn', status: 'inProgress', items: [{ id: 'reply', type: 'agentMessage', ...payload }] },
        ],
      },
      7,
      scope,
    )
  const initial = applyLivePatch([], frame({ text: 'A' }, true))
  const full = applyLivePatch(initial, frame({ text: 'AB', delta: null }))
  assert.equal(full[0].items[0].text, 'AB')
  const updated = applyLivePatch(full, frame({ text: null, delta: 'C' }))
  assert.equal(updated[0].items[0].text, 'ABC')
  assert.equal(applyLivePatch(updated, frame({ type: 'userMessage', delta: 'D' })), null)
  assert.equal(
    applyLivePatch(updated, frame({ text: '新快照', delta: null }, true))[0].items[0].text,
    '新快照',
  )
  for (const bad of [
    { text: null, delta: null },
    { text: 'x', delta: 1 },
    { text: {}, delta: 'x' },
    { text: 'x', delta: 'y' },
  ])
    assert.equal(frame(bad), null)
  assert.equal(frame({ text: null, delta: 'D' }, true), null)
})

test('live metadata accepts nullable and empty values but rejects malformed messages, turns and tools', () => {
  const scope = { target: 'east', epoch: 'first', threadId: 'shared' }
  const parse = (message = {}, turn = {}, tool = {}) =>
    parseLiveTranscript(
      {
        type: 'transcript.live',
        schemaVersion: 2,
        subscription: 7,
        targetId: scope.target,
        epoch: scope.epoch,
        threadId: scope.threadId,
        reset: true,
        turns: [
          {
            id: 'turn',
            status: 'inProgress',
            startedAt: null,
            completedAt: null,
            durationMs: null,
            actualModel: null,
            hasActivity: false,
            ...turn,
            items: [{ id: 'input', type: 'userMessage', text: '[image]', ...message }],
          },
        ],
        activity: { turnId: 'turn', items: [{ id: 'tool', type: 'commandExecution', text: '', ...tool }] },
      },
      7,
      scope,
    )
  const nullable = { status: null, startedAtMs: null, completedAtMs: null, truncatedText: null }
  assert.ok(
    parse(
      { ...nullable, imageLines: null, clientId: null },
      {},
      {
        ...nullable,
        output: null,
        exitCode: null,
        durationMs: null,
        truncatedOutput: null,
        activityActions: null,
      },
    ),
  )
  assert.ok(
    parse(
      { text: '', imageLines: [], clientId: '', startedAtMs: 0, truncatedText: false },
      { actualModel: '', startedAt: 0, completedAt: 0, durationMs: 0, retryProgress: '' },
      { status: '', exitCode: 0, durationMs: 0, output: '', truncatedOutput: false, activityActions: [] },
    ),
  )
  assert.ok(parse({ imageLines: Array.from({ length: 10 }, (_, i) => i) }))
  for (const imageLines of [{ length: 1 }, '0', [null], [false], ['0'], [-1], [1.5], Array(11).fill(0)])
    assert.equal(parse({ imageLines }), null)
  for (const metadata of [
    { status: {} },
    { startedAtMs: '0' },
    { completedAtMs: false },
    { truncatedText: 1 },
  ]) {
    assert.equal(parse(metadata), null)
    assert.equal(parse({}, {}, metadata), null)
  }
  assert.equal(parse({ clientId: [] }), null)
  for (const turn of [
    { actualModel: [] },
    { startedAt: '1' },
    { completedAt: {} },
    { durationMs: false },
    { hasActivity: 0 },
  ])
    assert.equal(parse({}, turn), null)
  for (const tool of [{ exitCode: '0' }, { durationMs: [] }, { truncatedOutput: 'false' }])
    assert.equal(parse({}, {}, tool), null)
})

test('live windows keep a separate older cursor until the missing range is proved continuous', () => {
  const turn = (i) => ({
    id: String(i),
    status: 'completed',
    startedAt: i,
    items: [{ id: 'reply', type: 'agentMessage', text: String(i) }],
  })
  const section = (ids, nextCursor) => ({ turns: ids.map(turn), nextCursor })
  const initial = section([1, 2, 3], 'older')
  let ranges = retainLive([initial], [turn(3), turn(4)], true)
  assert.equal(ranges.length, 1)
  ranges = retainLive(ranges, [turn(8)], true)
  assert.equal(ranges.length, 2)
  ranges = reconcileTail(ranges, section([7, 8], 'middle'))
  assert.deepEqual(
    ranges.map((r) => r.nextCursor),
    ['older', 'middle'],
  )
  assert.deepEqual(reconcileTail(ranges, initial), ranges)
  ranges = prependSegment(ranges, 1, section([5, 6], 'bridge'))
  assert.equal(ranges.length, 2)
  ranges = prependSegment(ranges, 1, section([3, 4], 'unused'))
  assert.equal(ranges.length, 1)
  assert.equal(ranges[0].nextCursor, 'older')
  assert.deepEqual(
    ranges[0].turns.map((t) => Number(t.id)),
    [1, 2, 3, 4, 5, 6, 7, 8],
  )
})

test('a delayed partial page cannot shorten a final reply or undo its completion', () => {
  const final = { id: 't', status: 'completed', items: [{ id: 'r', type: 'agentMessage', text: '已完成' }] }
  const old = { ...final, status: 'inProgress', items: [{ ...final.items[0], text: '已' }] }
  assert.deepEqual(mergeLive([final], [old]), [final])
  const other = { ...old, items: [{ ...old.items[0], id: 'other' }] }
  assert.equal(mergeLive([final], [other]), null)
})

function untimedTurn(id, ...items) {
  return {
    id,
    status: 'completed',
    items: items.map((name) => ({ id: name, type: 'agentMessage', text: name })),
  }
}
const timelinePage = (nextCursor, ...turns) => ({ nextCursor, turns })

function budgetTurn(id, text = '中'.repeat(490)) {
  return { id, status: 'completed', items: [{ id: 'row', type: 'agentMessage', text }] }
}

test('active history evicts complete, reloadable pages, retaining the protected reading window', () => {
  const budget = createTimelineBudget(6700)
  const [a, b, c, d, e, f] = ['a', 'b', 'c', 'd', 'e', 'f'].map((id) => budgetTurn(id))
  budget.record(timelinePage(null, a, b), 'before-c')
  budget.record(timelinePage('before-c', c, d), 'before-e')
  const pages = [timelinePage(null, a, b, c, d, e, f)]
  const pins = new Set([JSON.stringify(['a', 'row'])])
  assert.ok(budget.overBudget(pages))
  const cut = budget.trim(pages, pins)
  assert.deepEqual(cut, [timelinePage(null, a, b), timelinePage('before-e', e, f)])
  assert.ok(!budget.overBudget(cut))
  assert.ok(budget.isTrimmed('before-e'))
  assert.deepEqual(budget.trim(pages, new Set()), [timelinePage('before-c', c, d, e, f)])
  assert.equal(pages[0].turns.length, 6)
  budget.clear()
  assert.equal(budget.isTrimmed('before-c'), false)
  assert.equal(budget.trim(pages, new Set()), pages)
  budget.restoreTrimmed(['before-c'])
  assert.equal(budget.isTrimmed('before-c'), true)
})

test('active history excludes partial turns, new projections, live data and selected messages', () => {
  const budget = createTimelineBudget(1)
  const [a, b, c, d, e] = ['a', 'b', 'c', 'd', 'e'].map((id) => budgetTurn(id))
  budget.record(timelinePage(null, a, b), 'before-c')
  const pages = [timelinePage(null, a, b, c, d, e)]
  assert.equal(budget.trim(pages, new Set(['["b","row"]'])), pages)
  const changed = [timelinePage(null, a, { ...b, items: [] }, c, d, e)]
  assert.equal(budget.trim(changed, new Set()), changed)
  for (const fields of [{ truncatedItems: true }, { status: 'inProgress' }, { items: [] }]) {
    const piece = { ...b, ...fields }
    const parts = [timelinePage(null, piece, c, d, e)]
    budget.record(timelinePage(null, piece), 'before-c')
    assert.equal(budget.trim(parts, new Set()), parts)
  }
  budget.record(timelinePage(null, d), 'before-e')
  const tail = [timelinePage(null, d, e)]
  assert.equal(budget.trim(tail, new Set()), tail)
})

test('paging towards older records grows a single reloadable gap, preserving both reading edges', () => {
  const budget = createTimelineBudget(13_000)
  const turn = (n) => budgetTurn('turn-' + n)
  let pages = [timelinePage('before-0', turn(0), turn(1))]
  for (let n = 2; n <= 440; n += 2) {
    const prior = pages[0]
    const older = timelinePage('before-' + n, turn(-n), turn(1 - n))
    budget.record(older, prior.nextCursor)
    const pins = new Set(['["turn-0","row"]', JSON.stringify(['turn-' + -n, 'row'])])
    const next = [timelinePage(older.nextCursor, ...older.turns, ...prior.turns), ...pages.slice(1)]
    pages = budget.trim(next, pins)
    assert.ok(!budget.overBudget(pages))
    assert.ok(pages.length <= 2)
    assert.equal(pages[0].turns[0].id, 'turn-' + -n)
    assert.equal(pages.at(-1).turns.at(-1).id, 'turn-1')
    if (pages.length > 1) {
      assert.ok(budget.isTrimmed(pages[1].nextCursor))
      assert.equal(pages[1].nextCursor, 'before-' + -Number(pages[1].turns[0].id.slice(5)))
    }
  }
})

test('a parked reader restores only complete page boundaries from the matching snapshot', () => {
  const budget = createTimelineBudget(1)
  const [a, b, c, d, e, f] = ['a', 'b', 'c', 'd', 'e', 'f'].map((id) => budgetTurn(id))
  budget.record(timelinePage(null, a, b), 'before-c')
  budget.record(timelinePage('before-c', c, d), 'before-e')
  const pages = [timelinePage(null, a, b, c, { ...d }, e, f)]
  const boundaries = budget.exportBoundaries(pages)
  assert.deepEqual(boundaries, [[0, 0, 2, 'before-c']])
  const restored = structuredClone(pages)
  budget.clear()
  budget.restoreBoundaries(restored, [
    [-1, 0, 1, 'not-a-range'],
    [0, -1, 1, 'negative'],
    [0, 0, 7, 'too-long'],
    ...boundaries,
    [0, 1, 2, 'overlap'],
    [0, 2, 2, 'before-c'],
  ])
  assert.deepEqual(budget.exportBoundaries(restored), boundaries)
  assert.deepEqual(budget.trim(restored, new Set()), [timelinePage('before-c', c, d, e, f)])
})

test('a network gap cannot serve as the reload cursor for a cut or disappear into a trim', () => {
  const budget = createTimelineBudget(1)
  const [a, b, c, d, e, f] = ['a', 'b', 'c', 'd', 'e', 'f'].map((id) => budgetTurn(id))
  budget.record(timelinePage(null, a, b), 'before-missing')
  budget.record(timelinePage('network', c, d), 'another-gap')
  const pages = [timelinePage(null, a, b), timelinePage('network', c, d), timelinePage('evicted', e, f)]
  budget.restoreTrimmed(['evicted'])
  assert.equal(budget.trim(pages, new Set()), pages)
  assert.ok(!budget.isTrimmed('network'))
  budget.restoreTrimmed(['network'])
  assert.deepEqual(budget.trim(pages, new Set()), [timelinePage('evicted', e, f)])
  assert.ok(!budget.isTrimmed('network'))
})

test('a 36 MiB synthetic archive is reloadable without retaining the removed pages', () => {
  const budget = createTimelineBudget()
  const turns = Array.from({ length: 768 }, (_, i) => budgetTurn(String(i), 'x'.repeat(49152)))
  for (let i = 0; i < 766; i += 2)
    budget.record(timelinePage(i ? 'before' + i : null, turns[i], turns[i + 1]), 'before' + (i + 2))
  const cut = budget.trim([timelinePage(null, ...turns)], new Set())
  assert.equal(cut.length, 1)
  assert.ok(!budget.overBudget(cut))
  assert.equal(cut[0].nextCursor, 'before' + cut[0].turns[0].id)
  assert.equal(cut[0].turns.at(-1), turns.at(-1))
  assert.ok(cut[0].turns.length > 2 && cut[0].turns.length < 90)
})

test('a live delta reuses the same render blocks only for untouched turns in the same reader', () => {
  const project = createTranscriptBlocks()
  const old = budgetTurn('old')
  const tail = budgetTurn('tail')
  const before = project([old, tail])
  const after = project([old, budgetTurn('tail', 'changed')])
  assert.equal(before[0], after[0])
  assert.notEqual(before[1], after[1])
  assert.notEqual(before[0], createTranscriptBlocks()([old])[0])
})
const timelineIds = (ranges) => ranges.flatMap(({ turns }) => turns.map(({ id }) => id))

test('a disjoint completed live reset without timestamps remains visible behind a gap', () => {
  const old = timelinePage('older', untimedTurn('one', 'a'))
  const ranges = retainLive([old], [untimedTurn('two', 'b')], true)
  assert.deepEqual(timelineIds(ranges), ['one', 'two'])
  assert.equal(ranges.length, 2)
  assert.equal(ranges[0].nextCursor, 'older')
})

test('a live reset within a single long turn does not hide an item gap', () => {
  const old = timelinePage('older', untimedTurn('one', 'a', 'b'))
  const ranges = retainLive([old], [untimedTurn('one', 'y', 'z')], true)
  assert.equal(ranges.length, 2)
  assert.deepEqual(
    ranges.map(({ turns }) => turns[0].items.map((item) => item.id)),
    [
      ['a', 'b'],
      ['y', 'z'],
    ],
  )
})

test('refreshing only the newest live turn never prepends it before earlier live turns', () => {
  const first = timelinePage('older', untimedTurn('one', 'a'))
  const second = timelinePage(null, untimedTurn('two', 'b'), untimedTurn('three', 'c'))
  const refreshed = reconcileTail([first, second], timelinePage('before-three', untimedTurn('three', 'c')))
  assert.deepEqual(timelineIds(refreshed), ['one', 'two', 'three'])
  assert.equal(refreshed[0].nextCursor, 'older')
})

test('a tail snapshot can close a gap when the snapshot reaches the beginning', () => {
  const first = timelinePage(null, untimedTurn('one', 'a'))
  const second = timelinePage(null, untimedTurn('two', 'b'))
  const joined = reconcileTail([first, second], timelinePage(null, ...first.turns, ...second.turns))
  assert.equal(joined.length, 1)
  assert.deepEqual(timelineIds(joined), ['one', 'two'])
})

test('a delayed initial HTTP result never removes messages already shown by live delivery', () => {
  const live = timelinePage(null, untimedTurn('one', 'a'), untimedTurn('two', 'b'))
  const page = timelinePage('before-two', untimedTurn('two', 'b'))
  assert.deepEqual(timelineIds(reconcileOpen([live], page)), ['one', 'two'])
})

test('empty failed turns survive open and reset without replacing known messages', () => {
  const past = timelinePage('older', untimedTurn('one', 'question'))
  const failure = { id: 'two', status: 'failed', items: [], failureMessage: 'model unavailable' }
  const page = timelinePage('before-two', failure)
  for (const result of [retainLive([past], [failure], true), reconcileTail([past], page)]) {
    assert.deepEqual(timelineIds(result), ['one', 'two'])
    assert.equal(result.at(-1).turns.at(-1).failureMessage, failure.failureMessage)
    assert.equal(result[0].nextCursor, 'older')
  }
  const running = { ...failure, status: 'inProgress', failureMessage: null }
  const opened = reconcileOpen([timelinePage(null, running)], page)
  assert.equal(opened[0].turns[0].status, 'failed')
  assert.equal(opened[0].turns[0].failureMessage, failure.failureMessage)
  for (const merge of [overlayLiveTurns, mergePages, mergeLive]) {
    const [kept] = merge([failure], [running])
    assert.equal(kept.status, 'failed')
    assert.equal(kept.failureMessage, failure.failureMessage)
  }
})

test('a snapshot touching both sides of a gap joins once and keeps the oldest cursor', () => {
  const turns = ['a', 'b', 'c', 'd'].map((name) => untimedTurn(name, 'reply'))
  const left = timelinePage('before-a', turns[0], turns[1])
  const right = timelinePage('before-d', turns[3])
  const bridge = timelinePage('before-b', ...turns.slice(1))
  for (const result of [
    reconcileOpen([left, right], bridge),
    retainLive([left, right], bridge.turns, true),
    reconcileTail([left, right], bridge),
  ]) {
    assert.deepEqual(timelineIds(result), ['a', 'b', 'c', 'd'])
    assert.equal(result.length, 1)
    assert.equal(result[0].nextCursor, 'before-a')
  }
})

test('shared message anchors restore missing rows and turns in native order without duplicates', () => {
  const early = untimedTurn('one', 'a', 'c')
  const late = untimedTurn('one', 'a', 'b', 'b', 'c')
  const middle = untimedTurn('two', 'a')
  const end = untimedTurn('three', 'a')
  for (const merge of [mergePages, mergeLive, overlayLiveTurns]) {
    const rows = merge([early, end], [late, middle, end])
    assert.deepEqual(
      rows.map((turn) => turn.id),
      ['one', 'two', 'three'],
    )
    assert.deepEqual(
      rows[0].items.map((item) => item.id),
      ['a', 'b', 'c'],
    )
  }
})

test('late HTTP pages cannot shorten text, replace divergent live text, or erase completed item metadata', () => {
  const current = {
    ...untimedTurn('one', 'reply'),
    status: 'inProgress',
    items: [
      { id: 'reply', type: 'agentMessage', status: 'completed', text: 'streamed reply', completedAtMs: 27 },
    ],
  }
  for (const text of ['stream', 'unrelated']) {
    const snapshot = {
      ...current,
      items: [{ id: 'reply', type: 'agentMessage', status: 'inProgress', text, truncatedText: true }],
    }
    const page = timelinePage('before-one', snapshot)
    const loaded = [timelinePage(null, current)]
    for (const result of [reconcileOpen(loaded, page), reconcileTail(loaded, page)]) {
      const item = result[0].turns[0].items[0]
      assert.equal(item.text, 'streamed reply')
      assert.equal(item.status, 'completed')
      assert.equal(item.completedAtMs, 27)
      assert.ok(!item.truncatedText)
    }
  }
})

test('later HTTP-only reads can correct unfinished text and still cannot shorten a streamed prefix', () => {
  const frame = (text) =>
    timelinePage(null, {
      id: 'one',
      status: 'inProgress',
      items: [{ id: 'reply', type: 'agentMessage', text }],
    })
  const displayed = [frame('temporary text')]
  const changed = frame('updated text')
  const text = (pages) => pages[0].turns[0].items[0].text
  assert.equal(text(reconcileTail(displayed, changed, false)), 'updated text')
  assert.equal(text(reconcileTail(displayed, changed, true)), 'temporary text')
  assert.equal(text(reconcileTail(displayed, frame('temp'), false)), 'temporary text')
})

test('prepending history to a later range does not regress the finalized left boundary', () => {
  const final = untimedTurn('first', 'reply')
  final.items[0].text = 'complete'
  const stale = { ...untimedTurn('first', 'reply'), status: 'inProgress' }
  stale.items[0].text = 'com'
  const ranges = [timelinePage('old', final), timelinePage('bridge', untimedTurn('last', 'item'))]
  const joined = prependSegment(ranges, 1, timelinePage('late', stale))
  assert.equal(joined.length, 1)
  assert.equal(joined[0].turns[0].status, 'completed')
  assert.equal(joined[0].turns[0].items[0].text, 'complete')
})

test('opening history still fills an older prefix when the live turn has no rows yet', () => {
  const active = { ...untimedTurn('two'), status: 'inProgress' }
  const opening = timelinePage('older', untimedTurn('one', 'a'), {
    ...active,
    items: untimedTurn('two', 'b').items,
  })
  for (const result of [
    reconcileOpen([timelinePage(null, active)], opening),
    reconcileTail([timelinePage('earlier', untimedTurn('zero', 'z')), timelinePage(null, active)], opening),
  ]) {
    assert.deepEqual(timelineIds(result).slice(-2), ['one', 'two'])
    assert.equal(result.at(-1).nextCursor, 'older')
    assert.equal(result.at(-1).turns.at(-1).items[0].id, 'b')
  }
})

test('late repeated snapshots of a prior empty failure do not create a duplicate range', () => {
  const failed = { ...untimedTurn('zero'), status: 'failed', failureMessage: 'reason' }
  const older = timelinePage('before-zero', failed)
  const pages = [older, timelinePage('before-one', untimedTurn('one', 'new'))]
  assert.deepEqual(timelineIds(retainLive(pages, [failed], true)), ['zero', 'one'])
  assert.deepEqual(timelineIds(reconcileTail(pages, older)), ['zero', 'one'])
})

test('an ignored reset on an earlier fragment cannot reappear as a delta at the newest edge', () => {
  const earlier = untimedTurn('one', 'first')
  const latest = untimedTurn('three', 'last')
  const pages = [timelinePage('before-one', earlier), timelinePage('before-three', latest)]
  const ignored = retainLive(pages, [earlier], true)
  const result = retainLive(ignored, [untimedTurn('one', 'first', 'second')], false)
  assert.deepEqual(timelineIds(result), ['one', 'three'])
  assert.deepEqual(result[1], pages[1])
})

test('when live updates touch the rolling tail only, older turns retain their identity', () => {
  const history = Array.from({ length: 500 }, (_, index) => untimedTurn(String(index), 'message'))
  const tail = [untimedTurn('498', 'message'), untimedTurn('499', 'message', 'more')]
  const result = overlayLiveTurns(history, tail)
  assert.equal(result.length, history.length)
  assert.ok(result.slice(0, -2).every((turn, index) => turn === history[index]))
  assert.equal(result.at(-1).items.length, 2)
  assert.equal(history.at(-1).items.length, 1)
})

const cacheScope = (threadId, target = 'east') => ({ target, epoch: 'epoch-1', threadId })
const cacheBinding = { account: 'native-owner', revision: 2 }
const cacheView = (text = '消息') => ({
  depth: 2,
  anchor: { pages: 2, turn: 'turn', item: 'reply', width: 390, block: 1, offset: 20, fraction: 0.3 },
  pages: [
    timelinePage('older', {
      id: 'turn',
      status: 'completed',
      items: [{ id: 'reply', type: 'agentMessage', text }],
    }),
  ],
})
const viewBytes = (value) => Buffer.byteLength(JSON.stringify(value), 'utf8')

test('parked chat data is a detached projection without live state, tools, timers or image bytes', () => {
  const cache = createTimelineCache()
  const ref = cacheScope('shared')
  const original = cacheView()
  original.pages.push(timelinePage('gap', untimedTurn('later', 'message')))
  const snapshot = structuredClone(original)
  const timer = {}
  timer.self = timer
  Object.assign(snapshot, { timer, requests: ['pending'], decoder: {}, operationId: 'operation' })
  Object.assign(snapshot.pages[0].turns[0], {
    retryProgress: '1/5',
    activity: ['private'],
    metrics: { elapsed: 2 },
  })
  Object.assign(snapshot.pages[0].turns[0].items[0], { output: 'tool', image: 'image data', debug: timer })
  cache.park(ref, cacheBinding, snapshot)
  assert.equal(cache.byteLength, viewBytes(original))
  snapshot.pages[0].turns[0].items[0].text = 'later edit'
  snapshot.anchor.offset = 666
  assert.equal(cache.select(ref, cacheBinding), true)
  assert.deepEqual(cache.take(ref, cacheBinding), original)
  assert.equal(cache.take(ref, cacheBinding), undefined)
  assert.equal(cache.byteLength, 0)
  assert.equal(cache.count, 0)
})

test('account and revision are captured at park time even if the caller later mutates the binding', () => {
  for (const change of [{ account: 'different' }, { revision: 3 }]) {
    const cache = createTimelineCache()
    const binding = { ...cacheBinding }
    const ref = cacheScope('shared')
    cache.park(ref, binding, cacheView())
    Object.assign(binding, change)
    assert.equal(cache.take(ref, binding), undefined)
    assert.equal(cache.byteLength, 0)
  }
})

test('identical thread IDs on separate targets stay isolated; invalid scope consumes only its own entry', () => {
  const east = cacheScope('same', 'east')
  const west = cacheScope('same', 'west')
  for (const [scope, binding] of [
    [{ ...east, epoch: 'new-epoch' }, cacheBinding],
    [east, { ...cacheBinding, account: 'other' }],
    [east, { ...cacheBinding, revision: 3 }],
    [east, undefined],
  ]) {
    const cache = createTimelineCache()
    cache.park(east, cacheBinding, cacheView('east text'))
    cache.park(west, cacheBinding, cacheView('west text'))
    assert.equal(cache.select(scope, binding), false)
    assert.equal(cache.take(east, cacheBinding), undefined)
    assert.deepEqual(cache.take(west, cacheBinding), cacheView('west text'))
    assert.equal(cache.byteLength, 0)
  }
})

test('revocation, generation changes, forget and clear reclaim the exact parked payloads', () => {
  const cache = createTimelineCache()
  const active = cacheScope('available')
  const other = cacheScope('other')
  for (const ref of [active, other, cacheScope('revoked'), cacheScope('old'), cacheScope('changed')])
    cache.park(ref, cacheBinding, cacheView(ref.threadId))
  cache.prune((ref) => {
    if (ref.threadId === 'revoked') return
    const epoch = ref.threadId === 'old' ? 'new' : 'epoch-1'
    if (ref.epoch !== epoch) return
    return ref.threadId === 'changed' ? { ...cacheBinding, revision: 4 } : cacheBinding
  })
  assert.equal(cache.count, 2)
  cache.forget(other)
  cache.forget(other)
  assert.equal(cache.count, 1)
  assert.equal(cache.byteLength, viewBytes(cacheView('available')))
  cache.clear()
  assert.equal(cache.byteLength, 0)
  assert.equal(cache.count, 0)
  assert.equal(cache.take(active, cacheBinding), undefined)
})

test('a cache hit consumes its slot, a miss reserves an active slot, and revisits refresh eviction order', () => {
  const cache = createTimelineCache()
  const refs = Array.from({ length: 11 }, (_, i) => cacheScope(String(i)))
  for (const ref of refs.slice(0, 10)) cache.park(ref, cacheBinding, cacheView(ref.threadId))
  assert.equal(cache.count, 10)
  assert.equal(cache.select(refs[0], cacheBinding), true)
  const opened = cache.take(refs[0], cacheBinding)
  assert.equal(cache.count, 9)
  cache.park(refs[0], cacheBinding, opened)
  assert.equal(cache.select(refs[10], cacheBinding), false)
  assert.equal(cache.count, 9)
  assert.equal(cache.take(refs[1], cacheBinding), undefined)
  cache.park(refs[10], cacheBinding, cacheView('10'))
  cache.park(cacheScope('extra'), cacheBinding, cacheView('extra'))
  assert.equal(cache.count, 10)
  assert.equal(cache.take(refs[2], cacheBinding), undefined)
  assert.deepEqual(cache.take(refs[0], cacheBinding), cacheView('0'))
})

test('the exact 20 MiB UTF-8 budget fits five 4 MiB payloads and evicts the oldest on overflow', () => {
  const cache = createTimelineCache()
  const maxView = 4 * 1024 * 1024
  const full = cacheView('a'.repeat(maxView - viewBytes(cacheView(''))))
  assert.equal(viewBytes(full), maxView)
  for (let i = 0; i < 5; i++) cache.park(cacheScope(String(i)), cacheBinding, full)
  assert.equal(cache.count, 5)
  assert.equal(cache.byteLength, 20 * 1024 * 1024)
  const next = cacheView('中文😀')
  cache.park(cacheScope('next'), cacheBinding, next)
  assert.equal(cache.byteLength, 4 * maxView + viewBytes(next))
  assert.equal(cache.count, 5)
  assert.equal(cache.take(cacheScope('0'), cacheBinding), undefined)
  assert.deepEqual(cache.take(cacheScope('next'), cacheBinding), next)
  assert.equal(cache.byteLength, 4 * maxView)
})

test('oversize or non-chat replacements discard stale data but never evict an unrelated view', () => {
  const cache = createTimelineCache()
  const ref = cacheScope('one')
  const other = cacheScope('other')
  const maxView = 4 * 1024 * 1024
  const oversized = cacheView('a'.repeat(maxView - viewBytes(cacheView('')) - 1) + 'é')
  assert.equal(viewBytes(oversized), maxView + 1)
  const tool = cacheView('not chat')
  tool.pages[0].turns[0].items[0].type = 'commandExecution'
  cache.park(other, cacheBinding, cacheView('keep'))
  for (const rejected of [oversized, cacheView('x'.repeat(maxView + 1)), tool]) {
    cache.park(ref, cacheBinding, cacheView('old'))
    cache.park(ref, cacheBinding, rejected)
    assert.equal(cache.take(ref, cacheBinding), undefined)
    assert.equal(cache.count, 1)
    assert.equal(cache.byteLength, viewBytes(cacheView('keep')))
  }
})

test('a text-free image placeholder or failed turn remains recoverable without any binary content', () => {
  const cache = createTimelineCache()
  const ref = cacheScope('one')
  const image = cacheView('')
  image.pages[0].turns[0].items[0] = { id: 'image', type: 'userMessage', text: '', imageLines: [0] }
  const failure = cacheView('')
  failure.pages[0].turns[0] = {
    id: 'failed',
    status: 'failed',
    items: [],
    failureMessage: 'quota unavailable',
  }
  for (const snapshot of [image, failure]) {
    cache.park(ref, cacheBinding, snapshot)
    assert.deepEqual(cache.take(ref, cacheBinding), snapshot)
  }
})

test('W09-106/107/123: slot moves preserve source, raw IDs, peer boundaries and epoch', () => {
  const a = { target: 'east', epoch: 'first', threadId: 'same' }
  const b = { target: 'west', epoch: 'first', threadId: 'same' }
  const c = { target: 'east', epoch: 'first', threadId: 'other' }
  const rows = Object.freeze([a, b, c])
  for (const [source, to] of [
    [a, -1],
    [c, 1],
    [b, b],
    [b, { ...a, epoch: 'old' }],
    [{ ...a, epoch: 'old' }, c],
  ]) {
    assert.equal(moveManualRow(rows, source, to, sessionRefKey), undefined)
  }
  assert.deepEqual(moveManualRow(rows, { ...a }, 1, sessionRefKey), [b, a, c])
  assert.deepEqual(moveManualRow(rows, b, -1, sessionRefKey), [b, a, c])
  assert.deepEqual(moveManualRow(rows, c, a, sessionRefKey), [c, a, b])
  assert.deepEqual(moveManualRow(rows, a, c, sessionRefKey), [b, c, a])
  assert.deepEqual(rows, [a, b, c])
})

test('deletion range distinguishes a verified zero from an incomplete or incompatible diagnostic', () => {
  const empty = { reason: null, activeReferenceCount: 0, truncated: false, items: [] }
  assert.deepEqual(deleteRange(empty, 'main'), [])
  for (const count of [undefined, null, '0', false, -1, 0.1, 1, Number.MAX_SAFE_INTEGER + 1]) {
    assert.equal(deleteRange({ ...empty, activeReferenceCount: count }, 'main'), null)
  }
  const side = { relation: 'attached', status: 'notLoaded', persistent: true, canInclude: true }
  const items = Array.from({ length: 20 }, (_, i) => ({ ...side, threadId: 'side-' + i }))
  const valid = { ...empty, reason: 'attached_dependency', items }
  assert.deepEqual(
    deleteRange(valid, 'main'),
    items.map((item) => item.threadId),
  )
  assert.equal(deleteRange({ ...valid, items: [...items, { ...side, threadId: 'extra' }] }, 'main'), null)
  for (const mismatch of [
    { threadId: 'main' },
    { threadId: ' ' },
    { threadId: '书'.repeat(129) },
    { threadId: 'side-1' },
    { status: 'idle' },
    { status: 'active' },
    { status: 'unknown' },
    { persistent: false },
    { canInclude: false },
    { relation: 'fork' },
    { relation: 'descendant' },
  ])
    assert.equal(deleteRange({ ...valid, items: [{ ...items[0], ...mismatch }, items[1]] }, 'main'), null)
  for (const mismatch of [
    { items: [] },
    { activeReferenceCount: null },
    { truncated: true },
    { reason: null },
    { reason: 'occupied_elsewhere' },
  ])
    assert.equal(deleteRange({ ...valid, ...mismatch }, 'main'), null)
})

test('preference batches preserve unselected items and reject overflow before writing', () => {
  const rows = Array.from({ length: 100 }, (_, i) => ({ id: 'row-' + i, lastAgentVersion: 'v' + i }))
  const prefs = { pins: [], manualOrder: ['kept'], seen: { kept: 'old' } }
  const pins = applyBatch(prefs, rows, 'pin')
  assert.deepEqual(
    pins.pins,
    rows.map((row) => row.id),
  )
  assert.deepEqual(applyBatch(pins, rows.slice(1), 'unpin').pins, ['row-0'])
  assert.throws(() => applyBatch(pins, [{ id: 'more' }], 'pin'), /超过共享偏好容量/)
  assert.throws(() => applyBatch(prefs, [...rows, { id: 'more' }], 'seen'), /1–100/)
  const seen = Object.fromEntries(Array.from({ length: 2000 }, (_, i) => ['seen-' + i, 'old']))
  assert.throws(() => applyBatch({ ...prefs, seen }, rows, 'seen'), /超过共享偏好容量/)
  const next = applyBatch(prefs, rows, 'seen')
  assert.equal(next.seen.kept, 'old')
  assert.equal(next.seen['row-99'], 'v99')
  assert.deepEqual(next.manualOrder, ['kept'])
  assert.deepEqual(prefs, { pins: [], manualOrder: ['kept'], seen: { kept: 'old' } })
})
