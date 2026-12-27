import {
  test,
  assert,
  button,
  component,
  mount,
  patch,
  loginWorkspace,
  withWorkspaceFixture,
} from './harness.mjs'
import { workbench, phone, gone, tick, swipe } from './workbench.mjs'
const done = (p) => p.locator('.list-heading').getByText('扫描完成', { exact: true }).waitFor()
const more = (p) => button(p, /加载更多会话/)
const scan = (p) => button(p, '扫描会话')
const archiveRead = (p) =>
  p.waitForResponse(
    (res) => new URL(res.url()).searchParams.get('archived') === 'true' && res.url().includes('/threads?'),
  )
const error =
  (status = 403) =>
  (route) =>
    route.fulfill({ status, json: { detail: 'fixture', code: 'HTTP_' + status } })
const busy = (p, device) => p.getByText(device + ' · 正在加载会话…', { exact: true })

test('active rows paint before history, one pending preference read does not block another target', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page: p, sessionRow } = ctx
    p.setDefaultTimeout(5000)
    ctx.updateAttention(false, undefined, false)
    const prefs = Promise.withResolvers(),
      history = Promise.withResolvers(),
      targets = Promise.withResolvers()
    const params = []
    const delay = (gate) => async (route) => {
      await gate.promise
      await route.fallback()
    }
    await p.route('**/api/v2/targets', delay(targets))
    await p.route('**/targets/west/preferences', delay(prefs))
    await p.route('**/targets/*/threads?*', async (route) => {
      params.push(Object.fromEntries(new URL(route.request().url()).searchParams))
      await delay(history)(route)
    })
    const login = loginWorkspace(ctx)
    try {
      await p.getByText('正在加载会话…', { exact: true }).waitFor()
      targets.resolve()
      await sessionRow('项目 A').waitFor()
      await busy(p, 'west').waitFor()
      assert.equal(await sessionRow('项目 B').count(), 0)
      prefs.resolve()
      await login
      // CHECK catalog-prefs
      await gone(busy(p, 'west'))
      await sessionRow('项目 B').waitFor()
      assert.equal(await more(p).count(), 0)
    } finally {
      targets.resolve()
      prefs.resolve()
      history.resolve()
      await login
    }
    await more(p).waitFor()
    // CHECK catalog-start
    assert.deepEqual(params.slice(0, 2), Array(2).fill({ search: '', archived: 'false', limit: '30' }))
  }))

test('empty chat, selected target scan, narrow pointer and failure confirmation', () =>
  workbench(async ({ page: p, api, scanWrites, deviceFilter }) => {
    await p.getByText('你的远程工作台').waitFor()
    await button(p, '扫描活动会话').click()
    await done(p)
    // CHECK scan-body
    assert.deepEqual(scanWrites.sort(), [api + '/targets/east/scan', api + '/targets/west/scan'])
    await deviceFilter.selectOption('east')
    await scan(p).click()
    await done(p)
    // CHECK scan-limited
    assert.deepEqual(scanWrites.slice(2), [api + '/targets/east/scan'])
    await p.setViewportSize({ width: 680, height: 800 })
    await p.route(
      '**/targets/east/scan',
      (route) => route.fulfill({ json: { targetId: 'east', epoch: 'stale' } }),
      { times: 1 },
    )
    await scan(p).click()
    const incomplete = p.getByText(/部分连接的扫描结果未确认/)
    await incomplete.waitFor()
    await scan(p).click()
    await done(p)
    // CHECK scan-incomplete
    assert.equal(await incomplete.count(), 0)
    // CHECK scan-narrow
    assert.deepEqual(scanWrites.slice(3), [api + '/targets/east/scan'])
  }))

