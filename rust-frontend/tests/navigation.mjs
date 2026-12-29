import assert from 'node:assert/strict'
import { getEventListeners } from 'node:events'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { createRenderer, nextTick, reactive, ref } from 'vue'
import { createServer } from 'vite'

const vite = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const load = (name) => vite.ssrLoadModule('/src/features/navigation/' + name + '.ts')
const { usePanelNavigation } = await load('usePanelNavigation')
const { useSessionMenu } = await load('useSessionMenu')

// A mounted Vue scope so mobile watchers, template refs and teardown are real.
const renderer = createRenderer({
  createComment: () => ({}),
  insert() {},
  remove() {},
  parentNode() {},
})
function mount(t, setup) {
  let state
  const app = renderer.createApp({
    setup() {
      state = setup()
      return () => null
    },
  })
  app.mount({})
  t.after(() => app.unmount())
  return state
}

const mouse = { pointerType: 'mouse' }
function panels(t) {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  globalThis.window = Object.assign(new EventTarget(), { setTimeout, clearTimeout })
  const props = reactive({})
  const calls = []
  const requests = []
  const settingsPanel = ref()
  const mobile = ref(false)
  const pinned = ref(false)
  const drawerOpen = ref(false)
  const record = (action) => () => calls.push(action)
  const state = mount(t, () =>
    usePanelNavigation(props, {
      settingsPanel,
      mobile,
      pinned,
      drawerOpen,
      mobileChat: ref(false),
      closeDrawer(restore) {
        drawerOpen.value = false
        calls.push(['close', restore])
      },
      preparePanel() {
        return new Promise((resolve) => requests.push(resolve))
      },
      open: {
        connections: record('connections'),
        users: record('users'),
        tutorial: record('tutorial'),
      },
      closeManagement: record('closeManagement'),
      sessions: record('sessions'),
    }),
  )
  t.after(() => delete globalThis.window)
  return { ...state, calls, requests, props, mobile, pinned, drawerOpen }
}

test('侧栏仅鼠标悬停 150 ms 展开，菜单阻止折叠，移出 220 ms 才关闭', (t) => {
  const { desktopRail: rail, railOpen } = panels(t)
  const tick = (ms) => t.mock.timers.tick(ms)
  rail.enter({ pointerType: 'touch' })
  tick(500)
  assert.equal(railOpen.value, false)
  rail.enter(mouse)
  tick(149)
  assert.equal(railOpen.value, false)
  tick(1)
  assert.equal(railOpen.value, true)
  rail.leave(mouse)
  tick(219)
  assert.equal(railOpen.value, true)
  rail.accountMenuChanged(true)
  tick(300)
  assert.equal(railOpen.value, true)
  rail.accountMenuChanged(false)
  tick(219)
  assert.equal(railOpen.value, true)
  tick(1)
  assert.equal(railOpen.value, false)
})

test('侧栏固定不随移出关闭，移动断点撤销未到时的桌面预览', async (t) => {
  const { desktopRail: rail, mobile, pinned, railOpen, drawerOpen } = panels(t)
  rail.enter(mouse)
  rail.togglePin()
  rail.leave(mouse)
  t.mock.timers.tick(300)
  assert.equal(pinned.value, true)
  assert.equal(railOpen.value, true)
  rail.togglePin()
  rail.enter(mouse)
  mobile.value = true
  await nextTick()
  drawerOpen.value = true
  assert.equal(railOpen.value, true)
  t.mock.timers.tick(300)
  mobile.value = false
  assert.equal(railOpen.value, false)
})

test('管理锁禁止导航，无权限时不发出用户管理意图，回会话时关闭管理层', (t) => {
  const { props, navigate, calls, activePanel } = panels(t)
  props.connectionsLocked = true
  for (const name of ['settings', 'sessions', 'connections', 'users', 'tutorial']) navigate(name)
  assert.deepEqual(calls, [])
  assert.equal(activePanel.value, undefined)
  props.connectionsLocked = false
  navigate('users')
  assert.deepEqual(calls, [['close', false]])
  props.canManageUsers = true
  navigate('users')
  assert.equal(calls.at(-1), 'users')
  props.connectionsOpen = true
  navigate('sessions')
  assert.deepEqual(calls.slice(-3), ['closeManagement', ['close', true], 'sessions'])
})

test('设置关闭又打开时，旧准备完成不能解除新面板的加载状态', async (t) => {
  const { navigate, activePanel, loadingSettings, requests } = panels(t)
  navigate('settings')
  navigate('version')
  assert.equal(activePanel.value, 'version')
  assert.equal(loadingSettings.value, false)
  navigate('settings')
  requests[0]()
  await nextTick()
  assert.equal(activePanel.value, 'settings')
  assert.equal(loadingSettings.value, true)
  requests[1]()
  await nextTick()
  assert.equal(loadingSettings.value, false)
  navigate('settings')
  assert.equal(activePanel.value, undefined)
})

