import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { compileFunction } from 'node:vm'
import { assert, load, root, test } from './harness.mjs'

// Invoke the pinned workspace callbacks with fake clocks and observable stores.
// sync-workspace covers the surrounding event dispatcher and full page selection.
const ts = load('typescript')
const lines = readFileSync(join(root, 'src/workspace/SessionWorkspace.vue'), 'utf8').split('\n')
const range = (start, end) => lines.slice(start - 1, end).join('\n')
const source = [range(1067, 1073), range(2269, 2288), range(2305, 2398), range(2430, 2473)].join('\n')
assert.match(source, /function verifyForeground\(/)
assert.match(source, /const event = createWorkspaceEventHandler\(/)
assert.match(source, /clearInterval\(interval\)/)
const js = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2022 } }).outputText

function fixture() {
  const calls = [],
    timers = new Map(),
    intervals = new Map(),
    events = new Map()
  let serial = 0,
    now = 0,
    mount,
    dispose
  const callback =
    (name) =>
    (...args) =>
      calls.push([name, ...args])
  const ref = (value) => ({ value })
  const watch = {
    addEventListener: (name, fn) => events.set(name, fn),
    removeEventListener: (name, fn) => {
      if (events.get(name) === fn) events.delete(name)
    },
  }
  const context = {
    active: true,
    stopObservingViewport: null,
    scanTimer: 17,
    toastTimer: 23,
    window: {
      ...watch,
      setTimeout: (fn, ms) => {
        timers.set(++serial, { fn, ms })
        return serial
      },
      setInterval: (fn, ms) => {
        intervals.set(++serial, { fn, ms })
        return serial
      },
    },
    clearInterval: (id) => intervals.delete(id),
    clearTimeout: (id) => {
      timers.delete(id)
      calls.push(['clear', id])
    },
    performance: { now: () => now },
    document: { visibilityState: 'visible' },
    layoutMedia: watch,
    READ_CONNECTION_LOST: 'lost',
    READ_CONNECTION_RESTORED: 'restored',
    onMounted: (fn) => {
      mount = fn
    },
    onBeforeUnmount: (fn) => {
      dispose = fn
    },
    observeViewport: () => callback('stopViewport'),
    viewportFrame: { cancel: callback('frame') },
    connectionLost: callback('lost'),
    connectionRestored: callback('restored'),
    refreshScope: { abort: callback('abort') },
    environmentLoaded: ref(true),
    identityCurrent: () => true,
    props: {
      identity: {},
      identityWriteReady: () => false,
      adapter: { subscribe: () => ({ close: callback('close') }) },
    },
    versions: ref({ east: { epoch: 'e' }, west: { epoch: 'w', preferencesRevision: 0 } }),
    selected: ref({ target: 'east', epoch: 'e', threadId: 'one' }),
    environments: ref([
      { target: 'east', manageable: true },
      { target: 'west', manageable: false },
    ]),
    catalog: ref([
      { kind: 'ready', page: { target: 'east' } },
      { kind: 'ready', page: { target: 'west' } },
      { kind: 'error' },
    ]),
    streamIssue: ref(null),
    probing: ref(false),
    showExecution: ref(false),
    liveActivity: ref(null),
    interactionConnected: (item) => item.target === 'east',
    quotaRecovery: ref(false),
    outgoing: ref([]),
    drafts: { prune: callback('drafts') },
    prefs: { prune: callback('prefs'), pull: callback('pullPrefs') },
    usage: { prune: callback('usage'), disconnected: callback('usageLost') },
    commands: { control: ref('old'), refresh: callback('control'), syncMode: callback('syncMode') },
    transcriptSync: {
      connected: callback('connected'),
      disconnected: callback('disconnected'),
      poll: callback('poll'),
    },
    reader: {
      acceptLive: (e) => {
        calls.push(['accept', e])
        return false
      },
      clearLive: callback('clearLive'),
      reset: callback('reset'),
    },
    // Keep the callbacks themselves for direct invocation.
    createWorkspaceEventHandler: (options) => options,
  }
  for (const name of [
    'stopShortcut',
    'refresh',
    'refreshMutes',
    'checkAssets',
    'syncLiveSelection',
    'applyPendingVersions',
    'disconnectPending',
    'queuePendingRefresh',
    'resetForReconnect',
    'emit',
    'updateViewport',
    'fitViewport',
    'cancelPendingReads',
    'cancelPagination',
    'retryMutes',
    'pullUsage',
  ])
    context[name] = callback(name)
  const execute = compileFunction(
    js + '\nreturn {event,touch:()=>{lastRefreshStarted=performance.now()}}',
    Object.keys(context),
  )
  const { event, touch } = execute(...Object.values(context))
  mount()
  const flush = () => calls.splice(0)
  flush()
  return {
    event,
    touch,
    context,
    dispose,
    flush,
    events,
    timers,
    intervals,
    advance: (ms) => {
      now += ms
    },
    due: () => [...timers.values()].map((x) => x.ms),
    fire: () => {
      const [id, task] = timers.entries().next().value
      timers.delete(id)
      task.fn()
    },
    poll: () => intervals.values().next().value.fn(),
  }
}

