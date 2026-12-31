import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { openSessionMenu } from '../session-inspection.mjs'
import { sendLiveFrame } from '../live-transcript.mjs'

test('chat: fullscreen centers desktop replies at the saved content width', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    ctx.updateAttention(false, undefined, false)
    await page.setViewportSize({ width: 1600, height: 900 })
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    const reply = page.locator('.transcript .message.agent .bubble').first()
    await reply.waitFor()
    for (const percent of [60, 80, 100]) {
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      const dialog = page.getByRole('dialog', { name: '系统设置' })
      await dialog.getByRole('slider', { name: '桌面正文宽度' }).fill(String(percent))
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      await dialog.getByRole('button', { name: '关闭设置', exact: true }).click()
      await dialog.waitFor({ state: 'hidden' })
      await page.getByRole('button', { name: '窗口内全屏' }).click()
      await page.locator('.workspace.chat-fullscreen').waitFor()
      const box = await reply.boundingBox()
      const available = await page.locator('.chat .transcript').evaluate((el) => el.clientWidth)
      assert.ok(Math.abs(box.width - (available * percent) / 100) < 2, JSON.stringify(box))
      assert.ok(Math.abs(box.x + box.width / 2 - 800) < 1, JSON.stringify(box))
      await page.getByRole('button', { name: '退出全屏' }).click()
    }
  })
})

test('chat: fullscreen preserves drafts and shows the complete working directory on narrow screens', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, a } = ctx
    page.setDefaultTimeout(6000)
    ctx.updateAttention(false, undefined, false)
    a.cwd = '/fixture/workspace/' + 'deep-directory-'.repeat(6) + 'project'
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    const input = page.getByLabel('会话消息输入')
    await input.fill('未发送的阅读草稿')
    assert.equal(await page.locator('.chat-device').textContent(), 'east')
    assert.equal((await page.locator('.chat-header').textContent()).includes(a.cwd), false)
    assert.equal(await page.getByRole('button', { name: 'SSH 终端' }).count(), 0)
    assert.deepEqual(
      await page
        .locator('.chat-header .header-more')
        .evaluateAll((items) => items.map((el) => el.getAttribute('aria-label'))),
      ['工作计划', '窗口内全屏', '当前会话更多操作'],
    )
    const enter = page.getByRole('button', { name: '窗口内全屏' })
    const exit = page.getByRole('button', { name: '退出全屏' })
    const list = page.locator('aside.sessions')
    const chat = page.locator('main.chat')
    await page.setViewportSize({ width: 860, height: 890 })
    await page.evaluate(() => {
      window.fullscreenCalls = 0
      Object.defineProperty(document, 'fullscreenEnabled', { value: true, configurable: true })
      document.documentElement.requestFullscreen = async () => {
        window.fullscreenCalls++
      }
    })
    const width = (await chat.boundingBox()).width
    await enter.click()
    await page.locator('.workspace.chat-fullscreen').waitFor()
    await list.waitFor({ state: 'hidden' })
    assert.equal(await page.locator('.rail').isVisible(), false)
    assert.ok((await chat.boundingBox()).width > width)
    assert.deepEqual(await chat.boundingBox(), { x: 0, y: 0, width: 860, height: 890 })
    assert.equal(await page.evaluate(() => window.fullscreenCalls), 0)
    await input.waitFor()
    assert.equal(await input.inputValue(), '未发送的阅读草稿')
    await page.getByRole('button', { name: '收起输入区' }).click()
    await input.waitFor({ state: 'hidden' })
    await page.getByRole('button', { name: '展开输入区' }).click()
    assert.equal(await input.inputValue(), '未发送的阅读草稿')
    await exit.click()
    await list.waitFor()
    assert.equal((await chat.boundingBox()).width, width)
    assert.equal(await input.inputValue(), '未发送的阅读草稿')
    await page.evaluate(() =>
      Object.defineProperty(document, 'fullscreenEnabled', { value: false, configurable: true }),
    )
    await enter.click()
    await page.keyboard.press('Escape')
    await list.waitFor()
    assert.equal(await page.getByRole('dialog').count(), 0)
    await page.setViewportSize({ width: 320, height: 568 })
    await enter.waitFor({ state: 'detached' })
    const blank = page.getByRole('region', { name: '会话消息', exact: true })
    const tapBlank = () => blank.click({ position: { x: 2, y: 30 } })
    await tapBlank()
    await input.waitFor({ state: 'hidden' })
    assert.equal(await page.getByRole('button', { name: '展开输入区' }).count(), 0)
    assert.equal(await page.locator('.session-status-bar').isVisible(), false)
    await tapBlank()
    await input.waitFor()
    assert.equal(await input.inputValue(), '未发送的阅读草稿')
    const menu = await openSessionMenu(page)
    const path = menu.locator('.menu-session-directory')
    assert.equal(await path.textContent(), a.cwd)
    assert.ok(
      await path.evaluate(
        (el) =>
          el.scrollWidth <= el.clientWidth &&
          el.getBoundingClientRect().top >= el.previousElementSibling.getBoundingClientRect().bottom,
      ),
    )
    await page.keyboard.press('Escape')
    await menu.waitFor({ state: 'hidden' })
    assert.equal(await page.locator('.chat-header').isVisible(), true)
    await page.getByRole('button', { name: '返回会话列表' }).click()
    await list.waitFor()
    const verified = Promise.withResolvers()
    await page.route('**/targets/east/threads/shared/control', async (route) => {
      await verified.promise
      return route.fallback()
    })
    try {
      await sessionRow('项目 A').click()
      await page.locator('.workspace:not(.chat-fullscreen)').waitFor()
      await input.waitFor()
      assert.equal(await input.isDisabled(), true)
      assert.equal(await input.inputValue(), '')
    } finally {
      verified.resolve()
    }
    await page.locator('.attach-button:enabled').waitFor()
    assert.equal(await input.inputValue(), '未发送的阅读草稿')
    assert.equal(ctx.commandWrites.length, 0)
  })
})