function menu(t) {
  const writes = []
  const props = reactive({
    actions: [{ kind: 'delete', enabled: true }],
    thread: { attached: false },
    canInspect: true,
    progress: true,
    pending: [],
    favorites: ['copyId', 'mute', 'children'],
    order: ['copyId', 'search', 'details', 'mute', 'plan', 'delete'],
    saveMenu(...args) {
      return new Promise((resolve) => writes.push({ args, resolve }))
    },
  })
  return { ...mount(t, () => useSessionMenu(props)), props, writes }
}

test('桌面菜单收为四项，手机列出全部，归档、加载状态和待处理操作限制入口', (t) => {
  const { props, groups, disabled } = menu(t)
  assert.deepEqual(groups.value[0].ids, props.order.slice(0, 4))
  assert.deepEqual(groups.value[1].ids, ['copyId', 'mute'])
  props.mobile = true
  props.thread.attached = true
  assert.deepEqual(groups.value[0].ids, props.order)
  assert.deepEqual(groups.value[1].ids, props.favorites)
  props.archived = true
  props.pending.push('delete')
  assert.deepEqual(groups.value[1].ids, ['copyId', 'children'])
  assert.equal(disabled('delete'), true)
  assert.equal(disabled('copyId'), true)
})

test('保存菜单时保护初始快照，失败保留编辑，重复确认只写一次', async (t) => {
  const { props, writes, edit, save, editing, saving, failed } = menu(t)
  edit(true)
  props.favorites.splice(0, 1)
  const pending = save([])
  await save(['mute'])
  assert.equal(writes.length, 1)
  assert.deepEqual(writes[0].args, ['sessionMenuActions', [], ['copyId', 'mute', 'children']])
  writes[0].resolve(false)
  await pending
  assert.equal(saving.value, false)
  assert.equal(failed.value, true)
  assert.equal(editing.value.key, 'sessionMenuActions')
  const confirmed = save(['mute'])
  writes[1].resolve(true)
  await confirmed
  assert.equal(failed.value, false)
  assert.equal(editing.value, undefined)
})

for (const mode of ['drawer', 'actions', 'refresh']) {
  test('W07-024 作用域短暂失效后不能续接列表手势 · ' + mode, async (t) => {
    const { listGestures } = await load('touchNavigation')
    const scope = ref('same')
    const calls = []
    const record = (id) => () => calls.push(id)
    const { events, distance } = mount(t, () =>
      listGestures(
        () => scope.value,
        record('refresh'),
        record('drawer'),
        () => true,
        record('actions'),
      ),
    )
    globalThis.window = { getSelection: () => null }
    globalThis.innerWidth = 375
    globalThis.Element = class {
      closest(selector) {
        if (selector === '.thread-entry') return { dataset: { sessionKey: 'sample' } }
      }
    }
    t.after(() => {
      delete globalThis.window
      delete globalThis.innerWidth
      delete globalThis.Element
    })
    const target = new Element()
    const event = (x, y, end = false) => {
      const point = { identifier: 8, clientX: x, clientY: y }
      return {
        target,
        currentTarget: { scrollTop: 0 },
        timeStamp: 100,
        touches: end ? [] : [point],
        changedTouches: [point],
      }
    }
    const x = mode === 'drawer' ? 310 : mode === 'actions' ? 30 : 160
    const y = mode === 'refresh' ? 310 : 150
    const start = () => {
      events.touchstart(event(160, 150))
      events.touchmove(event(x, y))
    }
    start()
    scope.value = undefined
    scope.value = 'same'
    assert.equal(distance.value, 0)
    await events.touchend(event(x, y, true))
    assert.deepEqual(calls, [])
    start()
    await events.touchend(event(x, y, true))
    assert.deepEqual(calls, [mode])
    assert.equal(distance.value, 0)
  })
}

test('页面历史只保存当前身份定位所需的字段，拒绝跨设备和工作区回读', async (t) => {
  const { readOpenSession, saveOpenSession } = await vite.ssrLoadModule(
    '/src/shared/browser/openSessionHistory.ts',
  )
  globalThis.history = {
    state: { keep: true },
    replaceState(next) {
      this.state = next
    },
  }
  t.after(() => delete globalThis.history)
  const user = { principalId: 'owner', deviceId: 'device', workspaceId: 'space' }
  const scope = { target: 'first', epoch: 'current', threadId: 'same-id', draft: 'excluded' }
  const layout = { account: 'verified', revision: 4, fullscreen: true, selection: 'excluded' }
  for (const key of Object.keys(user)) {
    saveOpenSession(user, scope, false, layout)
    assert.deepEqual(Object.keys(history.state.codexRcOpenSession), [
      'account',
      'revision',
      'fullscreen',
      'owner',
      'target',
      'epoch',
      'threadId',
      'archived',
    ])
    assert.equal(readOpenSession(user).threadId, scope.threadId)
    assert.equal(readOpenSession({ ...user, [key]: 'other' }), null)
    assert.deepEqual(history.state, { keep: true, codexRcOpenSession: null })
  }
})

