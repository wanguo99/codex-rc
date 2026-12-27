import { assert, button, test } from '../harness.mjs'
import { workbench, tick } from '../workbench.mjs'

const path = '/api/v2/targets/east/threads/shared/transcript'
const turn = (id, text) => ({
  id,
  status: 'completed',
  items: [{ id: id + '-reply', type: 'agentMessage', text }],
})
const reply = (ctx, route, turns, nextCursor = null, prefetchOlder = false) =>
  route.fulfill({
    json: {
      targetId: 'east',
      threadId: 'shared',
      epoch: ctx.versions.east.epoch,
      turns,
      nextCursor,
      prefetchOlder,
    },
  })
const cursor = (request) => new URL(request.url()).searchParams.get('cursor')
const fail = (route, status) =>
  route.fulfill({ status, json: { detail: '合成历史读取失败', code: 'HTTP_' + status } })

// A stored anchor can trigger extra reads without the user having scrolled this page.
// Hold the account response until the authorized first page has actually painted.
for (const status of [200, 429, 503, 401, 403, 404]) {
  test('先显示当前页，偏好到达后按原书签跨页读取 · ' + status, async () => {
    const preferences = Promise.withResolvers()
    const cursors = []
    const positions = []
    try {
      await workbench(
        async (ctx) => {
          const { page, chat, controls, open } = ctx
          const older = button(chat, '加载更早消息')
          const current = chat.getByText('已核验的首屏', { exact: true })
          const previous = chat.getByText('较早的记录', { exact: true })
          const retry = button(page, '重试读取')
          await page.route('**/targets/east/threads/shared/reading?*', (route) => {
            positions.push(route.request().method())
            return route.fulfill({
              json: {
                revision: 3,
                mark: {
                  turn: 'anchor',
                  item: 'anchor-reply',
                  width: 0,
                  block: 8,
                  pages: 2,
                  offset: 0,
                  fraction: 0,
                },
              },
            })
          })
          await page.route('**' + path + '*', (route) => {
            const key = cursor(route.request())
            cursors.push(key)
            if (!key) return reply(ctx, route, [turn('now', '已核验的首屏')], 'previous')
            if (key === 'previous') {
              if (cursors.length === 2 && status !== 200) {
                if (status === 401) {
                  controls.expireOnRead = path
                  return route.fallback()
                }
                return fail(route, status)
              }
              return reply(ctx, route, [turn('previous', '较早的记录')], 'anchor')
            }
            return reply(ctx, route, [turn('anchor', '书签定位段落。\n\n'.repeat(65))])
          })
          await open()
          await current.waitFor()
          await older.and(page.locator(':enabled')).waitFor()
          // CHECK reading-boundary-first
          assert.deepEqual(
            [cursors, positions, await current.isVisible(), await older.isEnabled()],
            [[null], [], true, true],
          )
          const read = page.waitForResponse(
            (res) => new URL(res.url()).pathname === path && cursor(res.request()) === 'previous',
          )
          preferences.resolve()
          const response = await read
          assert.equal(response.status(), status)
          await response.finished()
          await tick(page)
          if (status === 200) {
            await previous.waitFor()
            await page.waitForFunction(() => {
              const view = document.querySelector('.transcript')
              return (
                view &&
                view.scrollTop > 0 &&
                view.scrollTop < 600 &&
                view.scrollHeight - view.clientHeight > 900
              )
            })
            const anchor = chat.getByText('书签定位段落。', { exact: true }).nth(8)
            const offset = await anchor.evaluate(
              (el) => el.getBoundingClientRect().top - el.closest('.transcript').getBoundingClientRect().top,
            )
            // CHECK reading-boundary-restored
            assert.deepEqual(cursors, [null, 'previous', 'anchor'])
            assert.ok(Math.abs(offset) < 3, '应恢复书签所指的第九个段落')
            assert.equal(await current.count(), 1)
          } else if (status === 429 || status === 503) {
            await older.and(page.locator(':enabled')).waitFor()
            // CHECK reading-boundary-transient
            assert.deepEqual(
              [cursors, await current.isVisible(), await previous.count(), await retry.count()],
              [[null, 'previous'], true, 0, 0],
            )
            assert.equal(await chat.getByRole('alert').count(), 0)
            await older.click()
            await previous.waitFor()
            assert.deepEqual(cursors, [null, 'previous', 'previous'])
            assert.equal(await current.count(), 1)
          } else {
            if (status === 401) {
              await button(page, '登录').waitFor()
              // CHECK reading-boundary-expired
              assert.equal(await page.locator('.workspace').count(), 0)
            } else {
              await page.getByText('你的远程工作台', { exact: true }).waitFor()
              // CHECK reading-boundary-denied
              assert.equal(await page.locator('.workspace').count(), 1)
              assert.equal(await button(page, '登录').count(), 0)
            }
            assert.deepEqual(
              [cursors, await current.count(), await previous.count(), await retry.count()],
              [[null, 'previous'], 0, 0, 0],
            )
          }
          assert.deepEqual(positions, ['GET'])
        },
        {},
        async ({ page }) => {
          await page.route('**/targets/east/preferences', async (route) => {
            if (route.request().method() === 'GET') await preferences.promise
            return route.fallback()
          })
        },
      )
    } finally {
      preferences.resolve()
    }
  })
}