test('chat: jump to a long reply, hold the reading position, and restore tail following', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, controls, updateAttention } = ctx
    updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    const start = page.getByRole('button', { name: '跳到回复开头' })
    const latest = page.getByRole('button', { name: '跳到最新消息' })
    const pane = page.locator('.transcript')
    async function scrollUp() {
      // Font loading and live layout can still resize the pane after the
      // reply becomes visible. Verify that a real upward scroll is possible.
      await pane.evaluate(async (el) => {
        await document.fonts.ready
        let last = ''
        for (let frame = 0; frame < 60; frame++) {
          await new Promise((resolve) => requestAnimationFrame(resolve))
          const geometry = [el.scrollTop, el.scrollHeight, el.clientHeight].join('/')
          if (el.scrollTop >= 160 && geometry === last) return
          last = geometry
        }
        throw new Error('Transcript not ready to scroll (top/height/viewport): ' + last)
      })
      await pane.hover()
      await page.mouse.wheel(0, -160)
      await page.waitForFunction(() => {
        const el = document.querySelector('.transcript')
        return el.scrollHeight - el.clientHeight - el.scrollTop >= 100
      })
    }
    async function checkJumpPositions() {
      await scrollUp()
      await latest.waitFor()
      const [area, up, down] = await Promise.all([
        pane.boundingBox(),
        start.boundingBox(),
        latest.boundingBox(),
      ])
      assert.ok(up.y > area.y && up.y - area.y <= 50)
      assert.ok(up.y + up.height < down.y)
      assert.ok(Math.abs(up.x + up.width - down.x - down.width) < 1)
      assert.ok(Math.abs(area.x + area.width - up.x - up.width - 14) < 1)
      assert.ok(Math.abs(area.y + area.height - down.y - down.height - 10) < 1)
      await page.mouse.move(0, 0)
      for (const button of [start, latest]) {
        assert.ok(await button.evaluate((el) => Number(getComputedStyle(el).opacity) < 1))
      }
    }
    const reply = pane.locator('.message.agent').filter({ hasText: '长回复首句' })
    const stream = (patch, reset = false) =>
      sendLiveFrame(controls, reset, [
        {
          id: 'turn',
          status: 'inProgress',
          items: [{ id: 'long-reply', type: 'agentMessage', status: 'inProgress', ...patch }],
        },
      ])
    const slider = page.getByRole('slider', { name: '当前回复阅读进度' })
    async function scrub() {
      await scrollUp()
      await slider.waitFor({ timeout: 3000 })
      const box = await slider.boundingBox()
      const x = box.x + box.width / 2
      const touch =
        page.viewportSize().width < 500 && page.context().browser().browserType().name() === 'chromium'
          ? await page.context().newCDPSession(page)
          : null
      if (touch) {
        await touch.send('Input.dispatchTouchEvent', {
          type: 'touchStart',
          touchPoints: [{ x, y: box.y + box.height - 8 }],
        })
        await touch.send('Input.dispatchTouchEvent', {
          type: 'touchMove',
          touchPoints: [{ x, y: box.y + box.height / 2 }],
        })
      } else {
        await page.mouse.move(x, box.y + box.height - 8)
        await page.mouse.down()
        await page.mouse.move(x, box.y + box.height / 2, { steps: 8 })
      }
      await page.locator('.reply-track output').waitFor({ timeout: 2000 })
      // seek() moves the pane immediately, then publishes progress on the next frame.
      await slider.evaluate(() => new Promise(requestAnimationFrame))
      assert.ok(Math.abs(Number(await slider.getAttribute('aria-valuenow')) - 50) < 2)
      const area = await pane.boundingBox()
      const body = await reply.boundingBox()
      assert.ok(Math.abs(body.y + body.height / 2 - area.y - area.height / 2) < body.height * 0.02)
      if (touch) {
        await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
        await touch.detach()
      } else await page.mouse.up()
      await slider.press('Home')
      await start.waitFor({ state: 'detached', timeout: 2000 })
      await slider.press('End')
      await start.waitFor({ timeout: 2000 })
      await slider.press('ArrowUp')
      await slider.blur()
      await latest.click({ timeout: 2000 })
      await latest.waitFor({ state: 'detached' })
    }
    stream({ text: '长回复首句' }, true)
    await reply.waitFor()
    assert.equal(await slider.count(), 0)
    assert.equal(await start.count(), 0)
    await scrollUp()
    await latest.waitFor()
    await latest.click()
    await latest.waitFor({ state: 'detached' })
    stream({ delta: '\n\n继续阅读'.repeat(65) })
    await start.waitFor()
    await scrub()
    await checkJumpPositions()
    // A second scroll renews the delay, even when both actions remain available.
    await page.waitForTimeout(1800)
    await scrollUp()
    await page.waitForTimeout(1500)
    assert.ok(await start.isVisible())
    assert.ok(await latest.isVisible())
    await start.waitFor({ state: 'hidden', timeout: 3000 })
    await latest.waitFor({ state: 'hidden', timeout: 1000 })
    assert.ok(await slider.isHidden())
    await scrollUp()
    await start.waitFor({ timeout: 2000 })
    await latest.waitFor({ timeout: 2000 })
    await start.click()
    await start.waitFor({ state: 'detached' })
    await latest.waitFor()
    const top = async () => (await reply.boundingBox()).y - (await pane.boundingBox()).y
    assert.ok(Math.abs((await top()) - 8) < 2)
    stream({ delta: '\n\n末尾新增' })
    await reply.getByText('末尾新增', { exact: true }).waitFor()
    assert.ok(Math.abs((await top()) - 8) < 2)
    await page.setViewportSize({ width: 375, height: 750 })
    await page.locator('.workspace.mobile-layout .transcript').waitFor()
    // The desktop list may briefly squeeze the reply before the mobile layout takes over.
    await latest.click({ trial: true })
    assert.ok(Math.abs((await top()) - 8) < 2)
    await latest.click()
    await latest.waitFor({ state: 'detached' })
    await start.waitFor()
    await page.waitForFunction(() => {
      const el = document.querySelector('.transcript')
      return el.scrollHeight - el.scrollTop - el.clientHeight < 2
    })
    await scrub()
    await checkJumpPositions()
    await latest.focus()
    await page.waitForTimeout(3300)
    assert.ok(await latest.isVisible())
    await pane.focus()
    await latest.waitFor({ state: 'hidden', timeout: 1500 })
    stream({ delta: '\n\n静止期间追加' })
    await reply.getByText('静止期间追加', { exact: true }).waitFor()
    await page.waitForTimeout(200)
    assert.ok(await latest.isHidden())
    await scrollUp()
    await start.click({ timeout: 2000 })
    await latest.waitFor()
    assert.ok(Math.abs((await top()) - 8) < 2)
    await latest.click()
    await latest.waitFor({ state: 'detached' })
    stream({ delta: '\n\n跟随输出' })
    await reply.getByText('跟随输出', { exact: true }).waitFor()
    await page.waitForFunction(() => {
      const el = document.querySelector('.transcript')
      return el.scrollHeight - el.scrollTop - el.clientHeight < 2
    })
  })
})