test('视口变化合帧，横竖屏切换清除抽屉，工作台退出撤销监听和绘制', async (t) => {
  const { useWorkspaceNavigation } = await load('useWorkspaceNavigation')
  const layout = Object.assign(new EventTarget(), { matches: true })
  const visual = Object.assign(new EventTarget(), {
    scale: 1,
    offsetTop: 24,
    offsetLeft: 0,
    width: 375,
    height: 475,
  })
  globalThis.window = Object.assign(new EventTarget(), {
    innerWidth: 375,
    innerHeight: 812,
    matchMedia: () => layout,
    visualViewport: visual,
  })
  const styles = new Map()
  const classes = new Set()
  globalThis.document = {
    documentElement: {
      style: { setProperty: (k, v) => styles.set(k, v), removeProperty: (k) => styles.delete(k) },
      classList: { toggle: (key, value) => (value ? classes.add(key) : classes.delete(key)) },
    },
  }
  let frames = 0
  const queue = new Map()
  globalThis.requestAnimationFrame = (callback) => {
    queue.set(++frames, callback)
    return frames
  }
  globalThis.cancelAnimationFrame = (id) => queue.delete(id)
  t.after(() => {
    for (const name of ['document', 'window', 'requestAnimationFrame', 'cancelAnimationFrame'])
      delete globalThis[name]
  })
  const calls = []
  const nav = useWorkspaceNavigation({
    restoreFocus: () => calls.push('focus'),
    leavePage: () => calls.push('leave'),
    clearLocator: () => calls.push('clear'),
  })
  const controller = new AbortController()
  nav.observe(controller.signal)
  nav.openDrawer()
  window.dispatchEvent(new Event('resize'))
  visual.dispatchEvent(new Event('scroll'))
  assert.equal(frames, 1)
  queue.get(1)()
  queue.clear()
  assert.equal(styles.get('--app-height'), '475px')
  assert.equal(styles.get('--app-top'), '24px')
  assert.ok(classes.has('rc-keyboard-open'))
  nav.closeDrawer()
  nav.showChat()
  nav.showList()
  assert.deepEqual(calls, ['focus'])
  nav.showChat()
  nav.backToList()
  assert.deepEqual(calls, ['focus', 'leave', 'clear'])
  assert.equal(nav.mobileChat.value, false)
  nav.openDrawer()
  layout.matches = false
  layout.dispatchEvent(new Event('change'))
  assert.equal(nav.drawerOpen.value, false)
  assert.equal(nav.mobile.value, false)
  assert.equal(queue.size, 1)
  controller.abort()
  assert.equal(styles.size, 0)
  assert.equal(classes.size, 0)
  window.dispatchEvent(new Event('resize'))
  layout.dispatchEvent(new Event('change'))
  visual.dispatchEvent(new Event('scroll'))
  assert.equal(queue.size, 0)
})

test('计划预览只显示当前项，直达与菜单进入保留各自返回层级，旧菜单不能接管失败打开', async (t) => {
  const { useTaskNavigation } = await load('useTaskNavigation')
  const current = ref({ target: 'first', epoch: 'a', threadId: 'same' })
  const management = ref(null)
  const managedRow = ref()
  const closeManagement = () => {
    management.value = null
    managedRow.value = undefined
  }
  const canViewPlan = ref(true)
  let valid = true
  const nav = mount(t, () =>
    useTaskNavigation({
      current,
      management,
      managedRow,
      canViewPlan,
      mobile: ref(true),
      mobileChat: ref(true),
      busy: () => false,
      anchor: () => null,
      prefersPlan: () => true,
      sameSelection: (row) => row === current.value,
      openManagement(row) {
        if (valid) {
          management.value = { scope: row }
          managedRow.value = row
        }
      },
      closeManagement,
    }),
  )
  nav.preview(true)
  assert.equal(nav.menuRow.value, current.value)
  assert.equal(management.value, null)
  assert.equal(nav.taskSection.value, undefined)
  nav.preview(false)
  assert.equal(nav.menuRow.value, undefined)
  nav.chatForward()
  assert.equal(nav.taskSection.value, 'plan')
  nav.backFromTask()
  assert.equal(management.value, null)
  canViewPlan.value = false
  nav.chatForward()
  assert.equal(nav.taskSection.value, undefined)
  assert.equal(managedRow.value, current.value)
  canViewPlan.value = true
  nav.taskSection.value = 'plan'
  nav.backFromTask()
  assert.equal(nav.taskSection.value, undefined)
  const previous = management.value
  valid = false
  nav.viewPlan(null)
  assert.equal(nav.taskSection.value, undefined)
  assert.equal(management.value, previous)
  valid = true
  nav.viewPlan(null)
  current.value = { ...current.value, epoch: 'replacement' }
  await nextTick()
  assert.equal(nav.taskSection.value, undefined)
  assert.equal(management.value, null)
})

