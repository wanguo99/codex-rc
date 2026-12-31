import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

async function notify(page, key, reply) {
  const ticket = key.repeat(32)
  const url = '**/notifications/open/' + ticket
  await page.route(url, (route) => route.fulfill(reply), { times: 1 })
  const received = page.waitForResponse(url)
  await page.evaluate((ticket) => {
    navigator.serviceWorker.dispatchEvent(
      new MessageEvent('message', { data: { type: 'rc-open-notice', ticket } }),
    )
  }, ticket)
  const response = await received
  assert.equal(response.status(), reply.status ?? 200)
  await response.finished()
  // Finish the browser's response handling before issuing another ticket.
  // Otherwise the earlier HTTP lookup itself may still be the only pending work.
  await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
}

async function delayedCatalog(ctx, replace) {
  const { page, sessionRow, controls, versions, b, row, deviceFilter } = ctx
  page.setDefaultTimeout(6500)
  ctx.updateAttention(false, undefined, false)
  // Hold the initial saved page before login. Both active targets can render
  // and subscribe while that page waits, regardless of the initial event order.
  const directory = '**/targets/west/threads?*'
  const release = Promise.withResolvers()
  const marker = '迟到目录已发布'
  await page.route(directory, async (route) => {
    await release.promise
    return route.fulfill({
      json: {
        targetId: 'west',
        epoch: versions.west.epoch,
        loadedIds: [b.id],
        loadedComplete: true,
        nextCursor: null,
        threads: [b, { ...row('notice-cold', marker), attached: false, status: 'notLoaded' }],
      },
    })
  })
  const expected = replace === 'select' ? '辅助项目' : replace === 'malformed' ? '项目 B' : '项目 A'
  const editor = page.getByLabel('会话消息输入', { exact: true })
  const draft = replace === 'select' ? '手动切换后的草稿' : '最初草稿'
  let current
  try {
    await Promise.all([page.waitForRequest(directory, { timeout: 12000 }), loginWorkspace(ctx)])
    await sessionRow('项目 A').locator('.thread-row').click()
    await controls.waitForLiveSelection('east', 'shared')
    await editor.fill('最初草稿')
    await notify(page, 'a', { json: { target: 'west', thread: 'shared' } })
    if (replace === 'select') {
      await sessionRow(expected).locator('.thread-row').click()
      await controls.waitForLiveSelection('east', 'auxiliary-id')
      await editor.fill(draft)
    } else if (replace === 'back') {
      await page.getByRole('button', { name: '返回会话列表', exact: true }).tap()
      await controls.waitForLiveSelection(undefined, undefined)
      await page.locator('.workspace.mobile-chat').waitFor({ state: 'detached' })
      assert.equal(await page.evaluate(() => history.state?.codexRcOpenSession ?? null), null)
    } else if (replace === 'malformed') {
      await page.evaluate(() =>
        navigator.serviceWorker.dispatchEvent(
          new MessageEvent('message', { data: { type: 'rc-open-notice', ticket: 'invalid' } }),
        ),
      )
    } else await notify(page, 'b', { status: 404, json: {} })
    current = controls.liveSelection
  } finally {
    release.resolve()
  }
  await sessionRow(marker).waitFor({ state: 'attached' })
  if (replace === 'back') {
    assert.equal(await page.locator('.workspace.mobile-chat').count(), 0)
    assert.equal(await page.evaluate(() => history.state?.codexRcOpenSession ?? null), null)
  }
  assert.equal(await page.locator('.chat-heading h2').textContent(), expected)
  if (replace === 'malformed') {
    await controls.waitForLiveSelection('west', 'shared')
    assert.equal(await deviceFilter.inputValue(), 'west')
    assert.equal(await editor.inputValue(), '')
  } else {
    assert.equal(await deviceFilter.inputValue(), '')
    assert.equal(controls.liveSelection, current)
    assert.equal(
      ctx.reads.some((path) => path.includes('/west/threads/shared/transcript')),
      false,
    )
  }
  if (replace === 'back') {
    // A subsequent valid ticket may reveal the original conversation again.
    await notify(page, 'c', { json: { target: 'east', thread: 'shared' } })
    await controls.waitForLiveSelection('east', 'shared')
    await page.locator('.workspace.mobile-chat').waitFor()
  }
  if (replace !== 'malformed') assert.equal(await editor.inputValue(), draft)
  assert.deepEqual(ctx.commandWrites, [])
  assert.deepEqual(ctx.interactionWrites, [])
  assert.deepEqual(ctx.lifecycleWrites, [])
}