test('transcript: malformed message metadata requests one snapshot only for the current subscription', async (t) => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, controls } = ctx
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    const initial = controls.liveSelection.subscription
    const errors = []
    page.on('pageerror', (error) => errors.push(error.message))
    const frame = (payload) => [
      { id: 'turn', status: 'inProgress', items: [{ id: 'input-marker', type: 'userMessage', ...payload }] },
    ]
    const malformed = frame({ text: '[image]', imageLines: { length: 1 } })
    sendLiveFrame(controls, true, frame({ text: '消息 A', clientId: null, imageLines: null }))
    sendLiveFrame(controls, false, malformed, undefined, initial - 1)
    sendLiveFrame(controls, false, frame({ delta: 'B' }), undefined, initial)
    await page.getByText('消息 AB', { exact: true }).waitFor({ timeout: 3000 })
    assert.equal(controls.liveSelection.subscription, initial)

    sendLiveFrame(controls, false, malformed)
    await t.waitFor(() => assert.equal(controls.liveSelection.subscription, initial + 1), { timeout: 3000 })
    sendLiveFrame(controls, true, malformed)
    sendLiveFrame(controls, false, frame({ delta: '忽略' }))
    sendLiveFrame(controls, true, frame({ text: '重建 A', clientId: '', imageLines: [] }))
    sendLiveFrame(controls, false, frame({ delta: 'B' }))
    await page.getByText('重建 AB', { exact: true }).waitFor({ timeout: 3000 })
    assert.equal(controls.liveSelection.subscription, initial + 1)
    assert.equal(controls.mostSockets, 1)
    assert.deepEqual(errors, [])
    assert.equal(ctx.commandWrites.length, 0)
  })
})

const firstOlder = 'opaque/+first=?'
const oldest = 'opaque-last'
// Scrolling a button into view can independently trigger top-edge loading.
async function activateOlder(button) {
  await button.evaluate((el) => el.focus({ preventScroll: true }))
  await button.press('Enter')
}

function historyTurn(id, text) {
  return {
    id,
    status: 'completed',
    items: [{ id: id + '-reply', type: 'agentMessage', text }],
  }
}

async function withRecovery(t, check) {
  await withWorkspaceFixture(
    async (ctx) => {
      const { controls, page, sessionRow, versions } = ctx
      page.setDefaultTimeout(6500)
      ctx.updateAttention(false, undefined, false)
      const requests = []
      const turns = Array.from({ length: 14 }, (_, i) => historyTurn('segment-' + i, '断线记录 ' + i))
      const state = { latest: 3, failure: 0 }
      await page.route('**/targets/east/threads/shared/transcript*', (route) => {
        const cursor = new URL(route.request().url()).searchParams.get('cursor')
        requests.push(cursor)
        if (state.failure)
          return route.fulfill({
            status: state.failure,
            headers: { 'Retry-After': '1' },
            json: { detail: '合成读取失败', code: 'HTTP_' + state.failure },
          })
        const end = cursor ? Number(cursor) : state.latest + 1
        const start = Math.max(0, end - (cursor ? 2 : 1))
        return route.fulfill({
          json: {
            targetId: 'east',
            threadId: 'shared',
            epoch: versions.east.epoch,
            turns: turns.slice(start, end),
            nextCursor: start ? String(start) : null,
            prefetchOlder: !cursor && state.latest > 3,
          },
        })
      })
      const advertise = (supported = true) => {
        controls.eventSocket.send(
          JSON.stringify({
            type: 'targets.changed',
            schemaVersion: 2,
            targets: versions,
            ...(supported && { transcriptRecoveryV1: true }),
          }),
        )
      }
      const reconnect = async (supported = true) => {
        const first = controls.eventSocket
        controls.liveSelection = null
        await first.close({ code: 1001 })
        await t.waitFor(() => assert.ok(controls.eventSocket !== first), { timeout: 6500 })
        advertise(supported)
        await controls.waitForLiveSelection('east', 'shared')
        assert.equal(controls.liveSelection.transcriptRecoveryV1, supported ? true : undefined)
      }
      const send = (generation, data, selection = controls.liveSelection) => {
        const { scope, subscription } = selection
        controls.eventSocket.send(
          JSON.stringify({
            type: 'transcript.live',
            schemaVersion: 2,
            subscription,
            targetId: scope.target,
            epoch: scope.epoch,
            threadId: scope.threadId,
            streamId: generation.repeat(32),
            reset: true,
            resetReason: 'initial',
            seq: 1,
            ...data,
          }),
        )
      }
      await loginWorkspace(ctx)
      await t.waitFor(() => assert.ok(controls.eventSocket))
      advertise()
      await sessionRow('项目 A').locator('.thread-row').click()
      const pane = page.locator('.transcript')
      const row = (i) => pane.getByText('断线记录 ' + i, { exact: true })
      await row(3).waitFor()
      await controls.waitForLiveSelection('east', 'shared')
      assert.equal(controls.liveSelection.transcriptRecoveryV1, true)
      const editor = page.getByLabel('会话消息输入')
      await editor.fill('未发送草稿')
      send('a', { turns: [turns[3]] })
      await check({ ...ctx, state, requests, turns, send, reconnect, pane, row })
      assert.equal(await editor.inputValue(), '未发送草稿')
      assert.equal(ctx.commandWrites.length, 0)
      assert.equal(ctx.lifecycleWrites.length, 0)
      assert.equal(ctx.interactionWrites.length, 0)
    },
    { holdVersions: () => true, viewport: { width: 390, height: 844 } },
  )
}