test('版本表修剪发件箱并把可管理目标、连接代次交给草稿、会话偏好和额度存储', () => {
  const { event, context: c, flush } = fixture()
  const item = (target, epoch) => ({ scope: { target, epoch } })
  const a = item('east', 'old'),
    b = item('east', 'e'),
    d = item('offline', 'previous')
  c.outgoing.value = [a, b, d]
  const scopes = [
    { target: 'east', epoch: 'e' },
    { target: 'west', epoch: 'w' },
  ]
  event.pruneEnvironmentData(c.versions.value, scopes)
  // CHECK proof-late-sync-outbox
  assert.deepEqual(c.outgoing.value, [b, d])
  // CHECK proof-late-sync-prune
  assert.deepEqual(flush(), [
    ['drafts', c.versions.value, new Set(['east'])],
    ['prefs', scopes],
    ['usage', scopes],
  ])
  event.refreshPending(scopes[0])
  event.refreshPending(scopes[1])
  c.document.visibilityState = 'hidden'
  event.refreshPending(scopes[0])
  // CHECK proof-late-sync-target
  assert.deepEqual(flush(), [['queuePendingRefresh', scopes[0]]])
})

test('后台漏刷、前台确认与在线作用域变更分别重置控制，并按身份复核旧读取', () => {
  const { event, context: c, flush, due, fire } = fixture()
  event.schedule(true)
  c.document.visibilityState = 'hidden'
  fire()
  event.responsive()
  // CHECK proof-late-sync-timer-hidden
  assert.deepEqual(
    [c.probing.value, c.commands.control.value, flush()],
    [true, 'old', [['clear', undefined]]],
  )
  c.document.visibilityState = 'visible'
  event.responsive()
  // CHECK proof-late-sync-responsive
  assert.deepEqual([c.probing.value, c.commands.control.value, due()], [false, null, [250]])
  assert.deepEqual(flush(), [
    ['disconnectPending', true],
    ['clear', undefined],
    ['control', true],
    ['queuePendingRefresh', { target: 'east', epoch: 'e' }],
  ])
  fire()
  assert.deepEqual(flush(), [['refresh']])
  c.document.visibilityState = 'hidden'
  event.schedule(false)
  // CHECK proof-late-sync-event-hidden
  assert.deepEqual([c.probing.value, due()], [true, []])
  c.document.visibilityState = 'visible'
  c.selected.value.epoch = 'previous'
  event.responsive()
  assert.deepEqual(flush(), [
    ['disconnectPending', true],
    ['clear', undefined],
    ['queuePendingRefresh', { target: 'east', epoch: 'e' }],
  ])
  event.disconnected('restart')
  event.disconnected('network')
  assert.equal(c.streamIssue.value, 'restart')
  flush()
  event.connected()
  // CHECK proof-late-sync-recovery
  assert.deepEqual(flush(), [['abort'], ['checkAssets'], ['refreshMutes'], ['connected']])
  assert.equal(c.streamIssue.value, null)
  c.props.identityWriteReady = () => true
  c.streamIssue.value = 'update'
  event.connected()
  assert.deepEqual(flush(), [['checkAssets'], ['refreshMutes'], ['connected']])
  event.connected()
  assert.deepEqual(flush(), [['connected']])
})

