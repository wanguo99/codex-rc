// Keep the real AbortSignal deadlines and the visible workspace's independent ten-second poll.
import strict from 'node:assert/strict'
import test from 'node:test'
import { getCallSites } from 'node:util'
import { component } from '../../frontend/tests/fixtures/component.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

// Count successful synchronous assertions in this test only, without modifying Node's assertion module.
function observe(t) {
  const lines = []
  const assert = {}
  for (const name of ['ok', 'equal', 'deepEqual', 'match']) {
    assert[name] = (...args) => {
      strict[name](...args)
      lines.push(getCallSites(2)[1].lineNumber)
    }
  }
  return { assert, record: (timing) => t.diagnostic('paging ' + JSON.stringify({ lines, timing })) }
}

function traceTimers() {
  const sources = []
  window.alarms = []
  window.alarmFor = (signal) =>
    sources.findIndex((source) => source.aborted && source.reason === signal.reason)
  AbortSignal.timeout = new Proxy(AbortSignal.timeout, {
    apply(target, context, args) {
      const start = performance.now()
      const signal = Reflect.apply(target, context, args)
      sources.push(signal)
      const alarm = { ms: args[0], start }
      alarms.push(alarm)
      signal.addEventListener(
        'abort',
        () => {
          alarm.reason = signal.reason.name
          alarm.elapsed = performance.now() - start
        },
        { once: true },
      )
      return signal
    },
  })
}

test(
  'W08 independent continuation expires, rejects late data and retries the original cursor',
  { timeout: 40000 },
  async (t) => {
    const { assert, record } = observe(t)
    const page = await component(t)
    await page.evaluate(traceTimers)
    await page.evaluate(async () => {
      const { useSessionPagination } = await import('/src/features/catalog/sessionPaginationStore.ts')
      const { effectScope, ref } = window.Vue
      const owner = effectScope()
      const keep = { id: 'seen', title: 'first' }
      const original = {
        target: 'west',
        epoch: 'current',
        rows: [keep],
        loadedIds: ['seen'],
        indexedHits: ['seen'],
        loadedComplete: true,
        nextCursor: 'second',
      }
      const catalog = ref([{ kind: 'ready', page: original }])
      const errors = [],
        calls = []
      const state = owner.run(() =>
        useSessionPagination({
          catalog,
          catalogQuery: ref({ search: '历史', archived: false }),
          filter: ref('all'),
          targetFilter: ref('west'),
          list: ref(null),
          identityCurrent: (signal) => !signal?.aborted,
          currentRowScope: (scope) => scope.target === original.target && scope.epoch === original.epoch,
          refreshInProgress: () => false,
          denyTarget: (target) => errors.push(target),
          classify: () => 'transient',
          report: (error) => errors.push(String(error)),
          async readCatalogPage({ target, epoch }, { search, archived }, cursor, signal) {
            const call = { target, epoch, search, archived, cursor }
            calls.push(call)
            const late = calls.length === 1
            if (late)
              await new Promise((resolve) =>
                signal.addEventListener(
                  'abort',
                  () => {
                    call.reason = signal.reason.name
                    call.timer = alarmFor(signal)
                    resolve()
                  },
                  { once: true },
                ),
              )
            const id = late ? 'obsolete' : 'next'
            return {
              ...original,
              rows: [
                { id: 'seen', title: 'rewrite' },
                { id, title: id },
              ],
              loadedIds: ['seen', id],
              indexedHits: ['seen', id],
              nextCursor: 'third',
            }
          },
        }),
      )
      const read = () => state.loadMore(state.pageable.value[0])
      window.paging = {
        read,
        stop: () => owner.stop(),
        first: read(),
        inspect: () => ({
          calls,
          errors,
          alarms,
          busy: state.paginating.value.has('west'),
          depth: state.completedDepth(original),
          ...JSON.parse(JSON.stringify(catalog.value[0].page)),
        }),
      }
      await read()
    })
    const original = { target: 'west', epoch: 'current', search: '历史', archived: false, cursor: 'second' }
    const inspect = () => page.evaluate(() => paging.inspect())
    const pending = await inspect()
    assert.deepEqual(pending.calls, [original])
    assert.deepEqual(
      pending.alarms.map((a) => a.ms),
      [12000],
    )
    assert.deepEqual([pending.busy, pending.depth], [true, 1])
    await page.evaluate(() => paging.first)
    const failed = await inspect()
    assert.deepEqual(failed.calls, [{ ...original, reason: 'TimeoutError', timer: 0 }])
    assert.deepEqual(
      failed.alarms.map((a) => a.reason),
      ['TimeoutError'],
    )
    assert.deepEqual([failed.busy, failed.depth, failed.errors], [false, 1, ['Error: 会话加载超时，请重试']])
    assert.deepEqual(failed.rows, [{ id: 'seen', title: 'first' }])
    assert.deepEqual(
      [failed.indexedHits, failed.loadedIds, failed.nextCursor],
      [['seen'], ['seen'], 'second'],
    )
    await page.evaluate(() => paging.read())
    const current = await inspect()
    assert.deepEqual(current.calls, [...failed.calls, original])
    assert.deepEqual([current.busy, current.depth, current.errors], [false, 2, failed.errors])
    assert.deepEqual(current.rows, [
      { id: 'seen', title: 'first' },
      { id: 'next', title: 'next' },
    ])
    assert.deepEqual(
      [current.indexedHits, current.loadedIds, current.nextCursor],
      [['seen', 'next'], ['seen', 'next'], 'third'],
    )
    await page.evaluate(() => paging.stop())
    record({ single: failed.alarms[0].elapsed })
  },
)