test('recovery: duplicates, generation changes and missing predecessors require at most one reset', (t) =>
  withRecovery(t, async ({ controls, pane, requests, send, turns, reconnect }) => {
    const initial = controls.liveSelection
    const row = turns[3]
    const patch = (seq, text, baseSeq = seq - 1) => ({
      reset: false,
      resetReason: undefined,
      seq,
      baseSeq,
      turns: [
        {
          ...row,
          status: 'inProgress',
          items: [{ id: row.items[0].id, type: 'agentMessage', delta: text }],
        },
      ],
    })
    send('a', patch(2, 'A'))
    send('a', patch(2, 'A'))
    send('a', { turns: [row] })
    send('a', { ...patch(2, '', 2), turns: [], activity: null })
    send('a', patch(3, 'B'))
    await pane.getByText('断线记录 3AB', { exact: true }).waitFor()
    assert.equal(controls.liveSelection, initial)
    send('a', patch(5, '越序'), initial)
    send('a', patch(6, '越序'), initial)
    await t.waitFor(() => assert.equal(controls.liveSelection.subscription, initial.subscription + 1))
    send('a', patch(4, '旧消息'), initial)
    send('b', { turns: [historyTurn(row.id, '断线记录 3ABC')] })
    send('b', patch(2, 'D'))
    await pane.getByText('断线记录 3ABCD', { exact: true }).waitFor()
    assert.equal(requests.length, 1)
    await reconnect(false)
    sendLiveFrame(controls, true, [historyTurn(row.id, '断线记录 3ABCDE')])
    await pane.getByText('断线记录 3ABCDE', { exact: true }).waitFor()
    assert.equal(requests.length, 1)
  }))

test('recovery: a two-turn disconnected window bridges at most two HTTP pages and keeps manual cursors', (t) =>
  withRecovery(t, async ({ requests, row, state, reconnect, send, turns, pane }) => {
    const original = await row(3).elementHandle()
    state.latest = 9
    await reconnect()
    send('b', { turns: turns.slice(8, 10) })
    await row(9).waitFor()
    await row(7).waitFor()
    assert.deepEqual(requests, [null, null, '9'])
    const gap = pane.getByRole('button', { name: /加载中间记录/ })
    await gap.click()
    await row(5).waitFor()
    await gap.click()
    await gap.waitFor({ state: 'detached' })
    await row(4).waitFor()
    await activateOlder(pane.getByRole('button', { name: '加载更早消息' }))
    await row(1).waitFor()
    assert.deepEqual(requests, [null, null, '9', '7', '5', '3'])
    assert.ok(await original.evaluate((el) => el.isConnected))
    for (let i = 1; i <= 9; i++) assert.equal(await row(i).count(), 1)
  }))

test('recovery: overlapping resumes skip HTTP and a throttled gap stays manual without disrupting live text', (t) =>
  withRecovery(t, async ({ requests, row, state, send, turns, pane }) => {
    send('a', { seq: 2, resetReason: 'reattach', turns: turns.slice(3, 5) })
    await row(4).waitFor()
    assert.deepEqual(requests, [null])
    state.latest = 6
    state.failure = 429
    // A skipped reset may hide the server's overlap with its previous send.
    send('a', { seq: 4, resetReason: 'window', turns: [turns[6]] })
    const retry = pane.getByRole('button', { name: '重试读取' })
    await retry.waitFor()
    send('a', { seq: 5, resetReason: 'window', turns: turns.slice(6, 8) })
    await row(7).waitFor()
    await row(3).waitFor()
    await pane.page().waitForTimeout(1350)
    assert.deepEqual(requests, [null, null])
    state.failure = 0
    await retry.click()
    await row(5).waitFor()
    await retry.waitFor({ state: 'detached' })
    assert.deepEqual(requests, [null, null, null, '6'])
    assert.equal(await pane.getByRole('button', { name: /加载中间记录/ }).count(), 0)
  }))

// Hold the continuation open so the first paint, scroll and cancellation can
// be checked against a real in-flight request, without a fixed network delay.
async function withOpeningHistory(scenario, check) {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, versions } = ctx
    page.setDefaultTimeout(6000)
    ctx.updateAttention(false, undefined, false)
    const archived = scenario === 'archived'
    const targetId = archived ? 'west' : 'east'
    const threadId = archived ? 'created-1' : 'shared'
    const title = archived ? '归档阅读夹具' : '项目 A'
    if (archived)
      ctx.created.push({
        target: targetId,
        archived,
        thread: { ...ctx.row(threadId, title), attached: false, status: 'notLoaded' },
      })
    const path = '**/targets/' + targetId + '/threads/' + threadId
    const scope = { targetId, threadId, epoch: versions[targetId].epoch }
    const cursors = []
    const gate = Promise.withResolvers()
    const newest = historyTurn('new', '最新一轮\n\n' + '当前回复正文。\n\n'.repeat(50))
    const prior = [historyTurn('early', '较早一轮'), historyTurn('previous', '前一轮')]
    const button = page.getByRole('button', { name: '加载更早消息' })
    const pane = page.locator('.transcript')
    const latest = pane.getByText('最新一轮', { exact: true })
    const received = pane.getByText('前一轮', { exact: true })
    await page.route(path + '/transcript*', async (route) => {
      const params = new URL(route.request().url()).searchParams
      assert.equal(params.get('archived'), String(archived))
      const cursor = params.get('cursor')
      if (!cursor)
        return route.fulfill({
          json: {
            ...scope,
            turns: [newest],
            nextCursor: scenario === 'no cursor' ? null : firstOlder,
            prefetchOlder: scenario !== 'no flag',
          },
        })
      cursors.push(cursor)
      if (cursors.length === 1) {
        await gate.promise
        if (typeof scenario === 'number')
          return route.fulfill({
            status: scenario,
            headers: { 'retry-after': '1' },
            json: { detail: '合成补读失败', code: 'TARGET_READ_UNAVAILABLE' },
          })
      }
      return route.fulfill({
        json: {
          ...scope,
          turns: cursor === firstOlder ? prior : [historyTurn('last', '最早一轮')],
          nextCursor: cursor === firstOlder ? oldest : null,
          // A malformed repeated hint on a continuation cannot start a loop.
          prefetchOlder: true,
        },
      })
    })
    if (scenario === 'bookmark' || scenario === 503) {
      await page.route(path + '/reading?*', (route) =>
        route.fulfill({
          json: {
            revision: 3,
            mark: {
              turn: 'previous',
              item: 'previous-reply',
              width: 0,
              block: 0,
              pages: 2,
              offset: 0,
              fraction: 0,
            },
          },
        }),
      )
    }
    try {
      await loginWorkspace(ctx)
      if (archived) await ctx.statusFilter.selectOption('archived')
      await sessionRow(title).locator('.thread-row').click()
      await latest.waitFor()
      if (!scenario.startsWith?.('no ')) {
        await button.and(page.locator(':disabled')).waitFor()
        await page.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 300)
      }
      await check({ ...ctx, pane, latest, received, button, cursors, release: gate.resolve })
      assert.deepEqual(ctx.lifecycleWrites, [])
      assert.deepEqual(ctx.commandWrites, [])
    } finally {
      gate.resolve()
    }
  })
}

