import assert from 'node:assert/strict'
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
  globalThis.window = { setTimeout, clearTimeout }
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
