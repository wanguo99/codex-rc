import { test, assert, button, field, active, component, mount } from './harness.mjs'
import { workbench, phone, tick, swipe, gone } from './workbench.mjs'

const desk = { holdVersions: () => true }
const handheld = { ...desk, ...phone }
const mode = (p) => field(p, '筛选类型')
const value = (p) => field(p, '筛选值')
const sort = (p) => field(p, '会话排序')
const input = (p) => p.getByRole('textbox', { name: '搜索会话', exact: true })
const count = (p, n) => p.waitForFunction((n) => document.querySelectorAll('.thread-row').length === n, n)
const titles = (p) => p.locator('.thread-row .session-title-text').allTextContents()
const next = (p) => button(p, /加载更多会话/)
const group = (entry) => entry.locator('.row-quick-actions')
const more = (entry) => entry.locator('.row-more')
const row = (entry) => entry.locator('.thread-row')
const patch = (p) =>
  p.waitForResponse((r) => r.request().method() === 'PATCH' && r.url().endsWith('/preferences'))
const same = (p) =>
  p.waitForResponse((r) => r.request().method() === 'PUT' && r.url().endsWith('/appearance'))
const search = (p, term) =>
  p.waitForRequest(
    (r) => r.url().includes('/east/threads?') && new URL(r.url()).searchParams.get('search') === term,
  )

test('changing the filter dimension clears the previous value but all statuses keeps search and order', () =>
  workbench(
    async ({ page: p }) => {
      await next(p).waitFor()
      const controls = () => Promise.all([mode(p).inputValue(), value(p).inputValue()])
      // CHECK proof-early-organize-default
      assert.deepEqual(await controls(), ['device', ''])
      await value(p).selectOption('west')
      assert.deepEqual(await titles(p), ['项目 B'])
      await mode(p).selectOption('status')
      await count(p, 3)
      // CHECK proof-early-organize-status
      assert.deepEqual(await controls(), ['status', 'all'])
      await value(p).selectOption('error')
      assert.deepEqual(await titles(p), ['项目 B'])
      await mode(p).selectOption('device')
      await count(p, 3)
      // CHECK proof-early-organize-device
      assert.deepEqual(await controls(), ['device', ''])
      await mode(p).selectOption('status')
      await value(p).selectOption('loaded')
      await sort(p).selectOption('title-desc')
      await button(p, '搜索会话').click()
      await input(p).fill('辅助')
      await Promise.all([search(p, '辅助'), input(p).press('Enter')])
      await count(p, 1)
      await value(p).selectOption('all')
      // CHECK proof-early-organize-all
      assert.deepEqual(
        [await input(p).inputValue(), await sort(p).inputValue(), await titles(p)],
        ['辅助', 'title-desc', ['辅助项目']],
      )
    },
    desk,
    (ctx) => {
      ctx.b.status = 'unknown'
    },
  ))