async function selectionFixture(t, preferencesStore) {
  const { useSessionSelection } = await vite.ssrLoadModule('/src/workspace/useSessionSelection.ts')
  const { useSessionCatalog } = await vite.ssrLoadModule('/src/features/catalog/index.ts')
  const { saveOpenSession } = await vite.ssrLoadModule('/src/shared/browser/openSessionHistory.ts')
  const identity = { principalId: 'owner', workspaceId: 'space', deviceId: 'device' }
  const saved = { target: 'east', epoch: 'prior', threadId: 'shared' }
  const page = { target: 'east', epoch: 'next', rows: [], loadedIds: [], loadedComplete: true }
  globalThis.history = {
    state: { keep: true },
    replaceState(next) {
      this.state = next
    },
  }
  t.after(() => delete globalThis.history)
  saveOpenSession(identity, saved, true, { account: 'account', revision: 7, fullscreen: true })
  const owner = useSessionSelection(identity)
  const archived = ref(owner.pendingSession().archived)
  const preferences = Promise.withResolvers()
  const checks = []
  const gate = Promise.withResolvers()
  const request = new AbortController()
  const reads = [],
    events = [],
    errors = []
  const access = { account: 'account', revision: 7, loaded: true, active: true }
  const projection = useSessionCatalog((target) => target)
  projection.catalog.value = [{ kind: 'ready', page }]
  const selected = ref(null)
  const fullscreen = ref(false)
  const actions = mount(t, () =>
    owner.bindSelection({
      runtime: access,
      source: {
        recovery: { confirmReadConnection: () => checks.push('confirmed') },
        readCatalogPage(ref, query, cursor, signal) {
          reads.push([ref.target, ref.epoch, query, cursor, signal])
          return gate.promise
        },
      },
      reader: {
        selected,
        reset() {
          selected.value = null
        },
        load(scope, kind) {
          events.push([kind, scope.target, scope.epoch, scope.threadId])
          selected.value = scope
        },
      },
      projection,
      prefs: preferencesStore ?? {
        loaded: () => access.loaded,
        accountScope: () => access.account,
        pull(scope, revision) {
          checks.push(['prefs', scope.target, revision])
          return preferences.promise
        },
      },
      archived,
      fullscreen,
      targetRevision: () => access.revision,
      identityCurrent: (signal) => access.active && !signal.aborted,
      denyDirectory: (scope) => checks.push(['forbidden', scope]),
      report: (error) => errors.push(error),
      showChat: () => events.push('chat'),
      showList: () => events.push('list'),
      backToList: () => events.push('back'),
    }),
  )
  return {
    ...owner,
    ...actions,
    page,
    archived,
    preferences,
    checks,
    access,
    events,
    errors,
    gate,
    reads,
    request,
    selected,
    projection,
    fullscreen,
    restore: () => actions.restoreOpenSession(page, request.signal),
    reply: () => gate.resolve({ ...page, rows: [{ id: 'shared' }] }),
  }
}

test('恢复跨代次定位，等待同账号和配置版本，回读归档原始 ID，断线保留新定位', async (t) => {
  const c = await selectionFixture(t)
  c.access.loaded = false
  await c.restore()
  assert.deepEqual(c.reads, [])
  assert.equal(c.pendingSession().epoch, 'prior')
  c.access.loaded = true
  const done = c.restore()
  assert.deepEqual(c.reads, [['east', 'next', { search: 'shared', archived: true }, null, c.request.signal]])
  c.reply()
  await done
  await nextTick()
  assert.deepEqual(c.events, ['chat', ['open', 'east', 'next', 'shared']])
  assert.equal(c.fullscreen.value, true)
  assert.equal(history.state.codexRcOpenSession.fullscreen, true)
  assert.equal(c.pendingSession(), null)
  c.resetForReconnect()
  await nextTick()
  assert.equal(c.pendingSession().epoch, 'next')
  assert.equal(c.events.at(-1), 'list')
  c.dismissOpenSession()
  assert.deepEqual(history.state, { keep: true, codexRcOpenSession: null })
})

