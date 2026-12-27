import { test, assert, component } from './harness.mjs'

test('本机外观读取，旧色板、非数字布局、旧勿扰列表、去重及禁用存储', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { loadAppearance, saveAppearance, defaults, matchesSession } = await import('/src/appearance.ts')
    const pair = { target: 'a', threadId: 'x' }
    const read = (data) => {
      localStorage.setItem('case', JSON.stringify(data))
      return loadAppearance('case')
    }
    const old = read({
      theme: 'light',
      popupExceptions: [pair, {}, null, false],
      width: 999,
      chatWidth: 49,
      statusFields: ['git', 'git', 'bad', 'quota'],
      notifications: ['failure', 'complete', 'complete', 'unknown'],
    })
    const scoped = read({
      popupExceptions: [pair],
      autoInteractionPopup: false,
      width: 222,
      chatWidth: 100.1,
    })
    const current = read({
      theme: 'system',
      themePaletteVersion: 2,
      mutedSessions: [],
      popupExceptions: [pair],
      width: 333.99,
      chatWidth: 75.4,
      renderAllMessages: true,
      sessionSort: 'invalid',
      confirmSystemPaste: false,
      syncReading: false,
      terminalPasteEnter: false,
    })
    const invalid = read({
      theme: 'other',
      themePaletteVersion: 2,
      width: '400',
      chatWidth: null,
      statusFields: false,
      mutedSessions: 1,
      notifications: false,
    })
    saveAppearance({ ...defaults(), theme: 'light' }, 'saved')
    const saved = [
      JSON.parse(localStorage.getItem('saved')).themePaletteVersion,
      loadAppearance('saved').theme,
    ]
    localStorage.setItem('saved', '}')
    const corrupt = loadAppearance('saved')
    Storage.prototype.getItem = Storage.prototype.setItem = () => {
      throw Error('unavailable')
    }
    saveAppearance(old)
    return {
      old,
      scoped,
      current,
      invalid,
      saved,
      corrupt,
      fallback: loadAppearance(),
      base: defaults(),
      matching: [pair, { ...pair, target: 'b' }, { ...pair, threadId: 'other' }].map(matchesSession(pair)),
    }
  })
  // CHECK sys-defaults
  assert.deepEqual(
    [
      result.base.theme,
      result.base.width,
      result.base.chatWidth,
      result.base.statusFields.length,
      result.base.sessionSort,
    ],
    ['dark', 348, 90, 9, 'recent'],
  )
  const { old, scoped, current } = result
  // CHECK sys-old
  assert.deepEqual(
    [old.theme, old.width, old.chatWidth, old.statusFields, old.notifications, old.mutedSessions],
    ['dark', 480, 50, ['git', 'quota'], ['complete', 'failure'], [{ target: 'a', threadId: 'x' }]],
  )
  assert.deepEqual([scoped.width, scoped.chatWidth, scoped.mutedSessions], [240, 100, []])
  // CHECK sys-layout
  assert.deepEqual(
    [
      current.theme,
      current.width,
      current.chatWidth,
      current.renderAllMessages,
      current.sessionSort,
      current.confirmSystemPaste,
      current.syncReading,
      current.terminalPasteEnter,
      current.mutedSessions,
    ],
    ['system', 334, 75, true, 'recent', false, false, false, []],
  )
  assert.deepEqual(result.matching, [true, false, false])
  // CHECK sys-store
  assert.deepEqual(result.saved, [2, 'light'])
  for (const k of ['invalid', 'corrupt', 'fallback']) {
    // CHECK sys-restore
    assert.deepEqual(result[k], result.base)
  }
})

test('首屏必须有设备和合法偏好，退出后重置，历史与浏览器配色彼此独立', async (t) => {
  const p = await component(t, { colorScheme: 'light' })
  const view = await p.evaluate(async () => {
    const {
      bootstrapDocumentTheme: boot,
      applyDocumentTheme: apply,
      resetDocumentTheme: reset,
      rememberDocumentTheme: remember,
    } = await import('/src/documentTheme.ts')
    const root = document.documentElement
    const meta = (name) => {
      const m = document.createElement('meta')
      m.name = name
      document.head.append(m)
      return m
    }
    const color = meta('theme-color'),
      mode = meta('color-scheme')
    root.style.setProperty('--browser-chrome', '#ff99cc')
    let n = 0
    const replace = history.replaceState.bind(history)
    history.replaceState = (...args) => {
      n++
      return replace(...args)
    }
    replace({ other: 1 }, '')
    apply('dark')
    remember('system')
    remember('system')
    boot()
    const anon = [n, root.dataset.theme]
    replace({ ...history.state, rcDevice: 'test', codexRcThemePreference: 'unknown' }, '')
    boot()
    const invalid = root.dataset.theme
    remember('system')
    boot()
    const valid = [root.dataset.theme, color.content, mode.content]
    reset()
    const cleared = [history.state, root.dataset.theme]
    history.replaceState = () => {
      throw Error('disabled')
    }
    remember('light')
    apply('light')
    Object.defineProperty(history, 'state', {
      get() {
        throw Error('disabled')
      },
    })
    boot()
    return { anon, invalid, valid, cleared, restricted: root.dataset.theme }
  })
  // CHECK sys-first-theme
  assert.deepEqual(
    [view.anon, view.invalid, view.valid],
    [[1, 'dark'], 'dark', ['light', '#ff99cc', 'light']],
  )
  // CHECK sys-reset
  assert.deepEqual(view.cleared, [{ other: 1, rcDevice: 'test' }, 'dark'])
  // CHECK sys-restricted
  assert.equal(view.restricted, 'light')
})

