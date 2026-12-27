import { test, assert, button, component } from './harness.mjs'
import { workbench, phone, tick, gone } from './workbench.mjs'
const thread = (ctx, title = '项目 A') => ctx.sessionRow(title).locator('.thread-row')
const preferred = (r) => r.request().method() === 'PATCH' && r.url().endsWith('/session-order')
const sort = (p) => p.getByLabel('会话排序', { exact: true })

test('mobile history scan uses six candidates, continues and labels partial results', () =>
  workbench(
    async ({ page: p }) => {
      const calls = []
      await p.route('**/threads/*/history-search', async (r) => {
        const q = r.request().postDataJSON()
        calls.push(q)
        await r.fulfill({
          json: {
            matches: q.cursor ? [{ turnId: 't', itemId: 'm', excerpt: '首次命中' }] : [],
            scanned: 1,
            partialCount: calls.length === 2 ? 1 : 0,
            nextCursor: calls.length === 1 ? 'older' : null,
          },
        })
      })
      const q = p.getByRole('textbox', { name: '搜索会话' })
      await q.fill('关键词')
      await q.press('Enter')
      await p.getByText('没有匹配的会话').waitFor()
      await button(p, '搜索历史消息').click()
      await p.getByText('已查 6 个会话 · 部分内容未能检查').waitFor()
      assert.equal(calls.length, 6)
      await button(p, '继续搜索').click()
      await p.getByText('消息：首次命中').waitFor()
      assert.equal(calls.length, 9)
      assert.equal(calls.at(-1).cursor, 'older')
      assert.ok(calls.every((q) => q.query === '关键词' && q.keywords && !q.archived))
      await p.getByLabel('筛选类型').selectOption('status')
      // CHECK organize-history
      await gone(p.getByText('消息：首次命中'))
    },
    phone,
    (ctx) => {
      for (let i = 0; i < 5; i++)
        ctx.created.push({ target: 'west', thread: ctx.row('created-' + i, '样例' + i) })
    },
    { expectedRows: 8 },
  ))

test('history denial, partial flag, cancellation and index expiry', async (t) => {
  const p = await component(t)
  const results = await p.evaluate(async () => {
    const { useSessionSearch } = await import('/src/workspace/sessionSearch.ts')
    const { ApiError } = await import('/src/api.ts')
    const watched = Vue.effectScope()
    const rows = Vue.ref(
      [403, 404, 409, 200, 401, 400].map((code) => ({
        target: 'east',
        epoch: 'epoch',
        threadId: String(code),
        thread: { title: 'sample', cwd: 'fixture' },
        label: 'east',
      })),
    )
    let signal
    const calls = [],
      denied = []
    let expired = 0
    const source = {
      async read(row, q, sig) {
        signal = sig
        const code = Number(row.threadId)
        calls.push(code)
        if (code !== 200) throw new ApiError('fixture', code)
        return { matches: [], limitReached: true }
      },
      current: () => true,
      expired: () => expired++,
      forbidden: (r) => denied.push(r.threadId),
    }
    const s = watched.run(() => useSessionSearch(rows, Vue.ref('needle'), Vue.ref(false), source))
    await s.scan()
    const message = s.status.value
    const flags = [...s.scans.values()].map((v) => v.partial)
    rows.value = []
    await Vue.nextTick()
    const cleared = s.scans.size
    watched.stop()
    return { calls, expired, denied, flags, message, cleared, aborted: signal.aborted }
  })
  // CHECK organize-denied
  assert.deepEqual(results, {
    calls: [403, 404, 409, 200, 401],
    expired: 1,
    denied: ['403', '404'],
    flags: [true, true, true, true],
    message: '已查 4 个会话 · 部分内容未能检查',
    cleared: 0,
    aborted: true,
  })
})

test('temporary and read-only preference scopes', () =>
  workbench(
    async (ctx) => {
      const { page: p, preferenceWrites, menu } = ctx
      await p.getByText('west · 当前设备仅同步查看。').waitFor()
      const west = ctx.sessionRow('项目 B')
      await west.locator('.row-more').click()
      assert.ok(await button(west, '置顶').isDisabled())
      await thread(ctx).press('ArrowDown')
      await p.getByText('手动排序仅在本次连接中保留。').waitFor()
      assert.equal(await sort(p).inputValue(), 'manual')
      await ctx.open()
      await button(p, '当前会话更多操作').click()
      await menu.getByText('会话偏好仅在本次连接中保留。').waitFor()
      await button(menu, '置顶会话').click()
      await ctx.sessionRow('项目 A').getByTitle('已置顶').waitFor()
      // CHECK organize-temporary
      assert.equal(preferenceWrites.length + ctx.sessionOrderWrites.length, 0)
    },
    {},
    (ctx) => {
      ctx.preferences.east.scope = null
      ctx.preferences.east.writable = false
      ctx.preferences.west.writable = false
    },
  ))

test('preference timeout does not hold up the first page', () =>
  workbench(
    async (ctx) => {
      const { page: p } = ctx
      await thread(ctx).waitFor()
      // CHECK organize-pref-time
      await p.getByText('east · 会话偏好读取超时').waitFor({ timeout: 8000 })
    },
    {},
    async (ctx) => {
      await ctx.page.route('**/targets/east/preferences', async (route) => {
        await new Promise((resolve) => setTimeout(resolve, 5300))
        await route.abort().catch(() => {})
      })
    },
  ))

