import { test, assert, component, button, field, withWorkspaceFixture, loginWorkspace } from './harness.mjs'
import { workbench, phone, tick, gone } from './workbench.mjs'

const more = (p) => button(p, /加载更多会话/)
const cursor = '**/targets/west/threads?*cursor=*'
const scan = (p) => button(p, '扫描会话')
const pageOf = (p, id) =>
  p.waitForResponse((r) => new URL(r.url()).pathname.endsWith('/targets/' + id + '/threads'))
const fixed = { holdVersions: () => true }

test('first discovery skips offline targets and no devices leaves a disabled scanner', () =>
  workbench(
    async ({ page: p, reads, sessionRow, targets }) => {
      const westReads = () => reads.filter((path) => /\/west\/(?:threads|active-threads|pending)/.test(path))
      await sessionRow('项目 A').waitFor()
      // CHECK proof-early-catalog-targets
      assert.deepEqual(westReads(), [])
      assert.equal(await sessionRow('项目 B').count(), 0)
      targets.splice(0)
      await Promise.all([p.waitForResponse('**/api/v2/targets'), scan(p).click()])
      await button(p.locator('.connections-empty'), '添加 Codex 设备').waitFor()
      await gone(sessionRow('项目 A'))
      // CHECK proof-early-catalog-none
      assert.ok(await p.getByText('暂无连接可用，请前往连接管理配置。', { exact: true }).isVisible())
      // CHECK proof-early-catalog-scan-disabled
      assert.ok(await button(p, '扫描活动会话').isDisabled())
    },
    fixed,
    (ctx) => {
      ctx.targets[1].connectionState = 'offline'
    },
    { expectedRows: 2 },
  ))

test('before target versions arrive, only a verified active reply starts the index read', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page: p, sessionRow, reads } = ctx
    p.setDefaultTimeout(6000)
    ctx.updateAttention(false, undefined, false)
    const gate = Promise.withResolvers()
    await p.route('**/targets/west/active-threads', async (r) => {
      await gate.promise
      await r.fallback()
    })
    const active = p.waitForRequest('**/targets/west/active-threads')
    const login = loginWorkspace(ctx)
    const pending = () => reads.filter((path) => path.endsWith('/west/pending')).length
    try {
      await active
      await sessionRow('项目 A').waitFor()
      assert.equal(pending(), 0)
    } finally {
      gate.resolve()
      await login
    }
    // CHECK proof-early-catalog-unknown
    assert.ok(pending() > 0)
    await sessionRow('项目 B').waitFor()
  }, fixed))

test('known epochs request pending before waiting for the active reply, even after a partial scan failure', () =>
  workbench(async ({ page: p }) => {
    await more(p).waitFor()
    const gate = Promise.withResolvers()
    await p.route('**/targets/east/scan', (r) => r.fulfill({ json: { targetId: 'east', epoch: 'stale' } }), {
      times: 1,
    })
    await p.route(
      '**/targets/east/active-threads',
      async (r) => {
        await gate.promise
        await r.fallback()
      },
      { times: 1 },
    )
    const both = Promise.all([pageOf(p, 'east'), pageOf(p, 'west')])
    try {
      const [active, index] = await Promise.all([
        p.waitForRequest('**/targets/east/active-threads'),
        p.waitForResponse('**/targets/east/pending'),
        scan(p).click(),
      ])
      // CHECK proof-early-catalog-parallel
      assert.ok(active.method() === 'GET' && index.ok())
    } finally {
      gate.resolve()
    }
    const pages = await both
    await p.getByText(/部分连接的扫描结果未确认/).waitFor()
    // CHECK proof-early-catalog-partial
    assert.deepEqual(
      pages.map((r) => r.ok()),
      [true, true],
    )
  }))