for (const scenario of ['tail', 'scrolled', 'bookmark', 'archived']) {
  test('transcript: prefetch one earlier page after first paint · ' + scenario, () =>
    withOpeningHistory(scenario, async ({ page, pane, latest, received, button, cursors, release }) => {
      const tailDistance = () => pane.evaluate((el) => el.scrollHeight - el.scrollTop - el.clientHeight)
      assert.equal(await received.count(), 0)
      await pane.evaluate(() => document.fonts.ready)
      if (scenario === 'scrolled') {
        await pane.evaluate((el) => {
          el.dispatchEvent(new WheelEvent('wheel', { deltaY: -250 }))
          el.scrollTop -= 250
          el.dispatchEvent(new Event('scroll'))
        })
        assert.ok((await tailDistance()) > 200)
      }
      const offset = () => latest.evaluate((el) => el.getBoundingClientRect().top)
      const before = await offset()
      release()
      await received.waitFor()
      await button.and(page.locator(':enabled')).waitFor()
      assert.deepEqual(cursors, [firstOlder])
      if (scenario === 'scrolled') assert.ok(Math.abs((await offset()) - before) < 3)
      else if (scenario === 'bookmark') {
        await page.waitForFunction(() => {
          const view = document.querySelector('.transcript')
          const block = view.querySelector('[data-message-key*="previous"] p')
          return block && Math.abs(block.getBoundingClientRect().top - view.getBoundingClientRect().top) < 3
        })
      } else assert.ok(Math.abs(await tailDistance()) < 2)
      await activateOlder(button)
      await pane.getByText('最早一轮', { exact: true }).waitFor()
      assert.deepEqual(cursors, [firstOlder, oldest])
      assert.equal(await pane.locator('.message.agent').count(), 4)
    }),
  )
}

for (const status of [429, 503]) {
  test('transcript: prefetch failures wait for manual pagination · ' + status, () =>
    withOpeningHistory(status, async ({ page, pane, button, latest, received, cursors, release }) => {
      release()
      await button.and(page.locator(':enabled')).waitFor()
      if (status === 503)
        await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.version === 3)
      assert.deepEqual(cursors, [firstOlder])
      assert.equal(await latest.isVisible(), true)
      assert.equal(await received.count(), 0)
      await page.getByText(/更早记录暂未加载/).waitFor()
      const retry = page.getByRole('button', { name: '重试读取' })
      // Bringing the button into view must not issue a request before activation.
      await retry.evaluate((el) => el.scrollIntoView({ block: 'start' }))
      await pane.evaluate(
        () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
      )
      assert.deepEqual(cursors, [firstOlder])
      assert.equal(await retry.isEnabled(), true)
      await retry.click()
      await received.waitFor()
      assert.equal(await page.getByText(/更早记录暂未加载/).count(), 0)
      assert.deepEqual(cursors, [firstOlder, firstOlder])
    }),
  )
}

for (const scenario of ['no cursor', 'no flag']) {
  test('transcript: prefetch needs an explicit hint and a cursor · ' + scenario, () =>
    withOpeningHistory(scenario, async ({ page, button, cursors, release }) => {
      release()
      if (scenario === 'no flag') await button.and(page.locator(':enabled')).waitFor()
      else assert.equal(await button.count(), 0)
      assert.deepEqual(cursors, [])
    }),
  )
}

test('transcript: prefetch authorization denial clears the selected page', () =>
  withOpeningHistory(403, async ({ latest, received, release }) => {
    release()
    await latest.waitFor({ state: 'detached' })
    assert.equal(await received.count(), 0)
  }))

test('transcript: prefetch is cancelled on a switch to another target with the same thread ID', () =>
  withOpeningHistory('switch', async ({ page, sessionRow, latest, received, release }) => {
    await sessionRow('项目 B').locator('.thread-row').click()
    const replacement = page.getByText('项目 B 最近消息', { exact: true })
    await replacement.waitFor()
    release()
    await latest.waitFor({ state: 'detached' })
    assert.equal(await received.count(), 0)
    assert.equal(await replacement.isVisible(), true)
  }))

