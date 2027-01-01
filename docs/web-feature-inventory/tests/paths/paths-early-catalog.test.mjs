import { assert, button, field, test } from '../harness.mjs'
import { gone, phone, swipe, tick, workbench } from '../workbench.mjs'

const steady = { holdVersions: () => true }
const more = (p) => button(p, /加载更多会话/)
const history = '**/targets/west/threads?*'
const west = (key) => '**/targets/west/' + key
const held = (gate) => async (r) => {
  await gate.promise
  await r.fallback()
}
const scan = (p) => button(p, '扫描会话')

for (const upgraded of [false, true]) {
  test(
    'remembered west waits for its pending index and, only after an epoch change, preferences ' + upgraded,
    () =>
      workbench(async ({ page: p, open, versions, lifecycleWrites, commandWrites }) => {
        await more(p).waitFor()
        await open('项目 B')
        await p.getByText('项目 B 最近消息', { exact: true }).waitFor()
        await p.waitForFunction(() => history.state?.codexRcOpenSession?.account)
        const prior = await p.evaluate(() => history.state.codexRcOpenSession)
        const index = Promise.withResolvers(),
          prefs = Promise.withResolvers(),
          directory = Promise.withResolvers()
        const log = []
        await p.route(west('pending'), held(index))
        await p.route(west('preferences'), held(prefs))
        await p.route(history, held(directory))
        if (upgraded) versions.west.epoch = 'other-epoch'
        p.on('request', (r) => {
          const path = new URL(r.url()).pathname
          if (path.includes('/targets/west/')) log.push(path.split('/targets/west/')[1])
        })
        try {
          await Promise.all([
            p.waitForResponse(west('active-threads')),
            p.waitForRequest(west('pending')),
            p.reload(),
          ])
          await tick(p)
          // CHECK path-early-restore-index
          assert.equal(log.includes('threads/shared/transcript'), false)
          assert.equal(log.includes('preferences'), false)
          assert.equal(log.includes('threads'), false)
          const preferencesStarted = p.waitForRequest(west('preferences'))
          index.resolve()
          await preferencesStarted
          if (upgraded) {
            await tick(p)
            // CHECK path-early-restore-prefs
            assert.equal(log.includes('threads/shared/transcript'), false)
            assert.equal(log.includes('threads'), false)
            prefs.resolve()
          }
          await p.getByText('项目 B 最近消息', { exact: true }).waitFor()
          const current = await p.evaluate(() => history.state.codexRcOpenSession)
          // CHECK path-early-restore-fast
          assert.equal(current.target, 'west')
          assert.equal(current.threadId, prior.threadId)
          assert.equal(current.epoch, versions.west.epoch)
          assert.equal(await more(p).count(), 0)
          assert.ok(log.includes('threads/shared/transcript'))
          assert.deepEqual([commandWrites.length, lifecycleWrites.length], [0, 0])
        } finally {
          index.resolve()
          prefs.resolve()
          directory.resolve()
        }
        await more(p).waitFor()
      }, steady),
  )
}

test('an ordinary query combines title hits and the unfiltered catalog without calling the active endpoint', () =>
  workbench(async ({ page: p, sessionRow }) => {
    await more(p).waitFor()
    await button(p, '搜索会话').click()
    const input = field(p, '搜索会话')
    const seen = []
    p.on('request', (req) => {
      const u = new URL(req.url())
      if (/\/(active-threads|threads)$/.test(u.pathname)) seen.push(u)
    })
    await input.fill('辅助')
    await Promise.all([
      p.waitForResponse('**/targets/east/threads?*search=*'),
      p.waitForResponse(history),
      input.press('Enter'),
    ])
    await sessionRow('辅助项目').waitFor()
    await tick(p)
    // CHECK path-early-query-projection
    assert.equal(
      seen.some((u) => u.pathname.endsWith('/active-threads')),
      false,
    )
    assert.deepEqual([...new Set(seen.map((u) => u.pathname.split('/')[4]))].sort(), ['east', 'west'])
    for (const target of ['east', 'west']) {
      const pages = seen.filter((u) => u.pathname.endsWith('/' + target + '/threads'))
      assert.deepEqual([...new Set(pages.map((u) => u.searchParams.get('search')))].sort(), ['', '辅助'])
      assert.ok(
        pages.every((u) => u.searchParams.get('archived') === 'false' && !u.searchParams.has('cursor')),
      )
    }
    assert.equal((await sessionRow('项目 A').count()) + (await sessionRow('项目 B').count()), 0)
  }, steady))