test('phone continuation uses one cursor even on an immediate second activation, then a tap opens the right target', () =>
  workbench(
    async ({ page: p, sessionRow }) => {
      const gate = Promise.withResolvers(),
        params = []
      await p.route(cursor, async (r) => {
        params.push(Object.fromEntries(new URL(r.request().url()).searchParams))
        await gate.promise
        await r.fallback()
      })
      try {
        await Promise.all([p.waitForRequest(cursor), more(p).tap()])
        await more(p).evaluate((el) => el.click())
        await tick(p)
        assert.ok(await more(p).isDisabled())
        // CHECK proof-early-catalog-double
        assert.equal(await more(p).getAttribute('aria-busy'), 'true')
        assert.equal(params.length, 1)
      } finally {
        gate.resolve()
      }
      await sessionRow('历史项目').waitFor()
      // CHECK proof-early-catalog-tap
      assert.deepEqual(params, [{ search: '', archived: 'false', limit: '30', cursor: 'older' }])
      await gone(more(p))
      const [control] = await Promise.all([
        p.waitForResponse('**/targets/west/threads/shared/control'),
        sessionRow('项目 B').locator('.thread-row').tap(),
      ])
      await p.locator('.chat-heading').getByText('项目 B', { exact: true }).waitFor()
      // CHECK proof-early-catalog-open
      assert.ok(control.ok())
    },
    { ...phone, ...fixed },
  ))

for (const archive of [false, true])
  test(
    'switching ' + (archive ? 'archive' : 'query') + ' aborts the held continuation and starts on page one',
    () =>
      workbench(async ({ page: p, sessionRow, statusFilter }) => {
        await more(p).waitFor()
        await p.evaluate(() => {
          const base = window.fetch.bind(window)
          window.fetch = (path, init) => {
            if (String(path).includes('/west/threads?') && String(path).includes('cursor='))
              return new Promise((resolve) => {
                window.held = { signal: init.signal, release: () => resolve(base(path, init)) }
              })
            return base(path, init)
          }
        })
        await more(p).click()
        await p.waitForFunction(() => !!window.held)
        const fresh = p.waitForRequest((req) => {
          const url = new URL(req.url())
          return (
            url.pathname.endsWith('/west/threads') &&
            (archive
              ? url.searchParams.get('archived') === 'true'
              : url.searchParams.get('search') === '辅助')
          )
        })
        if (archive) await statusFilter.selectOption('archived')
        else {
          await button(p, '搜索会话').click()
          await field(p, '搜索会话').fill('辅助')
          await field(p, '搜索会话').press('Enter')
        }
        const params = new URL((await fresh).url()).searchParams
        // CHECK proof-early-catalog-cancel
        assert.equal(await p.evaluate(() => window.held.signal.aborted), true)
        await p.evaluate(() => window.held.release())
        if (archive) {
          await p.getByText('没有匹配的会话', { exact: true }).waitFor()
          // CHECK proof-early-catalog-archive
          assert.equal(params.has('cursor'), false)
        } else {
          await sessionRow('辅助项目').waitFor()
          // CHECK proof-early-catalog-query
          assert.equal(params.has('cursor'), false)
        }
        await tick(p)
        assert.equal(await sessionRow('历史项目').count(), 0)
        assert.equal(await p.locator('.thread-list [aria-busy="true"]').count(), 0)
      }, fixed),
  )

test('row title is the full hover text even if the narrow visual label is clipped', () =>
  workbench(
    async ({ page: p, sessionRow, a }) => {
      const title = sessionRow(a.title).locator('.session-title-text')
      await title.hover()
      // CHECK proof-early-catalog-hover
      assert.equal(await title.getAttribute('title'), a.title)
      assert.ok(await title.evaluate((el) => el.scrollWidth > el.clientWidth))
    },
    { ...fixed, viewport: { width: 920, height: 780 } },
    ({ a }) => {
      a.title = '项目 A' + '长标题'.repeat(30)
    },
  ))

