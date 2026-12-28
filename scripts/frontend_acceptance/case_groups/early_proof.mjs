import { check } from './check.mjs'

export async function scanCleanup(page) {
  // A completed scan owns a separate three-second timer since FE4. Observe
  // its cancellation at the real effect scope boundary, outside the runtime.
  const result = await page.evaluate(async () => {
    const { useCatalogScan } = await import('/src/features/catalog/useCatalogScan.ts')
    const { ref, effectScope } = window.Vue
    const scope = effectScope()
    const old = { setTimeout: window.setTimeout, clearTimeout: window.clearTimeout }
    const timer = {},
      delays = []
    let cancelled = 0,
      reads = 0,
      refreshes = 0
    try {
      window.setTimeout = (handler, ms, ...args) => {
        if (ms !== 3000) return old.setTimeout.call(window, handler, ms, ...args)
        delays.push(ms)
        return timer
      }
      window.clearTimeout = (id) => {
        if (id === timer) cancelled++
        else old.clearTimeout.call(window, id)
      }
      const scan = scope.run(() =>
        useCatalogScan({
          catalog: ref([{ kind: 'ready', page: { target: 'one', epoch: 'now' } }]),
          selectedEnvironment: ref('one'),
          archived: ref(false),
          refreshing: ref(false),
          source: {
            scanCatalog: async () => {
              reads++
            },
          },
          identityCurrent: () => true,
          currentRowScope: () => true,
          writeReady: () => true,
          refresh: async () => {
            refreshes++
          },
        }),
      )
      await scan.scan()
      const state = [scan.scanResult.value, reads, refreshes, delays, cancelled]
      scope.stop()
      return [...state, cancelled]
    } finally {
      scope.stop()
      Object.assign(window, old)
    }
  })
  check('W22-128', result, ['complete', 1, 1, [3000], 0, 1])
}

const record = new WeakMap()
const calls = (event, name) => record.get(event).filter(([method]) => method === name)
export function observe(event, items) {
  record.set(event, items)
}
export function prune(event, c, scopes) {
  const messages = 'W22-092'
  check(
    messages,
    c.outgoing.value.map(({ scope }) => scope),
    [
      { target: 'east', epoch: 'e' },
      { target: 'offline', epoch: 'previous' },
    ],
  )
  const drafts = 'W22-093'
  check(drafts, calls(event, 'drafts'), [
    ['drafts', { east: { epoch: 'e' }, west: { epoch: 'w', preferencesRevision: 0 } }, new Set(['east'])],
  ])
  const preferences = 'W22-094'
  check(preferences, calls(event, 'prefs'), [['prefs', scopes]])
  const usage = 'W22-095'
  check(usage, calls(event, 'usage'), [['usage', scopes]])
}
export function queue(event, east) {
  const id = 'W22-096'
  check(id, record.get(event), [['queuePendingRefresh', east]])
}
export function defer(event, c, due, timer) {
  const id = timer ? 'W22-109' : 'W22-108'
  check(
    id,
    [
      c.probing.value,
      due,
      calls(event, 'refresh'),
      calls(event, 'control'),
      calls(event, 'queuePendingRefresh'),
    ],
    [true, [], [], [], []],
  )
}
export function restored(event, c, due, current) {
  const stale = 'W22-105'
  check(
    stale,
    [c.probing.value, c.commands.control.value, calls(event, 'disconnectPending'), due],
    [false, null, [['disconnectPending', true]], [250]],
  )
  const control = 'W22-106'
  check(control, calls(event, 'control'), current ? [['control', true]] : [])
  const pending = 'W22-107'
  check(pending, calls(event, 'queuePendingRefresh'), [
    ['queuePendingRefresh', { target: 'east', epoch: 'e' }],
  ])
}
export function connected(event, c, old) {
  const reset = 'W22-113'
  check(reset, [calls(event, 'abort'), c.streamIssue.value], [old ? [['abort']] : [], null])
  const assets = 'W22-114'
  check(assets, calls(event, 'checkAssets'), [['checkAssets']])
  const mutes = 'W22-115'
  check(mutes, calls(event, 'refreshMutes'), [['refreshMutes']])
  const body = 'W22-116'
  check(body, calls(event, 'connected'), [['connected']])
}
export function mode(event, c, frame, active) {
  const id = 'W22-111'
  check(
    id,
    [calls(event, 'syncMode'), c.liveActivity.value],
    active ? [[['syncMode', frame.scope, frame.collaboration]], frame.activity] : [[], null],
  )
}
export function quiet(event, intervals) {
  const id = 'W22-121'
  check(id, [[...intervals.values()].map((task) => task.ms), record.get(event)], [[10000], []])
}
export function poll(event, due, quota) {
  const settings = 'W22-122'
  check(settings, calls(event, 'retryMutes'), [['retryMutes']])
  const selected = 'W22-123'
  check(selected, calls(event, 'poll'), [['poll']])
  const scheduled = 'W22-124'
  check(scheduled, [due, calls(event, 'refresh'), calls(event, 'clear')], [[250], [], []])
  const control = 'W22-125'
  check(control, calls(event, 'control'), quota ? [['control']] : [])
  const usage = 'W22-126'
  check(usage, calls(event, 'pullUsage'), quota ? [['pullUsage']] : [])
  const legacy = 'W22-127'
  check(legacy, calls(event, 'pullPrefs'), [['pullPrefs', { target: 'east' }, 0, true]])
}
export function ready(event, events, intervals, timers) {
  const id = 'W22-128'
  check(
    id,
    [[...events.keys()].sort(), intervals.size, timers.size, record.get(event)],
    [['change', 'keydown', 'lost', 'online', 'restored'], 1, 1, []],
  )
}
export function stopped(event, events, intervals, timers) {
  const id = 'W22-128'
  const entries = record.get(event)
  check(
    id,
    [
      events.size,
      intervals.size,
      timers.size,
      entries.map(([name]) => name).sort(),
      calls(event, 'usage'),
      calls(event, 'clear'),
    ],
    [
      0,
      0,
      0,
      [
        'stopViewport',
        'abort',
        'clear',
        'frame',
        'fitViewport',
        'cancelPendingReads',
        'cancelPagination',
        'usage',
        'reset',
        'close',
        'clear',
      ].sort(),
      [['usage', []]],
      [
        ['clear', 2],
        ['clear', 23],
      ],
    ],
  )
}

// A poll must create the next catalog task even with no earlier timer to reuse.
export async function newTask(event, fire, flush, poll, due) {
  await fire()
  flush()
  const before = due()
  poll()
  const id = 'W22-124'
  check(id, [before, due(), calls(event, 'refresh')], [[], [250], []])
}