function tracePoll() {
  const trace = (window.trace = { first: [], cursors: [], events: [] })
  function changed() {
    const button = document.querySelector('button.reader-row')
    const alerts = Array.from(document.querySelectorAll('[role=alert]'), (n) => n.innerText)
    const state = [button?.disabled, button?.getAttribute('aria-busy'), alerts]
    if (JSON.stringify(state) !== JSON.stringify(trace.events.at(-1)?.state))
      trace.events.push({ at: performance.now(), state })
  }
  changed()
  new MutationObserver(changed).observe(document.body, {
    subtree: true,
    childList: true,
    attributes: true,
    characterData: true,
  })
  window.fetch = new Proxy(window.fetch, {
    apply(target, context, args) {
      const url = new URL(args[0], location.href)
      if (url.pathname.endsWith('/threads')) {
        const { method, signal } = args[1]
        const row = {
          target: url.pathname.split('/').at(-2),
          method,
          query: Object.fromEntries(url.searchParams),
        }
        if (url.searchParams.has('cursor')) {
          trace.cursors.push(row)
          signal.addEventListener(
            'abort',
            () =>
              Object.assign(row, {
                ended: performance.now(),
                reason: signal.reason.name,
                timer: alarmFor(signal),
              }),
            { once: true },
          )
        } else if (row.target === 'west') trace.first.push(row)
      }
      return Reflect.apply(target, context, args)
    },
  })
}