for (const mobile of [false, true]) {
  const choice = mobile ? handheld : desk
  const activate = (el) => (mobile ? el.tap() : el.click())
  const layout = mobile ? 'mobile' : 'desktop'
  test(
    layout + ' waits 300 ms from the last edit, submits immediately on Enter and restores the previous scope',
    () =>
      workbench(async ({ page: p }) => {
        await next(p).waitFor()
        await mode(p).selectOption('status')
        const q = input(p)
        if (!mobile) {
          await button(p, '搜索会话').click()
          await active(q)
          assert.equal(await button(p, '关闭会话搜索').getAttribute('aria-expanded'), 'true')
        }
        const seen = []
        p.on('request', (r) => {
          if (r.url().includes('/east/threads?')) seen.push(new URL(r.url()).searchParams.get('search'))
        })
        await p.clock.install()
        await p.clock.pauseAt(new Date(Date.now() + 1200))
        await q.fill('旧输入')
        await p.clock.runFor(216)
        await q.fill('   辅助   ')
        await p.clock.runFor(299)
        assert.deepEqual(seen, [])
        assert.equal(await p.locator('.thread-row').count(), 3)
        await p.clock.runFor(1)
        assert.equal(await p.locator('.thread-row').count(), 0)
        await p.clock.runFor(249)
        assert.deepEqual(seen, [])
        await Promise.all([search(p, '辅助'), p.clock.runFor(1)])
        await count(p, 1)
        // CHECK proof-early-organize-debounce
        assert.deepEqual(seen.filter(Boolean), ['辅助'])
        await q.fill('   项目   ')
        await q.press('Enter')
        assert.equal(await p.locator('.thread-row').count(), 0)
        await Promise.all([search(p, '项目'), p.clock.runFor(250)])
        await p.clock.runFor(320)
        // CHECK proof-early-organize-enter
        assert.deepEqual(seen.filter(Boolean), ['辅助', '项目'])
        await p.clock.resume()
        await count(p, 3)
        await Promise.all([
          p.waitForRequest('**/targets/east/active-threads'),
          activate(p.getByTitle('清空搜索', { exact: true })),
        ])
        await next(p).waitFor()
        // CHECK proof-early-organize-clear
        assert.deepEqual([await mode(p).inputValue(), await q.inputValue()], ['status', ''])
        await q.fill('辅助')
        await q.press('Enter')
        await count(p, 1)
        await Promise.all([p.waitForRequest('**/targets/east/active-threads'), q.press('Escape')])
        await count(p, 3)
        if (mobile) {
          // CHECK proof-early-organize-escape-phone
          assert.ok((await q.isVisible()) && (await q.inputValue()) === '')
        } else {
          // CHECK proof-early-organize-escape-desk
          await active(button(p, '搜索会话'))
          await button(p, '搜索会话').click()
          await q.fill('辅助')
          await q.press('Enter')
          await count(p, 1)
          await Promise.all([
            p.waitForRequest('**/targets/east/active-threads'),
            button(p, '关闭会话搜索').click(),
          ])
          await count(p, 3)
          // CHECK proof-early-organize-close
          await active(button(p, '搜索会话'))
          assert.equal(await q.count(), 0)
        }
      }, choice),
  )

  test(
    layout + ' history search displays progress, counts distinct threads and resumes only the missing page',
    () =>
      workbench(
        async ({ page: p }) => {
          const started = Promise.withResolvers(),
            gate = Promise.withResolvers(),
            seen = []
          await p.route('**/threads/*/history-search', async (r) => {
            const q = r.request().postDataJSON(),
              id = new URL(r.request().url()).pathname.split('/').slice(-4, -1).join('/')
            seen.push([id, q.cursor, q.keywords, q.query])
            if (seen.length === 1) {
              started.resolve()
              await gate.promise
            }
            const matches = q.cursor ? [{ excerpt: '首次匹配' }, { excerpt: '第二个匹配' }] : []
            await r.fulfill({
              json: {
                scanned: 1,
                matches,
                partialCount: seen.length === 2 ? 1 : 0,
                nextCursor: seen.length === 1 ? 'more' : q.cursor ? 'ignore' : null,
              },
            })
          })
          if (!mobile) await button(p, '搜索会话').click()
          await input(p).fill('关键词')
          await input(p).press('Enter')
          await p.getByText('没有匹配的会话', { exact: true }).waitFor()
          try {
            await Promise.all([started.promise, activate(button(p, '搜索历史消息'))])
            // CHECK proof-early-organize-scanning
            await p.getByText('正在搜索历史消息…', { exact: true }).waitFor()
          } finally {
            gate.resolve()
          }
          await p.getByText('已查 6 个会话 · 部分内容未能检查', { exact: true }).waitFor()
          // CHECK proof-early-organize-scan
          assert.equal(new Set(seen.map((x) => x[0])).size, 6)
          await activate(button(p, '继续搜索'))
          await p.getByText('消息：首次匹配', { exact: true }).waitFor()
          await p.getByText('已查 8 个会话 · 部分内容未能检查', { exact: true }).waitFor()
          // CHECK proof-early-organize-next
          assert.deepEqual(seen.at(-1), [seen[0][0], 'more', true, '关键词'])
          assert.ok(seen.length === 9 && new Set(seen.map((x) => x[0])).size === 8)
          assert.equal(await button(p, '继续搜索').count(), 0)
          assert.equal(await p.getByText('消息：第二个匹配').count(), 0)
        },
        choice,
        (ctx) => {
          for (let i = 0; i < 5; i++)
            ctx.created.push({ target: 'west', thread: ctx.row('created-' + i, '集成' + i) })
        },
        { expectedRows: 8 },
      ),
  )

  test(
    layout + ' quick panel tracks its own button and is dismissed by a second activation or the same row',
    () =>
      workbench(async ({ page: p, sessionRow }) => {
        const target = sessionRow('项目 A')
        await activate(more(target))
        await group(target).waitFor()
        // CHECK proof-early-organize-open
        assert.equal(await more(target).getAttribute('aria-controls'), await group(target).getAttribute('id'))
        assert.equal(await more(target).getAttribute('aria-expanded'), 'true')
        await activate(more(target))
        await gone(group(target))
        // CHECK proof-early-organize-fold
        assert.equal(await more(target).getAttribute('aria-controls'), null)
        assert.equal(await more(target).getAttribute('aria-expanded'), 'false')
        await activate(more(target))
        await activate(row(target))
        await gone(group(target))
        // CHECK proof-early-organize-same
        assert.equal(await row(target).getAttribute('aria-current'), null)
        assert.equal(await p.locator('.workspace.mobile-chat').count(), 0)
        if (!mobile) {
          for (const pin of [true, false]) {
            await more(target).click()
            await Promise.all([patch(p), button(group(target), pin ? '置顶' : '取消置顶').click()])
            await gone(group(target))
            // CHECK proof-early-organize-pin-focus
            assert.equal(await p.evaluate(() => document.activeElement === document.body), true)
            assert.equal(await row(target).getAttribute('title'), pin ? '已置顶' : null)
            if (pin) assert.match(await row(target).getAttribute('aria-description'), /已置顶/)
          }
        }
      }, choice),
  )
}