async function store(t) {
  const p = await component(t)
  await p.evaluate(async () => {
    const { useWorkspaceAppearance } = await import('/src/workspace/appearanceStore.ts')
    const { appearanceKeys } = await import('/src/browserStorage.ts')
    const api = await import('/src/api.ts')
    api.bindSessionDevice('fixture')
    api.bindMutationReadiness(() => true)
    const a = { target: 'a', threadId: '1' },
      b = { target: 'b', threadId: '1' }
    window.records = []
    window.waitReady = async () => {
      for (let n = 0; n < 1000; n++) {
        if (window.resume) return
        await new Promise((r) => setTimeout(r, 1))
      }
      throw Error('deferred response was never requested')
    }
    window.queue = []
    window.reply = (revision, settings = null) => queue.push(() => Response.json({ revision, settings }))
    window.error = (status) =>
      queue.push(() =>
        Response.json(
          { detail: 'fixture' },
          { status, headers: status === 429 ? { 'Retry-After': '10' } : {} },
        ),
      )
    window.hold = () =>
      queue.push(
        () =>
          new Promise(
            (resolve) =>
              (window.resume = (revision, settings = null) => resolve(Response.json({ revision, settings }))),
          ),
      )
    const native = window.fetch
    window.fetch = async (path, options) => {
      if (path !== '/api/v2/appearance') return native(path, options)
      records.push([options.method, options.body && JSON.parse(options.body)])
      return queue.shift()?.() ?? Response.json({ detail: 'unexpected' }, { status: 403 })
    }
    window.read = () => [
      records.length,
      state.loaded.value,
      state.readingRevision() ?? null,
      state.syncError.value,
      state.canNotify(a),
      state.canNotify(b),
      state.isMuted(a),
      state.isMuted(b),
    ]
    window.start = (principalId = 'first', workspaceId = 'one', deviceId = 'first') => {
      window.settingsApp?.unmount()
      const identity = { principalId, workspaceId, deviceId }
      window.keys = appearanceKeys(identity)
      window.settingsApp = Vue.createApp({
        setup() {
          window.state = useWorkspaceAppearance(
            identity,
            () => window.editing,
            () => (s) => s.target === 'a',
          )
          return () => null
        },
      })
      settingsApp.mount('#app')
      return state.preparePanel()
    }
  })
  return p
}

test('旧布局只由首个身份认领，账号与空间隔离，更换设备不强制丢弃', async (t) => {
  const p = await store(t)
  const v = await p.evaluate(async () => {
    localStorage.setItem('codex-rc.appearance.v1', JSON.stringify({ width: 370, chatWidth: 88 }))
    reply(0)
    await start()
    const current = () => [state.appearance.value.width, state.appearance.value.chatWidth]
    const a = current(),
      claimed = localStorage.getItem(keys.claimedKey)
    reply(0)
    await start('second')
    const b = current()
    reply(0)
    await start('first', 'two')
    const c = current()
    reply(0)
    await start('first', 'one', 'other')
    const d = current()
    state.clearDevice()
    const zero = [current(), localStorage.getItem(keys.key)]
    reply(4, { chatWidth: 69, theme: 'system' })
    await start()
    state.appearance.value.width = 410
    const cached = JSON.parse(localStorage.getItem(keys.key))
    state.clearDevice()
    const revised = [current(), localStorage.getItem(keys.key), state.appearance.value.theme]
    Storage.prototype.getItem =
      Storage.prototype.setItem =
      Storage.prototype.removeItem =
        () => {
          throw Error('blocked')
        }
    reply(0)
    await start()
    state.clearDevice()
    return { a, b, c, d, claimed, zero, revised, blocked: current(), cached: cached.width }
  })
  // CHECK sys-claim
  assert.deepEqual([v.a, v.b, v.c, v.d, v.claimed], [[370, 88], [348, 90], [348, 90], [370, 88], '1'])
  // CHECK sys-clear
  assert.deepEqual(
    [v.zero, v.revised, v.blocked, v.cached],
    [[[348, 90], null], [[348, 69], null, 'system'], [348, 90], 410],
  )
})