for (const [field, value] of [
  ['account', 'other'],
  ['revision', 8],
]) {
  test('代次变化后不恢复失配定位 ' + field, async (t) => {
    const c = await selectionFixture(t)
    c.access[field] = value
    await c.restore()
    assert.deepEqual(
      [c.reads, c.events, c.pendingSession(), history.state.codexRcOpenSession],
      [[], [], null, null],
    )
  })
}
for (const reason of ['dismiss', 'switch', 'abort', 'revoked']) {
  test('丢弃迟到的会话定位回读 ' + reason, async (t) => {
    const c = await selectionFixture(t)
    const done = c.restore()
    assert.equal(c.reads.length, 1)
    if (reason === 'switch') c.open({ target: 'west', epoch: 'same', threadId: 'shared' })
    if (reason === 'dismiss') c.dismissOpenSession()
    if (reason === 'abort') c.request.abort()
    if (reason === 'revoked') c.access.active = false
    const snapshot = structuredClone(history.state)
    c.reply()
    await done
    assert.deepEqual(c.events, reason === 'switch' ? ['chat', ['open', 'west', 'same', 'shared']] : [])
    assert.equal(c.projection.restoredRow.value, null)
    assert.deepEqual(history.state, snapshot)
    assert.equal(c.fullscreen.value, false)
  })
}
for (const status of [403, 404, 503]) {
  test('只在明确失效时丢弃定位，临时错误保留待核对 ' + status, async (t) => {
    const { ApiError } = await vite.ssrLoadModule('/src/shared/requestFailure.ts')
    const c = await selectionFixture(t)
    const done = c.restore()
    c.gate.reject(new ApiError('fixture', status))
    await done
    assert.deepEqual(c.events, [])
    assert.equal(!!c.pendingSession(), status === 503)
    assert.equal(!!history.state.codexRcOpenSession, status === 503)
    assert.deepEqual(
      c.errors.map((error) => error.status),
      status === 503 ? [503] : [],
    )
  })
}

for (const status of [403, 404, 503]) {
  test('先前连接代次的迟到错误不能清除新目录待核对的定位或覆盖当前错误 ' + status, async (t) => {
    const { ApiError } = await vite.ssrLoadModule('/src/shared/requestFailure.ts')
    const c = await selectionFixture(t)
    const done = c.restore()
    const prior = c.pendingSession()
    const historyBefore = structuredClone(history.state)
    const current = c.projection.catalog.value[0]
    c.projection.catalog.value = [{ ...current, page: { ...current.page, epoch: 'newer' } }]
    c.gate.reject(new ApiError('old catalog', status))
    await done
    assert.deepEqual([c.events, c.errors], [[], []])
    assert.equal(c.pendingSession(), prior)
    assert.deepEqual(history.state, historyBefore)
  })
}

async function catalogSelection(t, preferencesStore) {
  const ctx = await selectionFixture(t, preferencesStore)
  const { checks, page, request } = ctx
  const selected = { target: page.target, epoch: page.epoch, threadId: 'shared' }
  const current = ref()
  const releaseNote = ref('')
  const notice = ref(false)
  const valid = ref(true)
  const binding = mount(t, () =>
    ctx.bindCatalog({
      versions: ref({ east: { epoch: page.epoch, preferencesRevision: 4 } }),
      current,
      releaseNote,
      managedRow: ref(selected),
      closeManagement: () => checks.push('close'),
      showToast: (text) => checks.push(['toast', text]),
      consume(target) {
        checks.push(['notice', target])
        return notice.value
      },
      refreshSelected: () => checks.push('refresh'),
    }),
  )
  return {
    ...ctx,
    ...binding,
    current,
    releaseNote,
    notice,
    valid,
    scope: selected,
    ready: (early = null) =>
      binding.onReady(
        page,
        request.signal,
        early,
        () => valid.value,
        (error) => checks.push(['history', error.status]),
      ),
  }
}

test('未加载的定位只在同一目标、代次和会话撤权时清除，迟到的目录结果不能重开', async (t) => {
  const c = await catalogSelection(t)
  const saved = c.pendingSession()
  const loading = c.restore()
  assert.equal(c.reads.length, 1)
  for (const change of [{ target: 'west' }, { epoch: 'other' }, { threadId: 'other' }]) {
    c.clearLocator({ ...saved, ...change })
    assert.equal(c.pendingSession(), saved)
  }
  c.clearLocator(saved)
  assert.equal(c.pendingSession(), null)
  assert.deepEqual(history.state, { keep: true, codexRcOpenSession: null })
  c.reply()
  await loading
  assert.deepEqual(c.events, [])
  assert.equal(c.selected.value, null)
})