test('mobile menu switches use a real tap and leave the other target with the same id alone', () =>
  workbench(async ({ page: p, sessionRow, preferences, menu, input: text }) => {
    await row(sessionRow('项目 A')).tap()
    await text.waitFor()
    const open = () => button(p, '当前会话更多操作').tap()
    await open()
    const toggle = menu.getByRole('switch', { name: '会话勿扰' })
    for (const selected of [true, false]) {
      const [result] = await Promise.all([same(p), toggle.tap()])
      await tick(p)
      // CHECK proof-early-organize-mute-menu
      assert.equal(await toggle.isChecked(), selected)
      assert.deepEqual(
        result.request().postDataJSON().settings.mutedSessions,
        selected ? [{ target: 'east', threadId: 'shared' }] : [],
      )
    }
    for (const selected of [true, false]) {
      if (!selected) await open()
      await Promise.all([patch(p), button(menu, selected ? '置顶会话' : '取消置顶').tap()])
      await gone(menu)
      // CHECK proof-early-organize-pin-menu
      assert.deepEqual(preferences.east.data.pins, selected ? ['shared'] : [])
      assert.deepEqual(preferences.west.data.pins, [])
      await text.waitFor()
    }
  }, handheld))

test('a row kept mounted receives focus after pin, unpin and mute', async (t) => {
  const p = await component(t)
  await mount(
    p,
    'SessionRow.vue',
    {
      thread: { title: '示例', id: 'a' },
      attention: false,
      initials: '示例',
      device: 'east',
      statusText: '空闲',
      statusTone: 'idle',
      pinned: false,
      selected: false,
      unread: false,
      reorderable: false,
      dragging: false,
      muted: false,
      quickActions: { open: true, pin: { disabled: false } },
    },
    ['actionsChange', 'pin', 'mute'],
  )
  const entry = p.locator('.thread-entry')
  await button(entry, '置顶').click()
  // CHECK proof-early-organize-pin-kept
  await active(more(entry))
  await p.evaluate(() => (window.props.pinned = true))
  await button(entry, '取消置顶').click()
  await active(more(entry))
  await button(entry, '勿扰').click()
  await active(more(entry))
  assert.deepEqual(await p.evaluate(() => window.calls.map((group) => group[0])), [
    'actionsChange',
    'pin',
    'actionsChange',
    'pin',
    'actionsChange',
    'mute',
  ])
})