test('仅前台非探测时同步模式，执行摘要与正文修复按各自条件接收', () => {
  const { event, context: c, flush } = fixture()
  const frame = {
    scope: c.selected.value,
    collaboration: { mode: 'plan' },
    turns: [],
    activity: { id: 'activity' },
  }
  c.document.visibilityState = 'hidden'
  event.receiveTranscript(frame)
  c.document.visibilityState = 'visible'
  event.probing()
  event.receiveTranscript(frame)
  // CHECK proof-late-sync-mode-guard
  assert.deepEqual([flush(), c.liveActivity.value], [[], null])
  c.probing.value = false
  c.showExecution.value = true
  event.receiveTranscript(frame)
  assert.deepEqual(flush(), [['syncMode', frame.scope, frame.collaboration]])
  assert.deepEqual(c.liveActivity.value, frame.activity)
  const replacement = { scope: frame.scope, reset: true, turns: [], activity: null }
  event.receiveTranscript(replacement)
  // CHECK proof-late-sync-reset
  assert.equal(c.liveActivity.value, null)
  assert.deepEqual(flush(), [['accept', replacement], ['clearLive'], ['syncLiveSelection', true]])
})

test('目录刷新采用每目标间隔并合并较晚的任务，十秒轮询仅在有效前台运行', () => {
  const { event, touch, context: c, advance, flush, fire, due, poll, intervals } = fixture()
  touch()
  event.schedule(false)
  // CHECK proof-late-sync-schedule
  assert.deepEqual(due(), [6000])
  c.versions.value = { ...c.versions.value, a: {}, b: {}, d: {} }
  event.schedule(false)
  assert.deepEqual(due(), [6000])
  fire()
  touch()
  advance(100)
  event.schedule(false)
  assert.deepEqual(due(), [7400])
  advance(7300)
  event.schedule(false)
  assert.deepEqual(due(), [7400])
  advance(100)
  fire()
  touch()
  advance(7400)
  event.schedule(false)
  assert.deepEqual(due(), [250])
  flush()
  assert.deepEqual(
    [...intervals.values()].map((entry) => entry.ms),
    [10000],
  )
  c.document.visibilityState = 'hidden'
  poll()
  c.document.visibilityState = 'visible'
  c.probing.value = true
  poll()
  // CHECK proof-late-sync-poll
  assert.deepEqual(flush(), [])
  c.probing.value = false
  poll()
  assert.deepEqual(flush(), [['retryMutes'], ['poll'], ['pullPrefs', { target: 'east' }, 0, true]])
  assert.deepEqual(due(), [250])
  c.quotaRecovery.value = true
  poll()
  assert.deepEqual(flush(), [
    ['retryMutes'],
    ['poll'],
    ['control'],
    ['pullUsage'],
    ['pullPrefs', { target: 'east' }, 0, true],
  ])
})

test('卸载清空事件监听、待刷新定时器、页面观察、读取及工作台事件流', () => {
  const { event, dispose, events, timers, intervals, flush } = fixture()
  event.schedule(true)
  flush()
  assert.deepEqual([events.size, timers.size, intervals.size], [4, 1, 1])
  dispose()
  // CHECK proof-late-sync-dispose
  assert.deepEqual([events.size, timers.size, intervals.size], [0, 0, 0])
  assert.deepEqual(flush(), [
    ['stopViewport'],
    ['frame'],
    ['fitViewport'],
    ['cancelPendingReads'],
    ['abort'],
    ['cancelPagination'],
    ['usage', []],
    ['reset'],
    ['close'],
    ['clear', 2],
    ['clear', 17],
    ['clear', 23],
  ])
  event.schedule(true)
  assert.equal(timers.size, 0)
})