test('keyboard, optimistic ordering and stale result rollback', () =>
  workbench(async (ctx) => {
    const { page: p, preferences } = ctx
    const current = thread(ctx)
    await ctx.deviceFilter.selectOption('east')
    for (const [key, order] of [
      ['ArrowDown', ['auxiliary-id', 'shared']],
      ['ArrowUp', ['shared', 'auxiliary-id']],
    ]) {
      await Promise.all([p.waitForResponse(preferred), current.press(key)])
      await tick(p)
      // CHECK organize-arrows
      assert.deepEqual(preferences.east.data.manualOrder, order)
      assert.equal(await sort(p).inputValue(), 'manual')
    }
    await sort(p).selectOption('recent')
    let attempts = 0
    await p.route('**/session-order', async (r) => {
      if (r.request().method() !== 'PATCH') return r.fallback()
      attempts++
      await r.fulfill({
        json: [
          {
            ...preferences.east,
            targetId: 'east',
            epoch: 'other',
            revision: preferences.east.revision + 1,
            manualRanks: { 'auxiliary-id': 0, shared: 1 },
          },
        ],
      })
    })
    await current.press('ArrowDown')
    await p.getByText('east · 会话排序结果不完整，请刷新。').waitFor()
    await tick(p)
    assert.equal(await sort(p).inputValue(), 'recent')
    // CHECK organize-conflict
    assert.equal(attempts, 1)
  }))

test('reduced motion and cancelled drags never write a new order', () =>
  workbench(async (ctx) => {
    const { page: p, preferenceWrites } = ctx
    await p.emulateMedia({ reducedMotion: 'reduce' })
    const list = p.locator('.thread-list')
    const ghost = p.locator('.drag-preview')
    const source = list
      .locator('.thread-entry[data-session-key]')
      .filter({ hasText: '项目 A' })
      .locator('.thread-row')
    const peer = thread(ctx, '辅助项目')
    await source.evaluate((el) => el.addEventListener('pointerdown', (e) => (window.dragId = e.pointerId)))
    await list.evaluate((el) => {
      window.movements = []
      el.scrollBy = (x, y) => window.movements.push(y)
    })
    const bounds = await list.boundingBox()
    for (const reason of ['blur', 'Escape', 'pointercancel', 'lostpointercapture']) {
      const { x, y } = await source.boundingBox()
      const target = await peer.boundingBox()
      await p.mouse.move(x + 30, y + 20)
      await p.mouse.down()
      await p.mouse.move(x + 30, target.y + 20, { steps: 3 })
      await ghost.waitFor()
      assert.ok(
        await ghost.evaluate(
          (el) => el.inert && !el.hasAttribute('data-session-key') && !el.hasAttribute('data-thread-id'),
        ),
      )
      assert.equal(await peer.evaluate((el) => el.parentElement.getAnimations().length), 0)
      await p.mouse.move(x + 30, bounds.y + 4)
      await p.mouse.move(x + 30, bounds.y + bounds.height - 4)
      await p.mouse.move(x + 30, target.y + 20)
      if (reason === 'blur') await p.evaluate(() => window.dispatchEvent(new Event('blur')))
      else if (reason === 'Escape') await p.keyboard.press('Escape')
      else await source.dispatchEvent(reason, { pointerId: await p.evaluate(() => window.dragId) })
      await gone(ghost)
      await p.mouse.up()
      await tick(p)
      assert.equal(preferenceWrites.length + ctx.sessionOrderWrites.length, 0)
    }
    // CHECK organize-drag
    assert.deepEqual(
      [...new Set(await p.evaluate(() => window.movements))].sort((a, b) => a - b),
      [-14, 14],
    )
  }))

test('all five reorder scope changes cancel the current drag', async (t) => {
  const p = await component(t)
  const records = await p.evaluate(async () => {
    const { useSessionReorder } = await import('/src/workspace/sessionReorderStore.ts')
    const { rowKey } = await import('/src/workspace/sessionCatalogStore.ts')
    const scope = Vue.effectScope()
    const row = { target: 'east', epoch: '1', threadId: 'a' }
    const peers = [row, { ...row, threadId: 'b' }]
    const resetOn = [Vue.ref('all'), Vue.ref(''), Vue.ref(''), Vue.ref('recent'), Vue.ref(false)]
    const instance = scope.run(() =>
      useSessionReorder({
        batchMode: resetOn[4],
        archived: Vue.ref(false),
        reorderPeers: Vue.ref(new Map([[rowKey(row), peers]])),
        list: Vue.ref(null),
        sort: resetOn[3],
        prefs: {
          pendingEdit: () => undefined,
          reorder: () => {
            throw new Error('unexpected write')
          },
        },
        currentRow: () => row,
        resetOn,
        showToast: () => {},
      }),
    )
    const outcomes = []
    for (const [n, v] of ['active', 'east', 'q', 'manual', true].entries()) {
      instance.startDrag(row, { isPrimary: true, pointerId: 7 })
      outcomes.push(!!instance.drag.value)
      resetOn[n].value = v
      await Vue.nextTick()
      outcomes.push(!!instance.drag.value)
    }
    scope.stop()
    return outcomes
  })
  // CHECK organize-reset
  assert.deepEqual(records, [true, false, true, false, true, false, true, false, true, false])
})