test('row swipe respects 22 percent, screen edge, time, vertical slope and batch mode', () =>
  workbench(async ({ page: p, sessionRow }) => {
    const entry = sessionRow('项目 A'),
      target = row(entry)
    for (const [x, dx, dy, ms] of [
      [200, -85, 0, 140],
      [200, -86, 59, 140],
      [200, -100, 0, 700],
      [23, -100, 0, 140],
    ]) {
      await swipe(target, x, dx, dy, 'touchend', ms)
      assert.equal(await more(entry).getAttribute('aria-expanded'), 'false')
    }
    await swipe(target, 200, -86)
    // CHECK proof-early-organize-swipe
    assert.equal(await more(entry).getAttribute('aria-expanded'), 'true')
    await swipe(target, 85, 86)
    assert.equal(await more(entry).getAttribute('aria-expanded'), 'false')
    assert.equal(await p.locator('.rail-drawer').count(), 0)
    await button(p, '批量管理').tap()
    await swipe(target, 200, -102)
    await button(p, '关闭批量管理').tap()
    // CHECK proof-early-organize-swipe-batch
    assert.equal(await more(entry).getAttribute('aria-expanded'), 'false')
  }, handheld))

test('history snippets dropped from the current directory cannot return on a stale response or after disposal', async (t) => {
  const p = await component(t)
  const proof = await p.evaluate(async () => {
    const { useSessionSearch } = await import('/src/workspace/sessionSearch.ts')
    const owner = Vue.effectScope()
    const row = (id) => ({
      target: 'east',
      epoch: 'one',
      label: 'east',
      threadId: id,
      thread: { title: '样例', cwd: '测试' },
    })
    const a = row('a'),
      b = row('b'),
      rows = Vue.ref([a, b])
    const requests = []
    const session = owner.run(() =>
      useSessionSearch(rows, Vue.ref('片段'), Vue.ref(false), {
        read: (row, query, signal) => new Promise((resolve) => requests.push({ row, signal, resolve })),
        current: () => true,
        expired: () => {},
        forbidden: () => {},
      }),
    )
    const response = { matches: [{ excerpt: '片段' }] }
    const first = session.scan()
    requests[0].resolve(response)
    await Vue.nextTick()
    const loaded = session.results.value.map((r) => r.threadId)
    rows.value = []
    await Vue.nextTick()
    requests[1].resolve(response)
    await first
    const dropped = session.scans.size
    rows.value = [b]
    const second = session.scan()
    owner.stop()
    const cancelled = requests[2].signal.aborted
    requests[2].resolve(response)
    await second
    return { loaded, dropped, cancelled, busy: session.busy.value, after: session.scans.size }
  })
  // CHECK proof-early-organize-dropped
  assert.deepEqual(proof.loaded, ['a'])
  assert.equal(proof.dropped, 0)
  // CHECK proof-early-organize-disposed
  assert.ok(proof.cancelled && !proof.busy && proof.after === 0)
})