for (const [endpoint, code] of [
  ['active-threads', 403],
  ['threads?*', 404],
  ['pending', 403],
]) {
  test('denial of ' + endpoint + ' removes the current west draft and bookmark but keeps east', () =>
    workbench(async ({ page: p, sessionRow, open, input, commandWrites, lifecycleWrites }) => {
      await more(p).waitFor()
      await open()
      await p.locator('button.send').waitFor()
      await input.fill('东侧未发送')
      await open('项目 B')
      await p.getByText('项目 B 最近消息', { exact: true }).waitFor()
      await input.fill('西侧未发送')
      await p.waitForFunction(() => history.state?.codexRcOpenSession?.target === 'west')
      const deny = (route) => route.fulfill({ status: code, json: { detail: 'Fixture denial' } })
      await p.route(west(endpoint), deny)
      await Promise.all([
        p.waitForResponse((r) => r.status() === code && r.url().includes('/targets/west/')),
        scan(p).click(),
      ])
      await p.getByText('west · 会话暂不可用', { exact: true }).waitFor()
      await gone(sessionRow('项目 B'))
      await tick(p)
      // CHECK path-early-denied-bookmark
      assert.equal(await p.evaluate(() => history.state?.codexRcOpenSession), null)
      assert.equal(await p.getByText('没有匹配的会话', { exact: true }).count(), 0)
      assert.equal(await p.getByText('项目 B 最近消息', { exact: true }).count(), 0)
      await open()
      // CHECK path-early-denied-east
      assert.equal(await input.inputValue(), '东侧未发送')
      await p.unroute(west(endpoint), deny)
      await scan(p).click()
      await sessionRow('项目 B').waitFor()
      await open('项目 B')
      await p.getByText('项目 B 最近消息', { exact: true }).waitFor()
      await tick(p)
      // CHECK path-early-denied-west
      assert.equal(await input.inputValue(), '')
      assert.deepEqual([commandWrites.length, lifecycleWrites.length], [0, 0])
    }, steady),
  )
}

test('phone pull renders half the drag, switches at exactly 74 and caps at 120 pixels', () =>
  workbench(
    async ({ page: p, scanWrites }) => {
      await more(p).waitFor()
      const list = p.locator('.thread-list')
      const indicator = p.locator('.pull-refresh')
      for (const [dy, pixels, word] of [
        [73, 36.5, '下拉刷新'],
        [74, 37, '松开刷新'],
        [160, 60, '松开刷新'],
      ]) {
        await swipe(list, 120, 0, dy * 2, 'hold')
        await indicator.waitFor()
        // CHECK path-early-pull-limit
        assert.equal(await indicator.evaluate((n) => parseFloat(n.style.height)), pixels)
        assert.ok((await indicator.innerText()).includes(word))
        assert.deepEqual(scanWrites, [])
        await list.dispatchEvent('touchcancel')
        await gone(indicator)
      }
      await swipe(list, 120, 0, 73 * 2)
      await tick(p)
      // CHECK path-early-pull-below
      assert.equal(scanWrites.length, 0)
      await Promise.all([
        p.waitForResponse('**/targets/east/scan'),
        p.waitForResponse('**/targets/west/scan'),
        swipe(list, 120, 0, 74 * 2),
      ])
      // CHECK path-early-pull-commit
      assert.equal(scanWrites.length, 2)
    },
    { ...phone, ...steady },
  ))

test('phone row mute and unmute target one device and stay in the list', () =>
  workbench(
    async ({ page: p, sessionRow }) => {
      const row = sessionRow('项目 A')
      for (const mute of [true, false]) {
        await row.locator('.row-more').tap()
        const [response] = await Promise.all([
          p.waitForResponse((r) => r.url().endsWith('/appearance') && r.request().method() === 'PUT'),
          button(row, mute ? '勿扰' : '取消勿扰').tap(),
        ])
        const marker = row.getByLabel('已勿扰')
        await marker.waitFor({ state: mute ? 'visible' : 'detached' })
        // CHECK path-early-row-mute
        assert.deepEqual(
          response.request().postDataJSON().settings.mutedSessions,
          mute ? [{ target: 'east', threadId: 'shared' }] : [],
        )
        assert.equal(await p.locator('.workspace.mobile-chat').count(), 0)
        assert.equal(await sessionRow('项目 B').getByLabel('已勿扰').count(), 0)
        assert.equal(await row.locator('.row-quick-actions').count(), 0)
      }
    },
    { ...phone, ...steady },
  ))