test('archive refresh buttons and title query do not request active sessions', () =>
  workbench(async ({ page: p, scanWrites, statusFilter }) => {
    await more(p).waitFor()
    const seen = []
    p.on('request', (req) => seen.push(new URL(req.url())))
    await statusFilter.selectOption('archived')
    await p.getByText('没有匹配的会话', { exact: true }).waitFor()
    await Promise.all([archiveRead(p), button(p, '刷新历史').click()])
    await Promise.all([archiveRead(p), button(p, '扫描活动会话').click()])
    await button(p, '搜索会话').click()
    const q = p.getByLabel('搜索会话', { exact: true })
    await q.fill('needle')
    await Promise.all([
      p.waitForRequest((r) => new URL(r.url()).searchParams.get('search') === 'needle'),
      q.press('Enter'),
    ])
    assert.equal(scanWrites.length, 0)
    // CHECK catalog-secondary
    assert.ok(!seen.some((u) => u.pathname.endsWith('/active-threads')))
    assert.ok(
      seen
        .filter((u) => u.pathname.endsWith('/threads'))
        .every((u) => u.searchParams.get('archived') === 'true'),
    )
  }))

test('pull threshold, cancelled drag, scrolled list, in-flight refresh and archive fallback', () =>
  workbench(async ({ page: p, scanWrites, statusFilter }) => {
    await more(p).waitFor()
    const rows = p.locator('.thread-list')
    const pull = (dy, end) => swipe(rows, 140, 0, dy, end)
    await pull(126, 'hold')
    await p.locator('.pull-refresh').filter({ hasText: '下拉刷新' }).waitFor()
    await rows.dispatchEvent('touchcancel')
    await pull(100)
    await rows.evaluate((el) => {
      el.style.height = '115px'
      el.style.flex = 'none'
      el.scrollTop = 21
    })
    assert.ok(await rows.evaluate((el) => el.scrollTop > 0))
    await pull(204)
    await rows.evaluate((el) => {
      el.scrollTop = 0
      el.removeAttribute('style')
    })
    await tick(p)
    assert.equal(scanWrites.length, 0)
    await pull(180, 'hold')
    await p.locator('.pull-refresh').filter({ hasText: '松开刷新' }).waitFor()
    await rows.dispatchEvent('touchcancel')
    const gate = Promise.withResolvers()
    await p.route('**/targets/*/scan', async (route) => {
      await gate.promise
      await route.fallback()
    })
    try {
      await pull(180)
      await p.locator('.pull-refresh').filter({ hasText: '正在刷新…' }).waitFor()
      await pull(180)
    } finally {
      gate.resolve()
    }
    await done(p)
    await gone(p.locator('.pull-refresh'))
    await statusFilter.selectOption('archived')
    await p.getByText('没有匹配的会话', { exact: true }).waitFor()
    await Promise.all([archiveRead(p), pull(180)])
    // CHECK scan-pull
    assert.equal(scanWrites.length, 2)
  }, phone))

test('wrong active projections are ignored, independent history can still display', () =>
  workbench(async ({ page: p, sessionRow, b, versions }) => {
    const base = {
      targetId: 'west',
      epoch: versions.west.epoch,
      threads: [{ ...b, title: '不可发布' }],
      loadedIds: [b.id],
      loadedComplete: true,
      nextCursor: null,
    }
    for (const values of [
      { targetId: 'elsewhere' },
      { epoch: '' },
      { nextCursor: 'invalid' },
      { loadedIds: [] },
      { loadedIds: [b.id, 'missing'] },
    ]) {
      await p.route('**/targets/west/active-threads', (r) => r.fulfill({ json: { ...base, ...values } }), {
        times: 1,
      })
      await Promise.all([p.waitForResponse('**/targets/west/threads?*'), scan(p).click()])
      await p.getByRole('button', { name: '扫描会话', disabled: false }).waitFor()
      await sessionRow('项目 B').waitFor()
      // CHECK catalog-invalid
      assert.equal(await sessionRow('不可发布').count(), 0)
    }
  }))