test('W24-447: a later failed lookup cancels the previous notice waiting for its authorized directory', () =>
  withWorkspaceFixture((ctx) => delayedCatalog(ctx, 'failed')))
test('FE13.12: a late notice directory cannot replace a newer explicit selection and its draft', () =>
  withWorkspaceFixture((ctx) => delayedCatalog(ctx, 'select')))

test('W24-445/460: malformed notices leave a verified pending directory free to navigate once', () =>
  withWorkspaceFixture((ctx) => delayedCatalog(ctx, 'malformed')))

test('W24-447/455: supersession survives a workspace that is still loading', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, deviceFilter } = ctx
    page.setDefaultTimeout(7000)
    ctx.updateAttention(false, undefined, false)
    // WebKit can report a request for an immutable, memory-cached module
    // without invoking the route handler. Hold the first import too, so the
    // authenticated reload has to fetch the workspace before it can mount.
    const release = Promise.withResolvers()
    const asset = '**/assets/SessionWorkspace-*.js'
    let held = 0
    await page.route(asset, async (route) => {
      held++
      await release.promise
      return route.continue()
    })
    const loading = page.waitForRequest(asset)
    async function supersede() {
      try {
        await loading
        const reloading = page.waitForRequest(asset)
        await page.reload({ waitUntil: 'commit' })
        await reloading
        const shell = page.getByText('正在加载工作台…', { exact: true })
        await shell.waitFor()
        await notify(page, 'a', { json: { target: 'west', thread: 'shared' } })
        await notify(page, 'b', { status: 404, json: {} })
        assert.equal(held, 2)
        assert.ok(await shell.isVisible())
      } finally {
        release.resolve()
      }
    }
    await Promise.all([loginWorkspace(ctx), supersede()])
    await page.getByRole('button', { name: /加载更多会话/ }).waitFor()
    await page.evaluate(() => new Promise((done) => requestAnimationFrame(done)))
    assert.equal(await deviceFilter.inputValue(), '')
    assert.equal(await page.locator('.thread-row.selected').count(), 0)
    assert.equal(controls.liveSelection?.scope ?? null, null)
    assert.equal(
      ctx.reads.some((path) => path.includes('/west/threads/shared/transcript')),
      false,
    )
  }))

test('W24-766: a valid later ticket still replaces the original startup link', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, origin, deviceFilter } = ctx
    page.setDefaultTimeout(7000)
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    const ticket = 'x'.repeat(32)
    const release = Promise.withResolvers()
    await page.route('**/notifications/open/' + ticket, async (route) => {
      await release.promise
      return route.fulfill({ json: { target: 'west', thread: 'shared' } })
    })
    try {
      await page.goto(origin + '/?keep=1#target=east&thread=shared&notice=' + ticket)
      await controls.waitForLiveSelection('east', 'shared')
      assert.equal(await page.locator('.chat-heading h2').textContent(), '项目 A')
      assert.equal(new URL(page.url()).search, '?keep=1')
      assert.equal(new URL(page.url()).hash, '')
    } finally {
      release.resolve()
    }
    await controls.waitForLiveSelection('west', 'shared')
    assert.equal(await page.locator('.chat-heading h2').textContent(), '项目 B')
    assert.equal(await deviceFilter.inputValue(), 'west')
    assert.deepEqual(ctx.commandWrites, [])
  }))

const phone = { viewport: { width: 390, height: 844 }, hasTouch: true }

test('FE13.12 W24-457: mobile return discards an older directory without blocking a new notice', () =>
  withWorkspaceFixture((ctx) => delayedCatalog(ctx, 'back'), phone))

test('W24-458/460: leaving the archive for a notice must not cancel its own destination', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, created, row, statusFilter, sessionRow, controls } = ctx
    page.setDefaultTimeout(7000)
    ctx.updateAttention(false, undefined, false)
    created.push({
      target: 'west',
      archived: true,
      thread: { ...row('created-1', '归档项目'), attached: false, status: 'notLoaded' },
    })
    await loginWorkspace(ctx)
    await statusFilter.selectOption('archived')
    await sessionRow('归档项目').locator('.thread-row').tap()
    await page.locator('.chat-header').getByText('归档项目', { exact: true }).waitFor()
    await notify(page, 'd', { json: { target: 'east', thread: 'shared' } })
    await controls.waitForLiveSelection('east', 'shared')
    await page.locator('.workspace.mobile-chat .chat-header').getByText('项目 A', { exact: true }).waitFor()
    assert.equal(await ctx.deviceFilter.inputValue(), 'east')
    assert.deepEqual(ctx.lifecycleWrites, [])
    assert.deepEqual(ctx.commandWrites, [])
  }, phone))