test('pointer capture, 7 px movement, a 350 ms stationary press and generated click suppression', async (t) => {
  const p = await component(t)
  await p.clock.install()
  await p.clock.pauseAt(new Date(Date.now() + 1500))
  await p.evaluate(async () => {
    const { rowDrag } = await import('/src/rowDrag.ts')
    const list = document.createElement('div')
    const entry = document.createElement('div')
    entry.className = 'thread-entry'
    const row = document.createElement('button')
    row.textContent = '示例'
    row.className = 'thread-row'
    list.append(entry)
    entry.append(row)
    document.body.append(list)
    const events = []
    window.probe = { events }
    const fire = (type, props = {}) =>
      row.dispatchEvent(
        new PointerEvent(type, {
          pointerId: 5,
          isPrimary: true,
          pointerType: 'touch',
          clientX: 10,
          clientY: 10,
          button: 0,
          bubbles: true,
          cancelable: true,
          ...props,
        }),
      )
    window.probe.fire = fire
    row.setPointerCapture = (id) => events.push('capture ' + id)
    row.hasPointerCapture = (id) => id === 5
    row.addEventListener('pointerdown', (ev) =>
      rowDrag(
        ev,
        (e) => events.push('start ' + e.pointerType),
        (e) => events.push('move ' + e.clientX),
        (e, cancel) => events.push(cancel ? 'cancel' : 'end'),
      ),
    )
    row.addEventListener('click', (e) => events.push('click ' + e.detail))
    fire('pointerdown', { isPrimary: false })
    fire('pointerdown', { button: 1 })
    fire('pointerdown', { pointerType: 'mouse' })
    fire('pointermove', { clientX: 16, pointerType: 'mouse' })
  })
  const fire = (type, args = {}) =>
    p.evaluate(([type, params]) => window.probe.fire(type, params), [type, args])
  const read = () => p.evaluate(() => window.probe.events)
  const ghost = p.locator('.drag-preview')
  assert.deepEqual(await read(), ['capture 5'])
  assert.equal(await ghost.count(), 0)
  await fire('pointermove', { clientX: 17, pointerType: 'mouse' })
  // CHECK proof-early-organize-seven
  assert.deepEqual(await read(), ['capture 5', 'start mouse', 'move 17'])
  assert.equal(await ghost.count(), 1)
  await fire('pointerup')
  assert.equal(await ghost.count(), 0)
  // CHECK proof-early-organize-click
  assert.equal(await fire('click', { detail: 1 }), false)
  assert.deepEqual(await read(), ['capture 5', 'start mouse', 'move 17', 'end'])
  await fire('pointerdown')
  assert.equal(await fire('contextmenu'), false)
  await p.clock.runFor(349)
  assert.equal(await ghost.count(), 0)
  assert.equal(await fire('touchmove'), true)
  await p.clock.runFor(1)
  // CHECK proof-early-organize-hold
  assert.equal(await ghost.count(), 1)
  assert.equal(await fire('touchmove'), false)
  await fire('pointercancel')
  assert.equal(await fire('contextmenu'), true)
  // CHECK proof-early-organize-key-click
  assert.equal(await fire('click', { detail: 0 }), true)
  assert.equal((await read()).at(-1), 'click 0')
  await fire('pointerdown')
  await fire('pointermove', { clientY: 17 })
  await p.clock.runFor(350)
  // CHECK proof-early-organize-early-move
  assert.equal(await ghost.count(), 0)
  assert.equal(await fire('click', { detail: 1 }), false)
  await fire('pointerdown')
  await fire('pointermove', { clientY: 17 })
  await fire('pointerdown')
  await fire('pointerup')
  // CHECK proof-early-organize-next-click
  assert.equal(await fire('click', { detail: 1 }), true)
  assert.equal((await read()).at(-1), 'click 1')
})

