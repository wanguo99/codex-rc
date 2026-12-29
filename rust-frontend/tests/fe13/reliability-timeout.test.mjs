import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const message = '目标读取超时，请重试。'

// Leave the first continuation pending until the production client cancels
// the fetch. Its automatic retry reaches the fixture and receives a service
// error. Only an explicit retry can advance to the final page.
async function delayContinuation(page, suffix, initial, final) {
  const reads = []
  await page.route(
    (url) => url.pathname.endsWith(suffix),
    (route) => {
      const request = route.request()
      reads.push([request.method(), new URL(request.url()).searchParams.get('cursor')])
      const replies = [
        { json: initial },
        { status: 503, json: { code: 'TARGET_READ_UNAVAILABLE', detail: message } },
        { json: final },
      ]
      return route.fulfill(replies[reads.length - 1])
    },
  )
  await page.evaluate((suffix) => {
    const send = window.fetch.bind(window)
    const events = (window.continuationEvents = [])
    window.fetch = (url, init) => {
      const target = new URL(url, location.href)
      if (target.pathname.endsWith(suffix) && target.searchParams.has('cursor')) {
        events.push([performance.now(), target.search])
        if (events.length === 1) {
          return new Promise((_, reject) => {
            init.signal.addEventListener('abort', () => reject(init.signal.reason), { once: true })
          })
        }
      }
      return send(url, init)
    }
  }, suffix)
  return async (ctx, t) => {
    const events = await page.evaluate(() => window.continuationEvents)
    const elapsed = events[1][0] - events[0][0]
    t.diagnostic(suffix + ' automatic read retry after ' + Math.round(elapsed) + ' ms')
    assert.ok(elapsed >= 25000)
    assert.deepEqual(
      events.map(([, search]) => search),
      Array(3).fill(events[0][1]),
    )
    assert.deepEqual(reads, [
      ['GET', null],
      ['GET', 'older'],
      ['GET', 'older'],
    ])
    assert.deepEqual([ctx.commandWrites, ctx.lifecycleWrites], [[], []])
  }
}

async function directory(ctx, t) {
  const { page, versions } = ctx
  await loginWorkspace(ctx)
  const scope = { targetId: 'west', epoch: versions.west.epoch }
  const check = await delayContinuation(
    page,
    '/targets/west/directories',
    { ...scope, paths: ['/fixture/first'], nextCursor: 'older' },
    { ...scope, paths: ['/fixture/second'], nextCursor: null },
  )
  await button(page, '新建会话').click()
  const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  await dialog.getByLabel('新建会话连接').selectOption('west')
  await button(dialog, '工作目录').click()
  await dialog.getByRole('radio', { name: /first/ }).check()
  const more = button(dialog, '加载更多目录')
  await more.click()
  await dialog.getByRole('alert').filter({ hasText: message }).waitFor({ timeout: 35000 })
  assert.equal(await dialog.getByLabel('已选工作目录').innerText(), '/fixture/first')
  assert.equal(await dialog.getByRole('radio').count(), 1)
  await more.click()
  await dialog.getByRole('radio', { name: /second/ }).waitFor()
  assert.equal(await more.count(), 0)
  assert.equal(await dialog.getByLabel('已选工作目录').innerText(), '/fixture/first')
  await check(ctx, t)
}

async function execution(ctx, t) {
  const { page, versions } = ctx
  ctx.updateAttention(false, undefined, false)
  const turns = ['past', 'latest'].map((id) => ({
    id,
    status: 'completed',
    hasActivity: id === 'past',
    items: [{ id: id + '-item', type: 'agentMessage', text: id }],
  }))
  await page.route('**/threads/shared/transcript*', (route) =>
    route.fulfill({
      json: { targetId: 'east', epoch: versions.east.epoch, threadId: 'shared', turns, nextCursor: null },
    }),
  )
  await loginWorkspace(ctx)
  const entry = (id) => ({ id, text: id, type: 'commandExecution', status: 'completed' })
  const check = await delayContinuation(
    page,
    '/turns/past/activity',
    { items: [entry('newest')], nextCursor: 'older' },
    { items: [entry('earlier')], nextCursor: null },
  )
  await ctx.sessionRow('项目 A').locator('.thread-row').click()
  await button(page, '执行记录').click()
  const panel = page.locator('.turn-activity')
  const more = button(panel, '加载更早执行记录')
  await more.click()
  await panel.getByRole('alert').filter({ hasText: message }).waitFor({ timeout: 35000 })
  const rows = panel.locator('.tool-item pre')
  assert.deepEqual(await rows.allTextContents(), ['newest'])
  await button(panel, '重试').click()
  await panel.getByText('earlier', { exact: true }).waitFor()
  assert.deepEqual(await rows.allTextContents(), ['earlier', 'newest'])
  assert.equal(await more.count(), 0)
  await check(ctx, t)
}

test(
  'FE13.6 W11-044 W14-049 client read deadlines preserve each cursor through automatic and explicit retry',
  { timeout: 60000 },
  (t) => Promise.all([directory, execution].map((run) => withWorkspaceFixture((ctx) => run(ctx, t)))),
)