test('跨代次的活跃定位先等本目标偏好，同页历史不重复刷新已打开的会话', async (t) => {
  const c = await catalogSelection(t)
  const active = { ...c.page, rows: [{ id: 'shared' }], loadedIds: ['shared'] }
  c.projection.catalog.value = [{ kind: 'ready', page: active }]
  const begun = c.onActive(active, c.request.signal)
  await Promise.resolve()
  assert.deepEqual(c.events, [])
  assert.deepEqual(c.checks, [['prefs', 'east', 4]])
  c.preferences.resolve()
  const key = await begun
  assert.equal(key, JSON.stringify(['east', 'next', 'shared']))
  assert.deepEqual(c.events, ['chat', ['open', 'east', 'next', 'shared']])
  c.current.value = c.projection.currentRow(c.scope)
  await c.ready(key)
  assert.deepEqual(c.checks, [['prefs', 'east', 4], ['prefs', 'east', 4], 'confirmed', ['notice', 'east']])
  assert.deepEqual(c.reads, [])
})
test('通知先于保存的定位生效，其他目标的活跃页不能打开同名会话', async (t) => {
  const c = await catalogSelection(t)
  const other = { ...c.page, target: 'other', loadedIds: ['shared'] }
  assert.equal(await c.onActive(other, c.request.signal), null)
  c.notice.value = true
  await c.ready()
  assert.deepEqual(c.checks, [['prefs', 'other', 0], ['prefs', 'east', 4], 'confirmed', ['notice', 'east']])
  assert.deepEqual([c.events, c.reads], [[], []])
  assert.equal(c.pendingSession().target, 'east')
})
for (const mode of ['switch', 'new-query', 'denied', 'missing', 'temporary']) {
  test('会话离开首页后按原编号回读，只处理仍属于当前选择的结果 ' + mode, async (t) => {
    const { ApiError } = await vite.ssrLoadModule('/src/shared/requestFailure.ts')
    const c = await catalogSelection(t)
    c.dismissOpenSession()
    c.archived.value = false
    c.selected.value = c.scope
    await nextTick()
    c.unloaded(c.scope)
    const done = c.ready()
    assert.deepEqual(c.reads, [
      ['east', 'next', { search: 'shared', archived: false }, null, c.request.signal],
    ])
    if (mode === 'new-query') c.valid.value = false
    if (mode === 'switch') c.selected.value = { ...c.scope, target: 'other' }
    const code = mode === 'temporary' ? 503 : mode === 'missing' ? 404 : 403
    c.gate.reject(new ApiError('synthetic', code))
    await done
    const prefix = [['prefs', 'east', 4], 'confirmed', ['notice', 'east']]
    if (mode === 'denied' || mode === 'missing') prefix.push(['forbidden', c.scope])
    if (mode === 'temporary') prefix.push(['history', 503])
    assert.deepEqual(c.checks, prefix)
    assert.deepEqual(c.events, [])
    assert.equal(c.projection.restoredRow.value, null)
  })
}
for (const unloaded of [false, true]) {
  test('计划释放完成后区分卸载与接入恢复，提醒只出现一次 ' + unloaded, async (t) => {
    const c = await catalogSelection(t)
    c.dismissOpenSession()
    c.archived.value = false
    c.selected.value = c.scope
    c.current.value = { ...c.scope, thread: { attached: true }, loaded: true }
    c.releaseNote.value = 'pending'
    await nextTick()
    c.current.value = { ...c.scope, thread: { attached: !unloaded }, loaded: !unloaded }
    c.releaseNote.value = ''
    await nextTick()
    c.current.value = { ...c.current.value }
    await nextTick()
    assert.deepEqual(
      c.checks,
      unloaded
        ? ['close', ['toast', '原会话已卸载，请点击「恢复会话」。']]
        : [['toast', '会话未卸载，RC 已恢复监控。请在其他终端退出这条会话后重试。']],
    )
    assert.deepEqual([c.reads, c.events], [[], []])
  })
}

for (const page of ['活跃', '历史']) {
  test('已取消的' + page + '页不能用迟到的偏好结果丢弃原定位', async (t) => {
    const c = await catalogSelection(t)
    const remembered = c.pendingSession()
    const before = structuredClone(history.state)
    const pending =
      page === '活跃' ? c.onActive({ ...c.page, loadedIds: ['shared'] }, c.request.signal) : c.ready()
    c.request.abort()
    c.access.account = 'other-account'
    c.preferences.resolve()
    await pending
    assert.equal(c.pendingSession(), remembered)
    assert.deepEqual(history.state, before)
    assert.deepEqual([c.events, c.reads, c.errors], [[], [], []])
    assert.equal(c.selected.value, null)
    await c.restoreOpenSession(c.page, new AbortController().signal)
    assert.equal(c.pendingSession(), null)
    assert.equal(history.state.codexRcOpenSession, null)
    assert.deepEqual([c.events, c.reads, c.errors], [[], [], []])
  })
}

