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