// Reopening a cached conversation makes two disjoint, independently pageable segments.
// The failed middle request must not prevent a wheel gesture from paging above the first one.
for (const failEarlier of [false, true]) {
  test('中间游标失败后上滚到另一游标 · ' + (failEarlier ? '再次失败' : '成功'), () =>
    workbench(async (ctx) => {
      const { page, chat, open } = ctx
      const cursors = []
      const fresh = Promise.withResolvers()
      const earlier = turn('earlier', '首段之前')
      const cached = turn('saved', '缓存的首段')
      const fill = turn('fill', '缺口已接上')
      const latest = turn('latest', '新出现的尾段\n\n' + '填满视口的正文。\n\n'.repeat(45))
      const message = (t) => chat.getByText(t.items[0].text.split('\n')[0], { exact: true })
      const retry = button(chat, '重试读取')
      const gaps = button(chat, /继续加载中间记录/)
      await page.route('**' + path + '*', async (route) => {
        const key = cursor(route.request())
        const count = cursors.push(key)
        if (count === 1) return reply(ctx, route, [cached], 'earlier')
        if (!key) {
          await fresh.promise
          return reply(ctx, route, [latest], 'gap', true)
        }
        if (key === 'gap') {
          if (count === 3) return fail(route, 503)
          return reply(ctx, route, [cached, fill])
        }
        if (failEarlier && count === 4) return fail(route, 503)
        return reply(ctx, route, [earlier])
      })
      try {
        await open()
        await message(cached).waitFor()
        await page.locator('.attach-button:enabled').waitFor()
        await page.waitForFunction(() => history.state?.codexRcOpenSession?.account)
        await open('项目 B')
        await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
        await open()
        await message(cached).waitFor()
        fresh.resolve()
        await retry.waitFor()
        await page.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 600)
        await tick(page)
        assert.deepEqual(cursors, [null, null, 'gap'])
        assert.equal(await gaps.count(), 1)
        const result = page.waitForResponse(
          (res) => new URL(res.url()).pathname === path && cursor(res.request()) === 'earlier',
        )
        await chat.hover()
        await page.mouse.wheel(0, -18000)
        const response = await result
        await response.finished()
        await retry.and(page.locator(':enabled')).waitFor()
        await tick(page)
        // CHECK reading-boundary-independent
        assert.deepEqual(cursors, [null, null, 'gap', 'earlier'])
        assert.equal(response.status(), failEarlier ? 503 : 200)
        assert.equal(await retry.count(), 1)
        if (failEarlier) {
          assert.equal(await message(earlier).count(), 0)
          await page.mouse.wheel(0, 480)
          await page.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 100)
          await page.mouse.wheel(0, -1500)
          await page.waitForFunction(() => document.querySelector('.transcript')?.scrollTop === 0)
          await tick(page)
          // CHECK reading-boundary-new-failure
          assert.deepEqual(cursors, [null, null, 'gap', 'earlier'])
          await retry.click()
          await message(earlier).waitFor()
          await retry.waitFor({ state: 'detached' })
          assert.deepEqual(cursors, [null, null, 'gap', 'earlier', 'earlier'])
          assert.equal(await gaps.count(), 1)
          await gaps.click()
        } else {
          await message(earlier).waitFor()
          // CHECK reading-boundary-preserved
          assert.equal(await retry.isEnabled(), true)
          assert.equal(await gaps.count(), 1)
          await retry.click()
        }
        await message(fill).waitFor()
        await retry.waitFor({ state: 'detached' })
        // CHECK reading-boundary-joined
        assert.deepEqual(cursors, [null, null, 'gap', 'earlier', ...(failEarlier ? ['earlier'] : []), 'gap'])
        assert.equal(await gaps.count(), 0)
        for (const t of [earlier, cached, fill, latest]) assert.equal(await message(t).count(), 1)
      } finally {
        fresh.resolve()
      }
    }),
  )
}