for (const paths of [['active-threads'], ['threads?*'], ['active-threads', 'threads?*']]) {
  test('keep east on an unavailable west response: ' + paths.join(' and '), () =>
    workbench(async ({ page: p, sessionRow }) => {
      for (const path of paths)
        await p.route('**/targets/west/' + path, error(paths.length === 1 ? 403 : 409))
      await scan(p).click()
      await p.getByText('west · 会话暂不可用', { exact: true }).waitFor()
      // CHECK catalog-fail catalog-deny
      await gone(sessionRow('项目 B'))
      await sessionRow('项目 A').waitFor()
    }),
  )
}

test('native keyboard activation and selected target control and usage refresh', () =>
  workbench(async ({ page: p, sessionRow, input, commandWrites }) => {
    for (const [name, key] of [
      ['项目 A', 'Enter'],
      ['项目 B', 'Space'],
    ]) {
      await sessionRow(name).locator('.thread-row').press(key)
      // CHECK catalog-key
      await p.getByRole('heading', { name, exact: true }).waitFor()
      await input.waitFor()
    }
    let usageReads = 0
    p.on('request', (req) => {
      if (req.url().endsWith('/targets/west/limits')) usageReads++
    })
    await Promise.all([p.waitForResponse('**/targets/west/threads/shared/control'), scan(p).click()])
    await done(p)
    assert.equal(usageReads, 0)
    await p.evaluate(() => {
      const old = Date.now
      Date.now = () => old() + 31000
    })
    await Promise.all([
      p.waitForResponse('**/targets/west/threads/shared/control'),
      p.waitForResponse('**/targets/west/limits'),
      scan(p).click(),
    ])
    // CHECK catalog-current
    assert.equal(commandWrites.length, 0)
  }))

for (const options of [{}, phone]) {
  test(
    'only scrolling near the bottom starts one page at a time: ' + (options.hasTouch ? 'touch' : 'desktop'),
    () =>
      workbench(
        async ({ page: p, sessionRow }) => {
          const list = p.locator('.thread-list')
          await more(p).waitFor()
          const gate = Promise.withResolvers()
          let reads = 0
          await p.route('**/targets/west/threads?*cursor=*', async (r) => {
            reads++
            await gate.promise
            await r.fallback()
          })
          await list.evaluate((el) => {
            el.style.height = '110px'
            el.style.flex = 'none'
          })
          const scroll = (y) =>
            list.evaluate((el, y) => {
              el.scrollTop = y
              el.dispatchEvent(new Event('scroll'))
            }, y)
          try {
            await scroll(3)
            await tick(p)
            assert.equal(reads, 0)
            await scroll(99999)
            await p.getByRole('button', { name: /加载更多会话/, disabled: true }).waitFor()
            await scroll(0)
            await scroll(99999)
            await tick(p)
            assert.ok(await more(p).isDisabled())
          } finally {
            gate.resolve()
          }
          await sessionRow('历史项目').waitFor()
          // CHECK catalog-scroll
          assert.equal(reads, 1)
        },
        { ...options, holdVersions: () => true },
      ),
  )
}

test('repeated cursor cannot advance, a denied continuation removes the target', () =>
  workbench(async ({ page: p, sessionRow, versions }) => {
    await p.route(
      '**/targets/west/threads?*cursor=*',
      (r) =>
        r.fulfill({
          json: {
            targetId: 'west',
            epoch: versions.west.epoch,
            nextCursor: 'older',
            threads: [],
            loadedIds: [],
            loadedComplete: true,
          },
        }),
      { times: 1 },
    )
    await more(p).click()
    // CHECK catalog-cursor
    await p.getByText('会话分页未推进。', { exact: true }).waitFor()
    await p.route('**/targets/west/threads?*cursor=*', error(404))
    await p.route('**/targets/west/active-threads', error(404))
    await more(p).click()
    await gone(sessionRow('项目 B'))
    // CHECK catalog-page-deny
    await sessionRow('项目 A').waitFor()
  }))