test('drag movement scrolls strictly inside 24 pixels, preserves hidden order and respects a later sort choice', async (t) => {
  const p = await component(t)
  const proof = await p.evaluate(async () => {
    const { useSessionReorder } = await import('/src/workspace/sessionReorderStore.ts')
    const { rowKey } = await import('/src/workspace/sessionCatalogStore.ts')
    const a = { target: 'east', epoch: 'one', threadId: 'a' },
      b = { ...a, threadId: 'b' }
    const data = { manualOrder: ['old1', 'a', 'old2', 'b', 'old3'] }
    const changes = [],
      sort = Vue.ref('recent')
    const scope = Vue.effectScope()
    const saved = Promise.withResolvers()
    const store = scope.run(() =>
      useSessionReorder({
        batchMode: Vue.ref(false),
        archived: Vue.ref(false),
        sort,
        reorderPeers: Vue.ref(new Map([[rowKey(a), [a, b]]])),
        list: Vue.ref({
          scrollBy: (x, y) => changes.push(y),
          getBoundingClientRect: () => ({ top: 20, bottom: 280 }),
        }),
        currentRow: () => a,
        resetOn: [],
        prefs: { editable: () => true, busy: Vue.ref({}), temporary: () => false },
        changePreference: (_, apply) => {
          apply(data)
          return saved.promise
        },
        showToast: () => {},
      }),
    )
    const point = { pointerId: 5, isPrimary: true }
    const slot = { target: { dataset: { sessionKey: rowKey(b) } }, place: () => {} }
    store.startDrag(a, point)
    for (const clientY of [44, 43, 256, 257]) store.moveDrag({ ...point, clientY }, slot)
    store.endDrag(point, false)
    const projected = sort.value
    sort.value = 'title-desc'
    saved.resolve(false)
    await Vue.nextTick()
    scope.stop()
    return { changes, order: data.manualOrder, projected, after: sort.value }
  })
  // CHECK proof-early-organize-edge
  assert.deepEqual(proof.changes, [-14, 14])
  // CHECK proof-early-organize-hidden-order
  assert.deepEqual(proof.order, ['b', 'a', 'old1', 'old2', 'old3'])
  // CHECK proof-early-organize-failed-order
  assert.deepEqual([proof.projected, proof.after], ['manual', 'title-desc'])
})

test('sorting keeps blank titles last and ties use numeric device labels, raw ids, paths and input times', async (t) => {
  const p = await component(t)
  const outcome = await p.evaluate(async () => {
    const { sortRows, filterRows } = await import('/src/domain/catalog.ts')
    const row = (id, title, label, cwd, time, status = 'idle', loaded = true) => ({
      target: label,
      label,
      epoch: '1',
      loaded,
      time,
      thread: { id, title, cwd, status, needsAttention: false },
    })
    const rows = [
      row('b', '会话2', '设备2', '/e2/same', 11),
      row('z', '会话2', '设备10', '/e1/same', 30, 'unknown', null),
      row('c', '会话10', '设备10', '/e1/same', 2, 'active'),
      row('d', '  ', '设备3', '/e2/item2', 5, 'notLoaded', false),
      row('a', '会话2', '设备2', '/e2/same', 11, 'systemError'),
    ]
    const pref = () => ({ pins: [], manualOrder: [], seen: {} })
    const select = (mode) => filterRows(rows, mode, '', pref).map((r) => r.thread.id)
    const order = (mode) => sortRows(rows, pref, (r) => r.time, mode).map((r) => r.thread.id)
    return {
      asc: order('title-asc'),
      desc: order('title-desc'),
      directory: order('directory'),
      error: select('error'),
      busy: select('active'),
      cold: select('unloaded'),
      loaded: select('loaded'),
    }
  })
  // CHECK proof-early-organize-sorted-asc
  assert.deepEqual(outcome.asc, ['a', 'b', 'z', 'c', 'd'])
  // CHECK proof-early-organize-sorted-desc
  assert.deepEqual(outcome.desc, ['c', 'a', 'b', 'z', 'd'])
  // CHECK proof-early-organize-sorted-path
  assert.deepEqual(outcome.directory, ['d', 'z', 'c', 'a', 'b'])
  // CHECK proof-early-organize-error
  assert.deepEqual(outcome.error, ['z', 'a'])
  // CHECK proof-early-organize-running
  assert.deepEqual(outcome.busy, ['c'])
  // CHECK proof-early-organize-cold
  assert.deepEqual(outcome.cold, ['d'])
  assert.deepEqual(outcome.loaded, ['b', 'c', 'a'])
})