test(
  'W08 workspace poll rebuilds an interrupted page and keeps its notice until a successful retry',
  { timeout: 60000 },
  async (t) => {
    const { assert, record } = observe(t)
    await withWorkspaceFixture(async (ctx) => {
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const { page, controls, commandWrites, lifecycleWrites } = ctx
      page.setDefaultTimeout(8000)
      await page.getByRole('button', { name: '搜索会话', exact: true }).click()
      const input = page.getByRole('textbox', { name: '搜索会话' })
      await input.fill('历史')
      await input.press('Enter')
      await page.getByText('没有匹配的会话', { exact: true }).waitFor()
      const load = page.getByRole('button', { name: /加载更多会话/ })
      const older = page.locator('.thread-row').filter({ hasText: '历史项目' })
      await page.evaluate(traceTimers)
      await page.evaluate(tracePoll)
      const read = () => page.evaluate(() => ({ ...trace, alarms }))
      const queries = (entries) =>
        entries
          .map(({ target, method, query }) => ({ target, method, query }))
          .sort((a, b) => a.query.search.length - b.query.search.length)
      const first = ['', '历史'].map((search) => ({
        target: 'west',
        method: 'GET',
        query: { search, archived: 'false', limit: '30' },
      }))
      const next = first.map((item) => ({ ...item, query: { ...item.query, cursor: 'older' } }))
      let release
      const held = new Promise((resolve) => {
        release = resolve
      })
      controls.historyContinuationHook = async () => {
        await held
        return false
      }
      let timing
      try {
        assert.deepEqual((await read()).cursors, [])
        await load.click()
        await page.waitForFunction(() => trace.cursors.length === 2)
        const pending = await read()
        assert.deepEqual(queries(pending.cursors), next)
        assert.deepEqual(
          pending.alarms.filter((a) => a.ms === 12000).map((a) => a.reason),
          [undefined],
        )
        assert.ok(await load.isDisabled())
        assert.equal(await load.getAttribute('aria-busy'), 'true')
        await page.waitForFunction(() => trace.cursors.length === 4, undefined, { timeout: 18000 })
        const rebuild = await read()
        assert.deepEqual(queries(rebuild.first), first)
        assert.deepEqual(queries(rebuild.cursors.slice(2)), next)
        assert.deepEqual(
          rebuild.cursors.map((c) => c.reason),
          ['AbortError', 'AbortError', undefined, undefined],
        )
        assert.ok(await load.isDisabled())
        assert.equal(await load.getAttribute('aria-busy'), 'true')
        assert.equal(await older.count(), 0)
        await page.waitForFunction(() => trace.cursors[3]?.ended, undefined, { timeout: 18000 })
        await page.waitForFunction(() => document.querySelector('button.reader-row')?.disabled === false)
        const expired = await read()
        assert.equal(expired.cursors.length, 4)
        const [a, b] = expired.cursors.slice(2)
        assert.deepEqual([a.reason, b.reason], ['TimeoutError', 'TimeoutError'])
        assert.ok(a.timer >= 0 && a.timer === b.timer)
        assert.ok(a.ended - pending.alarms[0].start < 16500)
        const alarm = expired.alarms[a.timer]
        assert.equal(alarm.ms, 12000)
        assert.equal(alarm.reason, 'TimeoutError')
        assert.ok(await load.isEnabled())
        assert.equal(await load.getAttribute('aria-busy'), 'false')
        assert.equal(await older.count(), 0)
        await page.waitForFunction(() => trace.first.length >= 4, undefined, { timeout: 15000 })
        await page.waitForFunction(() => trace.first.filter((r) => r.query.search === '历史').length >= 2)
        const settled = await read()
        const events = settled.events
        const changes = events.map((e) => e.state[0]).filter((v, i, list) => i === 0 || v !== list[i - 1])
        assert.deepEqual(changes, [false, true, false])
        assert.ok(events.every(({ state: [disabled, busy] }) => String(disabled) === busy))
        const notices = events.filter((e) => e.state[2].length)
        assert.ok(notices.length > 0 && notices.every((e) => e.state[2].length === 1))
        assert.equal(events[0].state[2].length, 0)
        assert.equal(events.at(-1).state[2].length, 1)
        assert.ok(notices.every((e) => e.state[2][0] === '会话加载超时，请重试'))
        assert.equal(settled.cursors.length, 4)
        assert.equal(await page.getByRole('alert').count(), 1)
        assert.match(await load.innerText(), /重试/)
        assert.ok(await load.isEnabled())
        assert.equal(await load.getAttribute('aria-busy'), 'false')
        assert.equal(await older.count(), 0)
        timing = {
          single: alarm.elapsed,
          elapsed: a.ended - pending.alarms[0].start,
          notice: events.at(-1).at - notices[0].at,
        }
      } finally {
        controls.historyContinuationHook = undefined
        release()
      }
      await load.click()
      await older.waitFor()
      const recovered = await read()
      assert.equal(recovered.cursors.length, 6)
      assert.deepEqual(queries(recovered.cursors.slice(4)), next)
      assert.equal(await older.count(), 1)
      assert.equal(await page.getByRole('alert').count(), 0)
      assert.deepEqual([commandWrites, lifecycleWrites], [[], []])
      record(timing)
    })
  },
)