test('chat: sending across a one-turn page keeps loaded messages and their older cursor', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, commandWrites } = ctx
    ctx.updateAttention(false, undefined, false)
    const turns = ['最早记录', '较早记录', '前一轮记录', '发送前记录', '发送后回复'].map((text, i) =>
      historyTurn(String(i), text),
    )
    const cursors = []
    await page.route('**/targets/east/threads/shared/transcript*', (route) => {
      const cursor = new URL(route.request().url()).searchParams.get('cursor')
      if (cursor) cursors.push(cursor)
      const end = cursor ? Number(cursor) : commandWrites.length ? 5 : 4
      const start = Math.max(0, end - (cursor ? 2 : 1))
      return route.fulfill({
        json: {
          targetId: 'east',
          epoch: ctx.versions.east.epoch,
          threadId: 'shared',
          turns: turns.slice(start, end),
          nextCursor: start ? String(start) : null,
          prefetchOlder: !cursor,
        },
      })
    })
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    const pane = page.locator('.transcript')
    const earlier = pane.getByText('较早记录', { exact: true })
    await earlier.waitFor()
    const original = await earlier.elementHandle()
    await page.getByLabel('会话消息输入').fill('发送新消息')
    await page.locator('button.send').click()
    await pane.getByText('发送后回复', { exact: true }).waitFor({ timeout: 6000 })
    assert.ok(await original.evaluate((node) => node.isConnected))
    await activateOlder(page.getByRole('button', { name: '加载更早消息' }))
    await pane.getByText('最早记录', { exact: true }).waitFor({ timeout: 3000 })
    assert.deepEqual(cursors, ['3', '4', '1'])
    assert.equal(commandWrites.length, 1)
    for (const turn of turns)
      assert.equal(await pane.getByText(turn.items[0].text, { exact: true }).count(), 1)
  }))

test('chat: rolling live windows retain prior turns without rereading on a confirmed native echo', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, sessionRow, commandWrites } = ctx
    ctx.updateAttention(false, undefined, false)
    let reads = 0
    const turns = Array.from({ length: 6 }, (_, i) => historyTurn('rolling-' + i, '滚动回显 ' + i))
    await page.route('**/targets/east/threads/shared/transcript*', (route) => {
      reads++
      return route.fulfill({
        json: {
          targetId: 'east',
          threadId: 'shared',
          epoch: ctx.versions.east.epoch,
          turns: [turns[0]],
          nextCursor: null,
        },
      })
    })
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    const pane = page.locator('.transcript')
    const row = (i) => pane.getByText('滚动回显 ' + i, { exact: true })
    await row(0).waitFor()
    await controls.waitForLiveSelection('east', 'shared')
    await page.getByLabel('会话消息输入').fill('实时提问')
    const written = page.waitForResponse('**/targets/east/threads/shared/messages')
    await page.locator('button.send').click()
    await written
    turns[1].items.unshift({
      id: 'user-1',
      type: 'userMessage',
      text: '实时提问',
      clientId: commandWrites[0].body.operationId,
    })
    for (let i = 1; i < turns.length; i++) {
      sendLiveFrame(controls, true, turns.slice(i - 1, i + 1))
      await row(i).waitFor({ timeout: 2500 })
    }
    await page.waitForTimeout(2200)
    assert.equal(reads, 1)
    assert.equal(await pane.getByText('实时提问', { exact: true }).count(), 1)
    for (const i of turns.keys()) assert.equal(await row(i).count(), 1)
  }))

test('chat: a disconnected live tail can be joined without replacing the original oldest cursor', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, sessionRow } = ctx
    ctx.updateAttention(false, undefined, false)
    page.setDefaultTimeout(6000)
    const turns = Array.from({ length: 7 }, (_, i) => historyTurn('partial-' + i, '片段 ' + i))
    const requests = []
    let newest = 2
    await page.route('**/targets/east/threads/shared/transcript*', (route) => {
      const cursor = new URL(route.request().url()).searchParams.get('cursor')
      requests.push(cursor)
      const end = cursor ? Number(cursor) : newest + 1
      const start = Math.max(0, end - (cursor ? 2 : 1))
      return route.fulfill({
        json: {
          targetId: 'east',
          threadId: 'shared',
          epoch: ctx.versions.east.epoch,
          turns: turns.slice(start, end),
          nextCursor: start ? String(start) : null,
          prefetchOlder: !cursor && newest === 6,
        },
      })
    })
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    const pane = page.locator('.transcript')
    const message = (i) => pane.getByText('片段 ' + i, { exact: true })
    const original = await message(2).elementHandle()
    await controls.waitForLiveSelection('east', 'shared')
    newest = 6
    sendLiveFrame(controls, true, [turns[6]])
    await message(6).waitFor()
    const gap = pane.getByRole('button', { name: /加载中间记录/ })
    await gap.click()
    await message(4).waitFor()
    await gap.click()
    await message(3).waitFor()
    await gap.waitFor({ state: 'detached' })
    await activateOlder(pane.getByRole('button', { name: '加载更早消息' }))
    await message(0).waitFor()
    assert.ok(await original.evaluate((el) => el.isConnected))
    assert.deepEqual(requests, [null, null, '6', '4', '2'])
    for (const i of turns.keys()) assert.equal(await message(i).count(), 1)
  }))

test('chat: returning to cached history paints a disjoint latest turn before a failed continuation', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    ctx.updateAttention(false, undefined, false)
    page.setDefaultTimeout(6000)
    const pane = page.locator('.transcript')
    const message = (text) => pane.getByText(text, { exact: true })
    const open = (title) => sessionRow(title).locator('.thread-row').click()
    const requests = []
    const cached = historyTurn('before', '原有记录')
    const middle = historyTurn('middle', '中间一轮')
    const latest = historyTurn('after', '切回时新增的记录')
    const fresh = Promise.withResolvers()
    const supplement = Promise.withResolvers()
    await page.route('**/targets/east/threads/shared/transcript*', async (route) => {
      const cursor = new URL(route.request().url()).searchParams.get('cursor')
      const count = requests.push(cursor)
      if (count === 2) await fresh.promise
      if (count === 3) {
        await supplement.promise
        return route.fulfill({
          status: 503,
          json: { detail: '合成补读失败', code: 'TARGET_READ_UNAVAILABLE' },
        })
      }
      return route.fulfill({
        json: {
          targetId: 'east',
          threadId: 'shared',
          epoch: ctx.versions.east.epoch,
          turns: cursor ? [cached, middle] : count === 1 ? [cached] : [latest],
          nextCursor: count === 2 ? 'middle' : null,
          prefetchOlder: count === 2,
        },
      })
    })
    try {
      await loginWorkspace(ctx)
      await open('项目 A')
      await message('原有记录').waitFor()
      await page.locator('.attach-button:enabled').waitFor()
      await page.waitForFunction(() => history.state?.codexRcOpenSession?.account)
      await open('项目 B')
      await message('项目 B 最近消息').waitFor()
      await open('项目 A')
      const original = await message('原有记录').elementHandle()
      fresh.resolve()
      const newest = await message('切回时新增的记录').elementHandle()
      supplement.resolve()
      await pane.getByRole('alert').filter({ hasText: '更早记录暂未加载' }).waitFor()
      await page.getByRole('button', { name: '重试读取' }).click()
      await message('中间一轮').waitFor()
      assert.deepEqual(requests, [null, null, 'middle', 'middle'])
      for (const row of [original, newest]) assert.ok(await row.evaluate((el) => el.isConnected))
      for (const item of [cached, middle, latest]) assert.equal(await message(item.items[0].text).count(), 1)
      assert.equal(await pane.getByRole('button', { name: /加载中间记录/ }).count(), 0)
    } finally {
      fresh.resolve()
      supplement.resolve()
    }
  }))