for (const status of [403, 404]) {
  test('W08-034 a current saved-session lookup retires the denied target · ' + status, async (t) => {
    const { ApiError } = await vite.ssrLoadModule('/src/shared/requestFailure.ts')
    const c = await selectionFixture(t)
    const done = c.restore()
    c.gate.reject(new ApiError('directory denied', status))
    await done
    assert.equal(c.pendingSession(), null)
    assert.deepEqual(
      c.checks.map(([action, scope]) => [action, scope.target, scope.epoch, scope.threadId]),
      [['forbidden', 'east', 'next', 'shared']],
    )
    assert.deepEqual(c.errors, [])
  })
}
test('W08-034 a successful empty locator clears only that saved selection', async (t) => {
  const c = await selectionFixture(t)
  const done = c.restore()
  c.gate.resolve({ ...c.page, rows: [] })
  await done
  assert.equal(c.pendingSession(), null)
  assert.deepEqual([c.checks, c.events, c.errors], [[], [], []])
})
for (const sameEpoch of [false, true]) {
  for (const [field, value] of [
    ['account', 'replacement'],
    ['revision', 99],
  ]) {
    test(
      'W08-034 a stale locator rejection cannot withdraw a new binding · ' +
        field +
        ' sameEpoch=' +
        sameEpoch,
      async (t) => {
        const { ApiError } = await vite.ssrLoadModule('/src/shared/requestFailure.ts')
        const c = await selectionFixture(t)
        if (sameEpoch) c.page.epoch = 'prior'
        const locator = c.pendingSession()
        const before = structuredClone(history.state)
        const done = c.restore()
        assert.equal(c.reads.length, 1)
        c.access[field] = value
        c.gate.reject(new ApiError('prior directory', 403))
        await done
        assert.equal(c.pendingSession(), locator)
        assert.deepEqual(history.state, before)
        assert.deepEqual([c.checks, c.events, c.errors], [[], [], []])
      },
    )
  }
}

for (const status of [200, 'empty', 403, 404, 503]) {
  test(
    'W07-075/082/098/099 same-epoch lookup outlives first matching preference read · ' + status,
    async (t) => {
      const { ApiError } = await vite.ssrLoadModule('/src/shared/requestFailure.ts')
      const c = await selectionFixture(t)
      c.page.epoch = 'prior'
      c.access.loaded = false
      c.access.account = null
      const stored = c.pendingSession()
      const done = c.restore()
      assert.equal(c.reads.length, 1)
      c.access.loaded = true
      c.access.account = stored.account
      if (status === 200) c.reply()
      else if (status === 'empty') c.gate.resolve({ ...c.page, rows: [{ id: 'other' }] })
      else c.gate.reject(new ApiError('fixture', status))
      await done
      await nextTick()
      assert.equal(history.state.keep, true)
      assert.equal(c.reads.length, 1)
      assert.equal(c.selected.value?.threadId, status === 200 ? 'shared' : undefined)
      assert.equal(c.fullscreen.value, status === 200)
      assert.deepEqual(
        c.checks.map(([action]) => action),
        [403, 404].includes(status) ? ['forbidden'] : [],
      )
      assert.deepEqual(
        c.errors.map((e) => e.status),
        status === 503 ? [503] : [],
      )
      assert.equal(c.pendingSession(), status === 503 ? stored : null)
      if (status === 200 || status === 503) assert.equal(history.state.codexRcOpenSession.account, 'account')
      else assert.equal(history.state.codexRcOpenSession, null)
    },
  )
}

for (const reason of ['account', 'revision', 'abort', 'closed', 'temporary']) {
  for (const result of [200, 403]) {
    test(
      'W08-034 initial preference transition cannot reinstate stale lookup · ' + reason + ' ' + result,
      async (t) => {
        const { ApiError } = await vite.ssrLoadModule('/src/shared/requestFailure.ts')
        const c = await selectionFixture(t)
        c.page.epoch = 'prior'
        c.access.account = null
        c.access.loaded = reason === 'temporary'
        const lookup = c.restore()
        assert.equal(c.reads.length, 1)
        c.access.loaded = true
        c.access.account = reason === 'account' ? 'different' : 'account'
        if (reason === 'revision') c.access.revision++
        if (reason === 'abort') c.request.abort()
        if (reason === 'closed') c.dismissOpenSession()
        const before = structuredClone(history.state)
        if (result === 200) c.reply()
        else c.gate.reject(new ApiError('stale', result))
        await lookup
        assert.deepEqual(history.state, before)
        assert.deepEqual([c.checks, c.events, c.errors], [[], [], []])
        assert.equal(c.projection.restoredRow.value, null)
      },
    )
  }
}