test('preference loading releases rows at 250ms and allows a retry at 30s without starting a timer for the network request', async (t) => {
  const p = await component(t)
  await p.clock.install()
  await p.clock.pauseAt(new Date(Date.now() + 1500))
  await p.evaluate(async () => {
    const { useScopedPreferences } = await import('/src/workspace/preferencesStore.ts')
    window.east = { target: 'east', epoch: 'one' }
    window.calls = []
    const instance = Vue.createApp({
      setup() {
        window.prefs = useScopedPreferences({
          readPreferences: () => new Promise((resolve, reject) => window.calls.push({ resolve, reject })),
          writePreferences: () => {
            throw new Error('unexpected write')
          },
        })
        return () => null
      },
    })
    instance.mount(document.createElement('div'))
    window.pending = window.prefs.pull(window.east, 1)
  })
  const initial = () => p.evaluate(() => window.prefs.initialRead(window.east))
  await p.clock.runFor(249)
  assert.equal(await initial(), true)
  await p.clock.runFor(1)
  // CHECK proof-early-organize-first
  assert.equal(await initial(), false)
  await p.evaluate(async () => {
    window.calls[0].reject(new Error('fixture error'))
    await window.pending
  })
  const load = () =>
    p.evaluate(() => {
      window.pending = window.prefs.pull(window.east, 1)
      return window.calls.length
    })
  for (const prior of [1, 2]) {
    await p.clock.runFor(29999)
    assert.equal(await load(), prior)
    await p.clock.runFor(1)
    // CHECK proof-early-organize-retry
    assert.equal(await load(), prior + 1)
    await p.evaluate(async () => {
      window.calls.at(-1).resolve({
        ...window.east,
        writable: false,
        temporary: true,
        scope: null,
        data: { pins: [], manualOrder: [], seen: {} },
      })
      await window.pending
    })
  }
})

test('a write supersedes an old read, blocks competing changes and cannot publish after losing its scope', async (t) => {
  const p = await component(t)
  const proof = await p.evaluate(async () => {
    const { useScopedPreferences } = await import('/src/workspace/preferencesStore.ts')
    const row = { target: 'east', epoch: 'one' }
    const base = {
      ...row,
      writable: true,
      temporary: false,
      scope: 'account',
      revision: 3,
      data: { pins: [], manualOrder: ['a', 'b'], seen: {} },
    }
    const gate = Promise.withResolvers(),
      pending = Promise.withResolvers()
    let prefs,
      signal,
      reads = 0,
      writes = 0
    const app = Vue.createApp({
      setup() {
        prefs = useScopedPreferences({
          readPreferences: (_, sig) => {
            signal = sig
            return ++reads === 1 ? Promise.resolve(base) : gate.promise
          },
          writePreferences: () => {
            writes++
            return pending.promise
          },
        })
        return () => null
      },
    })
    app.mount(document.createElement('div'))
    await prefs.pull(row, 1)
    const unchanged = await prefs.change(row, (d) => (d.pins = []))
    const delayed = prefs.pull(row, 2)
    const write = prefs.change(row, (d) => (d.manualOrder = ['b', 'a']))
    const blocked = await prefs.change(row, (d) => (d.pins = ['b']))
    await prefs.pull(row, 2, true)
    gate.resolve({ ...base, data: { ...base.data, pins: ['old'] } })
    await delayed
    const shown = JSON.parse(JSON.stringify(prefs.data(row)))
    const during = {
      blocked,
      aborted: signal.aborted,
      reads,
      writes,
      unchanged,
      locked: !!prefs.busy.value[prefs.key(row)],
    }
    app.unmount()
    pending.resolve({ ...base, revision: 4, data: { ...base.data, pins: ['stale'] } })
    const accepted = await write
    return {
      shown,
      during,
      accepted,
      loaded: prefs.loaded(row),
      busy: Object.keys(prefs.busy.value),
      current: prefs.data(row),
    }
  })
  // CHECK proof-early-organize-writes
  assert.deepEqual(proof.during, {
    blocked: false,
    aborted: true,
    reads: 2,
    writes: 1,
    unchanged: true,
    locked: true,
  })
  assert.deepEqual(proof.shown, { pins: [], manualOrder: ['b', 'a'], seen: {} })
  // CHECK proof-early-organize-lost
  assert.ok(!proof.accepted && !proof.loaded)
  assert.deepEqual(proof.busy, [])
  assert.deepEqual(proof.current, { pins: [], manualOrder: [], seen: {} })
})