test('chat: unread native messages count once while reading above the tail', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, controls, sessionRow } = ctx
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      page.setDefaultTimeout(6000)
      await sessionRow('项目 A').locator('.thread-row').click()
      await controls.waitForLiveSelection('east', 'shared')
      const pane = page.locator('.transcript')
      const jump = page.getByRole('button', { name: '跳到最新消息', exact: true })
      const marker = pane.locator('.message.agent').filter({ hasText: '最新片段 A 4' })
      await pane.getByText('项目 A 最近消息', { exact: true }).waitFor()
      await marker.evaluate(async (node) => {
        await document.fonts.ready
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
        const view = node.closest('.transcript')
        view.dispatchEvent(new WheelEvent('wheel', { deltaY: -200 }))
        view.scrollTop += node.getBoundingClientRect().top - view.getBoundingClientRect().top - 15
        view.dispatchEvent(new Event('scroll'))
      })
      await jump.waitFor()
      assert.doesNotMatch(await jump.innerText(), /条新消息/)
      const offset = () =>
        marker.evaluate(
          (el) => el.getBoundingClientRect().top - el.closest('.transcript').getBoundingClientRect().top,
        )
      const initial = await offset()
      assert.ok(Math.abs(initial - 15) < 3)
      const check = async (count) => {
        await jump.waitFor()
        assert.match(await jump.innerText(), new RegExp('(?:^|\\s)' + count + ' 条新消息$'))
        assert.ok(Math.abs((await offset()) - initial) < 3, 'Reading anchor moved while away from the tail')
      }

      // The final item of the HTTP page anchors every reset to the same timeline.
      const anchor = { id: 'reply', type: 'agentMessage', text: '项目 A 最近消息' }
      const input = { id: 'remote-input', type: 'userMessage', text: '另一端的新输入' }
      const assistant = { id: 'streamed-output', type: 'agentMessage', status: 'inProgress' }
      const send = (reset, items) =>
        sendLiveFrame(controls, reset, [{ id: 'turn', status: 'inProgress', items }])
      send(true, [anchor, input])
      await pane.getByText(input.text, { exact: true }).waitFor()
      await check(1)
      let text = '新回复'
      send(false, [{ ...assistant, text }])
      await pane.getByText(text, { exact: true }).waitFor()
      await check(2)
      for (const delta of ['逐', '字']) {
        text += delta
        send(false, [{ ...assistant, delta }])
        await pane.getByText(text, { exact: true }).waitFor()
        await check(2)
      }
      await activateOlder(pane.getByRole('button', { name: '加载更早消息', exact: true }))
      await pane.getByText('历史消息 A 0', { exact: true }).waitFor()
      await check(2)
      for (let i = 0; i < 2; i++) send(true, [anchor, input, { ...assistant, text }])
      // Wait for an observable patch after both identical frames.
      send(false, [{ ...assistant, delta: '完成' }])
      await pane.getByText(text + '完成', { exact: true }).waitFor()
      await check(2)
      assert.equal(await pane.getByText(input.text, { exact: true }).count(), 1)
      await jump.click()
      await jump.waitFor({ state: 'detached' })
      send(false, [{ ...assistant, delta: '继续跟随' }])
      await pane.getByText(text + '完成继续跟随', { exact: true }).waitFor()
      await page.waitForFunction(() => {
        const view = document.querySelector('.transcript.follow-latest')
        return view && Math.abs(view.scrollHeight - view.clientHeight - view.scrollTop) < 2
      })
      assert.equal(
        await page
          .locator('.transcript-jumps')
          .getByText(/条新消息/)
          .count(),
        0,
      )
    },
    { assets: process.env.CODEX_RC_TIMELINE_ASSETS, viewport: { width: 390, height: 800 } },
  ))