async function distantBookmark(page) {
  await page.route('**/targets/east/threads/shared/reading?*', (route) =>
    route.fulfill({
      json: {
        revision: 3,
        mark: { turn: 'far', item: 'far-reply', width: 360, block: 0, pages: 40, offset: 0, fraction: 0 },
      },
    }),
  )
}

for (const repeat of [false, true]) {
  test('书签查找未命中 · ' + (repeat ? '重复游标即停' : '原页深超出 32 页上限'), () =>
    workbench(async (ctx) => {
      const { page, open, chat } = ctx
      const cursors = []
      await distantBookmark(page)
      await page.route('**' + path + '*', (route) => {
        const n = cursors.push(cursor(route.request()))
        const next = repeat ? 'page-2' : 'page-' + (n + 1)
        return reply(ctx, route, [turn('part-' + n, '查找第 ' + n + ' 页')], next)
      })
      const last = page.waitForResponse(
        (res) =>
          new URL(res.url()).pathname === path && cursor(res.request()) === (repeat ? 'page-2' : 'page-32'),
      )
      await open()
      await (await last).finished()
      await button(chat, '加载更早消息').and(page.locator(':enabled')).waitFor()
      await tick(page)
      // CHECK reading-boundary-cap
      assert.deepEqual(cursors, [
        null,
        ...Array.from({ length: repeat ? 1 : 31 }, (_, i) => 'page-' + (i + 2)),
      ])
      assert.equal(await chat.getByText('查找第 1 页', { exact: true }).count(), 1)
      assert.equal(await chat.getByText('查找第 2 页', { exact: true }).count(), 0)
      assert.equal(await button(chat, '重试读取').count(), 0)
    }),
  )
}

test('在途书签补页时切换到同编号的另一目标，旧请求取消后拒绝不能撤掉新会话', () =>
  workbench(async (ctx) => {
    const { page, open, chat } = ctx
    await distantBookmark(page)
    const release = Promise.withResolvers()
    const cursors = []
    await page.route('**' + path + '*', async (route) => {
      const key = cursor(route.request())
      cursors.push(key)
      if (!key) return reply(ctx, route, [turn('now', '旧目标的首屏')], 'old')
      await release.promise
      return fail(route, 403)
    })
    try {
      const target = (req) => new URL(req.url()).pathname === path && cursor(req) === 'old'
      const pending = page.waitForRequest(target)
      await open()
      await pending
      const aborted = page.waitForEvent('requestfailed', { predicate: target })
      await open('项目 B')
      const current = chat.getByText('项目 B 最近消息', { exact: true })
      await current.waitFor()
      release.resolve()
      const request = await aborted
      await tick(page)
      // CHECK reading-boundary-switched
      assert.ok(request.failure())
      assert.deepEqual(cursors, [null, 'old'])
      assert.equal(await current.isVisible(), true)
      assert.equal(await chat.getByText('旧目标的首屏', { exact: true }).count(), 0)
      assert.equal(await button(page, '重试读取').count(), 0)
    } finally {
      release.resolve()
    }
  }))

test('同一失败预取页滚入视野不自动重试，点击加载更早消息才后退一页', () =>
  workbench(async (ctx) => {
    const { page, open, chat } = ctx
    const cursors = []
    await page.route('**' + path + '*', (route) => {
      const key = cursor(route.request())
      cursors.push(key)
      if (!key) return reply(ctx, route, [turn('now', '首屏仍可阅读。\n\n'.repeat(45))], 'older', true)
      if (cursors.length === 2) return fail(route, 503)
      return reply(ctx, route, [turn('older', '手动取回的旧页')])
    })
    await open()
    const older = button(chat, '加载更早消息')
    const retry = button(chat, '重试读取')
    await retry.waitFor()
    await page.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 600)
    await chat.hover()
    await page.mouse.wheel(0, -18000)
    await page.waitForFunction(() => document.querySelector('.transcript')?.scrollTop === 0)
    await tick(page)
    // CHECK reading-boundary-manual
    assert.deepEqual(cursors, [null, 'older'])
    assert.equal(await retry.isEnabled(), true)
    assert.equal(await older.isEnabled(), true)
    await older.click()
    await chat.getByText('手动取回的旧页', { exact: true }).waitFor()
    assert.deepEqual(cursors, [null, 'older', 'older'])
    assert.equal(await retry.count(), 0)
    assert.equal(await older.count(), 0)
  }))