test('clock queue starts only two targets and respects server hints and the timeout signal', async (t) => {
  const p = await component(t)
  await p.clock.install()
  await p.clock.pauseAt(new Date(Date.now() + 2000))
  await p.evaluate(async () => {
    const { useSessionMessageTimes } = await import('/src/workspace/sessionMessageTimes.ts')
    const { ApiError } = await import('/src/api.ts')
    const timeout = AbortSignal.timeout
    window.calls = []
    window.scope = Vue.effectScope()
    AbortSignal.timeout = (ms) => {
      if (ms !== 15000) return timeout.call(AbortSignal, ms)
      const ctl = new AbortController()
      setTimeout(() => ctl.abort(new DOMException('fixture', 'TimeoutError')), ms)
      return ctl.signal
    }
    window.scope.run(() =>
      useSessionMessageTimes(
        Vue.ref(
          ['a', 'b', 'c'].map((id) => ({
            target: id,
            epoch: '1',
            threadId: id,
            thread: { status: 'notLoaded' },
          })),
        ),
        Vue.ref(false),
        Vue.ref('message-recent'),
        {
          updating: () => false,
          current: () => true,
          identityKey: () => 'fixture',
          async read({ target }, archived, signal) {
            window.calls.push(target)
            if (target === 'a' && window.calls.filter((id) => id === 'a').length === 1)
              throw Object.assign(new ApiError('fixture', 429), { retryAfterMs: 2300 })
            if (target === 'b')
              return await new Promise((resolve, reject) => {
                signal.addEventListener('abort', () => {
                  window.ended = signal.reason.name
                  reject(signal.reason)
                })
              })
            if (target === 'c')
              return await new Promise((resolve) => {
                window.resume = () => resolve({ lastMessageAt: 17 })
              })
            return { lastMessageAt: 16 }
          },
        },
      ),
    )
  })
  const calls = () => p.evaluate(() => window.calls)
  await p.clock.runFor(2400)
  // CHECK proof-early-catalog-two
  assert.deepEqual(await calls(), ['a', 'b', 'c'])
  await p.evaluate(() => window.resume())
  assert.deepEqual(await calls(), ['a', 'b', 'c', 'a'])
  await p.clock.runFor(12599)
  assert.equal(await p.evaluate(() => window.ended), undefined)
  await p.clock.runFor(1)
  // CHECK proof-early-catalog-timeout
  assert.equal(await p.evaluate(() => window.ended), 'TimeoutError')
  await p.clock.runFor(600)
  assert.deepEqual(await calls(), ['a', 'b', 'c', 'a', 'b'])
  await p.evaluate(() => window.scope.stop())
})

test('clock reads use a larger in-range server wait, then fall back to the second delay', async (t) => {
  const p = await component(t)
  await p.clock.install()
  await p.clock.pauseAt(new Date(Date.now() + 2000))
  await p.evaluate(async () => {
    const { useSessionMessageTimes } = await import('/src/workspace/sessionMessageTimes.ts')
    const { ApiError } = await import('/src/api.ts')
    window.tries = 0
    window.scope = Vue.effectScope()
    window.scope.run(() =>
      useSessionMessageTimes(
        Vue.ref([{ target: 'a', epoch: '1', threadId: 'a', thread: { status: 'notLoaded' } }]),
        Vue.ref(false),
        Vue.ref('message-recent'),
        {
          updating: () => false,
          current: () => true,
          identityKey: () => 'fixture',
          async read() {
            window.tries++
            throw Object.assign(new ApiError('fixture', 429), {
              retryAfterMs: window.tries === 1 ? 2300 : 700,
            })
          },
        },
      ),
    )
  })
  const attempts = () => p.evaluate(() => window.tries)
  for (const [delay, count] of [
    [2300, 1],
    [1200, 2],
  ]) {
    await p.clock.runFor(delay - 1)
    assert.equal(await attempts(), count)
    await p.clock.runFor(1)
    // CHECK proof-early-catalog-backoff
    assert.equal(await attempts(), count + 1)
  }
  await p.clock.runFor(5000)
  assert.equal(await attempts(), 3)
  await p.evaluate(() => window.scope.stop())
})