for (const overlap of [true, false]) {
  const outcome = overlap ? 'clears a filled gap' : 'retries the shifted cursor'
  test('chat: late control after a failed prefetch ' + outcome, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, sessionRow } = ctx
      ctx.updateAttention(false, undefined, false)
      page.setDefaultTimeout(6000)
      const pane = page.locator('.transcript')
      const message = (text) => pane.getByText(text, { exact: true })
      const open = (title) => sessionRow(title).locator('.thread-row').click()
      const requests = []
      const cached = historyTurn('before', '原有记录')
      const middle = historyTurn('middle', '中间一轮')
      const latest = historyTurn('after', '最新一轮')
      const verified = Promise.withResolvers()
      await page.route('**/targets/east/threads/shared/transcript*', (route) => {
        const cursor = new URL(route.request().url()).searchParams.get('cursor')
        const count = requests.push(cursor)
        if (count === 3)
          return route.fulfill({
            status: 503,
            json: { detail: '合成补读失败', code: 'TARGET_READ_UNAVAILABLE' },
          })
        return route.fulfill({
          json: {
            targetId: 'east',
            threadId: 'shared',
            epoch: ctx.versions.east.epoch,
            turns: cursor
              ? [cached, middle]
              : count === 1
                ? overlap
                  ? [cached, latest]
                  : [cached]
                : [latest],
            nextCursor: count === 2 ? 'previous' : null,
            prefetchOlder: count === 2,
          },
        })
      })
      try {
        await loginWorkspace(ctx)
        await open('项目 A')
        await message('原有记录').waitFor()
        await page.locator('.attach-button:enabled').waitFor()
        await page.waitForFunction(() => history.state?.codexRcOpenSession?.account)
        await open('项目 B')
        await message('项目 B 最近消息').waitFor()
        await page.route('**/targets/east/threads/shared/control', async (route) => {
          await verified.promise
          return route.fallback()
        })
        await open('项目 A')
        const warning = pane.getByRole('alert').filter({ hasText: '更早记录暂未加载' })
        await warning.waitFor()
        const newest = await message('最新一轮').elementHandle()
        assert.equal(await message('原有记录').count(), 0)
        assert.deepEqual(requests, [null, null, 'previous'])
        verified.resolve()
        await message('原有记录').waitFor()
        if (!overlap) {
          await page.getByRole('button', { name: '重试读取' }).click()
          await message('中间一轮').waitFor()
        }
        await warning.waitFor({ state: 'hidden' })
        assert.deepEqual(requests, overlap ? [null, null, 'previous'] : [null, null, 'previous', 'previous'])
        assert.ok(await newest.evaluate((el) => el.isConnected))
        assert.equal(await message('最新一轮').count(), 1)
        assert.equal(await message('原有记录').count(), 1)
        assert.equal(await pane.getByRole('button', { name: /加载中间记录/ }).count(), 0)
      } finally {
        verified.resolve()
      }
    }),
  )
}

test('INT-059: a layout clamp after returning to latest is not a second scroll gesture', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    page.setDefaultTimeout(6000)
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    const pane = page.locator('.transcript')
    await pane.getByText('项目 A 最近消息', { exact: true }).waitFor()
    const jump = page.getByRole('button', { name: '跳到最新消息' })
    await pane.evaluate(async (el) => {
      await document.fonts.ready
      el.dispatchEvent(new WheelEvent('wheel', { deltaY: -200 }))
      el.scrollTop -= 200
      el.dispatchEvent(new Event('scroll'))
    })
    await jump.waitFor()
    const geometry = await jump.evaluate(async (button) => {
      const view = document.querySelector('.transcript')
      const content = view.querySelector('.transcript-content')
      const distance = () => view.scrollHeight - view.clientHeight - view.scrollTop
      const before = distance()
      button.click()
      const initial = distance()
      const top = view.scrollTop
      // A collapsing editor enlarges the viewport and clamps the old scroll
      // position before media finishes expanding the same frame.
      document.querySelector('.chat .composer').style.display = 'none'
      const clamp = top - view.scrollTop
      content.style.paddingBottom = '128px'
      const pending = distance()
      view.dispatchEvent(new Event('scroll'))
      for (let i = 0; i < 5; ++i) await new Promise(requestAnimationFrame)
      return { before, initial, clamp, pending, after: distance() }
    })
    assert.ok(geometry.before >= 150 && geometry.initial < 4, JSON.stringify(geometry))
    assert.ok(geometry.clamp > 0 && geometry.pending > 40, JSON.stringify(geometry))
    assert.ok(geometry.after < 4, JSON.stringify(geometry))
  }))

test('INT-059: a lazy history thumbnail keeps its space when jumping back to live messages', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, controls } = ctx
    page.setDefaultTimeout(7000)
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    const image = await page.evaluate(() => document.createElement('canvas').toDataURL('image/jpeg'))
    const preview = Promise.withResolvers()
    const imageRead = Promise.withResolvers()
    await page.route('**/assets/AttachmentPreview-*.js', async (route) => {
      await preview.promise
      return route.fallback()
    })
    await page.route('**/items/photo?*', async (route) => {
      await imageRead.promise
      await route.fulfill({ json: { text: '', totalLength: 0, nextOffset: null, images: [image] } })
    })
    const pane = page.locator('.transcript')
    try {
      await sessionRow('项目 A').locator('.thread-row').click()
      await controls.waitForLiveSelection('east', 'shared')
      await pane.getByText('项目 A 最近消息', { exact: true }).waitFor()
      const photo = { id: 'photo', type: 'userMessage', text: '[image]', imageLines: [0] }
      const anchor = { id: 'reply', type: 'agentMessage', text: '项目 A 最近消息' }
      const patch = (...items) =>
        sendLiveFrame(controls, true, [
          { id: 'turn', status: 'inProgress', items: [anchor, photo, ...items] },
        ])
      patch()
      const loading = pane.getByText('加载图片…', { exact: true })
      await loading.waitFor()
      await pane.evaluate(async (el) => {
        await document.fonts.ready
        el.dispatchEvent(new WheelEvent('wheel', { deltaY: -200 }))
        el.scrollTop -= 200
        el.dispatchEvent(new Event('scroll'))
      })
      const jump = page.getByRole('button', { name: '跳到最新消息' })
      await jump.click()
      const before = await pane.evaluate((el) => el.scrollHeight)
      const chunk = page.waitForRequest('**/assets/AttachmentPreview-*.js')
      imageRead.resolve()
      await chunk
      await loading.waitFor({ state: 'detached' })
      assert.equal(await pane.evaluate((el) => el.scrollHeight), before)
      preview.resolve()
      await pane.getByRole('button', { name: '查看会话图片 1' }).waitFor()
      patch({ id: 'after', type: 'agentMessage', text: '图片后的新回复' })
      await pane.getByText('图片后的新回复', { exact: true }).waitFor()
      const gap = await pane.evaluate(async (el) => {
        for (let i = 0; i < 5; i++) await new Promise(requestAnimationFrame)
        return el.scrollHeight - el.scrollTop - el.clientHeight
      })
      assert.ok(gap < 4, 'distance after reply: ' + gap)
    } finally {
      imageRead.resolve()
      preview.resolve()
    }
  }))