test('勿扰修订中途变化只合并重读一次，旧值、首次失败和卸载后均有限制', async (t) => {
  const p = await store(t)
  const v = await p.evaluate(async () => {
    error(403)
    await start()
    const first = read()
    hold()
    const pending = state.refreshMutes(2)
    await waitReady()
    const pending2 = state.refreshMutes(3)
    const pending3 = state.refreshMutes(4)
    const before = read()
    reply(4, { mutedSessions: [{ target: 'a', threadId: '1' }] })
    resume(2)
    await Promise.all([pending, pending2, pending3])
    const after = read()
    await state.refreshMutes(4)
    await state.refreshMutes(1)
    const stale = read()
    settingsApp.unmount()
    dispatchEvent(new Event('focus'))
    await state.refreshMutes(5)
    const saved = await state.savePersonal({ theme: 'light' })
    return { first, before, after, stale, end: read(), saved }
  })
  // CHECK sys-first-failed
  assert.deepEqual(v.first, [1, true, null, '个人设置同步失败，正在沿用本机设置。', true, true, false, false])
  // CHECK sys-merge
  assert.deepEqual(v.before, [2, true, null, v.first[3], true, false, false, false])
  assert.deepEqual(v.after, [3, true, 4, '', false, true, true, false])
  assert.deepEqual(v.stale, v.after)
  // CHECK sys-disposed
  assert.deepEqual([v.end[0], v.end[2], v.saved], [3, null, false])
})

test('限流时推迟新提醒，到期才补读，版本落后时拒绝保存，旧面板不得覆盖', async (t) => {
  const p = await store(t)
  const v = await p.evaluate(async () => {
    let now = 20000
    performance.now = () => now
    reply(1)
    await start()
    error(429)
    await state.refreshMutes(3)
    const waiting = read()
    state.retryMutes()
    await state.refreshMutes(4)
    const held = read()
    now += 10010
    reply(3)
    state.retryMutes()
    await new Promise((r) => setTimeout(r, 15))
    const stale = read()
    const blocked = await state.savePersonal({ theme: 'light' })
    reply(4)
    state.retryMutes()
    await new Promise((r) => setTimeout(r, 15))
    const fresh = read()
    const panel = await state.savePanel(state.appearance.value)
    return { waiting, held, stale, blocked, fresh, panel, end: read() }
  })
  // CHECK sys-notify-check
  assert.deepEqual(v.waiting, [
    2,
    true,
    null,
    '正在重新核对勿扰设置，暂缓新提醒。',
    true,
    false,
    false,
    false,
  ])
  assert.deepEqual(v.held, v.waiting)
  // CHECK sys-mute-retry
  assert.deepEqual(
    [v.stale[0], v.stale[3], v.fresh],
    [3, v.waiting[3], [4, true, 4, '', true, true, false, false]],
  )
  // CHECK sys-rev-block
  assert.deepEqual(
    [v.blocked, v.panel, v.end[0], v.end[3]],
    [false, false, 4, '其他设备已修改设置，请重新打开设置。'],
  )
})

test('前台和焦点刷新受编辑状态约束，保存期间打开设置等确认后再读', async (t) => {
  const p = await store(t)
  const v = await p.evaluate(async () => {
    reply(1)
    await start()
    let hidden = true
    Object.defineProperty(document, 'hidden', { get: () => hidden })
    const visible = () => document.dispatchEvent(new Event('visibilitychange'))
    visible()
    hidden = false
    window.editing = true
    dispatchEvent(new Event('focus'))
    const ignored = records.length
    window.editing = false
    reply(2)
    visible()
    await state.preparePanel()
    reply(3)
    dispatchEvent(new Event('focus'))
    await state.preparePanel()
    const latest = read()
    hold()
    const save = state.savePersonal((view) => ({ theme: 'light', chatWidth: view.chatWidth - 5 }))
    const duplicate = await state.savePersonal({ theme: 'dark' })
    await waitReady()
    const prepared = state.preparePanel()
    const mutes = state.refreshMutes(4)
    const saving = [records.length, state.saving.value]
    reply(4, { theme: 'light', chatWidth: 85 })
    resume(4, { theme: 'light', chatWidth: 85 })
    await Promise.all([prepared, mutes])
    return { ignored, latest, saving, duplicate, ok: await save, records, end: read() }
  })
  // CHECK sys-foreground
  assert.deepEqual([v.ignored, v.latest[0], v.latest[2]], [1, 3, 3])
  // CHECK sys-queue
  assert.deepEqual(
    [v.saving, v.duplicate, v.ok, v.records.map((x) => x[0]), v.end[2]],
    [[4, true], false, true, ['GET', 'GET', 'GET', 'PUT', 'GET'], 4],
  )
  assert.deepEqual([v.records[3][1].revision, v.records[3][1].settings.chatWidth], [3, 85])
})