for (const change of ['verified', 'account', 'revision', 'cancel']) {
  test(
    'W07-077/079/080 history joins active preference verification across epochs · ' + change,
    async (t) => {
      const { useScopedPreferences } = await vite.ssrLoadModule('/src/features/catalog/index.ts')
      const pending = Promise.withResolvers()
      let calls = 0
      const prefs = mount(t, () =>
        useScopedPreferences(
          {
            readPreferences() {
              calls++
              return pending.promise
            },
          },
          () => false,
        ),
      )
      const c = await catalogSelection(t, prefs)
      const before = structuredClone(history.state)
      const active = { ...c.page, rows: [{ id: 'other' }], loadedIds: ['other'] }
      assert.equal(await c.onActive(active, c.request.signal), null)
      const ready = c.ready()
      await new Promise(setImmediate)
      assert.equal(calls, 1)
      assert.deepEqual(c.reads, [])
      if (change === 'revision') c.access.revision++
      if (change === 'cancel') c.request.abort()
      pending.resolve({
        target: c.page.target,
        epoch: c.page.epoch,
        scope: change === 'account' ? 'new' : 'account',
        writable: true,
        temporary: false,
        data: {},
      })
      c.reply()
      await ready
      await nextTick()
      assert.equal(calls, 1)
      assert.equal(c.reads.length, change === 'verified' ? 1 : 0)
      assert.equal(c.selected.value?.threadId, change === 'verified' ? 'shared' : undefined)
      if (change === 'verified') {
        assert.equal(history.state.codexRcOpenSession.epoch, c.page.epoch)
        assert.equal(c.fullscreen.value, true)
      } else if (change === 'cancel') assert.deepEqual(history.state, before)
      else assert.equal(history.state.codexRcOpenSession, null)
    },
  )
}

function railPointer(type, pointerId = 7) {
  const event = Object.assign(new Event(type, { cancelable: true }), {
    pointerType: 'mouse',
    pointerId,
    buttons: type === 'pointerdown' ? 1 : 0,
    button: 0,
    isPrimary: true,
  })
  assert.ok(window.dispatchEvent(event))
}
function noRailListeners(target) {
  for (const type of ['pointerdown', 'pointerup', 'pointercancel', 'pointermove', 'blur'])
    assert.equal(getEventListeners(target, type).length, 0, type)
}

test('W07-004 收起等待本次按压结束，取消和窗口失焦也能释放', (t) => {
  const { desktopRail: rail, railOpen } = panels(t)
  const tick = (ms) => t.mock.timers.tick(ms)
  for (const end of ['pointerup', 'pointercancel', 'pointermove', 'blur']) {
    rail.enter(mouse)
    tick(150)
    rail.leave(mouse)
    tick(219)
    railPointer('pointerdown')
    tick(1)
    assert.equal(railOpen.value, true)
    railPointer('pointerup', 8)
    tick(100)
    assert.equal(railOpen.value, true)
    railPointer(end)
    if (end === 'pointerup') assert.equal(railOpen.value, true, '保留原生点击的目标')
    tick(1)
    assert.equal(railOpen.value, false)
    noRailListeners(window)
  }
})

test('W07-004 短按不延长收起，重新进入、切换断点与卸载清理等待', async (t) => {
  const { desktopRail: rail, railOpen, mobile } = panels(t)
  const tick = (ms) => t.mock.timers.tick(ms)
  rail.enter(mouse)
  tick(150)
  rail.leave(mouse)
  railPointer('pointerdown')
  tick(80)
  railPointer('pointerup')
  tick(139)
  assert.equal(railOpen.value, true)
  tick(1)
  assert.equal(railOpen.value, false)
  noRailListeners(window)
  const hold = () => {
    rail.enter(mouse)
    tick(150)
    rail.leave(mouse)
    railPointer('pointerdown')
    tick(220)
    assert.equal(railOpen.value, true)
  }
  hold()
  rail.enter(mouse)
  railPointer('pointerup')
  tick(220)
  assert.equal(railOpen.value, true)
  noRailListeners(window)
  hold()
  mobile.value = true
  await nextTick()
  noRailListeners(window)
  mobile.value = false
  await nextTick()
  hold()
  const target = window
  t.after(() => noRailListeners(target))
})

test('W07-005 关闭账户菜单的按压仍在继续时不移走目标', (t) => {
  const { desktopRail: rail, railOpen } = panels(t)
  const tick = (ms) => t.mock.timers.tick(ms)
  rail.enter(mouse)
  tick(150)
  rail.accountMenuChanged(true)
  rail.leave(mouse)
  tick(300)
  railPointer('pointerdown')
  // The account menu closes from document capture, after window capture.
  rail.accountMenuChanged(false)
  tick(220)
  assert.equal(railOpen.value, true)
  railPointer('pointerup')
  tick(1)
  assert.equal(railOpen.value, false)
  noRailListeners(window)
})
