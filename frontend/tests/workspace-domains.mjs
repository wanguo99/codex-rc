import { assertCreationName } from './workspace/creation-name.mjs'
import {
  assertDelayedConfirmation,
  assertForegroundScopeChange,
  assertIndependentReadRetry,
} from './workspace/multi-device.mjs'
// Small independently runnable browser regressions. Each test starts a fresh
// synthetic account/browser/HTTP server; the full journey retains deeper,
// deliberately stateful coverage (including all operation reconciliation).
import assert from 'node:assert/strict'
import test from 'node:test'
import pkg from '../package.json' with { type: 'json' }
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'
import { assertAccountConnection } from './workspace/connection-status.mjs'
import { assertDirectoryCreation } from './workspace/directory-browser.mjs'
import { openSessionMenu } from './session-inspection.mjs'
import {
  assertRetryScope,
  assertRetryPreflight,
  assertImmediateSend,
  assertFailedSend,
  assertAnswerDelivery,
} from './workspace/outgoing.mjs'
import { assertChoiceCards, assertQuestionCards } from './workspace/question-cards.mjs'
import {
  assertAccessLost,
  assertAnswerDraft,
  assertHistoryPressure,
  assertLateIndexFailure,
  assertPersistentPressure,
  assertTransientPressure,
} from './workspace/read-pressure.mjs'
import { assertLiveMarkdown, sendLiveFrame } from './live-transcript.mjs'
import {
  assertStreamingChart,
  assertHistoryCharts,
  assertChartCancellation,
} from './workspace/flowcharts.mjs'

async function loggedIn(run) {
  await withWorkspaceFixture(async (context) => {
    await loginWorkspace(context)
    await run(context)
    assert.equal(context.controls.mostSockets, 1)
  })
}

test('MD0: phone confirmation preserves the desktop draft and other approval', assertDelayedConfirmation)
test('A8: cancelling mobile history does not cancel the desktop Retry-After', assertIndependentReadRetry)
for (const width of [375, 1280])
  for (const change of ['revocation', 'epoch'])
    test(`A7: foreground ${change} discards stale reads and isolates drafts ${width}`, () =>
      assertForegroundScopeChange(width, change))

test('catalog: show one empty state only when the combined filtered list is empty', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, controls, sessionRow, deviceFilter } = ctx
    await loginWorkspace(ctx)
    controls.omitWestPage = true
    ctx.updateAttention(false)
    await sessionRow('项目 B').waitFor({ state: 'detached', timeout: 5000 })
    const empty = page.getByText('没有匹配的会话', { exact: true })
    await page
      .getByRole('button', { name: /^加载更多会话/ })
      .first()
      .waitFor({ timeout: 5000 })
    await sessionRow('项目 A').waitFor()
    assert.equal(await empty.count(), 0)
    await deviceFilter.selectOption('west')
    await empty.waitFor({ timeout: 5000 })
    assert.equal(await page.locator('.thread-row').count(), 0)
    ctx.updateAttention(true)
    const pending = page.getByRole('region', { name: '待处理交互列表' })
    await pending.waitFor({ timeout: 5000 })
    assert.equal(await empty.count(), 0)
    ctx.updateAttention(false)
    await pending.waitFor({ state: 'detached', timeout: 5000 })
    await deviceFilter.selectOption('')
    await sessionRow('项目 A').waitFor()
    assert.equal(await empty.count(), 0)
    await page.getByRole('button', { name: '搜索会话', exact: true }).click()
    const search = page.getByRole('textbox', { name: '搜索会话', exact: true })
    await search.fill('不存在的会话名称')
    await search.press('Enter')
    await empty.waitFor({ timeout: 5000 })
    assert.equal(await empty.count(), 1)
    await search.fill('项目 A')
    await search.press('Enter')
    await sessionRow('项目 A').waitFor()
    assert.equal(await empty.count(), 0)
  })
})

test('catalog pressure: pending retry respects the delay and disables approval until verified', () =>
  loggedIn(assertTransientPressure))
test('catalog pressure: repeated failures name the device and live recovery clears the warning', () =>
  loggedIn(assertPersistentPressure))
test('catalog pressure: a late catalog error cannot undo a newer verified index', () =>
  loggedIn(assertLateIndexFailure))
test('catalog pressure: throttled history retains active rows and already loaded pages', () =>
  loggedIn(assertHistoryPressure))
test('catalog pressure: question details retry and unsent text survives an index outage', () =>
  loggedIn(assertAnswerDraft))
test('catalog pressure: access denial removes the affected target and its pending actions', () =>
  loggedIn(assertAccessLost))

test('catalog: active rows and paginated saved rows remain distinct', async () => {
  await loggedIn(async ({ page, sessionRow, lifecycleWrites, deviceFilter }) => {
    await page.getByRole('button', { name: /加载更多会话/ }).click()
    await sessionRow('历史项目').waitFor()
    await sessionRow('历史项目').locator('.avatar-status.cold').waitFor()
    await page.getByRole('button', { name: '活跃会话', exact: true }).click()
    await sessionRow('历史项目').waitFor({ state: 'detached' })
    await sessionRow('项目 A').waitFor()
    await sessionRow('项目 B').waitFor()
    await deviceFilter.selectOption('east')
    await sessionRow('项目 B').waitFor({ state: 'detached' })
    assert.equal(lifecycleWrites.length, 0)
  })
})

test('catalog: visible unloaded rows show authoritative message time without resuming', async () => {
  await loggedIn(async ({ page, sessionRow, lifecycleWrites, reads }) => {
    await page.getByLabel('会话排序', { exact: true }).selectOption('message-recent')
    await page.getByRole('button', { name: /加载更多会话/ }).click()
    const cold = sessionRow('历史项目')
    await cold.waitFor()
    await cold.scrollIntoViewIfNeeded()
    const clock = cold.locator('.time time')
    await clock.waitFor()
    assert.equal(await clock.getAttribute('datetime'), new Date(1700000000 * 1000).toISOString())
    await cold.locator('.avatar-status.cold').waitFor()
    await page.setViewportSize({ width: 390, height: 844 })
    await cold.scrollIntoViewIfNeeded()
    await clock.waitFor()
    assert.equal(await clock.getAttribute('datetime'), new Date(1700000000 * 1000).toISOString())
    assert.equal(lifecycleWrites.length, 0)
    assert.equal(reads.filter((path) => path.includes('/older-id/message-time')).length, 1)
    assert.equal(reads.filter((path) => path.includes('/older-id/transcript')).length, 0)
  })
})

test('catalog: offscreen paginated history joins both input and message orders on mobile and desktop', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, row, versions, a, a2, b, lifecycleWrites, reads } = ctx
    ctx.updateAttention(false, undefined, false)
    const base = 1700000000
    const times = (input, message) => ({ lastInputAt: base + input, lastMessageAt: base + message })
    Object.assign(a, times(40, 60))
    Object.assign(a2, times(10, 20))
    Object.assign(b, times(30, 70))
    await loginWorkspace(ctx)
    await page.setViewportSize({ width: 390, height: 690 })
    const scope = { targetId: 'west', epoch: versions.west.epoch }
    let lastReply = 80
    const history = (id, title, extra = {}) => ({
      ...row(id, title),
      attached: false,
      status: 'notLoaded',
      cwd: '/fixture/archive',
      ...extra,
    })
    await page.route('**/targets/west/threads?*', (route) => {
      if (new URL(route.request().url()).searchParams.get('cursor') !== 'older') return route.fallback()
      return route.fulfill({
        json: {
          ...scope,
          loadedIds: [],
          loadedComplete: true,
          nextCursor: null,
          threads: [
            ...Array.from({ length: 12 }, (_, i) => history('f' + i, '合成记录 ' + i, times(5, 15))),
            history('indexed', '目录索引', { recencyAt: base + 1 }),
            history('missing', '时间未知', { updatedAt: base + 1000 }),
            history('saved', '历史项目', { updatedAt: base + lastReply }),
          ],
        },
      })
    })
    const lookedUp = []
    await page.route('**/targets/west/threads/*/message-time?*', (route) => {
      const threadId = new URL(route.request().url()).pathname.split('/').at(-2)
      lookedUp.push(threadId)
      const stamps = {
        saved: times(20, lastReply),
        indexed: times(1, 90),
        missing: { lastInputAt: null, lastMessageAt: null },
      }
      return route.fulfill({ json: { ...scope, threadId, ...stamps[threadId] } })
    })
    await page.getByRole('button', { name: /加载更多会话/ }).click()
    const order = async (expected) => {
      await page.waitForFunction((titles) => {
        const names = [...document.querySelectorAll('.thread-entry .session-title-text')]
          .map((el) => el.textContent)
          .filter((name) => !name.startsWith('合成记录'))
        return JSON.stringify(names) === JSON.stringify(titles)
      }, expected)
    }
    const sort = page.getByLabel('会话排序', { exact: true })
    await order(['项目 A', '项目 B', '历史项目', '辅助项目', '目录索引', '时间未知'])
    const checkClock = async (title, offset, label) => {
      const clock = sessionRow(title).locator('.time')
      assert.equal(
        await clock.locator('time').getAttribute('datetime'),
        new Date((base + offset) * 1000).toISOString(),
      )
      assert.ok((await clock.getAttribute('aria-label')).startsWith(label))
    }
    await checkClock('项目 A', 40, '最后输入')
    await checkClock('历史项目', 20, '最后输入')
    await checkClock('目录索引', 1, '输入排序参考')
    assert.equal(lookedUp.includes('indexed'), false, 'indexed input requires no offscreen read')
    await sort.selectOption('message-recent')
    await order(['目录索引', '历史项目', '项目 B', '项目 A', '辅助项目', '时间未知'])
    assert.equal(
      await sessionRow('目录索引').locator('time').getAttribute('datetime'),
      new Date((base + 90) * 1000).toISOString(),
    )
    await page.setViewportSize({ width: 1280, height: 820 })
    await sort.selectOption('message-oldest')
    await order(['辅助项目', '项目 A', '项目 B', '历史项目', '目录索引', '时间未知'])
    await checkClock('项目 A', 60, '最后消息')
    await sort.selectOption('oldest')
    await order(['目录索引', '辅助项目', '历史项目', '项目 B', '项目 A', '时间未知'])
    await checkClock('项目 A', 40, '最后输入')
    await page.getByRole('button', { name: '目录列表', exact: true }).click()
    await sort.selectOption('directory')
    await checkClock('项目 A', 40, '最后输入')
    await sort.selectOption('message-recent')
    await page.locator('.folder-section').first().getByText('目录索引', { exact: true }).waitFor()
    assert.deepEqual(lookedUp.sort(), ['indexed', 'missing', 'saved'])
    assert.equal(await sessionRow('时间未知').locator('.time').innerText(), '—')
    lastReply = 100
    versions.west.revision++
    ctx.publish()
    await page.locator('.thread-entry').first().getByText('历史项目', { exact: true }).waitFor()
    assert.equal(await page.locator('.thread-entry').count(), 18)
    assert.deepEqual(lookedUp.sort(), ['indexed', 'missing', 'saved', 'saved'])
    assert.equal(lifecycleWrites.length, 0)
    assert.equal(reads.filter((path) => /\/(saved|indexed|missing)\/transcript/.test(path)).length, 0)
  })
})

test('chat: streaming Markdown wraps tables and copies individual blocks', async () => {
  await loggedIn(async ({ page, sessionRow, controls, commandWrites, updateAttention }) => {
    await sessionRow('项目 A').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    updateAttention(false)
    await page.getByRole('button', { name: '同意本次', exact: true }).waitFor({ state: 'detached' })
    await assertLiveMarkdown(page, controls)
    assert.equal(commandWrites.length, 0)
  })
})

test('chat: flowcharts render once per completed fence, keep source and fit the reader', () =>
  loggedIn(assertStreamingChart))
test('chat: historical flowcharts are inert and invalid charts keep their source', () =>
  loggedIn(assertHistoryCharts))

test('chat: switching targets cancels flowcharts and missing workers leave readable source', () =>
  loggedIn(assertChartCancellation))

test('chat: asset refresh waits for draft clearance and skips unchanged builds', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, controls, sessionRow } = ctx
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await page.setViewportSize({ width: 375, height: 812 })
    await sessionRow('项目 A').click()
    const editor = page.getByLabel('会话消息输入')
    await editor.waitFor()
    const url = page.url()
    let checks = 0
    let reloads = 0
    await page.route(new URL(url).origin + '/', async (route) => {
      if (route.request().resourceType() !== 'fetch') return route.continue()
      const response = await route.fetch()
      const html = await response.text()
      checks++
      await route.fulfill({
        response,
        body: checks === 1 ? html : html.replace('/assets/index-', '/assets/index-next-'),
      })
    })
    page.on('request', (request) => {
      if (request.isNavigationRequest() && request.frame() === page.mainFrame()) reloads++
    })
    async function reconnect() {
      controls.eventSocket.send(JSON.stringify({ type: 'service.updating', schemaVersion: 2 }))
      const notice = page.locator('.service-notice')
      await notice.waitFor()
      await notice.waitFor({ state: 'detached', timeout: 12000 })
      await page.waitForTimeout(650)
    }
    await reconnect()
    assert.equal(checks, 1)
    assert.equal(reloads, 0)
    await editor.fill('保留草稿')
    await editor.blur()
    await reconnect()
    assert.equal(checks, 2)
    assert.equal(reloads, 0)
    assert.equal(await editor.inputValue(), '保留草稿')
    const loaded = page.waitForEvent('load', { timeout: 10000 })
    await editor.fill('')
    await editor.blur()
    await loaded
    await sessionRow('项目 A').waitFor({ state: 'attached' })
    assert.equal(page.url(), url)
    assert.equal(reloads, 1)
    assert.equal(checks, 2)
    assert.equal(ctx.commandWrites.length, 0)
  })
})

test('chat: a service update keeps the mobile draft and waits for a valid replacement stream', async () => {
  let held = false
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow, controls, publish } = ctx
      page.setDefaultTimeout(8500)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await page.setViewportSize({ width: 375, height: 812 })
      await sessionRow('项目 A').click()
      const editor = page.getByLabel('会话消息输入')
      await editor.fill('未发送的草稿')
      await page.locator('button.send:enabled').waitFor()
      // Establish the normal mobile layout before comparing it to an outage.
      await page.locator('.workspace.mobile-layout').waitFor()
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
      await page.getByRole('button', { name: /额度 75% · 60%/ }).waitFor()
      await page.evaluate(async () => {
        await document.fonts.ready
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      })
      const before = await editor.boundingBox()
      const focus = () => editor.evaluate((el) => el === document.activeElement)
      const notice = page.locator('.service-notice')
      const updating = page.getByText('服务更新中，正在自动重连…', { exact: true })
      held = true
      controls.interruptRead = true
      // Observe each outage while its trigger runs. A detached waiter used to
      // reject on fixture teardown and hide the failing UI assertion.
      const duringOutage = (trigger) =>
        Promise.all([
          page.waitForResponse(
            (response) =>
              response.request().method() === 'GET' &&
              new URL(response.url()).pathname.endsWith('/targets') &&
              response.status() === 502,
          ),
          trigger(),
        ])
      async function nextSocket(previous) {
        const deadline = Date.now() + 6000
        while (controls.eventSocket === previous && Date.now() < deadline) await page.waitForTimeout(50)
        assert.notEqual(controls.eventSocket, previous)
        return controls.eventSocket
      }
      const first = controls.eventSocket
      await duringOutage(async () => {
        first.send(JSON.stringify({ type: 'service.updating', schemaVersion: 2 }))
        await updating.waitFor()
      })
      assert.equal(await notice.evaluate((el) => getComputedStyle(el).pointerEvents), 'none')
      const box = await notice.boundingBox()
      assert.ok(box.width >= 300 && box.height >= 54)
      assert.equal(await notice.evaluate((el) => getComputedStyle(el).backgroundColor), 'rgb(255, 235, 194)')
      assert.equal(await notice.evaluate((el) => getComputedStyle(el).color), 'rgb(83, 41, 0)')
      const header = await page.locator('.chat-header').boundingBox()
      assert.ok(box.y >= header.y + header.height && box.y + box.height <= before.y)
      assert.ok(box.x >= 0 && box.x + box.width <= page.viewportSize().width)
      assert.deepEqual(await editor.boundingBox(), before)
      assert.equal(await focus(), true)
      await editor.press('End')
      await editor.pressSequentially('123')
      // A replacement socket opening, a malformed message or another failed
      // handshake must not prematurely dismiss an update announcement.
      const second = await nextSocket(first)
      second.send(JSON.stringify({ type: 'targets.changed', targets: { broken: {} } }))
      await second.close({ code: 1001 })
      await nextSocket(second)
      assert.equal(await updating.isVisible(), true)
      assert.equal(await focus(), true)
      held = false
      // Observe a fresh failed read after the valid event map, independently
      // of how long the browser takes to schedule the catalogue refresh.
      await duringOutage(publish)
      assert.equal(await updating.isVisible(), true)
      controls.interruptRead = false
      // The failed post-reconnect read may need the next 10s catalogue poll.
      await page.getByText('服务已恢复，已自动重连', { exact: true }).waitFor({ timeout: 12000 })
      await notice.waitFor({ state: 'detached' })
      assert.equal(await focus(), true)
      assert.equal(await editor.inputValue(), '未发送的草稿123')
      assert.deepEqual(await editor.boundingBox(), before)
      for (const writes of [ctx.lifecycleWrites, ctx.commandWrites, ctx.interactionWrites, ctx.scanWrites])
        assert.equal(writes.length, 0)
    },
    { holdVersions: () => held },
  )
})

test('chat: foreground repairs a silently lost workbench without resuming a thread or losing the draft', async () => {
  const probes = []
  const firstProbe = Promise.withResolvers()
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow, controls, publish, versions, updateAttention } = ctx
      page.setDefaultTimeout(8500)
      updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await page.setViewportSize({ width: 390, height: 844 })
      await sessionRow('项目 A').click()
      const editor = page.getByLabel('会话消息输入')
      await editor.fill('切回前台时保留的草稿')
      const enabled = page.locator('button.send:enabled')
      await enabled.waitFor()
      const first = controls.eventSocket
      const selection = controls.liveSelection
      assert.equal(selection.scope.target, 'east')
      const visible = (value) =>
        page.evaluate((show) => {
          Object.defineProperty(document, 'visibilityState', {
            value: show ? 'visible' : 'hidden',
            configurable: true,
          })
          document.dispatchEvent(new Event('visibilitychange'))
          if (show) {
            window.dispatchEvent(new Event('online'))
            window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))
          }
        }, value)
      await visible(false)
      await visible(true)
      await firstProbe.promise
      assert.equal(await enabled.count(), 0)
      assert.equal(await editor.inputValue(), '切回前台时保留的草稿')
      const pending = page.waitForRequest('**/targets/east/pending')
      const control = page.waitForRequest('**/targets/east/threads/shared/control')
      first.send(JSON.stringify({ type: 'workbench.pong', schemaVersion: 2, sequence: probes[0] }))
      await Promise.all([pending, control, enabled.waitFor()])
      await page.waitForTimeout(2300)
      assert.equal(probes.length, 1)
      assert.equal(controls.eventSocket, first)
      assert.equal(controls.liveSelection, selection)

      await visible(false)
      ctx.a.attached = false
      controls.controlStatusOverride = {
        attached: false,
        status: 'notLoaded',
        canSend: false,
        attachmentPending: true,
      }
      versions.east.catalogRevision = 2
      publish()
      const syncing = page.getByText('正在同步会话状态…', { exact: true })
      await syncing.waitFor()
      assert.equal(await enabled.count(), 0)
      assert.equal(await page.getByRole('button', { name: '接入会话' }).count(), 0)
      let release
      const slowHistory = new Promise((resolve) => (release = resolve))
      await page.route('**/targets/east/threads?*', async (route) => {
        await slowHistory
        await route.fallback()
      })
      try {
        ctx.a.attached = true
        controls.controlStatusOverride = null
        controls.liveSelection = null
        await visible(true)
        await enabled.waitFor({ timeout: 5500 })
        await syncing.waitFor({ state: 'detached' })
        assert.equal(probes.length, 2)
        assert.notEqual(controls.eventSocket, first)
        assert.deepEqual(controls.liveSelection.scope, selection.scope)
        assert.equal(await editor.inputValue(), '切回前台时保留的草稿')
        for (const writes of [ctx.lifecycleWrites, ctx.commandWrites, ctx.interactionWrites, ctx.scanWrites])
          assert.equal(writes.length, 0)
      } finally {
        release()
      }
    },
    {
      onProbe(socket, sequence) {
        probes.push(sequence)
        if (probes.length === 1) return firstProbe.resolve()
        // The first probe succeeds. Only its stale response arrives on the next wake.
        socket.send(JSON.stringify({ type: 'workbench.pong', schemaVersion: 2, sequence: probes[0] }))
      },
    },
  )
})

for (const quotaRecovery of [null, 'waiting', 'unavailable', 'ready'])
  test('delivery: native failure permits only a manual next turn · ' + quotaRecovery, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, controls, commandWrites, sessionRow } = ctx
        ctx.updateAttention(false, undefined, false)
        controls.controlStatusOverride = { status: 'systemError', quotaRecovery }
        await loginWorkspace(ctx)
        const failureMessage = quotaRecovery ? 'Usage limit exceeded' : 'unexpected status 403 Forbidden'
        await page.route('**/threads/shared/transcript*', (route) =>
          route.fulfill({
            json: {
              targetId: 'east',
              epoch: 'east-epoch',
              threadId: 'shared',
              nextCursor: null,
              turns: [
                {
                  id: 'failed-turn',
                  status: 'failed',
                  failureMessage,
                  items: [{ type: 'userMessage', id: 'original', text: '原始输入' }],
                },
              ],
            },
          }),
        )
        await sessionRow('项目 A').locator('.thread-row').click()
        const bubble = page.locator('.turn-failure')
        await bubble.waitFor()
        assert.equal(await bubble.innerText(), failureMessage)
        const input = page.getByLabel('会话消息输入')
        await input.fill('手动继续')
        assert.equal(commandWrites.length, 0)
        const write = page.waitForRequest('**/targets/east/threads/shared/messages')
        await page.locator('button.send').click()
        const body = (await write).postDataJSON()
        assert.equal(body.expectedTurnId, null)
        assert.equal(body.text, '手动继续')
      },
      { viewport: { width: quotaRecovery ? 1280 : 375, height: 800 } },
    ),
  )

test('delivery: instant mobile preview and early native echo', () =>
  withWorkspaceFixture(assertImmediateSend, { hasTouch: true }))
test('delivery: long messages, refusal, recovery and a lost receipt', () =>
  withWorkspaceFixture(assertFailedSend))
for (const mode of ['dock', 'inline', 'rejected', 'secret'])
  test('delivery: async answer · ' + mode, () =>
    withWorkspaceFixture((ctx) => assertAnswerDelivery(ctx, mode)),
  )

test('chat: confirmed messages and late replies synchronize without reloading the catalog', async () => {
  await loggedIn(async ({ page, sessionRow, commandWrites }) => {
    const prompt = '模拟延迟保存的新消息'
    let showEcho = false
    let continueReply = false
    let readsAfterSend = 0
    let releaseCatalog
    const delayedCatalog = new Promise((resolve) => (releaseCatalog = resolve))
    await page.route('**/targets/east/threads/shared/transcript?*', (route) => {
      const operation = commandWrites[0]?.body.operationId
      if (operation) readsAfterSend++
      const items = Array.from({ length: 12 }, (_, i) => ({
        id: 'prior-' + i,
        type: 'agentMessage',
        text: '已有历史 ' + i + '。'.repeat(400),
      }))
      return route.fulfill({
        json: {
          targetId: 'east',
          threadId: 'shared',
          epoch: 'east-epoch',
          turns: [
            {
              id: 'fixture-active',
              status: operation ? 'inProgress' : 'completed',
              items: [
                ...items,
                ...(showEcho
                  ? [{ id: 'native-input', type: 'userMessage', text: prompt, clientId: null }]
                  : []),
                {
                  id: 'anchor',
                  type: 'agentMessage',
                  text: showEcho
                    ? '合成输出已补齐'
                    : continueReply
                      ? '合成输出仍在继续'
                      : operation
                        ? '合成输出已开始'
                        : '此前输出',
                },
              ],
            },
          ],
          nextCursor: null,
        },
      })
    })
    await page.route('**/targets/east/threads?*', async (route) => {
      if (commandWrites.length) {
        await delayedCatalog
        await route.abort('aborted').catch(() => {})
      } else await route.fallback()
    })
    try {
      await sessionRow('项目 A').click()
      const transcript = page.getByRole('region', { name: '会话消息', exact: true })
      await transcript.getByText('此前输出', { exact: true }).waitFor()
      const composer = page.getByLabel('会话消息输入')
      await composer.fill(prompt)
      await Promise.all([
        page.waitForRequest(
          (request) => commandWrites.length > 0 && new URL(request.url()).pathname.endsWith('/east/threads'),
          { timeout: 10000 },
        ),
        page.getByRole('button', { name: '发送', exact: true }).click(),
        transcript.getByText('合成输出已开始', { exact: true }).waitFor({ timeout: 10000 }),
      ])
      assert.equal(await transcript.getByText(prompt, { exact: true }).count(), 1)
      await page.locator('.composer-stop').waitFor()
      await page.clock.setFixedTime(new Date(Date.now() + 45_000))
      await transcript.evaluate((node) => (node.scrollTop = 100))
      await page.locator('.transcript:not(.follow-latest)').waitFor()
      const scrollTop = await transcript.evaluate((node) => node.scrollTop)

      continueReply = true
      await transcript.getByText('合成输出仍在继续', { exact: true }).waitFor({ timeout: 6000 })
      assert.equal(await transcript.getByText(prompt, { exact: true }).count(), 1)
      assert.equal(await page.getByText(/历史尚未同步/).count(), 0)
      showEcho = true
      await transcript.getByText('合成输出已补齐', { exact: true }).waitFor({ timeout: 6000 })
      await transcript.locator('[data-message-key]').getByText(prompt, { exact: true }).waitFor()
      assert.equal(await transcript.getByText(prompt, { exact: true }).count(), 1)
      assert.ok(
        (await transcript.innerText()).indexOf(prompt) <
          (await transcript.innerText()).indexOf('合成输出已补齐'),
      )
      assert.ok(Math.abs((await transcript.evaluate((node) => node.scrollTop)) - scrollTop) < 3)
      assert.ok(readsAfterSend >= 3 && readsAfterSend <= 5)
      assert.equal(commandWrites.length, 1)
      assert.equal(await page.getByText(/历史尚未同步/).count(), 0)
    } finally {
      releaseCatalog()
    }
  })
})

test('chat: stop confirmation stays in the viewport and applies only to the original turn', async () => {
  await loggedIn(async ({ page, sessionRow, a, versions, publish, commandWrites }) => {
    a.status = 'active'
    a.activeTurnId = 'initial-turn'
    await page.locator('.rail-footer .rail-theme-picker select').selectOption('system')
    await sessionRow('项目 A').click()
    const stop = page.getByRole('button', { name: '■ 停止', exact: true })
    const dialog = page.getByRole('dialog', { name: '停止当前任务？', exact: true })
    const cancel = dialog.getByRole('button', { name: '取消', exact: true })
    const confirm = dialog.getByRole('button', { name: '确认停止', exact: true })
    const height = 800
    for (const width of [1280, 850, 390, 320]) {
      await page.setViewportSize({ width, height })
      for (const colorScheme of ['light', 'dark']) {
        await page.emulateMedia({ colorScheme })
        await page.waitForFunction((theme) => document.documentElement.dataset.theme === theme, colorScheme)
        await stop.waitFor()
        const paste = page.locator('.composer-bottom .paste-button')
        const palette = (locator) =>
          locator.evaluate((button) => {
            const style = getComputedStyle(button)
            return [
              style.backgroundColor,
              style.color,
              style.borderTopColor,
              style.fontWeight,
              style.textDecorationLine,
            ]
          })
        await page.mouse.move(0, 0)
        const secondary = await palette(paste)
        assert.deepEqual(await palette(stop), secondary)
        assert.notEqual(secondary[0], (await palette(page.locator('.composer-send-group .send')))[0])
        await paste.hover()
        const hover = await palette(paste)
        await stop.hover()
        assert.deepEqual(await palette(stop), hover)
      }
      await stop.click()
      await dialog.getByText(/项目 A/).waitFor()
      const bounds = await dialog.boundingBox()
      assert.ok(bounds && bounds.x >= 0 && bounds.x + bounds.width <= width)
      assert.ok(bounds.y > 0 && bounds.y + bounds.height <= height)
      if (width > 760) {
        assert.ok(Math.abs(bounds.y + bounds.height / 2 - height / 2) < 2)
      } else {
        assert.ok(height - bounds.y - bounds.height < 24)
      }
      await dialog.locator('button:focus').filter({ hasText: '取消' }).waitFor()
      await page.keyboard.press('Shift+Tab')
      assert.ok(await confirm.evaluate((button) => button === document.activeElement))
      await page.keyboard.press('Escape')
      await dialog.waitFor({ state: 'detached' })
      await page.locator('.composer-stop:focus').waitFor()
      assert.equal(commandWrites.length, 0)
    }

    await stop.press('Escape')
    await cancel.click()
    await dialog.waitFor({ state: 'detached' })
    assert.equal(commandWrites.length, 0)
    await stop.click()
    await dialog.waitFor()

    const replacementRead = page.waitForResponse(async (response) => {
      if (!new URL(response.url()).pathname.endsWith('/east/threads/shared/control') || !response.ok())
        return false
      return (await response.json()).thread?.activeTurnId === 'replacement-turn'
    })
    a.activeTurnId = 'replacement-turn'
    await confirm.click()
    await replacementRead
    await dialog.waitFor({ state: 'detached' })
    await page.locator('.composer-stop:enabled').waitFor()
    assert.equal(commandWrites.length, 0)

    await stop.click()
    await dialog.waitFor()
    versions.east.epoch = 'replacement-connection'
    publish()
    await dialog.waitFor({ state: 'detached' })
    assert.equal(commandWrites.length, 0)
  })
})

test('account: device badge summarizes failures, available devices and disconnected devices', async () => {
  await loggedIn(async ({ page, controls, commandWrites, lifecycleWrites }) => {
    const account = page.locator('.account-trigger')
    const verify = async (state, title) => {
      await assertAccountConnection(page, state)
      assert.match(await account.getAttribute('title'), title)
    }
    await verify('online', /有可用设备已连接/)
    controls.setTargetConnection('west', 'failed')
    await verify('failed', /存在设备连接异常/)
    controls.setTargetConnection('east', 'offline')
    await verify('failed', /存在设备连接异常/)
    controls.setTargetConnection('west', 'offline')
    await verify('offline', /暂无可用设备已连接/)
    controls.setTargetConnection('west', 'connecting')
    // A connecting target alone is not a successfully connected device.
    await page.locator('.thread-entry').first().waitFor({ state: 'detached' })
    await verify('offline', /暂无可用设备已连接/)
    await page.setViewportSize({ width: 390, height: 844 })
    controls.setTargetConnection('east', 'online')
    await verify('online', /有可用设备已连接/)
    assert.equal(commandWrites.length, 0)
    assert.equal(lifecycleWrites.length, 0)
  })
})

test('layout: hover preview collapses, holds the account menu and persists only a pin', async () => {
  await loggedIn(async ({ page, sessionRow }) => {
    const rail = page.getByRole('complementary', { name: '工作台工具', exact: true })
    const expanded = page.locator('.workspace.rail-expanded')
    const pin = rail.getByRole('button', { name: '固定侧栏', exact: true })
    const unpin = rail.getByRole('button', { name: '取消固定', exact: true })
    const avatar = rail.getByRole('button', { name: /用户账户菜单$/ })
    const menu = page.getByRole('menu', { name: '用户账户菜单', exact: true })
    const outside = () => page.mouse.move(620, 150)

    await rail.hover({ position: { x: 25, y: 180 } })
    await expanded.waitFor()
    await outside()
    await expanded.waitFor({ state: 'detached' })

    await avatar.hover()
    await expanded.waitFor()
    await avatar.click()
    await menu.waitFor()
    await outside()
    // Hold past the leave delay while the account menu is open.
    await page.waitForTimeout(300)
    assert.equal(await expanded.count(), 1)
    await page.keyboard.press('Escape')
    await menu.waitFor({ state: 'detached' })
    await expanded.waitFor({ state: 'detached' })

    await pin.press('Enter')
    await unpin.waitFor()
    await page.reload()
    await sessionRow('项目 A').waitFor()
    await unpin.waitFor()
    assert.equal(await expanded.count(), 1)
    await unpin.press('Escape')
    assert.equal(await expanded.count(), 1)

    await unpin.click()
    await pin.waitFor()
    assert.equal(await expanded.count(), 1)
    await outside()
    await expanded.waitFor({ state: 'detached' })
    await page.reload()
    await sessionRow('项目 A').waitFor()
    await pin.waitFor()
    assert.equal(await expanded.count(), 0)
  })
})

test('connections: manager summary, search, state filters and narrow layout stay consistent', async () => {
  await loggedIn(async ({ page, controls, enrollmentAttempts, environmentWrites }) => {
    await page.getByRole('button', { name: '连接管理', exact: true }).click()
    const panel = page.getByRole('dialog', { name: '连接管理', exact: true })
    const all = panel.locator('.device-summary-tile[data-state="all"]')
    const online = panel.locator('.device-summary-tile[data-state="online"]')
    const failed = panel.locator('.device-summary-tile[data-state="failed"]')
    const rows = panel.locator('.environment-card:visible')
    const search = panel.getByLabel('搜索连接', { exact: true })
    await all.getByText('2', { exact: true }).waitFor()
    assert.equal(
      await panel.getByText('填写目标 SSH 登录信息，验证通过后自动添加。', { exact: true }).count(),
      0,
    )
    assert.equal(await rows.count(), 2)
    await online.click()
    assert.equal(await rows.count(), 2)
    await search.fill('east')
    assert.equal(await rows.count(), 1)
    assert.match(await rows.first().innerText(), /east/)
    await search.fill('unmatched-device')
    await panel.getByText('没有符合条件的连接。', { exact: true }).waitFor()
    const field = await search.boundingBox()
    const frame = await panel.boundingBox()
    const scrim = await panel.locator('..').boundingBox()
    assert.ok(field && frame && scrim && frame.y > scrim.y)
    const x = field.x + field.width / 2
    const outsideY = (scrim.y + frame.y) / 2
    const insideY = field.y + field.height / 2
    for (const [start, end] of [
      [insideY, outsideY],
      [outsideY, insideY],
    ]) {
      await page.mouse.move(x, start)
      await page.mouse.down()
      await page.mouse.move(x, end, { steps: 8 })
      await page.mouse.up()
      assert.ok(await panel.isVisible(), 'Dragging across the backdrop must keep the panel open')
      assert.equal(await search.inputValue(), 'unmatched-device')
    }
    await page.mouse.click(x, outsideY)
    await panel.waitFor({ state: 'detached' })
    await page.getByRole('button', { name: '连接管理', exact: true }).click()
    await all.getByText('2', { exact: true }).waitFor()
    await online.click()
    await search.fill('')
    controls.setTargetConnection('west', 'failed')
    const refresh = panel.getByRole('button', { name: '刷新连接列表' })
    const refreshedPolicy = page.waitForResponse((response) => response.url().endsWith('/enrollment-policy'))
    await refresh.click()
    assert.ok((await refreshedPolicy).ok())
    await failed.getByText('1', { exact: true }).waitFor()
    assert.equal(await rows.count(), 1)
    await failed.click()
    assert.match(await rows.first().innerText(), /west/)
    assert.equal(await rows.getByRole('button', { name: '查看会话', exact: true }).count(), 0)
    await all.click()
    assert.equal(await rows.count(), 2)
    controls.setTargetConnection('east', 'connecting')
    controls.setTargetConnection('west', 'online')
    await refresh.click()
    await panel.locator('[data-environment-id="east"] .device-state[data-state="connecting"]').waitFor()
    assert.deepEqual(await rows.evaluateAll((cards) => cards.map((card) => card.dataset.environmentId)), [
      'west',
      'east',
    ])
    for (const width of [1280, 390, 320]) {
      await page.setViewportSize({ width, height: 800 })
      // matchMedia updates the Vue layout after the browser changes CSS breakpoints.
      await panel.and(page.locator(width <= 760 ? '[aria-modal="true"]' : ':not([aria-modal])')).waitFor()
      const header = panel.locator('.enrollment-header')
      const titleRect = await header.getByRole('heading', { name: 'SSH 连接', exact: true }).boundingBox()
      const refreshRect = await header.getByRole('button', { name: '刷新连接列表' }).boundingBox()
      const add = header.getByRole('button', { name: '添加 Codex 设备', exact: true })
      assert.equal((await add.textContent()).trim(), '＋')
      const addRect = await add.boundingBox()
      assert.ok(titleRect && refreshRect && addRect)
      assert.ok(
        titleRect.x + titleRect.width <= refreshRect.x && refreshRect.x + refreshRect.width <= addRect.x,
      )
      if (width <= 600) assert.ok(addRect.width >= 44 && addRect.height >= 44)
      for (const action of [refreshRect, addRect]) {
        assert.ok(Math.abs(titleRect.y + titleRect.height / 2 - action.y - action.height / 2) <= 1)
      }
      const tiles = await panel.locator('.device-summary-tile').evaluateAll((buttons) =>
        buttons.map((button) => {
          const { y, height } = button.getBoundingClientRect()
          const label = button.querySelector('.device-summary-label').getBoundingClientRect()
          const count = button.querySelector('.device-summary-count').getBoundingClientRect()
          return {
            y,
            height,
            inline:
              label.right <= count.left &&
              Math.abs(label.y + label.height / 2 - count.y - count.height / 2) <= 1,
          }
        }),
      )
      assert.equal(new Set(tiles.map((tile) => tile.y)).size, width <= 760 ? 2 : 1)
      assert.ok(tiles.every((tile) => tile.inline && tile.height <= 44))
      if (width <= 760) assert.ok(tiles.every((tile) => tile.height >= 44))
      assert.ok(
        await panel.evaluate((el) => {
          const body = el.querySelector('.workspace-panel-body')
          return body.scrollWidth <= body.clientWidth + 1 && el.scrollWidth <= el.clientWidth + 1
        }),
      )
      if (process.env.CODEX_RC_SCREENSHOT_DIR)
        await panel.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + `/connections-${width}.png` })
    }
    assert.equal(enrollmentAttempts.length, 0)
    assert.equal(environmentWrites.length, 0)
  })
})

for (const [catalogEmpty, width] of [
  [true, 375],
  [true, 1280],
  [false, 375],
  [false, 1280],
  [undefined, 390],
]) {
  test(`connections: first-use fingerprint precedes SSH password submission (empty=${catalogEmpty}, width=${width})`, async () => {
    await loggedIn(async ({ page, commandWrites, lifecycleWrites }) => {
      await page.setViewportSize({ width, height: 800 })
      await page.route('**/api/v2/enrollment-policy', (route) =>
        route.fulfill({ json: { selfService: true, firstUseAvailable: true, directOnly: true } }),
      )
      const confirmationId = '5fa2215e-39e3-469e-a479-5b87fb3c1c94'
      const fingerprint = `SHA256:${'a'.repeat(43)}`
      const endpoint = { address: '10.253.0.20', port: 22, linuxUser: 'fixture-user' }
      const detected = width === 390 ? 'unknown' : catalogEmpty ? 'linux' : 'windows'
      let submissions = 0
      await page.route('**/api/v2/ssh-host-check', (route) => {
        assert.deepEqual(route.request().postDataJSON(), endpoint)
        return route.fulfill({ json: { confirmationId, fingerprint, sshPlatform: detected } })
      })
      await page.route(
        detected === 'linux' ? '**/api/v2/enroll-ssh' : '**/api/v2/enroll-windows-ssh',
        (route) => {
          assert.equal(
            route.request().postDataJSON()[detected === 'linux' ? 'linuxUser' : 'windowsUser'],
            endpoint.linuxUser,
          )
          submissions++
          const body = route.request().postDataJSON()
          assert.equal(body.credential.remember, false)
          assert.equal(body.confirmationId, confirmationId)
          assert.equal(body.credential.password, 'fixture-ssh-password')
          return route.fulfill({ status: 201, json: { state: 'online', targetId: 'east', catalogEmpty } })
        },
      )
      if (width <= 760) await page.getByRole('button', { name: '展开导航侧栏' }).click()
      await page.getByRole('button', { name: '连接管理', exact: true }).click()
      const panel = page.getByRole('dialog', { name: '连接管理', exact: true })
      await panel.getByRole('heading', { name: 'SSH 连接', exact: true }).waitFor()
      await page.setViewportSize({ width: 390, height: 800 })
      await panel.getByRole('button', { name: '添加 Codex 设备' }).click()
      const enrollment = page.getByRole('dialog', { name: '新增 SSH 连接', exact: true })
      await enrollment.waitFor()
      assert.equal(await panel.locator('.central-enroll-form').count(), 0)
      assert.ok(await page.locator('.workspace-panel[inert]').count())
      await enrollment.getByLabel('SSH 密码', { exact: true }).fill('discard')
      await page.evaluate(() => {
        Object.defineProperties(window.visualViewport, {
          height: { value: 296, configurable: true },
          offsetTop: { value: 32, configurable: true },
        })
        window.visualViewport.dispatchEvent(new Event('resize'))
      })
      await page.waitForFunction(
        () => document.documentElement.style.getPropertyValue('--app-height') === '296px',
      )
      const footer = enrollment.locator('.dialog-footer')
      const anchors = await footer.evaluate((el) =>
        [...el.querySelectorAll('button')].map((b) => {
          const box = b.getBoundingClientRect()
          return [b.textContent.trim(), box.top, box.bottom, box.left, box.right]
        }),
      )
      assert.deepEqual(
        anchors.map((a) => a[0]),
        ['取消', '验证并连接'],
      )
      assert.ok(
        anchors.every(
          ([, top, bottom, left, right]) =>
            top >= 32 && bottom <= 328 && left >= 0 && right <= 390 && bottom - top >= 44,
        ),
      )
      assert.equal(anchors[0][1], anchors[1][1])
      await enrollment.locator('form').evaluate((el) => {
        el.scrollTop = el.scrollHeight
      })
      assert.equal((await footer.locator('button').first().boundingBox()).y, anchors[0][1])
      await page.evaluate(() => {
        delete window.visualViewport.height
        delete window.visualViewport.offsetTop
        window.visualViewport.dispatchEvent(new Event('resize'))
      })
      await page.keyboard.press('Escape')
      await enrollment.waitFor({ state: 'detached' })
      await panel.getByRole('button', { name: '添加 Codex 设备' }).click()
      assert.equal(await enrollment.getByLabel('SSH 密码', { exact: true }).inputValue(), '')
      assert.equal(await enrollment.getByLabel('SSH 端口').isVisible(), false)
      await enrollment.getByLabel('主机 IP').fill(endpoint.address)
      await enrollment.getByLabel('SSH 用户名').fill(endpoint.linuxUser)
      await enrollment.getByLabel('SSH 密码', { exact: true }).fill('fixture-ssh-password')
      await enrollment.getByLabel('主机 IP').fill('10.253.0.21')
      assert.equal(await enrollment.getByLabel('SSH 密码', { exact: true }).inputValue(), '')
      await enrollment.getByLabel('主机 IP').fill(endpoint.address)
      await enrollment.getByLabel('SSH 密码', { exact: true }).fill('fixture-ssh-password')
      const submit = enrollment.getByRole('button', { name: '验证并连接' })
      const dialog = page.getByRole('dialog', { name: '确认 SSH 主机', exact: true })
      await submit.click()
      await dialog.getByText('是否信任该主机？', { exact: false }).waitFor()
      await dialog.getByText(fingerprint, { exact: true }).waitFor()
      assert.equal(submissions, 0)
      await dialog.getByRole('button', { name: '取消', exact: true }).click()
      await dialog.waitFor({ state: 'detached' })
      assert.equal(submissions, 0)
      await submit.click()
      if (detected === 'unknown') {
        assert.ok(await dialog.getByRole('button', { name: '信任并连接' }).isDisabled())
        await dialog.getByLabel('目标系统').selectOption('windows')
      }
      await dialog.getByRole('button', { name: '信任并连接' }).click()
      await panel.getByText('设备已就绪。', { exact: true }).waitFor()
      assert.equal(submissions, 1)
      const actions = panel.locator('.enrollment-notice button')
      assert.deepEqual(
        await actions.allTextContents(),
        catalogEmpty ? ['新建会话', '继续已有会话'] : ['继续已有会话', '新建会话'],
      )
      assert.equal(await actions.first().getAttribute('class'), 'primary')
      assert.equal(await actions.last().getAttribute('class'), 'outline')
      await actions.first().click()
      const creation = page.getByRole('dialog', { name: '新建会话', exact: true })
      if (catalogEmpty) {
        await creation.waitFor()
        assert.equal(await creation.getByLabel('新建会话连接').inputValue(), 'east')
      } else {
        await panel.waitFor({ state: 'detached' })
        await page.locator('.thread-row').filter({ hasText: '项目 A' }).waitFor()
        await page.locator('.thread-row').filter({ hasText: '项目 B' }).waitFor({ state: 'detached' })
        assert.equal(await creation.count(), 0)
      }
      assert.equal(commandWrites.length + lifecycleWrites.length, 0)
    })
  })
}

test('connections: details keep the list in place and contain focus, scrolling and rejected writes', async () => {
  await loggedIn(async ({ page }) => {
    const binding = {
      linuxUser: 'fixture-user',
      address: '192.0.2.42',
      port: 22,
      hostFingerprint: 'SHA256:' + 'a'.repeat(43),
    }
    await page.route('**/api/v2/targets/west/status', (route) =>
      route.fulfill({ json: { targetId: 'west', state: 'online', binding } }),
    )
    await page.route('**/api/v2/targets/west/credentials', (route) =>
      route.fulfill({ json: { active: null, candidate: null, canRememberPassword: true } }),
    )
    let attempts = 0
    await page.route('**/api/v2/targets/west', (route) => {
      assert.equal(route.request().method(), 'PATCH')
      attempts++
      return route.fulfill({ status: 403, json: { code: 'FORBIDDEN', detail: '权限已变化' } })
    })
    await page.getByRole('button', { name: '连接管理', exact: true }).click()
    const panel = page.locator('.workspace-panel[aria-label="连接管理"]')
    const row = panel.locator('[data-environment-id="west"]')
    const trigger = row.getByRole('button', { name: '详情', exact: true })
    const dialog = page.getByRole('dialog', { name: '连接详情', exact: true })
    const close = dialog.getByRole('button', { name: '关闭连接详情' })
    const focused = (element) => element.evaluate((el) => document.activeElement === el)
    const layout = () =>
      row.evaluate((el) => ({
        height: el.offsetHeight,
        top: el.getBoundingClientRect().top,
        scroll: el.closest('.workspace-panel-body').scrollTop,
      }))
    assert.equal(await trigger.getAttribute('aria-haspopup'), 'dialog')
    await trigger.click()
    await dialog.getByText(binding.hostFingerprint).waitFor()
    assert.equal(await dialog.getAttribute('aria-modal'), 'true')
    assert.ok(await panel.evaluate((el) => el.inert))
    assert.ok(await focused(close))
    await page.keyboard.press('Shift+Tab')
    assert.ok(await focused(dialog.getByRole('button', { name: '移除连接' })))
    await page.keyboard.press('Tab')
    assert.ok(await focused(close))
    await dialog.getByRole('button', { name: '改名' }).click()
    const name = dialog.getByLabel('连接显示名')
    assert.ok(await focused(name))
    await name.fill('未保存的名称')
    await dialog.getByRole('button', { name: '保存名称' }).click()
    const confirm = page.getByRole('dialog', { name: '确认 Web 账号身份' })
    await dialog.getByText('权限已变化', { exact: true }).waitFor()
    assert.equal(await confirm.count(), 0)
    assert.equal(await name.inputValue(), '未保存的名称')
    assert.equal(attempts, 1)
    assert.ok(await dialog.evaluate((el) => el.contains(document.activeElement)))
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'detached' })
    assert.ok(await focused(trigger))

    await page.setViewportSize({ width: 320, height: 420 })
    await trigger.scrollIntoViewIfNeeded()
    const before = await layout()
    assert.ok(before.scroll > 0)
    await trigger.click()
    await dialog.getByText(binding.hostFingerprint).waitFor()
    assert.equal(await name.count(), 0)
    assert.deepEqual(await layout(), before)
    await dialog.getByRole('button', { name: '移除连接' }).scrollIntoViewIfNeeded()
    const body = dialog.locator('.dialog-body')
    assert.ok(await body.evaluate((el) => el.scrollTop > 0 && el.scrollWidth <= el.clientWidth + 1))
    assert.ok(await close.evaluate((el) => el.getBoundingClientRect().top >= 0))
    await page.mouse.click(3, 3)
    await dialog.waitFor({ state: 'detached' })
    assert.deepEqual(await layout(), before)
    assert.ok(await focused(trigger))
  })
})

test('connections: only an empty session list offers setup and reconnect requires an explicit action', async () => {
  await loggedIn(async ({ page, controls, sessionRow, commandWrites, lifecycleWrites }) => {
    const reads = []
    const connects = []
    let state = 'failed'
    let verifyingQuickAction = false
    const binding = { linuxUser: 'fixture-user', address: '192.0.2.42', port: 22, hostFingerprint: 'fixture' }
    const revision = '00000000-0000-4000-8000-000000000051'
    await page.route(/\/api\/v2\/targets\/(east|west)\/(status|credentials|reconnect)$/, async (route) => {
      const request = route.request()
      const [, target, action] = new URL(request.url()).pathname.match(/targets\/(east|west)\/(\w+)$/)
      if (action === 'reconnect') {
        assert.equal(request.method(), 'POST')
        const body = request.postDataJSON()
        connects.push({ target, body })
        verifyingQuickAction = true
        return route.fulfill({ json: { targetId: target, state: 'connecting', binding } })
      }
      assert.equal(request.method(), 'GET')
      reads.push([target, action])
      if (verifyingQuickAction && action === 'status') {
        verifyingQuickAction = false
        state = 'online'
        controls.setTargetConnection(target, state)
      }
      return route.fulfill({
        json:
          action === 'status'
            ? { targetId: target, state, binding }
            : {
                active: null,
                candidate: null,
                canRememberPassword: true,
                savedPassword: { revision, updatedAt: 1 },
              },
      })
    })
    const shortcut = page.getByRole('button', { name: '前往连接管理', exact: true })
    const empty = page.getByText('暂无连接可用，请前往连接管理配置。', { exact: true })
    await sessionRow('项目 B').waitFor()
    controls.setTargetConnection('west', 'failed')
    await sessionRow('项目 B').waitFor({ state: 'detached' })
    await sessionRow('项目 A').waitFor()
    assert.equal(await page.locator('.thread-list').getByText('west · 连接失败', { exact: true }).count(), 0)
    assert.equal(await empty.count(), 0)
    assert.equal(await shortcut.count(), 0)
    assert.equal(await page.getByText(/运行环境暂不可用|连接暂不可用|前往重连/).count(), 0)
    controls.setTargetConnection('east', 'offline')
    await shortcut.waitFor()
    assert.equal(await page.locator('.thread-list').getByText('east · 离线', { exact: true }).count(), 0)
    assert.equal(await empty.count(), 1)
    assert.equal(reads.length, 0)
    await shortcut.click()
    const panel = page.getByRole('dialog', { name: '连接管理', exact: true })
    const card = panel.locator('.environment-card[data-environment-id="west"]')
    const manage = card.getByRole('button', { name: '详情', exact: true })
    const details = page.getByRole('dialog', { name: '连接详情', exact: true })
    await manage.click()
    await details.locator('.connection-detail-state[data-state="failed"]').waitFor()
    await details.getByText('west', { exact: true }).waitFor()
    await details.getByText('使用服务端已加密保存的密码，无需重新输入。').waitFor()
    assert.equal(await details.getByLabel('SSH 认证方式').inputValue(), 'saved_password')
    assert.equal(await page.locator('.environment-card .environment-controls').count(), 0)
    assert.ok(reads.length >= 2 && reads.every(([target]) => target === 'west'))
    assert.equal(connects.length, 0)
    await details.getByRole('button', { name: '关闭连接详情' }).click()
    await panel.getByRole('button', { name: '关闭管理面板' }).click()
    await panel.waitFor({ state: 'detached' })
    assert.equal(await shortcut.evaluate((node) => node === document.activeElement), true)

    await page.setViewportSize({ width: 320, height: 720 })
    await shortcut.click()
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true)
    const readsBeforeConnect = reads.length
    await card.getByRole('button', { name: '连接', exact: true }).click()
    await card.locator('.device-state[data-state="online"]').waitFor()
    assert.equal(await details.count(), 0)
    assert.equal(connects.length, 1)
    assert.equal(connects[0].target, 'west')
    assert.deepEqual(Object.keys(connects[0].body), ['operationId'])
    assert.deepEqual(reads.slice(readsBeforeConnect), [['west', 'status']])
    assert.ok(connects[0].body.operationId)
    assert.equal(await panel.locator('.environment-card').first().getAttribute('data-environment-id'), 'west')
    await panel.getByRole('button', { name: '关闭管理面板' }).click()
    await shortcut.waitFor({ state: 'detached' })
    assert.equal(commandWrites.length, 0)
    assert.equal(lifecycleWrites.length, 0)

    state = 'connecting'
    controls.setTargetConnection('west', 'connecting')
    await shortcut.click()
    await manage.click()
    await details.locator('.connection-detail-state[data-state="connecting"]').waitFor()
    assert.equal(await details.getByRole('button', { name: '验证并连接', exact: true }).count(), 0)
    await details.getByRole('button', { name: '关闭连接详情' }).click()
    assert.ok(await card.getByRole('button', { name: '连接', exact: true }).isDisabled())
    assert.ok(await card.getByRole('button', { name: '断开', exact: true }).isEnabled())
    assert.equal(connects.length, 1)
  })
})

test('A12: stale shared disconnect confirmation cannot stop a replacement', async () => {
  await loggedIn(async ({ page, targets }) => {
    const target = targets.find((item) => item.id === 'east')
    let epoch = 'first'
    const writes = []
    await page.route('**/targets/east/status', (route) =>
      route.fulfill({
        json: {
          targetId: 'east',
          state: target.connectionState,
          connectionEpoch: epoch,
          binding: { linuxUser: 'fixture', address: '192.0.2.42', port: 22 },
        },
      }),
    )
    await page.route('**/targets/east/disconnect', (route) => {
      const body = route.request().postDataJSON()
      writes.push(body)
      if (body.connectionEpoch === epoch) target.connectionState = 'offline'
      return body.connectionEpoch === epoch
        ? route.fulfill({ json: { targetId: 'east', state: 'offline' } })
        : route.fulfill({ status: 409, json: { detail: '连接已变化，请刷新后重新确认。' } })
    })
    await page.getByRole('button', { name: '连接管理', exact: true }).click()
    await page.setViewportSize({ width: 390, height: 812 })
    const card = page.locator('.environment-card').filter({ hasText: 'east' })
    const open = card.getByRole('button', { name: '断开', exact: true })
    const modal = page.getByRole('dialog', { name: '断开连接', exact: true })
    const confirm = modal.getByRole('button', { name: '断开连接' })
    await open.click()
    await modal.getByText(/所有页面/).waitFor()
    await modal.getByRole('button', { name: '取消' }).click()
    assert.equal(writes.length, 0)
    await open.click()
    await confirm.waitFor()
    epoch = 'second'
    await confirm.click()
    await card.getByRole('alert').waitFor()
    assert.deepEqual(writes, [{ connectionEpoch: 'first' }])
    await open.click()
    await confirm.click()
    await card.locator('.device-state[data-state="offline"]').waitFor()
    assert.deepEqual(writes, [{ connectionEpoch: 'first' }, { connectionEpoch: 'second' }])
  })
})

test('connections: status remains usable when credential reads fail', async () => {
  await loggedIn(async ({ page, controls }) => {
    let statusReads = 0
    let credentialReads = 0
    let state = 'online'
    await page.route('**/api/v2/targets/east/status', (route) => {
      statusReads++
      return route.fulfill({
        json: {
          targetId: 'east',
          state,
          binding: { linuxUser: 'fixture-user', address: '192.0.2.42', port: 22, hostFingerprint: 'fixture' },
        },
      })
    })
    await page.route('**/api/v2/targets/east/credentials', (route) => {
      credentialReads++
      return route.fulfill({ status: 409, json: { detail: '此环境已有凭证，请刷新。' } })
    })
    await page.clock.install()
    await page.getByRole('button', { name: '连接管理', exact: true }).click()
    const online = page.locator('.device-summary-tile[data-state="online"]')
    await online.click()
    const card = page.locator('.environment-card').filter({ hasText: 'east' })
    const details = page.getByRole('dialog', { name: '连接详情', exact: true })
    await card.getByRole('button', { name: '详情', exact: true }).click()
    await details.getByText('此连接已有凭证，请刷新。', { exact: false }).waitFor({ timeout: 4000 })
    await details.locator('.connection-detail-state[data-state="online"]').waitFor({ timeout: 3000 })
    assert.equal(statusReads, 1)
    assert.equal(credentialReads, 1)
    const nextStatus = () =>
      page.waitForResponse((response) => response.url().endsWith('/targets/east/status'))
    const unchanged = nextStatus()
    await page.clock.runFor(10001)
    await unchanged
    assert.equal(credentialReads, 1)

    state = 'offline'
    controls.setTargetConnection('east', state)
    const credentials = page.waitForResponse((response) =>
      response.url().endsWith('/targets/east/credentials'),
    )
    await page.clock.runFor(10001)
    await details.locator('.connection-detail-state[data-state="offline"]').waitFor()
    await credentials
    await details.getByRole('button', { name: '关闭连接详情' }).click()
    assert.equal(await online.getAttribute('aria-pressed'), 'true')
    assert.ok(await card.isHidden())
    assert.ok(
      await page.getByRole('heading', { name: /已登记连接/ }).evaluate((el) => el === document.activeElement),
    )
    const before = { statusReads, credentialReads }
    await page.clock.runFor(20000)
    assert.deepEqual({ statusReads, credentialReads }, before)
  })
})

test('connections: reopening ignores the previous credential read', async () => {
  await loggedIn(async ({ page, controls }) => {
    controls.setTargetConnection('east', 'offline')
    await page.route('**/api/v2/targets/east/status', (route) =>
      route.fulfill({
        json: {
          targetId: 'east',
          state: 'offline',
          binding: { linuxUser: 'fixture-user', address: '192.0.2.42', port: 22, hostFingerprint: 'fixture' },
        },
      }),
    )
    let outstanding
    let reads = 0
    await page.route('**/api/v2/targets/east/credentials', (route) => {
      if (++reads === 1) {
        outstanding = route
        return
      }
      return route.fulfill({ json: { active: null, candidate: null, canRememberPassword: false } })
    })
    await page.route('**/api/v2/targets/east/reconnect', (route) =>
      route.fulfill({
        status: 409,
        json: {
          code: 'SAVED_SSH_CREDENTIALS_UNAVAILABLE',
          detail: '请在详情中验证并保存此连接的 SSH 凭据。',
        },
      }),
    )
    await page.getByRole('button', { name: '连接管理', exact: true }).click()
    const card = page.locator('.environment-card').filter({ hasText: 'east' })
    const first = page.waitForRequest((request) => request.url().endsWith('/targets/east/credentials'))
    await card.getByRole('button', { name: '连接', exact: true }).click()
    await first
    const details = page.getByRole('dialog', { name: '连接详情', exact: true })
    await details.getByRole('alert').filter({ hasText: '请在详情中验证并保存此连接的 SSH 凭据。' }).waitFor()
    await details.locator('.connection-detail-state[data-state="offline"]').waitFor()
    const aborted = page.waitForEvent('requestfailed', {
      predicate: (request) => request.url().endsWith('/targets/east/credentials'),
    })
    await details.getByRole('button', { name: '关闭连接详情' }).click()
    await aborted
    assert.ok(
      await card
        .getByRole('button', { name: '连接', exact: true })
        .evaluate((el) => el === document.activeElement),
    )
    await outstanding?.abort().catch(() => {})
    await card.getByRole('button', { name: '详情', exact: true }).click()
    await details.getByText('服务未初始化加密凭据库，密码不会保存。').waitFor()
    assert.equal(await details.getByLabel('SSH 认证方式').inputValue(), 'password')
    assert.equal(reads, 2)
  })
})

test('appearance: browser chrome follows actual light, dark and system theme changes', async () => {
  await loggedIn(async ({ page, sessionRow, commandWrites }) => {
    async function assertEdges(theme, top, bottom) {
      const edges = await page.evaluate(
        ([top, bottom]) => {
          const workspace = document.querySelector('.workspace').getBoundingClientRect()
          return [top, bottom].map((selector, i) => {
            const element = document.querySelector(selector)
            const style = getComputedStyle(element)
            const rect = element.getBoundingClientRect()
            return {
              position: style.position,
              color: style.backgroundColor,
              fillsWidth: Math.abs(rect.width - workspace.width) < 2,
              touchesEdge: Math.abs(i === 0 ? rect.top - workspace.top : rect.bottom - workspace.bottom) < 2,
            }
          })
        },
        [top, bottom],
      )
      assert.deepEqual(
        edges,
        Array(2).fill({
          position: 'sticky',
          color: theme === 'light' ? 'rgb(245, 251, 255)' : 'rgb(3, 10, 17)',
          fillsWidth: true,
          touchesEdge: true,
        }),
      )
      assert.equal(await page.locator('.browser-chrome-edge').count(), 0)
    }
    async function assertTheme(theme) {
      await page.waitForFunction((value) => document.documentElement.dataset.theme === value, theme)
      const actual = await page.evaluate(() => {
        const rail = document.querySelector('.tool-rail')
        const active = rail?.querySelector('.rail-tool.active')
        return {
          tint: document.querySelector('meta[name="theme-color"]').content,
          scheme: document.querySelector('meta[name="color-scheme"]').content,
          cssScheme: getComputedStyle(document.documentElement).colorScheme,
          root: getComputedStyle(document.documentElement).backgroundColor,
          body: getComputedStyle(document.body).backgroundColor,
          rail:
            rail?.getClientRects().length && active
              ? [
                  getComputedStyle(rail).backgroundColor,
                  getComputedStyle(active).backgroundColor,
                  getComputedStyle(active).color,
                ]
              : null,
        }
      })
      const light = theme === 'light'
      const background = light ? 'rgb(245, 251, 255)' : 'rgb(3, 10, 17)'
      assert.deepEqual(actual, {
        tint: light ? '#f5fbff' : '#030a11',
        scheme: theme,
        cssScheme: theme,
        root: background,
        body: background,
        rail: (await page.locator('.tool-rail').isVisible())
          ? light
            ? ['rgb(231, 240, 246)', 'rgb(185, 216, 229)', 'rgb(21, 63, 77)']
            : ['rgb(3, 10, 17)', 'rgb(15, 41, 54)', 'rgb(244, 251, 255)']
          : null,
      })
    }
    async function checkAppearance(settings) {
      const groups = settings.locator('.appearance-group')
      await groups.first().waitFor()
      const opened = () =>
        groups.evaluateAll((items) => items.map((item) => item.getClientRects().length > 0))
      assert.deepEqual(await opened(), [true, false, false, false])
      const layout = settings.getByRole('tab', { name: '外观', exact: true })
      const reading = settings.getByRole('tab', { name: '交互', exact: true })
      await layout.click()
      await reading.click()
      const full = settings.getByLabel('完整渲染已加载消息（辅助阅读）')
      const initial = await full.isChecked()
      await full.setChecked(!initial)
      await reading.click()
      await reading.press('ArrowDown')
      assert.deepEqual(await opened(), [false, false, true, false])
      await reading.click()
      assert.equal(await full.isChecked(), !initial)
      await full.setChecked(initial)
      await layout.click()
      assert.deepEqual(await opened(), [true, false, false, false])
      assert.equal(await settings.getByRole('tab').count(), 5)
    }
    async function selectTheme(value) {
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      const settings = page.getByRole('dialog', { name: '系统设置', exact: true })
      await checkAppearance(settings)
      await settings.getByLabel('主题', { exact: true }).selectOption(value)
      await settings.getByRole('button', { name: '保存设置', exact: true }).click()
      await settings.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      await settings.getByRole('button', { name: '关闭设置', exact: true }).click()
      await settings.waitFor({ state: 'detached' })
    }
    await assertTheme('light')
    const rail = page.getByRole('complementary', { name: '工作台工具', exact: true })
    const picker = rail.locator('.rail-footer .rail-theme-picker')
    const select = picker.getByRole('combobox')
    await select.waitFor()
    assert.equal(await picker.locator('.rail-theme-sun').count(), 1)
    assert.deepEqual(await select.locator('option').allTextContents(), ['深色模式', '浅色模式', '跟随系统'])
    assert.equal(await select.inputValue(), 'light')
    await select.selectOption('dark')
    await assertTheme('dark')
    assert.equal(await picker.locator('.rail-theme-moon').count(), 1)
    await rail.getByRole('button', { name: '固定侧栏', exact: true }).click()
    const desktopLabel = picker.locator('.rail-label')
    await desktopLabel.filter({ hasText: /^深色模式$/ }).waitFor()
    await rail.getByRole('button', { name: 'Codex RC v' + pkg.version, exact: true }).click()
    const versionPanel = page.getByRole('dialog', { name: '版本信息' })
    await versionPanel.getByText('当前版本 v' + pkg.version, { exact: true }).waitFor()
    assert.equal(await versionPanel.getByText('检查更新').count(), 0)
    await versionPanel.getByRole('button', { name: '关闭版本信息' }).click()
    await select.selectOption('light')
    await desktopLabel.filter({ hasText: /^浅色模式$/ }).waitFor()
    await assertTheme('light')
    await rail.getByRole('button', { name: '取消固定', exact: true }).click()
    await selectTheme('dark')
    await assertTheme('dark')
    await selectTheme('light')
    await assertTheme('light')
    await page.reload()
    await sessionRow('项目 A').waitFor()
    await assertTheme('light')
    await page.emulateMedia({ colorScheme: 'dark' })
    await select.selectOption('system')
    await assertTheme('dark')
    await page.emulateMedia({ colorScheme: 'light' })
    await assertTheme('light')
    await page.setViewportSize({ width: 390, height: 844 })
    await page.locator('.workspace.mobile-layout').waitFor()
    await assertTheme('light')
    await assertEdges('light', '.list-header', '.session-view-tabs')
    await page.getByRole('button', { name: '展开导航侧栏', exact: true }).click()
    const drawer = page.getByRole('dialog', { name: '导航侧栏', exact: true })
    await drawer
      .locator('.rail-theme-picker .rail-label')
      .filter({ hasText: /^跟随系统$/ })
      .waitFor()
    const mobilePicker = drawer.locator('.rail-theme-picker').getByRole('combobox')
    assert.equal(await mobilePicker.inputValue(), 'system')
    await mobilePicker.selectOption('dark')
    await assertTheme('dark')
    await assertEdges('dark', '.list-header', '.session-view-tabs')
    assert.equal(await mobilePicker.inputValue(), 'dark')
    await mobilePicker.selectOption('light')
    await assertTheme('light')
    await mobilePicker.selectOption('system')
    await page.emulateMedia({ colorScheme: 'dark' })
    await assertTheme('dark')
    await page.emulateMedia({ colorScheme: 'light' })
    await assertTheme('light')
    await mobilePicker.selectOption('dark')
    await assertTheme('dark')
    await drawer.getByRole('button', { name: '系统设置', exact: true }).click()
    const settings = page.getByRole('dialog', { name: '系统设置', exact: true })
    await checkAppearance(settings)
    assert.equal(await settings.getByLabel('主题', { exact: true }).inputValue(), 'dark')
    await settings.getByLabel('主题', { exact: true }).selectOption('system')
    await settings.getByRole('button', { name: '保存设置', exact: true }).click()
    await settings.getByRole('status').filter({ hasText: '已保存' }).waitFor()
    await settings.getByRole('button', { name: '关闭设置', exact: true }).click()
    await settings.waitFor({ state: 'detached' })
    await sessionRow('项目 A').locator('.thread-row').click()
    const composer = page.locator('.chat .composer textarea')
    await composer.fill('保留的合成草稿')
    assert.equal(await page.locator('.account-trigger').count(), 0)
    for (const [width, height, theme] of [
      [390, 844, 'light'],
      [320, 720, 'dark'],
      [650, 390, 'light'],
      [390, 420, 'dark'],
    ]) {
      await page.setViewportSize({ width, height })
      await page.emulateMedia({ colorScheme: theme })
      await assertTheme(theme)
      await page.waitForFunction((value) => {
        const height = document.querySelector('.workspace').getBoundingClientRect().height
        return Math.abs(height - value) < 2
      }, height)
      await assertEdges(theme, '.chat-header', '.status-strip')
      assert.equal(await composer.inputValue(), '保留的合成草稿')
      assert.ok(
        await composer.evaluate((node) => {
          const bounds = node.getBoundingClientRect()
          const visible = window.visualViewport
          return (
            node === document.activeElement &&
            bounds.top >= (visible?.offsetTop ?? 0) &&
            bounds.bottom <= (visible?.offsetTop ?? 0) + (visible?.height ?? innerHeight)
          )
        }),
      )
    }
    await page.getByRole('button', { name: '返回会话列表', exact: true }).click()
    const account = page.locator('.list-header .account-trigger')
    await account.click()
    const navigationDrawer = page.getByRole('dialog', { name: '导航侧栏', exact: true })
    const railAccount = navigationDrawer.getByRole('button', { name: /用户账户菜单$/ })
    await railAccount.click()
    const menu = navigationDrawer.getByRole('menu', { name: '用户账户菜单', exact: true })
    await menu.waitFor()
    await page.evaluate(() => {
      const viewport = window.visualViewport
      Object.defineProperties(viewport, {
        scale: { value: 1.25, configurable: true },
        width: { value: 290, configurable: true },
        height: { value: 350, configurable: true },
        offsetLeft: { value: 24, configurable: true },
        offsetTop: { value: 16, configurable: true },
      })
      viewport.dispatchEvent(new Event('resize'))
      viewport.dispatchEvent(new Event('scroll'))
    })
    await page.waitForFunction(() => {
      const menu = document.querySelector('.account-popup')?.getBoundingClientRect()
      const rail = document.querySelector('.rail-drawer')?.getBoundingClientRect()
      return (
        menu &&
        rail &&
        rail.left >= 24 &&
        rail.right <= 314 &&
        rail.top >= 16 &&
        rail.bottom <= 366 &&
        menu.left >= rail.left &&
        menu.right <= rail.right
      )
    })
    await page.keyboard.press('Escape')
    await menu.waitFor({ state: 'detached' })
    assert.ok(await railAccount.evaluate((node) => node === document.activeElement))
    await page.keyboard.press('Escape')
    await navigationDrawer.waitFor({ state: 'detached' })
    assert.ok(await account.evaluate((node) => node === document.activeElement))
    assert.equal(commandWrites.length, 0)
  })
})

test('layout: pending approvals leave mobile navigation and the visible composer usable', async () => {
  await loggedIn(async ({ page, sessionRow, interactionWrites, commandWrites }) => {
    const stack = page.locator('.interaction-window-stack')
    for (const width of [390, 320]) {
      await page.setViewportSize({ width, height: 844 })
      await stack.locator('.interaction-banner-title').getByText('项目 B · west', { exact: true }).waitFor()
      await page.waitForFunction(() => {
        const footer = document.querySelector('.session-view-tabs')
        const dock = document.querySelector('.interaction-window-stack')
        return dock && footer && dock.getBoundingClientRect().bottom <= footer.getBoundingClientRect().top
      })
      for (const label of ['活跃会话', '目录列表', '全部会话']) {
        const tab = page.getByRole('button', { name: label, exact: true })
        await tab.click()
        assert.equal(await tab.getAttribute('aria-pressed'), 'true')
      }
    }
    await page.setViewportSize({ width: 844, height: 390 })
    await sessionRow('项目 A').locator('.thread-row').click()
    const composer = page.getByRole('textbox', { name: '会话消息输入', exact: true })
    await composer.fill('横屏未发送草稿')
    await page.evaluate(() => {
      const viewport = window.visualViewport
      Object.defineProperties(viewport, {
        height: { value: 225, configurable: true },
        offsetTop: { value: 12, configurable: true },
      })
      viewport.dispatchEvent(new Event('resize'))
    })
    await page.waitForFunction(() => {
      const rect = document.querySelector('.workspace').getBoundingClientRect()
      return Math.abs(rect.height - 225) < 2 && Math.abs(rect.top - 12) < 2
    })
    assert.equal(await composer.inputValue(), '横屏未发送草稿')
    assert.ok(
      await composer.evaluate((node) => {
        const rect = node.getBoundingClientRect()
        return node === document.activeElement && rect.top >= 12 && rect.bottom <= 237
      }),
    )
    await page.evaluate(() => {
      Object.defineProperty(window.visualViewport, 'scale', { value: 1.3, configurable: true })
      window.visualViewport.dispatchEvent(new Event('resize'))
    })
    await page.waitForFunction(() => !document.documentElement.classList.contains('rc-mobile-viewport'))
    assert.equal(await composer.inputValue(), '横屏未发送草稿')
    assert.equal(interactionWrites.length, 0)
    assert.equal(commandWrites.length, 0)
  })
})

test('layout: long approval details scroll independently of every decision button', async () => {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, b, controls, sessionRow, windowWrites } = ctx
      const approval = {
        key: 'same-request',
        method: 'item/fileChange/requestApproval',
        title: '文件修改审批',
        submitted: false,
        reason: '请核对修改范围。',
        fileChanges: 'src/fixture.ts\n'.repeat(75),
        diff: '+changed line\n'.repeat(900) + '+last line',
        options: ['accept', 'acceptForSession', 'decline', 'cancel'],
      }
      const pending = [approval, { ...approval, key: 'next' }, { ...approval, key: 'last' }]
      controls.windowFixtures = { west: pending, east: [] }
      b.pendingKeys = pending.map((item) => item.key)
      b.pendingCount = pending.length
      await loginWorkspace(ctx)
      await sessionRow('项目 B').locator('.thread-row').click()
      await page.locator('.composer textarea').waitFor()

      const details = page.locator('.request-approval-details[open]')
      async function verifyLayout(width, height) {
        await page.setViewportSize({ width, height })
        await page.evaluate(
          () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
        )
        // Playwright's click() scrolls offscreen controls into view, so check
        // the hit targets directly before interacting with any of them.
        await page.waitForFunction(
          () => {
            const review = document.querySelector('.request-approval-details[open]')
            if (!review || review.clientHeight < 32 || review.scrollHeight <= review.clientHeight)
              return false
            const buttons = review.closest('.request-card').querySelectorAll('button.option')
            const stack = review.closest('.interaction-window-stack')
            const editor = document.querySelector('.composer textarea')
            if (stack && stack.getBoundingClientRect().bottom > editor.getBoundingClientRect().top)
              return false
            return (
              buttons.length === 4 &&
              [...buttons].every((button) => {
                const { left, width, top, bottom } = button.getBoundingClientRect()
                return [top + 2, bottom - 2].every((y) =>
                  button.contains(document.elementFromPoint(left + width / 2, y)),
                )
              })
            )
          },
          null,
          { timeout: 4000 },
        )
        const positions = await details.evaluate(async (review) => {
          const card = review.closest('.request-card')
          const actions = card.querySelector('.option-list')
          review.scrollTop = 0
          const before = actions.getBoundingClientRect().top
          review.scrollTop = review.scrollHeight
          await new Promise((resolve) => requestAnimationFrame(resolve))
          return {
            before,
            after: actions.getBoundingClientRect().top,
            scrolled: review.scrollTop > 0,
            endVisible:
              review.querySelector('[aria-label="Diff完整内容"]').getBoundingClientRect().bottom <=
              review.getBoundingClientRect().bottom + 1,
          }
        })
        assert.equal(positions.scrolled, true)
        assert.equal(positions.endVisible, true)
        assert.equal(positions.after, positions.before)
      }

      const sizes = [
        [1280, 800],
        [390, 720],
        [320, 568],
        [844, 390],
        [667, 320],
        [844, 300],
      ]
      const stack = page.locator('.interaction-window-stack')
      await stack.getByRole('button', { name: '查看详情', exact: true }).click()
      assert.equal(await details.getByLabel('Diff完整内容').textContent(), approval.diff)
      for (const [width, height] of sizes) await verifyLayout(width, height)
      await stack.getByRole('button', { name: '收起交互面板' }).click()
      await stack.locator('.interaction-stack-preview').first().waitFor()

      await page.setViewportSize({ width: 1280, height: 800 })
      await page.getByLabel('工作台工具', { exact: true }).getByRole('button', { name: '系统设置' }).click()
      const settings = page.getByRole('dialog', { name: '系统设置', exact: true })
      await settings.getByRole('tab', { name: '交互', exact: true }).click()
      await settings.getByLabel('待处理交互', { exact: true }).selectOption('false')
      await settings.getByRole('button', { name: '保存设置' }).click()
      await settings.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      await settings.getByRole('button', { name: '关闭设置', exact: true }).click()
      const inline = page.getByRole('group', { name: '待处理交互', exact: true })
      const second = inline.locator('.request-card').nth(1)
      await second.locator('summary').click()
      for (const [width, height] of sizes) await verifyLayout(width, height)
      await verifyLayout(390, 720)
      await details.locator('summary').click()
      await inline.locator('.request-full-body').waitFor({ state: 'detached' })
      await second.locator('summary').click()
      await details.waitFor()
      await second.getByRole('button', { name: '折叠请求' }).click()
      await inline.locator('.request-full-body').waitFor({ state: 'detached' })
      await page.setViewportSize({ width: 844, height: 390 })
      await second.getByRole('button', { name: '展开请求' }).click()
      await second.getByText('查看详情', { exact: true }).waitFor()
      await page.setViewportSize({ width: 320, height: 720 })
      const close = (panel) => panel.getByRole('button', { name: '关闭待处理交互', exact: true })
      assert.equal(await close(second).innerText(), '关闭')
      assert.ok(
        await close(second).evaluate((button) => {
          const heading = button.closest('.request-heading')
          const rect = button.getBoundingClientRect()
          return Math.abs(heading.getBoundingClientRect().right - rect.right) < 1 && rect.right <= innerWidth
        }),
      )
      await close(second).click()
      assert.equal(await inline.locator('.request-card').count(), 2)
      await close(inline).first().click()
      await close(inline).click()
      await inline.waitFor({ state: 'detached' })
      await page.setViewportSize({ width: 1280, height: 800 })
      await sessionRow('项目 B').locator('.red-dot.big').waitFor()
      await page.getByRole('button', { name: '快捷处理 项目 B', exact: true }).click()
      await inline.locator('.request-card').nth(2).waitFor()
      assert.equal(windowWrites.length, 0)
    },
    { hasTouch: true },
  )
})

test('chat: mobile swipes open only the current menu or return to the list', async () => {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow } = ctx
      page.setDefaultTimeout(5000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').click()
      const input = page.getByLabel('会话消息输入', { exact: true })
      await input.fill('手势草稿')
      const transcript = page.locator('.chat .transcript')
      const menu = page.getByRole('dialog', { name: '会话管理' })
      const list = page.getByRole('complementary', { name: '会话列表' })
      async function swipe(target, x, dx, dy = 0, kind = 'touchend') {
        await target.evaluate(
          (el, { x, dx, dy, kind }) => {
            const touch = (type, cx, cy) => {
              const e = new Event(type, { bubbles: true, cancelable: true })
              const points = [{ identifier: 7, clientX: cx, clientY: cy }]
              Object.defineProperties(e, {
                touches: { value: type === 'touchend' ? [] : points },
                changedTouches: { value: points },
              })
              el.dispatchEvent(e)
            }
            touch('touchstart', x, 200)
            touch('touchmove', x + dx / 2, 200 + dy / 2)
            if (kind !== 'hold') touch(kind, x + dx, 200 + dy)
          },
          { x, dx, dy, kind },
        )
      }
      await page.locator('.chat-avatar .session-header-status').waitFor()
      for (const name of ['SSH 终端', '当前会话更多操作'])
        await page.locator('.chat-header').getByLabel(name).waitFor()
      await swipe(input, 230, -150)
      await swipe(transcript, 275, -18)
      await swipe(transcript, 275, -110, 145)
      await swipe(transcript, 371, -140)
      await swipe(transcript, 275, -140, 0, 'touchcancel')
      const settled = () => page.locator('.workspace[data-swipe]').waitFor({ state: 'detached' })
      await settled()
      for (const dx of [-180, 180]) {
        await swipe(transcript, 180, dx, 0, 'hold')
        const pane = page.locator(dx < 0 ? '.session-menu-dialog' : '.chat')
        await pane.waitFor()
        const rect = await pane.boundingBox()
        assert.ok(dx < 0 ? rect.x > 250 && rect.x < 355 : Math.abs(rect.x - 90) < 2, JSON.stringify(rect))
        if (dx < 0) assert.equal(await menu.count(), 0)
        else assert.ok(await page.locator('.sessions').isVisible())
        await transcript.dispatchEvent('touchcancel')
        await settled()
      }
      assert.equal(await menu.count(), 0)
      assert.equal(await input.inputValue(), '手势草稿')
      const cdp =
        page.context().browser().browserType().name() === 'chromium'
          ? await page.context().newCDPSession(page)
          : null
      async function drag(target, x, dx, dy = 0) {
        if (!cdp) return swipe(target, x, dx, dy)
        const rect = await target.boundingBox()
        for (let i = 0; i <= 6; i++)
          await cdp.send('Input.dispatchTouchEvent', {
            type: i ? 'touchMove' : 'touchStart',
            touchPoints: [{ x: x + (dx * i) / 6, y: rect.y + 50 + (dy * i) / 6 }],
          })
        await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
      }
      await drag(transcript, 275, -170, 9)
      await menu.waitFor()
      await menu.getByText('项目 A', { exact: true }).waitFor()
      const rect = await menu.boundingBox()
      assert.ok(rect.width <= 345 && rect.height < 490 && Math.abs(rect.y + rect.height / 2 - 333.5) < 3)
      assert.ok(
        await menu
          .locator('.menu-action')
          .evaluateAll((nodes) =>
            nodes.every(
              (n) =>
                (n.querySelector('svg') || n.querySelector('input[role=switch]')) &&
                n.offsetHeight >= 44 &&
                getComputedStyle(n).borderTopStyle !== 'none',
            ),
          ),
      )
      for (const name of ['查看操作记录', '归档', '快捷动作'])
        assert.equal(await menu.getByRole('button', { name, exact: true }).count(), 0)
      if (process.env.MENU_SHOT) await page.screenshot({ path: process.env.MENU_SHOT })
      await swipe(menu, 90, 160, 0, 'hold')
      assert.ok((await menu.boundingBox()).x > rect.x + 65)
      await menu.dispatchEvent('touchcancel')
      await settled()
      await swipe(menu, 90, 24)
      await settled()
      await swipe(menu, 90, 15, 130)
      assert.ok(Math.abs((await menu.boundingBox()).x - rect.x) < 1)
      await drag(menu, 90, 170)
      await menu.waitFor({ state: 'detached' })
      assert.equal(await input.inputValue(), '手势草稿')
      assert.ok(await transcript.isVisible())
      await drag(transcript, 70, 165)
      await settled()
      await list.waitFor()
      const rows = page.locator('.thread-list')
      if (process.env.MENU_SHOT) await page.screenshot({ path: process.env.MENU_SHOT + '.list.png' })
      assert.equal(
        await page.locator('.list-header .scan-button,.list-header .list-search-toggle').count(),
        0,
      )
      const search = page.getByPlaceholder('搜索', { exact: true })
      await search.fill('项目 A')
      await search.press('Enter')
      await sessionRow('项目 B').waitFor({ state: 'hidden' })
      await search.press('Escape')
      await sessionRow('项目 B').waitFor()
      const drawer = page.getByRole('dialog', { name: '导航侧栏' })
      await swipe(rows, 90, 30)
      await swipe(rows, 90, 160, 0, 'touchcancel')
      await swipe(rows, 90, 80, -130)
      assert.equal(await drawer.count(), 0)
      const entry = sessionRow('项目 A')
      await drag(entry.locator('.thread-row'), 230, -150, 4)
      const mute = entry.getByRole('button', { name: '勿扰', exact: true })
      await mute.waitFor()
      await page.setViewportSize({ width: 320, height: 667 })
      assert.ok(
        await entry.evaluate((el) => {
          const row = el.getBoundingClientRect()
          const buttons = [...el.querySelectorAll('.row-quick-actions button')]
          return (
            buttons.length === 4 &&
            buttons.every((b) => {
              const r = b.getBoundingClientRect()
              const range = document.createRange()
              range.selectNodeContents(b)
              const text = range.getBoundingClientRect()
              return (
                b.childElementCount === 0 &&
                Math.abs(text.top + text.height / 2 - r.top - r.height / 2) < 2 &&
                r.left >= row.left &&
                r.right <= row.right &&
                b.scrollWidth <= b.clientWidth
              )
            })
          )
        }),
      )
      await mute.click()
      await page.setViewportSize({ width: 375, height: 667 })
      await entry.getByLabel('已勿扰').waitFor()
      assert.equal(await entry.locator('.row-quick-actions').count(), 0)
      await drag(sessionRow('项目 A').locator('.thread-row'), 66, 164, 6)
      await drawer.waitFor()
      await page.locator('.rail-scrim').click({ position: { x: 345, y: 220 } })
      await drawer.waitFor({ state: 'hidden' })
      await list.waitFor()
      await swipe(rows, 180, 1, 32)
      await swipe(rows, 180, 1, 210, 'touchcancel')
      assert.equal(ctx.scanWrites.length, 0)
      await drag(rows, 180, 1, 205)
      const notice = page.locator('.list-heading').getByText('扫描完成', { exact: true })
      await notice.waitFor()
      const started = Date.now()
      await notice.waitFor({ state: 'detached', timeout: 4100 })
      assert.ok(Date.now() - started >= 2700)
      assert.equal(ctx.scanWrites.length, 2)
      await sessionRow('项目 A').locator('.thread-row').click()
      await input.waitFor()
      assert.equal(await input.inputValue(), '手势草稿')
      assert.equal(ctx.commandWrites.length, 0)
      assert.equal(ctx.interactionWrites.length, 0)
      assert.equal(ctx.lifecycleWrites.length, 0)
    },
    { terminal: true, hasTouch: true, viewport: { width: 375, height: 667 } },
  )
})

test('accessibility: session inspection dialogs contain focus and return it to the opening control', async () => {
  await loggedIn(async ({ page, sessionRow, interactionWrites }) => {
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    const more = page.getByRole('button', { name: '当前会话更多操作', exact: true })
    const header = page.locator('.chat-header')
    assert.equal(await header.getByRole('button', { name: /复制|查找|详情/ }).count(), 0)
    const desktop = await more.boundingBox()
    const menu = await openSessionMenu(page)
    const anchored = await menu.boundingBox()
    assert.ok(
      anchored.y >= desktop.y + desktop.height &&
        Math.abs(anchored.x + anchored.width - desktop.x - desktop.width) < 2,
    )
    async function checkCopyActions() {
      const primary = menu.getByRole('group', { name: '查看与复制', exact: true })
      assert.equal(await primary.getByRole('button').first().innerText(), '复制终端恢复命令')
      assert.equal(await primary.getByRole('button').nth(1).innerText(), '复制会话 ID')
    }
    await checkCopyActions()
    await menu.getByRole('button', { name: '关闭会话管理', exact: true }).press('Escape')
    await menu.waitFor({ state: 'detached' })
    assert.ok(await more.evaluate((node) => node === document.activeElement))
    await openSessionMenu(page)
    const details = menu.getByRole('button', { name: '会话详情', exact: true })
    async function checkDialog(trigger, title, first, last, returnTo = trigger) {
      await trigger.press('Enter')
      const dialog = page.getByRole('dialog', { name: title, exact: true })
      const close = dialog.getByRole('button', { name: first, exact: true })
      await page.waitForFunction(
        (label) => document.activeElement?.getAttribute('aria-label') === label,
        first,
      )
      const end = dialog.getByRole(last.role, { name: last.name, exact: true })
      await close.press('Shift+Tab')
      assert.ok(await end.evaluate((node) => node === document.activeElement))
      await end.press('Tab')
      assert.ok(await close.evaluate((node) => node === document.activeElement))
      await close.press('Escape')
      await dialog.waitFor({ state: 'detached' })
      assert.ok(await returnTo.evaluate((node) => node === document.activeElement))
    }
    await checkDialog(details, '会话详情', '关闭会话详情', { role: 'button', name: '导出已加载消息' }, more)
    await openSessionMenu(page)
    await menu.getByRole('button', { name: '查找消息', exact: true }).click()
    await page.getByRole('textbox', { name: '查找已加载消息', exact: true }).fill('合成')
    await checkDialog(
      page.getByRole('button', { name: '搜索更早历史', exact: true }),
      '搜索会话历史',
      '关闭历史搜索',
      { role: 'button', name: '开始搜索' },
    )
    await page.getByRole('textbox', { name: '查找已加载消息' }).press('Escape')
    assert.ok(await more.evaluate((node) => node === document.activeElement))
    await page.setViewportSize({ width: 320, height: 620 })
    await openSessionMenu(page)
    const sheet = await menu.boundingBox()
    assert.ok(sheet.x >= 12 && sheet.x + sheet.width <= 308 && Math.abs(sheet.y + sheet.height / 2 - 310) < 2)
    await checkCopyActions()
    await menu.getByRole('button', { name: '关闭会话管理', exact: true }).click()
    assert.equal(interactionWrites.length, 0)
  })
})

test('chat: measuring the status bar preserves the execution switch and transcript scroll position', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, a, sessionRow, versions, publish } = ctx
    ctx.updateAttention(false, undefined, false)
    Object.assign(a, { status: 'active', activeTurnId: 'turn', activeTurnStartedAt: Date.now() / 1000 - 90 })
    await page.setViewportSize({ width: 1680, height: 800 })
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await page.locator('.quota-control').filter({ hasText: '75%' }).waitFor()
    const transcript = page.locator('.transcript')
    const fold = page.locator('.status-fold')
    const position = () =>
      transcript.evaluate(async (view) => {
        // Let both the scheduled width measurement and any resulting scroll event run.
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
        const button = view.querySelector('.execution-switch').getBoundingClientRect()
        const dot = document.querySelector('.working .processing-dot').getBoundingClientRect()
        return {
          remaining: view.scrollHeight - view.clientHeight - view.scrollTop,
          following: view.classList.contains('follow-latest'),
          gap: dot.top - button.bottom,
        }
      })
    const desktop = await position()
    assert.equal(await fold.count(), 0)
    assert.ok(Math.abs(desktop.remaining) <= 1 && desktop.following, JSON.stringify(desktop))
    a.contextRemainingPercent = 63
    versions.east.revision++
    publish()
    await page.locator('.context-control').filter({ hasText: '63%' }).waitFor()
    assert.deepEqual(await position(), desktop)

    await page.setViewportSize({ width: 390, height: 800 })
    await fold.click()
    await page.locator('.context-control').waitFor()
    const mobile = await position()
    assert.ok(Math.abs(mobile.remaining) <= 1 && mobile.following, JSON.stringify(mobile))
    // Request another measurement without actually changing the available space.
    const measure = () => page.evaluate(() => window.dispatchEvent(new Event('resize')))
    await measure()
    assert.deepEqual(await position(), mobile)
    await transcript.evaluate((view) => (view.scrollTop -= 150))
    const history = await position()
    assert.equal(history.following, false)
    await measure()
    assert.deepEqual(await position(), history)
  })
})

test('chat: searching loaded messages reveals offscreen blocks and keeps the selected scope', async () => {
  await loggedIn(async ({ page, sessionRow, commandWrites }) => {
    const turnId = 'long-loaded-turn'
    let paginatedTranscriptReads = 0
    await page.route('**/targets/east/threads/shared/transcript?*', (route) => {
      if (new URL(route.request().url()).searchParams.has('cursor')) paginatedTranscriptReads++
      return route.fulfill({
        json: {
          targetId: 'east',
          epoch: 'east-epoch',
          threadId: 'shared',
          turns: [
            {
              id: turnId,
              status: 'completed',
              items: Array.from({ length: 150 }, (_, index) => ({
                id: String(index),
                type: 'agentMessage',
                text:
                  (index === 0 || index === 149 ? '合成唯一标记 ' + index : '合成消息 ' + index) +
                  '。'.repeat(140),
              })),
            },
          ],
          nextCursor: null,
        },
      })
    })
    await page.route('**/targets/east/threads/shared/history-search', (route) =>
      route.fulfill({
        json: {
          matches: [{ turnId, itemId: '0', role: 'assistant', excerpt: '合成历史查找记录' }],
          scanned: 150,
          partialCount: 0,
          nextCursor: null,
          limitReached: false,
        },
      }),
    )
    await sessionRow('项目 A').locator('.thread-row').click()
    const first = page.getByText(/^合成唯一标记 0/)
    const last = page.getByText(/^合成唯一标记 149/)
    await last.waitFor()
    await first.waitFor({ state: 'detached' })
    const menu = await openSessionMenu(page)
    await menu.getByRole('button', { name: '查找消息', exact: true }).click()
    const query = page.getByRole('textbox', { name: '查找已加载消息', exact: true })
    await query.fill('合成唯一标记')
    const position = page.locator('.message-search').getByRole('status')
    await position.getByText('2 / 2', { exact: true }).waitFor()
    await page.getByRole('button', { name: '下一个匹配' }).click()
    async function assertVisible(index) {
      await page.waitForFunction(
        (key) => {
          const viewport = document.querySelector('.transcript')
          const message = Array.from(viewport.querySelectorAll('[data-message-key]')).find(
            (node) => node.getAttribute('data-message-key') === key,
          )
          const box = message?.getBoundingClientRect()
          const area = viewport.getBoundingClientRect()
          return (
            box &&
            box.bottom > area.top &&
            box.top < area.bottom &&
            message.classList.contains('message-match')
          )
        },
        JSON.stringify([turnId, String(index)]),
      )
      assert.ok(await page.locator('.turn-placeholder').count())
    }
    await assertVisible(0)
    await position.getByText('1 / 2', { exact: true }).waitFor()
    await page.getByRole('button', { name: '上一个匹配' }).click()
    await assertVisible(149)
    await first.waitFor({ state: 'detached' })
    await page.getByRole('button', { name: '搜索更早历史', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: '搜索会话历史', exact: true })
    await dialog.getByRole('button', { name: '开始搜索', exact: true }).click()
    await dialog.getByRole('button', { name: '定位已加载消息', exact: true }).click()
    await assertVisible(0)
    assert.equal(paginatedTranscriptReads, 0)
    await sessionRow('项目 B').locator('.thread-row').click()
    await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
    assert.equal(await query.count(), 0)
    assert.equal(await first.count(), 0)
    assert.equal(commandWrites.length, 0)
  })
})

test('chat: same native thread ID is scoped to the selected environment', async () => {
  await loggedIn(async ({ page, sessionRow, reads, commandWrites }) => {
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await sessionRow('项目 B').locator('.thread-row').click()
    await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
    assert.equal(await page.getByText('项目 A 最近消息', { exact: true }).count(), 0)
    assert.ok(reads.some((path) => path.includes('/targets/east/threads/shared/transcript')))
    assert.ok(reads.some((path) => path.includes('/targets/west/threads/shared/transcript')))
    assert.equal(commandWrites.length, 0)
  })
})

test('chat: header and list status follow the same scoped catalog despite stale control data', async () => {
  await loggedIn(
    async ({
      page,
      sessionRow,
      a,
      versions,
      publish,
      controls,
      updateAttention,
      commandWrites,
      showSessionList,
    }) => {
      controls.controlStatusOverride = { status: 'idle', needsAttention: false, pendingCount: 0 }
      const header = page.locator('.session-header-status')
      async function assertRowMetadata(title, text, device) {
        const metadata = sessionRow(title).locator('.thread-meta')
        await metadata.waitFor()
        assert.equal(await metadata.innerText(), `${text} · ${device}`)
        assert.equal(await metadata.getAttribute('title'), `${text} · ${device}`)
      }
      async function assertStatus(title, tone, dark, light) {
        const dot = sessionRow(title).locator('.session-avatar-status.' + tone)
        await dot.waitFor()
        await page.locator('.session-header-status.' + tone).waitFor()
        const text = { idle: '空闲', running: '正在执行', waiting: '等待交互', cold: '未加载' }[tone]
        const device = title === '项目 A' ? 'east' : 'west'
        await assertRowMetadata(title, text, device)
        if (tone === 'running') {
          assert.ok(!(await page.locator('.chat-sub').innerText()).includes(text))
          await page.locator('.chat-avatar .session-header-status.running').waitFor()
        } else await page.locator('.chat-sub').getByText(text, { exact: true }).waitFor()
        const colors = await header.evaluate((el, selector) => {
          const selectedDot = document.querySelector(selector)
          const root = document.documentElement
          const previous = root.dataset.theme
          try {
            return ['dark', 'light'].map((theme) => {
              root.dataset.theme = theme
              return [getComputedStyle(el).backgroundColor, getComputedStyle(selectedDot).backgroundColor]
            })
          } finally {
            if (previous === undefined) delete root.dataset.theme
            else root.dataset.theme = previous
          }
        }, '.thread-entry.selected .session-avatar-status')
        assert.deepEqual(colors, [
          [dark, dark],
          [light, light],
        ])
      }
      await sessionRow('项目 A').locator('.thread-row').click()
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
      await assertStatus('项目 A', 'idle', 'rgb(86, 255, 173)', 'rgb(36, 135, 84)')
      a.status = 'active'
      versions.east.revision++
      publish()
      await assertStatus('项目 A', 'running', 'rgb(255, 211, 92)', 'rgb(202, 147, 0)')
      await sessionRow('项目 B').locator('.thread-row').click()
      await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
      await assertStatus('项目 B', 'waiting', 'rgb(255, 96, 116)', 'rgb(211, 50, 62)')
      updateAttention(false)
      await assertStatus('项目 B', 'idle', 'rgb(86, 255, 173)', 'rgb(36, 135, 84)')
      await page.getByRole('button', { name: /加载更多会话/ }).click()
      await sessionRow('历史项目').locator('.thread-row').click()
      await assertStatus('历史项目', 'cold', 'rgb(145, 160, 170)', 'rgb(124, 135, 147)')
      await page.setViewportSize({ width: 390, height: 844 })
      await page.locator('.session-header-status.cold').waitFor()
      await showSessionList()
      await assertRowMetadata('历史项目', '未加载', 'west')
      assert.equal(commandWrites.length, 0)
    },
  )
})

test('preferences: pin applies only to the chosen target', async () => {
  await loggedIn(async ({ page, sessionRow, managePreference, preferences, lifecycleWrites, a }) => {
    const first = page.locator('.thread-entry').first()
    await first.getByText('项目 B', { exact: true }).waitFor()
    await managePreference('项目 A', 'east', '置顶会话')
    await first.getByText('项目 A', { exact: true }).waitFor()
    await first.getByTitle('已置顶').waitFor()
    await sessionRow('项目 B').getByLabel('等待交互').waitFor()
    assert.deepEqual(preferences.east.data.pins, [a.id])
    assert.deepEqual(preferences.west.data.pins, [])
    await page.mouse.move(0, 0)
    const colors = await first.evaluate((pin) => {
      const other = document.querySelector('.thread-entry:not(.pinned):not(.selected)')
      const root = document.documentElement
      const previous = root.dataset.theme
      try {
        return ['dark', 'light'].map((theme) => {
          root.dataset.theme = theme
          return [getComputedStyle(pin).backgroundColor, getComputedStyle(other).backgroundColor]
        })
      } finally {
        if (previous === undefined) delete root.dataset.theme
        else root.dataset.theme = previous
      }
    })
    for (const [pinned, ordinary] of colors) assert.notEqual(pinned, ordinary)
    await managePreference('项目 A', 'east', '取消置顶')
    await first.getByText('项目 B', { exact: true }).waitFor()
    assert.equal(await page.locator('.thread-entry.pinned').count(), 0)
    assert.equal(lifecycleWrites.length, 0)
  })
})

test('chat: text files stay scoped and retry independently after a rejected send', async () => {
  await loggedIn(async ({ page, sessionRow, controls, commandWrites }) => {
    const open = async (name) => {
      await sessionRow(name).locator('.thread-row').click()
      await page.getByRole('heading', { name, exact: true }).waitFor()
    }
    const attach = async (files) => {
      const picker = page.waitForEvent('filechooser')
      await page.getByRole('button', { name: '添加附件', exact: true }).click()
      await (await picker).setFiles(files)
    }
    const file = { name: 'fixture.csv', content: 'item,count\nexample,7\n' }
    const listed = page.getByRole('list', { name: '待发送文件', exact: true })
    const input = page.getByLabel('会话消息输入')
    const send = page.getByRole('button', { name: '发送', exact: true })

    await open('项目 A')
    await attach([
      { name: file.name, mimeType: 'text/csv', buffer: Buffer.from(file.content) },
      { name: 'discard.txt', mimeType: 'text/plain', buffer: Buffer.from('synthetic discarded') },
      { name: 'unsupported.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.7') },
    ])
    await listed.getByText(file.name, { exact: true }).waitFor()
    await page.getByText('请选择 UTF-8 文本文件。', { exact: true }).waitFor()
    await listed.getByRole('button', { name: '移除文件 discard.txt', exact: true }).click()
    assert.equal(await listed.getByRole('listitem').count(), 1)
    assert.equal(commandWrites.length, 0)

    await open('项目 B')
    await listed.waitFor({ state: 'detached' })
    await open('项目 A')
    await listed.getByText(file.name, { exact: true }).waitFor()
    await input.fill('查看合成附件')
    controls.rejectNext = true
    const rejected = page.waitForResponse(
      (response) => new URL(response.url()).pathname.endsWith('/messages') && response.status() === 409,
    )
    await send.click()
    await rejected
    await page.getByRole('button', { name: '发送失败' }).waitFor()
    assert.equal(await input.inputValue(), '')
    assert.equal(await listed.count(), 0)
    assert.deepEqual(commandWrites[0].body.files, [file])

    await page.setViewportSize({ width: 390, height: 844 })
    await page
      .locator('.interaction-window-stack')
      .getByRole('button', { name: '关闭待处理交互', exact: true })
      .click()
    await input.fill('另一条草稿')
    await page.getByRole('button', { name: '发送失败' }).click()
    await page.getByRole('button', { name: '重新发送', exact: true }).click()
    await page
      .locator('.message.user[data-message-key]')
      .getByText(/文件附件 fixture\.csv/)
      .waitFor()
    assert.equal(await input.inputValue(), '另一条草稿')
    assert.deepEqual(commandWrites[1].body.files, [file])
    await attach([{ name: file.name, mimeType: 'text/csv', buffer: Buffer.from(file.content) }])
    await listed.getByText(file.name, { exact: true }).waitFor()
    const preflight = Promise.withResolvers()
    await page.route(
      '**/targets/east/threads/shared/control',
      async (route) => {
        await preflight.promise
        await route.fallback()
      },
      { times: 1 },
    )
    try {
      await input.focus()
      assert.ok(await input.evaluate((node) => node === document.activeElement))
      // Keep Safari's button-click focus behavior even on Chromium.
      await send.evaluate((button) => button.click())
      assert.ok(await input.evaluate((node) => node !== document.activeElement))
      assert.equal(commandWrites.length, 2, 'Keyboard dismissal does not wait for the send preflight')
    } finally {
      preflight.resolve()
    }
    await listed.waitFor({ state: 'detached' })
    await page
      .locator('.message.user[data-message-key]')
      .getByText(/另一条草稿/)
      .waitFor()
    assert.equal(await page.getByText(/文件附件 fixture\.csv/).count(), 2)
    assert.equal(commandWrites.length, 3)
    assert.deepEqual(commandWrites[2].body.files, [file])
  })
})

test('interactions: separate question cards can rotate through four choices', () =>
  withWorkspaceFixture(assertChoiceCards))

for (const mode of ['dock', 'inline']) {
  for (const blocking of [false, true]) {
    test(`interactions: separate question cards (${mode}, ${blocking ? 'blocking' : 'async'})`, async () =>
      withWorkspaceFixture((ctx) => assertQuestionCards(ctx, mode, blocking), { hasTouch: true }))
  }
}

for (const outcome of ['ready', 'muted', 'muted-inline', 'edited', 'disconnected']) {
  test(`interactions: front async answer with a same-thread approval (${outcome})`, async () => {
    await loggedIn(async (ctx) => {
      const { page, a, controls, publish, updateAttention, versions, windowWrites, sessionRow } = ctx
      const stack = page.locator('.interaction-window-stack')
      updateAttention(false)
      await stack.waitFor({ state: 'detached' })
      await sessionRow('项目 A').locator('.thread-row').click()
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
      const bubble = page.locator('.message.user').filter({ hasText: '排队的明确答案' })
      const queued = bubble.getByRole('status', { name: '已排队，等待发送' })
      const approval = {
        key: 'ordered-approval',
        title: '同一会话的独立审批',
        method: 'item/commandExecution/requestApproval',
        reason: '',
        options: ['accept', 'decline'],
        submitted: false,
        command: 'echo fixture',
        cwd: '/fixture/project',
        contextIncomplete: false,
      }
      const question = {
        key: 'ordered-question',
        title: '同一会话的异步提问',
        method: 'agentMessage/asyncQuestion',
        reason: '',
        options: [],
        submitted: false,
        blocking: false,
        responseDisabled: true,
        questions: [{ id: 'answer', header: '说明', question: '请填写本次答复', isOther: true }],
      }
      const update = () => {
        ++versions.east.revision
        publish()
      }
      controls.windowFixtures = { east: [approval, question], west: [] }
      a.needsAttention = true
      a.pendingKeys = [approval.key, question.key]
      a.pendingCount = 2
      update()
      const questionPreview = stack.getByRole('button', { name: /^显示 请填写本次答复/ })
      const openInput = stack.getByRole('button', { name: '输入', exact: true })
      const answerBox = stack.getByRole('textbox', { name: '说明：其他操作或答案' })
      const queue = stack.getByRole('button', { name: '排队提交', exact: true })
      const cancel = stack.getByRole('button', { name: '取消排队', exact: true })
      await questionPreview.click()
      await openInput.click()
      await answerBox.fill('排队的明确答案')
      await queue.click()
      await answerBox.waitFor({ state: 'detached' })
      await queued.waitFor()
      await stack.getByRole('button', { name: '同意本次', exact: true }).waitFor()
      await cancel.click()
      await bubble.waitFor({ state: 'detached' })
      await questionPreview.click()
      await openInput.click()
      assert.equal(await answerBox.inputValue(), '排队的明确答案')
      await queue.click()
      await cancel.waitFor()
      await queued.waitFor()
      assert.equal(
        windowWrites.length,
        0,
        'Queueing an answer cannot execute the approval or send blocked input',
      )

      if (outcome === 'disconnected') {
        controls.setTargetConnection('east', 'offline')
        await cancel.waitFor({ state: 'detached' })
        await bubble.waitFor({ state: 'detached' })
        assert.equal(windowWrites.length, 0)
        return
      }

      const entry = sessionRow('项目 A')
      async function muteWhileQueued() {
        await entry.locator('.row-more').click()
        await entry.getByRole('button', { name: '勿扰', exact: true }).click()
        await entry.getByLabel('已勿扰').waitFor()
        await stack.waitFor({ state: 'detached' })
        await queued.waitFor()
      }
      let approve = stack.getByRole('button', { name: '同意本次', exact: true })
      if (outcome === 'muted-inline') {
        await muteWhileQueued()
        await page.getByRole('button', { name: '系统设置', exact: true }).click()
        const dialog = page.getByRole('dialog', { name: '系统设置' })
        await dialog.getByRole('tab', { name: '交互', exact: true }).click()
        await dialog.getByLabel('待处理交互', { exact: true }).selectOption({ label: '会话内' })
        await dialog.getByRole('button', { name: '保存设置' }).click()
        await dialog.getByText('已保存', { exact: true }).waitFor()
        await dialog.getByRole('button', { name: '关闭设置', exact: true }).click()
        await entry.locator('.row-more').click()
        await entry.getByRole('button', { name: '取消勿扰', exact: true }).click()
        const inline = page.locator('.reader-inline-interaction')
        approve = inline.getByRole('button', { name: '允许本次', exact: true })
        await approve.waitFor()
        await cancel.waitFor()
        await queued.waitFor()
        assert.equal(await inline.locator('.request-card').count(), 1)
        assert.equal(await inline.getByText('请填写本次答复', { exact: true }).count(), 0)
        assert.equal(await stack.locator('.interaction-banner-main, .request-card').count(), 0)
        assert.equal(windowWrites.length, 0)
      }
      const approved = page.waitForResponse((response) =>
        response.url().endsWith('/ordered-approval/responses'),
      )
      await approve.click()
      await approved
      await cancel.waitFor()
      await queued.waitFor()
      assert.equal(await page.locator('.message.user:not([data-message-key])').count(), 1)
      assert.deepEqual(
        windowWrites.map((write) => write.key),
        [approval.key],
      )
      if (outcome === 'muted') {
        await muteWhileQueued()
        assert.equal(windowWrites.length, 1)
      }
      question.responseDisabled = false
      if (outcome === 'edited') question.questions[0].question = '请核对已修改的问题'
      const answered =
        outcome === 'edited'
          ? undefined
          : page.waitForResponse((response) => response.url().endsWith('/ordered-question/responses'))
      update()
      if (answered) {
        await answered
        await stack.waitFor({ state: 'detached' })
        await bubble.locator('.message-delivery').waitFor({ state: 'detached' })
        assert.equal(await bubble.count(), 1)
        assert.deepEqual(
          windowWrites.map(({ key }) => key),
          [approval.key, question.key],
        )
        assert.deepEqual(windowWrites[1].body.answers, { answer: ['排队的明确答案'] })
      } else {
        await stack.getByText('排队答案未发送，请按最新内容作答。', { exact: true }).waitFor()
        await bubble.waitFor({ state: 'detached' })
        await openInput.click()
        assert.equal(await answerBox.inputValue(), '', 'Changed questions need a fresh explicit answer')
        assert.equal(windowWrites.length, 1)
        await answerBox.fill('重新核对后的答案')
        const sent = page.waitForResponse((response) =>
          response.url().endsWith('/ordered-question/responses'),
        )
        await stack.getByRole('button', { name: '提交答案', exact: true }).click()
        await sent
        await stack.waitFor({ state: 'detached' })
        assert.deepEqual(windowWrites[1].body.answers, { answer: ['重新核对后的答案'] })
        assert.equal(windowWrites.length, 2)
      }
    })
  })
}

test('lifecycle: browsing Linux directories clears stale choices across targets and epochs', () =>
  assertDirectoryCreation({ windows: false }))

test('lifecycle: mobile creation in a new Windows directory without any recent directories', () =>
  assertDirectoryCreation({ windows: true }))

test('lifecycle: renaming keeps the draft through pointer interactions outside the dialog', async () => {
  await loggedIn(async ({ page, sessionRow, lifecycleWrites, created, row, state, versions, publish }) => {
    const title = '重命名测试会话'
    created.push({ target: 'west', thread: row('created-1', title) })
    state.revision++
    versions.west.revision++
    publish()
    const entry = sessionRow(title)
    const rename = page.getByRole('dialog', { name: '重命名会话', exact: true })
    const name = rename.getByLabel('新名称')
    async function openRename() {
      await entry.locator('.row-more').click()
      await entry.locator('.row-quick-actions').getByRole('button', { name: '重命名', exact: true }).click()
      await rename.waitFor()
    }

    for (const width of [1280, 390]) {
      await page.setViewportSize({ width, height: 800 })
      await openRename()
      assert.equal(await name.inputValue(), title)
      const draft = '拖选时保留这段尚未保存的新名称'
      await name.fill(draft)
      const input = await name.boundingBox()
      assert.ok(input)
      const y = input.y + input.height / 2
      await page.mouse.move(input.x + Math.min(input.width / 2, 180), y)
      await page.mouse.down()
      await page.mouse.move(5, y, { steps: 8 })
      await page.mouse.up()
      assert.ok(await rename.isVisible(), 'Releasing a text selection over the backdrop must keep the dialog')
      await page.mouse.click(5, 5)
      assert.ok(await rename.isVisible(), 'Clicking the backdrop must keep the dialog')
      assert.equal(await name.inputValue(), draft)
      assert.equal(lifecycleWrites.length, 0)

      if (width === 1280) await rename.getByTitle('关闭', { exact: true }).click()
      else await name.press('Escape')
      await rename.waitFor({ state: 'detached' })
    }

    await openRename()
    assert.equal(await name.inputValue(), title)
    await name.fill('保存的新名称')
    await rename.getByRole('button', { name: '重命名会话', exact: true }).click()
    await rename.waitFor({ state: 'detached' })
    await sessionRow('保存的新名称').waitFor()
    assert.deepEqual(
      lifecycleWrites.map(({ action, body }) => [action, body.name]),
      [['rename', '保存的新名称']],
    )
  })
})

test('lifecycle: historical preview never resumes until an explicit click', async () => {
  await loggedIn(async ({ page, sessionRow, lifecycleWrites }) => {
    await page.getByRole('button', { name: /加载更多会话/ }).click()
    await sessionRow('历史项目').locator('.thread-row').click()
    await page.getByRole('heading', { name: '历史项目', exact: true }).waitFor()
    const resume = page.getByRole('button', { name: '恢复会话', exact: true })
    await resume.waitFor()
    const centered = () =>
      resume.evaluate((button) => {
        const box = button.getBoundingClientRect()
        const chat = button.closest('.chat').getBoundingClientRect()
        return Math.abs(box.x + box.width / 2 - chat.x - chat.width / 2) < 1
      })
    assert.ok(await centered())
    await page.setViewportSize({ width: 390, height: 844 })
    assert.ok(await centered())
    assert.equal(lifecycleWrites.length, 0)
    await resume.click()
    await resume.waitFor({ state: 'detached' })
    assert.equal(lifecycleWrites.length, 1)
    assert.ok(lifecycleWrites[0].path.endsWith('/targets/west/threads/older-id/resume'))
  })
})

for (const typing of [true, false])
  test('interactions: approval focus and steering while typing=' + typing, async () => {
    await withWorkspaceFixture(async (ctx) => {
      const { page, a, controls, versions, publish, commandWrites, windowWrites } = ctx
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').click()
      page.setDefaultTimeout(6000)
      const input = page.getByLabel('会话消息输入')
      await input.fill(typing ? '继续补充' : '')
      await input.focus()
      const approval = {
        key: 'steer-approval',
        title: '审批测试',
        method: 'item/commandExecution/requestApproval',
        command: 'echo fixture',
        cwd: '/fixture/project',
        reason: '',
        submitted: false,
        options: ['accept', 'decline'],
        contextIncomplete: false,
      }
      controls.windowFixtures = { east: [approval], west: [] }
      Object.assign(a, {
        status: 'active',
        activeTurnId: 'fixture-active',
        flags: ['waitingOnApproval'],
        needsAttention: true,
        blockingAttention: true,
        pendingKeys: [approval.key],
        pendingCount: 1,
      })
      versions.east.revision++
      publish()
      const allow = page.getByRole('button', { name: '同意本次', exact: true })
      await allow.waitFor()
      assert.ok(await (typing ? input : allow).evaluate((el) => el === document.activeElement))
      if (typing) {
        await page.locator('button.send:enabled').click()
        for (let i = 0; i < 60 && !commandWrites.length; i++) await page.waitForTimeout(50)
        assert.equal(commandWrites[0]?.body.expectedTurnId, 'fixture-active')
      }
      assert.equal(windowWrites.length, 0)
    })
  })

test('interactions: mobile transcript tap dismisses approval before fullscreen', async () => {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow, interactionWrites } = ctx
      page.setDefaultTimeout(5000)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').click()
      const stack = page.locator('.interaction-window-stack')
      await stack.getByRole('button', { name: '查看详情', exact: true }).click()
      const choices = stack.locator('.request-approval button.option')
      await choices.first().waitFor()
      assert.match(await choices.first().innerText(), /拒绝/)
      assert.match(await choices.last().innerText(), /允许/)
      await stack.getByRole('button', { name: '收起交互面板' }).click()
      const chat = page.locator('.transcript')
      const tap = () => chat.tap({ position: { x: 3, y: 10 } })
      await tap()
      await stack.getByRole('button', { name: '同意本次' }).waitFor({ state: 'hidden' })
      assert.equal(await page.locator('.workspace.chat-fullscreen').count(), 0)
      await tap()
      await page.locator('.workspace.chat-fullscreen').waitFor()
      assert.equal(interactionWrites.length, 0)
    },
    { hasTouch: true, viewport: { width: 390, height: 844 } },
  )
})

test('interactions: dismissing a banner is not approval or resolution', async () => {
  await loggedIn(async ({ page, sessionRow, interactionWrites, updateAttention }) => {
    const banner = page.getByRole('region', { name: '待处理交互', exact: true })
    await banner.getByRole('button', { name: '同意本次', exact: true }).waitFor()
    await banner.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
    await banner.waitFor({ state: 'detached' })
    await sessionRow('项目 B').locator('.red-dot').waitFor()
    assert.equal(interactionWrites.length, 0)
    updateAttention(false)
    await sessionRow('项目 B').locator('.red-dot').waitFor({ state: 'detached' })
    assert.equal(interactionWrites.length, 0)
  })
})

test('prompt library: drag and keyboard reorder persist without sending', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, promptLibraries, commandWrites } = ctx
    const items = ['第一条', '第二条', '第三条']
    promptLibraries[0].items = items
    await loginWorkspace(ctx)
    await page.getByRole('button', { name: '常用提示词', exact: true }).click()
    const choices = page.locator('.template-choice')
    const save = () =>
      page.waitForResponse((r) => r.url().endsWith('/prompts') && r.request().method() === 'PUT', {
        timeout: 5000,
      })
    const first = await choices.first().boundingBox()
    const last = await choices.last().boundingBox()
    await page.mouse.move(first.x + 10, first.y + 10)
    await page.mouse.down()
    await page.mouse.move(last.x + 10, last.y + 10, { steps: 6 })
    const ghost = page.locator('.drag-preview')
    assert.match(await ghost.textContent(), /第一条/)
    assert.ok(Math.abs((await ghost.boundingBox()).y - last.y) < 6)
    assert.ok((await page.locator('[data-drag-slot]').boundingBox()).y > first.y)
    await Promise.all([save(), page.mouse.up()])
    assert.equal(await ghost.count(), 0)
    assert.deepEqual(promptLibraries[0].items, [items[1], items[2], items[0]])
    await page.waitForFunction(
      () => document.querySelectorAll('.template-choice')[2].textContent.trim() === '第一条',
    )
    await page.locator('.template-remove:enabled').last().waitFor()
    await Promise.all([save(), choices.last().press('ArrowUp')])
    assert.deepEqual(promptLibraries[0].items, [items[1], items[0], items[2]])
    assert.equal(commandWrites.length, 0)
  })
})

test('prompt library: use the fewest columns that fit and scroll only within the list', async () => {
  await withWorkspaceFixture(async (context) => {
    const { page, promptLibraries, commandWrites } = context
    const items = Array.from({ length: 12 }, (_, i) => '提示词 ' + (i + 1))
    items[0] += ' 长文本'.repeat(8)
    promptLibraries[0].items = items
    await loginWorkspace(context)
    await page.getByRole('button', { name: '常用提示词', exact: true }).click()
    const list = page.locator('.template-list')
    await list.getByText(items[0], { exact: true }).waitFor()
    async function check(width, height, columns, scroll) {
      await page.setViewportSize({ width, height })
      await page.waitForFunction(
        ([n, overflow]) => {
          const el = document.querySelector('.template-list')
          const left = [...el.querySelectorAll('.template-choice')].map((b) => b.getBoundingClientRect().left)
          return new Set(left).size === n && el.scrollHeight > el.clientHeight === overflow
        },
        [columns, scroll],
      )
      assert.equal(await list.evaluate((el) => el.scrollWidth <= el.clientWidth), true)
    }
    await check(1440, 1100, 1, false)
    await check(1440, 630, 2, false)
    await check(1440, 475, 3, false)
    await check(1440, 350, 3, true)
    await check(390, 640, 1, true)
    await check(1440, 1100, 1, false)
    assert.deepEqual(await list.locator('.template-choice').allTextContents(), items)
    const dialog = page.getByRole('dialog', { name: '常用提示词' })
    const height = await dialog.evaluate((el) => el.offsetHeight)
    await check(1440, height, 2, false)
    await list.getByRole('button', { name: '移除常用提示词' }).first().click()
    await check(1440, height, 1, false)
    await dialog.getByRole('button', { name: /添加常用提示词/ }).click()
    await dialog.getByLabel('新的常用提示词').fill(items[0])
    await dialog.getByRole('button', { name: '添加', exact: true }).click()
    await list.getByText(items[0], { exact: true }).waitFor()
    await check(1440, height, 2, false)
    assert.equal(commandWrites.length, 0)
  })
})

test('accounts and devices: a fresh identity receives no previous session or prompt data', async () => {
  await loggedIn(async ({ page, controls, enrollmentAttempts, environmentWrites }) => {
    await page.getByRole('button', { name: /用户账户菜单$/ }).click()
    await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
    await page.getByRole('heading', { name: '登录工作台' }).waitFor()
    controls.secondAccount = true
    await page.getByLabel('用户名', { exact: true }).fill('fixture')
    await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.getByText('暂无连接可用，请前往连接管理配置。', { exact: true }).waitFor()
    assert.equal(await page.locator('.thread-entry').count(), 0)
    await page.getByRole('button', { name: '常用提示词', exact: true }).click()
    const prompts = page.getByRole('dialog', { name: '常用提示词', exact: true })
    await prompts.getByRole('button', { name: '另一账号收藏', exact: true }).waitFor()
    assert.equal(await prompts.getByRole('button', { name: '账号收藏', exact: true }).count(), 0)
    assert.equal(enrollmentAttempts.length, 0)
    assert.equal(environmentWrites.length, 0)
  })
})

test('registration: public registration does not provision any environment', async () => {
  await withWorkspaceFixture(
    async ({ page, origin, recoveryCode, enrollmentAttempts, environmentWrites }) => {
      await page.goto(origin + '/central/?register=1')
      await page.getByRole('heading', { name: '注册普通账号', exact: true }).waitFor()
      await page.getByLabel('用户名', { exact: true }).fill('fixture-public')
      await page.getByLabel('新密码', { exact: true }).fill('synthetic-public-password')
      await page.getByLabel('确认新密码', { exact: true }).fill('synthetic-public-password')
      await page.getByRole('button', { name: '创建账号', exact: true }).click()
      await page.getByText('账号已创建。请保存这组单次恢复码，它只显示这一次。').waitFor()
      assert.equal(await page.getByLabel('恢复码', { exact: true }).inputValue(), recoveryCode)
      assert.equal(enrollmentAttempts.length, 0)
      assert.equal(environmentWrites.length, 0)
    },
  )
})

test('catalog: refresh preserves a single explicitly requested continuation', async () => {
  await loggedIn(
    async ({ page, sessionRow, controls, versions, publish, lifecycleWrites, commandWrites }) => {
      let firstStarted, releaseFirst
      const started = new Promise((resolve) => {
        firstStarted = resolve
      })
      const held = new Promise((resolve) => {
        releaseFirst = resolve
      })
      let attempts = 0
      controls.historyContinuationHook = async () => {
        attempts++
        if (attempts !== 1) return true
        firstStarted()
        await held
        return false
      }
      try {
        await page.getByRole('button', { name: /加载更多会话/ }).click()
        let timeout
        try {
          await Promise.race([
            started,
            new Promise((_, reject) => {
              timeout = setTimeout(() => reject(new Error('Continuation did not start')), 12000)
            }),
          ])
        } finally {
          clearTimeout(timeout)
        }
        versions.west.revision++
        publish()
        await sessionRow('历史项目').waitFor()
        assert.equal(attempts, 2)
        assert.equal(lifecycleWrites.length, 0)
        assert.equal(commandWrites.length, 0)
      } finally {
        releaseFirst()
        controls.historyContinuationHook = undefined
      }
    },
  )
})

test('catalog: sustained updates coalesce full refreshes while a new approval still appears', async (t) => {
  await loggedIn(
    async ({ page, reads, versions, publish, updateAttention, interactionWrites, sessionRow, api }) => {
      await sessionRow('项目 A').click()
      await page.getByLabel('会话消息输入').waitFor()
      updateAttention(false)
      const approval = page.getByRole('button', { name: '同意本次', exact: true })
      await approval.waitFor({ state: 'detached' })
      const offset = reads.length
      updateAttention(true, 'burst-approval')
      await Promise.all([
        approval.waitFor({ timeout: 2500 }),
        (async () => {
          for (let i = 0; i < 32; i++) {
            versions.east.revision++
            versions.west.revision++
            publish()
            await page.waitForTimeout(125)
          }
        })(),
      ])
      const burst = reads.slice(offset)
      const environmentLists = burst.filter((path) => path === api + '/targets').length
      const pendingReads = burst.filter((path) => path.endsWith('/pending')).length
      t.diagnostic(
        `${environmentLists} environment lists, ${pendingReads} pending reads, ${burst.length} total reads`,
      )
      assert.ok(
        environmentLists <= 6 && pendingReads <= 20 && burst.length <= 40,
        `Burst made ${environmentLists} environment lists and ${pendingReads} pending reads (${burst.length} total)`,
      )
      assert.equal(interactionWrites.length, 0)
    },
  )
})

for (const scenario of [
  'control-only hint',
  'server refusal during cold load',
  'pagehide during cold load',
]) {
  test('terminal: ' + scenario, async () => {
    const restricted = scenario === 'control-only hint'
    await withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        page.setDefaultTimeout(5000)
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        await ctx.sessionRow('项目 A').click()
        let sockets = 0,
          chunks = 0,
          opens = 0,
          closed = 0,
          release
        const held = new Promise((resolve) => {
          release = resolve
        })
        await page.route('**/SshTerminal-*.js', async (route) => {
          chunks++
          await held
          await route.continue()
        })
        await page.routeWebSocket('**/api/v2/terminal', (ws) => {
          sockets++
          ws.onClose(() => closed++)
          ws.onMessage((raw) => {
            if (typeof raw === 'string' && JSON.parse(raw).type === 'open') {
              opens++
              ws.send(JSON.stringify({ type: 'error', code: 'restricted' }))
            }
          })
        })
        const pane = page.getByRole('region', { name: 'SSH 终端' })
        try {
          await page.getByRole('button', { name: 'SSH 终端', exact: true }).click()
          if (restricted) {
            await page.getByText('此连接仅支持 Codex，无法打开 SSH 终端。', { exact: true }).waitFor()
            assert.deepEqual([sockets, chunks, await pane.count()], [0, 0, 0])
            return
          }
          for (let i = 0; i < 100 && (!sockets || !chunks); i++) await page.waitForTimeout(20)
          assert.deepEqual([sockets, chunks, opens], [1, 1, 0])
          if (scenario.startsWith('pagehide')) {
            await page.evaluate(() => window.dispatchEvent(new Event('pagehide')))
            for (let i = 0; i < 100 && !closed; i++) await page.waitForTimeout(20)
            assert.deepEqual([closed, opens, await pane.count()], [1, 0, 0])
            return
          }
        } finally {
          release()
        }
        await pane
          .getByRole('status')
          .filter({ hasText: '此连接仅支持 Codex，无法打开 SSH 终端。' })
          .waitFor()
        assert.equal(await pane.getByText(/正在核对|正在连接|连接中/).count(), 0)
        assert.equal(opens, 1)
      },
      { terminal: true, controlOnly: restricted ? 'east' : undefined },
    )
  })
}

for (const width of [1280, 375]) {
  test('terminal: system paste never sends Ctrl+V before bracketed text ' + width, async () => {
    await withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        page.setDefaultTimeout(5000)
        const frames = []
        await page.routeWebSocket('**/api/v2/terminal', (ws) =>
          ws.onMessage((raw) => {
            if (typeof raw !== 'string') frames.push(raw.toString())
            else if (JSON.parse(raw).type === 'open') {
              ws.send(
                JSON.stringify({
                  type: 'ready',
                  user: 'test',
                  host: 'host.invalid',
                  port: 22,
                  cwd: '/fixture',
                }),
              )
              ws.send(Buffer.from('\x1b[?2004hpaste-ready'))
            }
          }),
        )
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        await ctx.sessionRow('项目 A').click()
        await page.getByRole('button', { name: 'SSH 终端', exact: true }).click()
        const panel = page.getByRole('region', { name: 'SSH 终端' })
        await panel.getByText('paste-ready', { exact: false }).first().waitFor()
        const field = panel.locator(width < 760 ? '.native-input' : '.xterm-helper-textarea')
        await page.evaluate(() =>
          Object.defineProperty(navigator, 'clipboard', {
            configurable: true,
            value: {
              writeText: async (value) => {
                window.copied = value
              },
            },
          }),
        )
        await panel.getByRole('button', { name: '恢复会话' }).click()
        await page.waitForFunction(() => window.copied)
        await page.waitForTimeout(100)
        const command = "codex resume --remote 'unix:///fixture/runtime/remote socket.sock' shared"
        assert.equal(await page.evaluate(() => window.copied), command)
        assert.deepEqual(frames.splice(0), [command + '\r'])
        await page.evaluate(() => delete navigator.clipboard)
        await field.focus()
        if (process.env.PLAYWRIGHT_BROWSER !== 'webkit') {
          await page.evaluate(() => navigator.clipboard.writeText('native'))
          await page.keyboard.press('Control+v')
        } else {
          await field.evaluate((el) => {
            const key = new KeyboardEvent('keydown', {
              ctrlKey: true,
              key: 'v',
              bubbles: true,
              cancelable: true,
            })
            el.dispatchEvent(key)
            if (key.defaultPrevented) throw new Error('native paste suppressed')
            const paste = new Event('paste', { cancelable: true, bubbles: true })
            Object.defineProperty(paste, 'clipboardData', { value: { getData: () => 'native' } })
            el.dispatchEvent(paste)
          })
        }
        const bracket = (text) => '\x1b[200~' + text + '\x1b[201~'
        await page.waitForTimeout(150)
        assert.equal(frames.join(''), bracket('native'))
        if (width < 760) {
          await page.evaluate(() =>
            Object.defineProperty(navigator, 'clipboard', { value: { readText: async () => 'mobile' } }),
          )
          await panel.getByRole('button', { name: 'Ctrl', exact: true }).tap()
          await page.keyboard.insertText('v')
          await page.waitForTimeout(150)
          assert.equal(frames.join(''), bracket('native') + bracket('mobile'))
        }
        await panel.getByRole('button', { name: '断开终端' }).click()
      },
      { terminal: true, hasTouch: width < 760, viewport: { width, height: 720 } },
    )
  })
}

for (const width of [1280, 375, 390]) {
  test('terminal: separate floating shell, paste and preserved draft ' + width, async () => {
    await withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow } = ctx
        page.setDefaultTimeout(6500)
        await page.setViewportSize({ width, height: 800 })
        const frames = []
        const controls = []
        let opened = 0,
          closed = 0
        await page.routeWebSocket('**/api/v2/terminal', (ws) => {
          opened++
          ws.onClose(() => closed++)
          ws.onMessage((raw) => {
            if (typeof raw !== 'string') {
              frames.push(raw.toString())
              return
            }
            const frame = JSON.parse(raw)
            controls.push(frame)
            if (frame.type === 'open') {
              assert.equal(frame.targetId, 'east')
              assert.equal(frame.threadId, 'shared')
              ws.send(
                JSON.stringify({
                  type: 'ready',
                  user: 'fixture',
                  host: 'host.invalid',
                  port: 22,
                  cwd: '/fixture',
                }),
              )
              ws.send(Buffer.from('fixture-output\r\n'))
            }
          })
        })
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        if (width < 760) {
          await page.getByRole('button', { name: '展开导航侧栏', exact: true }).click()
          await page
            .getByRole('dialog', { name: '导航侧栏' })
            .getByRole('button', { name: '系统设置' })
            .click()
          const settings = page.getByRole('dialog', { name: '系统设置' })
          await settings.getByRole('tab', { name: '终端', exact: true }).click()
          const section = settings.getByRole('tabpanel', { name: '终端', exact: true })
          assert.ok(await section.getByRole('switch', { name: '系统粘贴前提示' }).isChecked())
          assert.equal(
            await section.getByRole('switch', { name: '粘贴后自动回车', checked: true }).count(),
            1,
          )
          await settings.getByRole('button', { name: '保存设置' }).click()
          await settings.getByRole('status').filter({ hasText: '已保存' }).waitFor()
          await settings.getByRole('button', { name: '关闭设置', exact: true }).click()
          await settings.waitFor({ state: 'detached' })
        }
        await sessionRow('项目 A').click()
        const input = page.getByLabel('会话消息输入')
        await input.fill('terminal draft')
        assert.equal(
          await page.evaluate(() =>
            performance.getEntriesByType('resource').some((r) => r.name.includes('SshTerminal')),
          ),
          false,
        )
        const buttons = await page.locator('.chat-header .header-more').evaluateAll((items) =>
          items.map((el) => {
            const box = el.getBoundingClientRect()
            return {
              label: el.getAttribute('aria-label'),
              left: box.left,
              right: box.right,
              icon: el.querySelector('svg').getBoundingClientRect().width,
            }
          }),
        )
        assert.deepEqual(
          buttons.map((b) => b.label),
          width > 760 ? ['SSH 终端', '窗口内全屏', '当前会话更多操作'] : ['SSH 终端', '当前会话更多操作'],
        )
        assert.ok(buttons.every((button, i) => button.right <= (buttons[i + 1]?.left ?? width)))
        assert.equal(buttons[0].icon, 26)
        const open = page.getByRole('button', { name: 'SSH 终端', exact: true })
        await open.click()
        const panel = page.getByRole('region', { name: 'SSH 终端' })
        await panel.getByText('fixture@host.invalid:22').waitFor()
        const endButtons = panel.locator('header button')
        assert.equal(await endButtons.last().getAttribute('aria-label'), '收起终端')
        assert.equal(await endButtons.nth(-2).getAttribute('aria-label'), '断开终端')
        const expand = panel.getByRole('button', { name: '最大化终端' })
        if (width >= 760) {
          const header = page.locator('.chat-header').getByRole('button', { name: '窗口内全屏' })
          const icon = async (b) => b.locator('svg path').getAttribute('d')
          assert.equal(await icon(expand), await icon(header))
          await expand.click()
          assert.equal(await header.getAttribute('aria-pressed'), 'false')
          assert.equal(await page.locator('.workspace.chat-fullscreen').count(), 0)
          const restore = panel.getByRole('button', { name: '还原终端' })
          assert.equal(await restore.getAttribute('aria-pressed'), 'true')
          assert.notEqual(await icon(restore), await icon(header))
          await restore.click()
          await expand.waitFor()
          assert.equal(await input.inputValue(), 'terminal draft')
        } else assert.equal(await expand.count(), 0)
        const target = panel.locator('textarea.xterm-helper-textarea')
        await target.focus()
        await page.keyboard.press('Control+c')
        const systemPaste = () =>
          target.evaluate((el) => {
            const data = new DataTransfer()
            data.setData('text/plain', 'a\nb\n')
            const ev = new Event('paste', { bubbles: true, cancelable: true })
            Object.defineProperty(ev, 'clipboardData', { value: data })
            el.dispatchEvent(ev)
          })
        await systemPaste()
        const dialog = panel.getByRole('dialog', { name: '确认粘贴' })
        const skip = dialog.getByRole('checkbox', { name: '不再提示' })
        const savedPrompt = () =>
          page.evaluate(() => {
            const key = Object.keys(localStorage).find((k) =>
              k.startsWith('codex-rc.workspace.appearance.v1:'),
            )
            return JSON.parse(localStorage.getItem(key)).confirmSystemPaste
          })
        assert.ok(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth))
        assert.equal(await skip.isChecked(), false)
        await skip.check()
        await dialog.getByRole('button', { name: '取消' }).click()
        assert.equal(await savedPrompt(), true)
        assert.deepEqual(frames, ['\x03'])
        await systemPaste()
        await panel.getByText('确认粘贴', { exact: true }).waitFor()
        assert.deepEqual(frames, ['\x03'])
        assert.equal(await panel.getByRole('button', { name: '去掉末尾换行' }).count(), 0)
        assert.equal(await skip.isChecked(), false)
        await skip.check()
        const saved = page.waitForResponse(
          (r) => r.url().endsWith('/api/v2/appearance') && r.request().method() === 'PUT',
        )
        await panel.getByRole('button', { name: '原样发送' }).click()
        assert.equal((await (await saved).json()).settings.confirmSystemPaste, false)
        await page.waitForFunction(() => {
          const key = Object.keys(localStorage).find((k) => k.startsWith('codex-rc.workspace.appearance.v1:'))
          return JSON.parse(localStorage.getItem(key)).confirmSystemPaste === false
        })
        await panel.getByRole('button', { name: '收起终端' }).click()
        await panel.waitFor({ state: 'hidden' })
        assert.equal(await page.locator('.terminal-chip').count(), 0)
        await open.click()
        await panel.waitFor()
        assert.equal(opened, 1)
        assert.equal(frames.join(''), '\x03a\rb\r')
        assert.equal(await input.inputValue(), 'terminal draft')
        if (width < 760) {
          assert.equal((await panel.boundingBox()).width, width)
          assert.equal(await panel.getByRole('button', { name: '键盘', exact: true }).count(), 0)
          await panel.locator('.screen').tap()
          const ime = panel.getByLabel('终端输入', { exact: true })
          assert.ok(await ime.evaluate((el) => document.activeElement === el))
          const screen = panel.locator('.screen')
          await screen.tap()
          assert.ok(await ime.evaluate((el) => document.activeElement !== el))
          await screen.tap()
          assert.ok(await ime.evaluate((el) => document.activeElement === el))
          const [up, left, down, right] = await Promise.all(
            ['↑', '←', '↓', '→'].map((name) =>
              panel.getByRole('button', { name, exact: true }).boundingBox(),
            ),
          )
          assert.ok(up.y + up.height <= down.y && Math.abs(up.x - down.x) < 1)
          assert.ok(left.y === down.y && right.y === down.y && left.x < down.x && down.x < right.x)
          assert.equal(frames.join(''), '\x03a\rb\r')
          await ime.evaluate((el) => {
            el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
            el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, isComposing: true }))
            el.value = 'pin'
            el.dispatchEvent(
              new InputEvent('input', {
                data: 'pin',
                isComposing: true,
                inputType: 'insertCompositionText',
                bubbles: true,
              }),
            )
          })
          await page.waitForTimeout(50)
          assert.equal(frames.join(''), '\x03a\rb\r')
          await ime.evaluate((el) => {
            el.value = '拼音'
            el.dispatchEvent(new CompositionEvent('compositionend', { data: '拼音', bubbles: true }))
            el.dispatchEvent(
              new InputEvent('input', { data: '拼音', inputType: 'insertFromComposition', bubbles: true }),
            )
          })
          await page.waitForTimeout(50)
          await page.keyboard.type('x')
          await page.keyboard.press('Backspace')
          await page.keyboard.press('Enter')
          await page.waitForTimeout(100)
          assert.equal(frames.join(''), '\x03a\rb\r拼音x\x7f\r')
          assert.equal(await ime.inputValue(), '')
          assert.ok(await ime.evaluate((el) => document.activeElement !== el))
          for (const kind of ['insertLineBreak', 'insertParagraph']) {
            await panel.locator('.screen').tap()
            assert.ok(await ime.evaluate((el) => document.activeElement === el))
            await ime.evaluate((el, inputType) => {
              el.dispatchEvent(new InputEvent('beforeinput', { inputType, bubbles: true, cancelable: true }))
            }, kind)
            assert.ok(await ime.evaluate((el) => document.activeElement !== el))
          }
          await page.waitForTimeout(100)
          assert.equal(frames.join(''), '\x03a\rb\r拼音x\x7f\r\r\r')
          await panel.getByRole('button', { name: 'Ctrl+C', exact: true }).tap()
          await page.waitForTimeout(100)
          assert.equal(frames.at(-1), '\x03')
          assert.ok(await ime.evaluate((el) => document.activeElement === el))
          for (const name of ['↑', '←', '↓', '→']) {
            await panel.getByRole('button', { name, exact: true }).tap()
          }
          await page.waitForTimeout(100)
          assert.equal(frames.slice(-4).join(''), '\x1b[A\x1b[D\x1b[B\x1b[C')
          assert.ok(await ime.evaluate((el) => document.activeElement === el))
          assert.ok(await panel.evaluate((el) => el.scrollWidth <= el.clientWidth))
          await page.goBack()
          await panel.waitFor({ state: 'hidden' })
          assert.equal(await page.locator('.terminal-chip').count(), 0)
          await open.click()
          await panel.getByRole('button', { name: 'Ctrl', exact: true }).click()
          await page.keyboard.press('d')
          await panel.getByRole('button', { name: 'Esc', exact: true }).click()
          await page.setViewportSize({ width: 740, height: 340 })
          await page.waitForTimeout(200)
          assert.equal((await panel.boundingBox()).height, 340)
          assert.equal(frames.slice(-2).join(''), '\x04\x1b')
          assert.equal(opened, 1)
        }
        await page.setViewportSize({ width: width === 1280 ? 800 : 320, height: 590 })
        await page.waitForTimeout(300)
        assert.ok(controls.some((x) => x.type === 'resize'))
        const pasteButton = panel.getByRole('button', { name: '粘贴', exact: true })
        assert.equal(await pasteButton.count(), 1)
        assert.equal(await panel.getByRole('button', { name: '复制', exact: true }).count(), 0)
        assert.equal(await panel.locator('.tools button').count(), 0)
        assert.equal(await endButtons.last().innerText(), '收起')
        assert.ok(
          await pasteButton.evaluate((el) => {
            const nextButton = el.nextElementSibling
            const bar = el.parentElement
            return (
              bar.tagName === 'HEADER' &&
              bar.scrollWidth <= bar.clientWidth &&
              !bar.textContent.includes('已连接') &&
              nextButton?.tagName === 'BUTTON' &&
              el.getBoundingClientRect().right <= nextButton.getBoundingClientRect().left &&
              bar.lastElementChild.getBoundingClientRect().right <= window.innerWidth
            )
          }),
        )
        await page.evaluate(() => {
          const texts = ['echo fixture', 'first\nsecond\n', 'third\r\n', 'plain', 'run']
          Object.defineProperty(navigator, 'clipboard', {
            configurable: true,
            value: { readText: async () => texts.shift() },
          })
        })
        const before = frames.join('')
        const pressPaste = () => (width < 760 ? pasteButton.tap() : pasteButton.click())
        let expected = before
        async function pasteOnce(text) {
          await pressPaste()
          await page.waitForTimeout(100)
          assert.equal(await panel.getByRole('dialog', { name: '确认粘贴' }).count(), 0)
          expected += text
          assert.equal(frames.join(''), expected)
        }
        await pasteOnce('echo fixture\r')
        if (width < 760) assert.equal(await panel.locator('.native-input:focus').count(), 0)
        await pasteOnce('first\rsecond\r')
        await pasteOnce('third\r')
        await systemPaste()
        await page.waitForTimeout(100)
        assert.equal(await dialog.count(), 0)
        expected += 'a\rb\r'
        assert.equal(frames.join(''), expected)
        if (width === 1280) {
          async function toggleEnter(checked) {
            await panel.getByLabel('收起终端').click()
            await page.setViewportSize({ width: 1280, height: 800 })
            await page.getByRole('button', { name: '系统设置', exact: true }).click()
            const settings = page.getByRole('dialog', { name: '系统设置' })
            await settings.getByRole('tab', { name: '终端', exact: true }).click()
            const prompt = settings.getByRole('switch', { name: '系统粘贴前提示' })
            assert.equal(await prompt.isChecked(), checked)
            if (!checked) await prompt.check()
            const submit = settings.getByRole('switch', { name: '粘贴后自动回车' })
            assert.equal(await submit.isChecked(), !checked)
            await submit.click()
            await settings.getByRole('button', { name: '保存设置' }).click()
            await settings.getByRole('status').filter({ hasText: '已保存' }).waitFor()
            await settings.getByRole('button', { name: '关闭设置', exact: true }).click()
            await settings.waitFor({ state: 'detached' })
            await open.click()
          }
          await toggleEnter(false)
          assert.equal(await savedPrompt(), true)
          await systemPaste()
          await dialog.getByRole('button', { name: '取消' }).click()
          assert.equal(frames.join(''), expected)
          await pasteOnce('plain')
          await toggleEnter(true)
          await pasteOnce('run\r')
          await target.evaluate((el) => {
            const e = new Event('paste', { cancelable: true, bubbles: true })
            Object.defineProperty(e, 'clipboardData', { value: { getData: () => 'system' } })
            el.dispatchEvent(e)
          })
          await page.waitForTimeout(100)
          assert.equal(frames.join(''), expected + 'system')
          assert.equal(opened, 1)
        }
        await panel.getByRole('button', { name: '断开终端' }).click()
        await panel.waitFor({ state: 'detached' })
        for (let i = 0; i < 30 && !closed; i++) await page.waitForTimeout(40)
        assert.equal(closed, 1)
        assert.equal(ctx.commandWrites.length, 0)
      },
      { terminal: true, hasTouch: width < 760 },
    )
  })
}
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
      ['窗口内全屏', '当前会话更多操作'],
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
    assert.equal(await page.locator('.central-status-footer').isVisible(), false)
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
    await sessionRow('项目 A').click()
    await page.locator('.workspace:not(.chat-fullscreen)').waitFor()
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

for (const automatic of [true, false])
  test('appearance: session popup exception, default=' + automatic, async () => {
    const personal = {
      revision: 1,
      settings: { autoInteractionPopup: automatic, popupExceptions: [], mutedSessions: [] },
    }
    await withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow, updateAttention, interactionWrites } = ctx
        updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        const menu = page.getByRole('dialog', { name: '会话管理' })
        const toggle = menu.getByRole('switch', { name: automatic ? '忽略此会话弹窗' : '允许此会话弹窗' })
        const open = async () => {
          await page.getByRole('button', { name: '当前会话更多操作' }).click()
          await toggle.waitFor()
        }
        const close = () => menu.getByRole('button', { name: '关闭会话管理' }).click()
        const entry = sessionRow('项目 B')
        const west = [{ target: 'west', threadId: 'shared' }]
        for (const muted of [false, true]) {
          await entry.locator('.row-more').click()
          const panel = entry.locator('.row-quick-actions')
          await panel.getByRole('button', { name: muted ? '取消勿扰' : '勿扰', exact: true }).click()
          await entry.getByLabel('已勿扰').waitFor({ state: muted ? 'detached' : 'visible', timeout: 3000 })
          assert.equal(await panel.count(), 0)
          assert.deepEqual(personal.settings.mutedSessions, muted ? [] : west)
          assert.deepEqual(personal.settings.popupExceptions, [])
        }
        await sessionRow('项目 B').locator('.thread-row').click()
        await open()
        await toggle.click()
        await menu.locator('input:checked').waitFor({ timeout: 3000 })
        await close()
        assert.deepEqual(personal.settings.popupExceptions, west)
        assert.deepEqual(personal.settings.mutedSessions, [])
        await sessionRow('项目 A').locator('.thread-row').click()
        await open()
        assert.equal(await toggle.isChecked(), false)
        await close()
        updateAttention(true)
        const stack = page.locator('.interaction-window-stack')
        const approve = stack.getByRole('button', { name: '同意本次', exact: true })
        if (automatic) {
          await sessionRow('项目 B').locator('.thread-row').click()
          await page
            .getByRole('group', { name: '待处理交互', exact: true })
            .getByText('合成审批', { exact: true })
            .waitFor({ timeout: 5000 })
          assert.equal(await approve.count(), 0)
        } else await approve.waitFor({ timeout: 5000 })
        await entry.locator('.row-more').click()
        await entry.getByRole('button', { name: '勿扰', exact: true }).click()
        await entry.getByLabel('已勿扰').waitFor()
        await page.locator('.reader-inline-interaction, .interaction-window-stack').waitFor({
          state: 'detached',
        })
        assert.deepEqual(personal.settings.popupExceptions, west)
        await entry.locator('.row-more').click()
        await entry.getByRole('button', { name: '取消勿扰', exact: true }).click()
        if (automatic)
          await page.locator('.reader-inline-interaction').getByText('合成审批', { exact: true }).waitFor()
        else await approve.waitFor({ timeout: 5000 })
        updateAttention(false)
        await approve.waitFor({ state: 'detached' })
        await page.getByRole('button', { name: '系统设置', exact: true }).click()
        const dialog = page.getByRole('dialog', { name: '系统设置' })
        await dialog.getByRole('tab', { name: '交互', exact: true }).click()
        await dialog.getByText(/管理例外会话/).click()
        await dialog.getByText(/项目 B/).waitFor({ timeout: 3000 })
        await dialog.getByRole('button', { name: '移除', exact: true }).click()
        await dialog.getByRole('tab', { name: '通知', exact: true }).click()
        await dialog.getByRole('switch', { name: '系统推送跟随交互弹窗范围' }).check()
        await dialog.getByRole('button', { name: '保存设置' }).click()
        await dialog.getByText('已保存', { exact: true }).waitFor()
        assert.deepEqual(personal.settings.popupExceptions, [])
        assert.equal(personal.settings.pushFollowsPopup, true)
        assert.equal(interactionWrites.length, 0)
      },
      { personal },
    )
  })

test('appearance: remote mute changes close popups and survive an old settings dialog', async () => {
  const personal = { revision: 1, settings: { mutedSessions: [] } }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, controls, sessionRow, interactionWrites } = ctx
      await loginWorkspace(ctx)
      const entry = sessionRow('项目 B')
      const popup = page.locator('.interaction-window-stack')
      await popup.getByRole('button', { name: '同意本次', exact: true }).waitFor()
      const change = (mutedSessions) => {
        personal.settings.mutedSessions = mutedSessions
        controls.eventSocket.send(
          JSON.stringify({ type: 'mutes.changed', schemaVersion: 2, revision: ++personal.revision }),
        )
      }
      const west = [{ target: 'west', threadId: 'shared' }]
      change(west)
      await entry.getByLabel('已勿扰').waitFor()
      await popup.waitFor({ state: 'detached' })
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      const dialog = page.getByRole('dialog', { name: '系统设置' })
      const save = dialog.getByRole('button', { name: '保存设置' })
      await save.waitFor()
      change([])
      await entry.locator('.bell').waitFor({ state: 'detached' })
      await save.click()
      await dialog.getByText(/其他设备已修改设置/).waitFor()
      assert.deepEqual(personal.settings.mutedSessions, [])
      assert.equal(personal.revision, 3)
      assert.equal(interactionWrites.length, 0)
      await dialog.getByRole('button', { name: '关闭设置' }).click()
      await popup.getByRole('button', { name: '同意本次', exact: true }).waitFor()
    },
    { personal },
  )
})

test('appearance: mute closes manual alerts and keeps live text and native requests available', async () => {
  const personal = { revision: 0, settings: null }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, controls, sessionRow, a, b, menu, interactionWrites, commandWrites } = ctx
      a.lastAgentVersion = b.lastAgentVersion = 'a'.repeat(24)
      b.lastMessage = { role: 'agent', preview: '合成列表预览' }
      await loginWorkspace(ctx)
      const entry = sessionRow('项目 B')
      const stack = page.locator('.interaction-window-stack')
      const approve = stack.getByRole('button', { name: '同意本次', exact: true })
      await approve.waitFor()
      const badge = page.locator('.rail-badge')
      await badge.waitFor()
      await entry.getByLabel('未读消息').waitFor()
      await entry.getByText('合成列表预览').waitFor()
      await entry.getByRole('button', { name: '快捷处理 项目 B' }).click()
      await entry.locator('.row-more').click()
      await entry.getByRole('button', { name: '勿扰', exact: true }).click()
      await entry.getByLabel('已勿扰').waitFor()
      await stack.waitFor({ state: 'detached' })
      const hints = entry.locator('.red-dot, .unread-dot, .quick-key, .waiting, .thread-preview')
      assert.equal(await hints.count(), 0)
      assert.equal(await badge.count(), 0)
      await sessionRow('项目 A').getByLabel('未读消息').waitFor()
      assert.equal(await sessionRow('项目 A').getByLabel('已勿扰').count(), 0)
      assert.deepEqual(personal.settings.mutedSessions, [{ target: 'west', threadId: 'shared' }])
      await entry.locator('.thread-row').click()
      await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
      assert.equal(controls.liveSelection?.scope?.target, 'west')
      sendLiveFrame(controls, true, [
        {
          id: 'turn',
          status: 'inProgress',
          items: [{ id: 'reply-while-muted', type: 'agentMessage', text: '勿扰期间的实时正文' }],
        },
      ])
      await page.locator('.transcript').getByText('勿扰期间的实时正文').waitFor()
      assert.equal(await page.locator('.reader-inline-interaction, .header-interaction-link').count(), 0)
      assert.equal(await page.locator('.chat-header .waiting, .interaction-window-stack').count(), 0)
      await page.getByRole('button', { name: '当前会话更多操作' }).click()
      const mute = menu.getByRole('switch', { name: '会话勿扰', exact: true })
      assert.ok(await mute.isChecked())
      await mute.click()
      await entry.getByLabel('已勿扰').waitFor({ state: 'detached' })
      await menu.getByRole('button', { name: '关闭会话管理' }).click()
      await entry.getByLabel('等待交互').waitFor()
      await approve.waitFor({ timeout: 5000 })
      assert.deepEqual(personal.settings.mutedSessions, [])
      assert.equal(interactionWrites.length, 0)
      assert.equal(commandWrites.length, 0)
    },
    { personal },
  )
})

test('appearance: independent status fields persist without model or quota', async () => {
  const personal = { revision: 0, settings: null }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow } = ctx
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      const dialog = page.getByRole('dialog', { name: '系统设置' })
      await dialog.getByRole('tab', { name: '状态', exact: true }).click()
      for (const name of ['模型', '权限', '重置时间', '账户额度', '上下文', 'Git 分支', '连接状态']) {
        await dialog.getByRole('checkbox', { name, exact: true }).uncheck()
      }
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      assert.equal(await dialog.getByRole('tab', { name: '状态' }).getAttribute('aria-selected'), 'true')
      const permission = dialog.getByRole('checkbox', { name: '权限', exact: true })
      await permission.check()
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      assert.ok(await dialog.getByRole('button', { name: '保存设置', exact: true }).isEnabled())
      await dialog.getByText('已保存', { exact: true }).waitFor({ state: 'detached', timeout: 4000 })
      assert.equal(personal.revision, 2)
      assert.ok(personal.settings.statusFields.includes('permission'))
      await permission.uncheck()
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      await dialog.getByRole('button', { name: '关闭设置', exact: true }).click()
      await dialog.waitFor({ state: 'detached' })
      assert.deepEqual(personal.settings.statusFields, ['effort', 'resetCountdown'])
      await sessionRow('项目 A').click()
      const strip = page.locator('.central-status-footer')
      await strip.locator('.quota-reset-control').filter({ hasText: '剩余' }).waitFor()
      assert.doesNotMatch(await strip.innerText(), /权限|额度|\d+:\d+/)
      assert.equal(await strip.getByRole('button', { name: /推理强度/ }).count(), 1)
    },
    { personal },
  )
})

test('chat: quota countdown fits a phone and recalculates on foreground', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, updateAttention } = ctx
    updateAttention(false, undefined, false)
    await page.setViewportSize({ width: 375, height: 750 })
    await loginWorkspace(ctx)
    const deadline = 2000000000 * 1000
    await page.clock.setFixedTime(new Date(deadline - 4800000))
    await sessionRow('项目 A').click()
    await page.locator('.status-fold').click()
    const reset = page.locator('.quota-reset-control')
    await reset.filter({ hasText: '（剩余1h 20m）' }).waitFor()
    assert.match(await reset.innerText(), /7d .* \(周[日一二三四五六]\) \d{2}:\d{2}（剩余7d 00h）/)
    assert.ok(
      await reset.evaluate(
        (el) => el.scrollWidth <= el.clientWidth + 1 && el.getBoundingClientRect().right <= innerWidth,
      ),
    )
    await page.clock.setFixedTime(new Date(deadline))
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
    await reset.filter({ hasText: '（待更新）' }).waitFor()
    assert.match(await reset.innerText(), /7d .*（剩余6d 22h）/)
  })
})

for (const source of ['全部会话', '活跃会话', '目录列表']) {
  test('navigation: mobile create, return and refresh from ' + source, async () => {
    await withWorkspaceFixture(
      async (ctx) => {
        const { page, lifecycleWrites, commandWrites } = ctx
        ctx.updateAttention(false)
        await loginWorkspace(ctx)
        const button = (name) => page.getByRole('button', { name, exact: true })
        await button(source).click()
        await button('新建会话').click()
        const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
        await dialog.getByLabel('新建会话连接').selectOption('west')
        const directory = dialog.getByRole('button', { name: '工作目录', exact: true })
        assert.ok(
          await directory.evaluate((el) => {
            const field = getComputedStyle(el)
            const select = getComputedStyle(el.closest('.workspace-picker').querySelector('select'))
            const arrows = el.querySelector('svg').getBoundingClientRect()
            const box = el.getBoundingClientRect()
            return (
              field.backgroundColor === select.backgroundColor &&
              field.borderTopColor === select.borderTopColor &&
              arrows.width > 0 &&
              arrows.right <= box.right &&
              box.right - arrows.right < 18
            )
          }),
        )
        await directory.click()
        await dialog.getByRole('button', { name: '加载更多目录', exact: true }).click()
        await dialog.getByRole('radio', { name: /west-page-two/ }).check()
        await dialog.getByRole('button', { name: '选择此目录', exact: true }).click()
        await button('创建会话').click()
        const heading = page.getByRole('heading', { name: '空白会话 1', exact: true })
        await heading.waitFor()
        await button('返回会话列表').click()
        await button(source).waitFor()
        assert.equal(await button(source).getAttribute('aria-pressed'), 'true')
        await page.reload()
        await button('新建会话').waitFor()
        assert.equal(await heading.isVisible(), false)
        assert.equal(lifecycleWrites.length, 1)
        assert.equal(commandWrites.length, 0)
      },
      { viewport: { width: 390, height: 800 }, hasTouch: true },
    )
  })
}

for (const managed of [true, false])
  test('updates: settings tabs and service policy ' + managed, async () => {
    const updates = []
    await withWorkspaceFixture(
      async (ctx) => {
        await loginWorkspace(ctx)
        const { page } = ctx
        page.setDefaultTimeout(6000)
        await page.getByRole('button', { name: '固定侧栏', exact: true }).click()
        await page.getByRole('button', { name: '系统设置', exact: true }).click()
        const panel = page.getByRole('dialog', { name: '系统设置' })
        await panel.getByRole('tab', { name: '更新' }).click()
        const size = await panel.boundingBox()
        assert.ok(size.width >= 820 && size.height >= 520, JSON.stringify(size))
        const tabs = panel.getByRole('tablist')
        const firstTab = tabs.getByRole('tab').first()
        const layout = await firstTab.evaluate((tab) => {
          const x = tab.getBoundingClientRect().left
          return {
            inset: x - tab.closest('[role=dialog]').getBoundingClientRect().left,
            icon: tab.querySelector('svg').getBoundingClientRect().left - x,
            border: getComputedStyle(tab).borderLeftWidth,
          }
        })
        assert.ok(layout.inset <= 14 && layout.icon <= 16, JSON.stringify(layout))
        assert.equal(layout.border, '1px')
        assert.ok(await tabs.evaluate((el) => parseFloat(getComputedStyle(el).rowGap) <= 4))
        const period = panel.getByLabel('版本检测周期')
        const strategy = panel.getByLabel('升级操作')
        await period.selectOption('weekly')
        await panel.getByRole('tab', { name: '外观' }).click()
        await panel.getByRole('tab', { name: '更新' }).click()
        assert.equal(await period.inputValue(), 'weekly')
        const save = panel.getByRole('button', { name: '保存更新策略' })
        const visibleSave = () =>
          save.evaluate((button) => {
            const box = button.getBoundingClientRect()
            return [box.top + 2, box.bottom - 2].every((y) =>
              button.contains(document.elementFromPoint(box.left + box.width / 2, y)),
            )
          })
        assert.ok(await visibleSave())
        if (managed) {
          await strategy.selectOption('auto')
          assert.ok(await save.isDisabled())
          await panel.getByRole('checkbox', { name: /允许服务器/ }).check()
        } else {
          assert.ok(await strategy.locator('option[value=auto]').isDisabled())
          await strategy.selectOption('ignore')
        }
        await save.click()
        await panel.getByText('更新策略已保存').waitFor()
        assert.equal(updates.length, 1)
        assert.equal(updates[0].action, 'configure')
        assert.equal(updates[0].settings.confirmAutomatic, managed)
        assert.equal(updates[0].settings.period, 'weekly')
        if (!managed) {
          assert.equal(await page.getByTitle('有版本更新').count(), 0)
          await period.selectOption('off')
          await save.click()
          await panel.getByText('更新策略已保存').waitFor()
        }
        const checking = panel.getByRole('button', { name: '立即检查', exact: true })
        await checking.click()
        await panel.getByText(/发现新版 v0.1.0/).waitFor()
        await page.waitForFunction(() => !document.querySelector('.policy .outline')?.disabled)
        assert.equal(updates.at(-1).action, 'check')
        assert.equal(updates.filter((x) => x.action === 'install').length, 0)
        assert.equal(await period.inputValue(), managed ? 'weekly' : 'off')
        await page.setViewportSize({ width: 320, height: 640 })
        // The workspace applies the mobile viewport on the next animation frame.
        await page.waitForFunction(
          () => document.documentElement.style.getPropertyValue('--app-height') === '640px',
        )
        assert.ok(await visibleSave())
        assert.ok(await panel.getByRole('tabpanel').evaluate((el) => el.scrollHeight <= el.clientHeight + 1))
        await panel.getByText('预览诊断信息').scrollIntoViewIfNeeded()
        assert.ok(await visibleSave())
        assert.ok(
          await firstTab.evaluate((tab) => {
            const box = tab.getBoundingClientRect()
            const icon = tab.querySelector('svg').getBoundingClientRect()
            return (
              box.width >= 44 &&
              box.height >= 44 &&
              Math.abs(box.x + box.width / 2 - icon.x - icon.width / 2) < 1
            )
          }),
        )
        const start = panel.getByRole('button', { name: '开始更新' })
        await panel.getByLabel('更新通道').selectOption('preview')
        assert.equal(await start.count(), 0)
        await panel.getByLabel('更新通道').selectOption('stable')
        if (managed) {
          await start.click()
          await page.locator('.update-float').getByText('升级成功', { exact: true }).waitFor()
          assert.equal(await page.locator('.toast').filter({ hasText: '升级成功' }).count(), 0)
          assert.equal(updates.at(-1).target, '0.1.0')
          assert.equal(updates.filter((x) => x.action === 'install').length, 1)
        } else {
          assert.equal(await start.count(), 0)
          await panel.getByText(/尚未启用托管升级/).waitFor()
        }
        assert.ok(
          await panel.locator('[role=tablist]').evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
        )
      },
      { updates, managed, terminal: true, updateOutcome: 'completed' },
    )
  })
for (const lost of [false, true])
  test('updates: checking gives feedback and only polls after submission, lost=' + lost, async () => {
    await withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        await loginWorkspace(ctx)
        await page.getByRole('button', { name: '固定侧栏', exact: true }).click()
        await page.getByRole('button', { name: /^Codex RC v/ }).click()
        const dialog = page.getByRole('dialog', { name: '版本信息' })
        await dialog.getByRole('button', { name: '开始更新' }).waitFor()
        let posts = 0,
          reads = 0,
          operationId = ''
        await page.route('**/api/v2/admin/updates', async (route) => {
          const req = route.request()
          if (req.method() === 'POST') {
            posts++
            assert.equal(req.postDataJSON().action, 'check')
            operationId = req.postDataJSON().operationId
            if (lost) return route.abort()
          } else reads++
          return route.fulfill({
            json: {
              state: reads === 0 ? 'queued' : reads === 1 ? 'checking' : 'completed',
              operationId,
              latest: reads < 2 ? '0.1.0' : '0.2.0',
              checkedAt: 1700000000,
              managed: true,
              installable: true,
              channel: 'stable',
              error: null,
            },
          })
        })
        await dialog.getByRole('button', { name: '检查更新' }).click()
        await dialog.getByText(lost ? /正在核对检查结果/ : /正在检查更新/).waitFor({ timeout: 2500 })
        assert.equal(await dialog.getByRole('button', { name: '开始更新' }).count(), 0)
        await dialog.getByText(/正在检查更新/).waitFor({ timeout: 6000 })
        await dialog.getByText(/发现 v0.2.0/).waitFor({ timeout: 2500 })
        assert.equal(posts, 1)
        assert.equal(reads, 2)
        assert.ok(await dialog.getByRole('button', { name: '检查更新' }).isEnabled())
      },
      { updates: [] },
    )
  })

test('updates: automatic local selection binds installation to the displayed commit', () =>
  withWorkspaceFixture(
    async (ctx) => {
      await loginWorkspace(ctx)
      const { page } = ctx
      await page.getByRole('button', { name: '固定侧栏', exact: true }).click()
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      const panel = page.getByRole('dialog', { name: '系统设置' })
      await panel.getByRole('tab', { name: '更新' }).click()
      assert.equal(await panel.getByLabel('软件源').count(), 0)
      await panel.getByRole('button', { name: '立即检查' }).click()
      await panel.getByText(/本地构建 v0.1.0 · bbbbbbbb/).waitFor({ timeout: 5000 })
      assert.equal(await panel.locator('a[href*="releases/tag"]').count(), 0)
      const request = page.waitForRequest(
        (req) =>
          req.url().endsWith('/admin/updates') &&
          req.method() === 'POST' &&
          req.postDataJSON().action === 'install',
      )
      await panel.getByRole('button', { name: '开始更新' }).click()
      assert.equal((await request).postDataJSON().target, 'b'.repeat(40))
    },
    { updates: [], localSource: true },
  ))

test('updates: floating progress follows a lost install response without blocking settings or replaying', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      await loginWorkspace(ctx)
      await page.getByRole('button', { name: '固定侧栏', exact: true }).click()
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      const panel = page.getByRole('dialog', { name: '系统设置' })
      await panel.getByRole('tab', { name: '更新' }).click()
      const start = panel.getByRole('button', { name: '开始更新' })
      await start.waitFor()
      await page.setViewportSize({ width: 375, height: 650 })
      let id,
        posts = 0,
        step = 0
      await page.route('**/api/v2/admin/updates', async (route) => {
        if (route.request().method() === 'POST') {
          id = route.request().postDataJSON().operationId
          posts++
          return route.abort()
        }
        const state = ['downloading', 'verifying', 'switching', 'switching', 'completed'][step]
        return route.fulfill({
          json: {
            state,
            operationId: id,
            installPhase: ['downloading', 'verifying', 'installing', 'restarting', null][step],
            downloadedBytes: 500000,
            totalBytes: 2000000,
            managed: true,
            channel: 'stable',
            strategy: 'notify',
            period: 'daily',
          },
        })
      })
      await start.click()
      const floating = page.locator('.update-float')
      await floating.getByText(/25%/).waitFor({ timeout: 6000 })
      assert.equal(await floating.locator('progress').getAttribute('value'), '25')
      await panel.getByRole('tab', { name: '外观' }).click()
      await floating.getByRole('button').click()
      await panel.getByRole('tab', { name: '更新' }).click()
      await panel.getByRole('button', { name: '更新中', exact: true }).click()
      for (const label of [/校验/, /安装/, /重启/, /升级成功/]) {
        step++
        await floating.getByText(label).waitFor({ timeout: 6000 })
      }
      assert.equal(posts, 1)
    },
    { updates: [] },
  ))

test('updates: one click, no replay through restart, rollback reports failure', async () => {
  const updates = []
  await withWorkspaceFixture(
    async (ctx) => {
      await loginWorkspace(ctx)
      const { page } = ctx
      await page.getByRole('button', { name: '固定侧栏', exact: true }).click()
      const version = page.getByRole('button', { name: /^Codex RC v/ })
      await version.getByTitle('有版本更新', { exact: true }).waitFor({ timeout: 5000 })
      await version.click()
      const dialog = page.getByRole('dialog', { name: '版本信息' })
      const start = dialog.getByRole('button', { name: '开始更新' })
      await start.click()
      const floating = page.locator('.update-float')
      await floating.getByText(/正在准备更新/).waitFor()
      await floating.getByRole('button', { name: '收起更新进度' }).click()
      await floating.waitFor({ state: 'hidden' })
      assert.equal(await start.count(), 0)
      await dialog.getByRole('button', { name: '更新中', exact: true }).click()
      await floating.waitFor()
      await dialog.getByRole('button', { name: '关闭版本信息' }).click()
      await floating.filter({ hasText: '升级失败' }).waitFor({ timeout: 10000 })
      assert.equal(updates.length, 1)
      assert.equal(updates[0].action, 'install')
      assert.equal(updates[0].target, '0.1.0')
      assert.match(updates[0].operationId, /^[0-9a-f-]{36}$/)
    },
    { updates, updateOutcome: 'rolledBack' },
  )
})

for (const outcome of ['confirmed', 'blank', 'rejected', 'unknown', 'model-rejected']) {
  test('NS07 named creation · ' + outcome, () => assertCreationName(outcome))
}

for (const reason of ['revoked', 'offline', 'epoch'])
  for (const width of [375, 1280])
    test(`MR06 retry preflight ${reason} at ${width}`, () =>
      withWorkspaceFixture((ctx) => assertRetryPreflight(ctx, reason), { viewport: { width, height: 800 } }))

for (const changed of [false, true])
  test('MR03 MR06 identical failed messages and changed turn ' + changed, () =>
    withWorkspaceFixture((ctx) => assertRetryScope(ctx, changed)),
  )

test('A9: a fast turn between idle snapshots cannot silently start another turn', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, sessionRow, commandWrites } = ctx
    ctx.updateAttention(false, undefined, false)
    controls.controlStatusOverride = { inputVersion: 'a'.repeat(64) }
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    const input = page.getByLabel('会话消息输入')
    await input.fill('在旧的空闲画面输入')
    const send = page.locator('button.send:enabled')
    await send.waitFor()
    // Change the boundary only after the click has captured its snapshot.
    await page.route(
      '**/targets/east/threads/shared/control',
      async (route) => {
        controls.controlStatusOverride = { inputVersion: 'b'.repeat(64) }
        await route.fallback()
      },
      { times: 1 },
    )
    await send.evaluate((el) => el.click())
    await page.getByText(/该会话已有新输入/).waitFor()
    assert.equal(commandWrites.length, 0)
    await page.getByRole('button', { name: '发送失败' }).waitFor()
    await page.locator('.attach-button:enabled').waitFor()
    await page.getByRole('button', { name: '发送失败' }).click()
    await page.getByRole('button', { name: '重新发送', exact: true }).click()
    await page.locator('.message.user[data-message-key]').filter({ hasText: '在旧的空闲画面输入' }).waitFor()
    assert.equal(commandWrites.length, 1)
    assert.equal(commandWrites[0].body.inputVersion, 'b'.repeat(64))
    assert.equal(commandWrites[0].body.expectedTurnId, null)
  }))

test('connections: DB02 opt-in and disable share the current owner policy revision', async () => {
  await loggedIn(async ({ page, commandWrites }) => {
    page.setDefaultTimeout(6000)
    const status = {
      targetId: 'east',
      connectionEpoch: 'epoch',
      state: 'online',
      binding: { linuxUser: 'fixture', address: '192.0.2.42', port: 22 },
      recoveryPolicy: 'legacy',
      recoveryRevision: 0,
    }
    await page.route('**/targets/east/status', (route) => route.fulfill({ json: status }))
    const writes = []
    await page.route('**/targets/east/recovery', (route) => {
      const body = route.request().postDataJSON()
      writes.push(body)
      status.recoveryPolicy = body.policy
      status.recoveryRevision++
      return route.fulfill({ json: status })
    })
    await page.getByRole('button', { name: '连接管理', exact: true }).click()
    await page
      .locator('.environment-card')
      .filter({ hasText: 'east' })
      .getByRole('button', { name: '详情', exact: true })
      .click()
    const policy = page.getByLabel('设备上线后自动恢复')
    assert.equal(await policy.inputValue(), 'legacy')
    assert.equal(writes.length, 0)
    for (const [i, value] of ['enabled', 'disabled'].entries()) {
      if (i) await page.setViewportSize({ width: 375, height: 740 })
      await policy.selectOption(value)
      await page.waitForFunction(
        (v) => document.querySelector('select.recovery-policy')?.value === v,
        value,
        { timeout: 4000 },
      )
      assert.deepEqual(writes[i], { policy: value, expectedRevision: i, connectionEpoch: 'epoch' })
    }
    assert.equal(commandWrites.length, 0)
  })
})

for (const width of [390, 1280])
  for (const outcome of ['refresh-before', 'refresh-confirmed', 'refresh-unknown'])
    test('NS15 ' + outcome + ' ' + width, () => assertCreationName(outcome, width))

for (const width of [375, 1280])
  test('EX15 prepend and live append preserve expanded reading position ' + width, async () => {
    await loggedIn(async ({ page, sessionRow, controls, updateAttention }) => {
      page.setDefaultTimeout(6500)
      updateAttention(false, undefined, false)
      await page.setViewportSize({ width, height: 800 })
      const scope = { targetId: 'east', epoch: 'east-epoch', threadId: 'shared' }
      const turn = (id, n, hasActivity = false) => ({
        id,
        status: 'completed',
        hasActivity,
        items: Array.from({ length: n }, (_, i) => ({ type: 'agentMessage', id: id + i, text: id + i })),
      })
      let pages = 0,
        activities = 0
      await page.route('**/threads/shared/transcript*', (route) => {
        const older = new URL(route.request().url()).searchParams.has('cursor')
        if (older) pages++
        return route.fulfill({
          json: {
            ...scope,
            turns: older
              ? [turn('prior', 6)]
              : [turn('read', 12, true), { ...turn('turn', 9), status: 'inProgress' }],
            nextCursor: older ? null : 'previous',
          },
        })
      })
      await page.route('**/turns/*/activity*', (route) => {
        activities++
        return route.fulfill({
          json: {
            ...scope,
            items: [{ id: 'cmd', type: 'commandExecution', status: 'completed', text: 'anchor command' }],
            nextCursor: null,
          },
        })
      })
      await sessionRow('项目 A').click()
      const entry = page.getByRole('button', { name: '执行记录', exact: true })
      await entry.click()
      const anchor = page.getByText('anchor command', { exact: true })
      await anchor.waitFor()
      await anchor.evaluate(async (el) => {
        await document.fonts.ready
        el.scrollIntoView({ block: 'center' })
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      })
      const latest = page.getByRole('button', { name: '跳到最新消息' })
      await latest.waitFor()
      const y = (await anchor.boundingBox()).y
      await page.getByRole('button', { name: '加载更早消息' }).evaluate((el) => el.click())
      await page.getByText('prior0', { exact: true }).waitFor()
      assert.ok(Math.abs((await anchor.boundingBox()).y - y) < 8)
      sendLiveFrame(controls, true, [
        {
          id: 'turn',
          status: 'inProgress',
          items: [{ id: 'live', type: 'agentMessage', text: 'appended text', status: 'inProgress' }],
        },
      ])
      const appended = page.getByText('appended text', { exact: true })
      await appended.waitFor()
      assert.ok(Math.abs((await anchor.boundingBox()).y - y) < 8)
      assert.equal(await entry.getAttribute('aria-expanded'), 'true')
      await latest.click()
      await latest.waitFor({ state: 'detached' })
      assert.equal(pages, 1)
      assert.equal(activities, 1)
    })
  })

for (const width of [375, 1280]) {
  test('EX01 EX04 EX05 EX17 EX18 archived execution search and retry ' + width, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, created, row, statusFilter, sessionRow, commandWrites, lifecycleWrites } = ctx
        page.setDefaultTimeout(6500)
        await page.addInitScript(() =>
          localStorage.setItem('codex-rc.appearance.v1', JSON.stringify({ renderAllMessages: true })),
        )
        ctx.updateAttention(false, undefined, false)
        created.push({
          target: 'west',
          archived: true,
          thread: { ...row('created-1', '归档执行夹具'), attached: false, status: 'notLoaded' },
        })
        const items = Array.from({ length: 135 }, (_, i) => ({
          id: 'm' + i,
          type: 'agentMessage',
          text: '归档正文' + i,
        }))
        const reads = []
        await page.route('**/threads/created-1/transcript*', (r) =>
          r.fulfill({
            json: {
              targetId: 'west',
              threadId: 'created-1',
              epoch: 'west-epoch',
              turns: [{ id: 'arch', status: 'completed', hasActivity: true, items }],
              nextCursor: null,
            },
          }),
        )
        await page.route('**/threads/created-1/turns/arch/activity*', (r) => {
          reads.push(new URL(r.request().url()).searchParams.get('archived'))
          if (reads.length === 1) return r.abort('timedout')
          if (reads.length === 2)
            return r.fulfill({
              status: 503,
              json: { code: 'TARGET_READ_UNAVAILABLE', detail: '合成设备暂时离线' },
            })
          return r.fulfill({ json: { items: [], nextCursor: null } })
        })
        await loginWorkspace(ctx)
        await ctx.showSessionList()
        await statusFilter.selectOption('archived')
        await sessionRow('归档执行夹具').locator('.thread-row').click()
        await page.getByText('归档正文134', { exact: true }).waitFor()
        assert.equal(await page.locator('.turn-placeholder').count(), 0)
        assert.equal(await page.locator('.message.agent').count(), 135)
        const menu = await openSessionMenu(page)
        await menu.getByRole('button', { name: '查找消息', exact: true }).click()
        const query = page.getByLabel('查找已加载消息')
        await query.fill('归档正文')
        await page.getByText('135 / 135', { exact: true }).waitFor()
        await query.press('Enter')
        await page.getByText('1 / 135', { exact: true }).waitFor()
        await query.press('Escape')
        const entry = page.getByRole('button', { name: '执行记录', exact: true })
        assert.equal(await entry.count(), 1)
        assert.deepEqual(reads, [])
        await entry.press('Enter')
        const panel = page.locator('.turn-activity')
        await panel.getByRole('alert').waitFor()
        assert.deepEqual(reads, ['true', 'true'])
        await panel.getByRole('button', { name: '重试', exact: true }).click()
        await panel.getByText('本轮暂无可用执行记录。').waitFor()
        await entry.press('Enter')
        assert.equal(await entry.getAttribute('aria-expanded'), 'false')
        assert.ok(await entry.evaluate((el) => document.activeElement === el))
        assert.deepEqual(reads, ['true', 'true', 'true'])
        assert.equal(commandWrites.length + lifecycleWrites.length, 0)
      },
      { viewport: { width, height: 800 } },
    ),
  )
}

for (const width of [375, 1280])
  test('EX03 EX05 append across execution block boundaries without prefetch ' + width, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, controls, sessionRow } = ctx
        page.setDefaultTimeout(7000)
        ctx.updateAttention(false, undefined, false)
        const item = (i) => ({ id: 'chunk' + i, type: 'agentMessage', text: '分块正文' + i })
        const history = {
          id: 'saved',
          status: 'completed',
          hasActivity: true,
          items: Array.from({ length: 15 }, (_, i) => item(i)),
        }
        const last = { id: 'turn', status: 'inProgress', items: [item(99)] }
        const reads = []
        page.on('request', (r) => {
          if (/\/(activity\?|items\/)/.test(r.url())) reads.push(r.url())
        })
        await page.route('**/threads/shared/transcript*', (r) => {
          const older = new URL(r.request().url()).searchParams.has('cursor')
          return r.fulfill({
            json: {
              targetId: 'east',
              epoch: 'east-epoch',
              threadId: 'shared',
              turns: older
                ? [{ id: 'prior', status: 'completed', hasActivity: false, items: [item(100)] }]
                : [history, last],
              nextCursor: older ? null : 'prior',
            },
          })
        })
        await loginWorkspace(ctx)
        await sessionRow('项目 A').click()
        const toggle = page.getByRole('button', { name: '执行记录', exact: true })
        await toggle.waitFor()
        // Scrolling to the top can load this page before the button receives the click.
        await page.getByRole('button', { name: '加载更早消息' }).evaluate((el) => el.click())
        await page.getByText('分块正文100', { exact: true }).waitFor()
        const subscription = controls.liveSelection.subscription
        for (const end of [15, 16, 30, 31, 32]) {
          if (end > 15)
            sendLiveFrame(controls, true, [
              { ...history, items: Array.from({ length: end - 15 }, (_, i) => item(15 + i)) },
              last,
            ])
          const tail = page.getByText('分块正文' + (end - 1), { exact: true })
          await tail.waitFor()
          assert.equal(await toggle.count(), 1)
          assert.equal(
            await page
              .locator('section.turn')
              .filter({ has: tail })
              .getByRole('button', { name: '执行记录', exact: true })
              .count(),
            1,
          )
          assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
          assert.equal(controls.liveSelection.subscription, subscription)
        }
        assert.deepEqual(reads, [])
      },
      { viewport: { width, height: 800 } },
    ),
  )

for (const width of [375, 1280])
  test('PR-12 historical output stops after four pages until next segment ' + width, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow } = ctx
        page.setDefaultTimeout(8000)
        ctx.updateAttention(false, undefined, false)
        const scope = { targetId: 'east', threadId: 'shared', epoch: 'east-epoch' }
        const offsets = []
        const output = '示例🙂x'.repeat(7500)
        await page.route('**/threads/shared/transcript*', (r) =>
          r.fulfill({
            json: {
              ...scope,
              turns: ['history', 'turn'].map((id) => ({
                id,
                status: 'completed',
                hasActivity: true,
                items: [{ id, type: 'agentMessage', text: id }],
              })),
              nextCursor: null,
            },
          }),
        )
        await page.route('**/turns/history/activity*', (r) =>
          r.fulfill({
            json: {
              ...scope,
              items: [
                {
                  id: 'cmd',
                  type: 'commandExecution',
                  text: '合成分页',
                  status: 'completed',
                  output: '短预览',
                  truncatedOutput: true,
                },
              ],
              nextCursor: null,
            },
          }),
        )
        await page.route('**/items/cmd*', (r) => {
          const params = new URL(r.request().url()).searchParams
          assert.equal(params.get('turnId'), 'history')
          assert.equal(params.get('field'), 'output')
          const offset = Number(params.get('offset'))
          offsets.push(offset)
          return r.fulfill({
            json: {
              ...scope,
              text: offset < 120000 ? output : '示例🙂x',
              nextOffset: offset < 120000 ? offset + 30000 : null,
              totalLength: 120004,
            },
          })
        })
        await loginWorkspace(ctx)
        await sessionRow('项目 A').click()
        await page.getByRole('button', { name: '执行记录', exact: true }).click()
        const first = page.getByRole('button', { name: '查看完整输出' })
        await first.waitFor()
        assert.deepEqual(offsets, [])
        await first.click()
        const next = page.getByRole('button', { name: '查看下一段输出' })
        await next.waitFor()
        assert.deepEqual(offsets, [0, 30000, 60000, 90000])
        const panel = page.locator('.turn-activity')
        assert.ok((await panel.textContent()).includes(output.repeat(4)))
        await next.click()
        await panel.getByText(/从偏移 120000 开始/).waitFor()
        await panel.getByText('示例🙂x', { exact: true }).waitFor()
        assert.equal(await next.count(), 0)
        assert.deepEqual(offsets, [0, 30000, 60000, 90000, 120000])
        assert.ok(!(await panel.textContent()).includes(output))
      },
      { viewport: { width, height: 800 } },
    ),
  )

for (const width of [375, 1280])
  test('DA01 cancelled enrollment cannot overwrite a new device or its retry ' + width, () =>
    loggedIn(async ({ page, showSessionList, commandWrites, lifecycleWrites }) => {
      page.setDefaultTimeout(7000)
      await page.setViewportSize({ width, height: 800 })
      await page.route('**/api/v2/enrollment-policy', (r) =>
        r.fulfill({ json: { selfService: true, directOnly: true } }),
      )
      const panel = page.getByRole('dialog', { name: '连接管理', exact: true })
      const enrollment = page.getByRole('dialog', { name: '新增 SSH 连接', exact: true })
      const address = enrollment.getByLabel('主机 IP')
      const user = enrollment.getByLabel('SSH 用户名')
      const password = enrollment.getByLabel('SSH 密码', { exact: true })
      const submit = enrollment.getByRole('button', { name: '验证并连接' })
      async function openForm(ip) {
        await showSessionList()
        if (width <= 760) await page.getByRole('button', { name: '展开导航侧栏' }).click()
        await page.getByRole('button', { name: '连接管理', exact: true }).click()
        await panel.getByRole('button', { name: '添加 Codex 设备', exact: true }).click()
        assert.equal(await password.inputValue(), '')
        await address.fill(ip)
        await user.fill('fixture-user')
        await password.fill('synthetic-ssh')
      }
      await openForm('192.0.2.31')
      await page.evaluate(() => {
        const original = window.fetch.bind(window)
        window.fetch = (path, init) => {
          if (!String(path).endsWith('/enroll-ssh')) return original(path, init)
          window.fetch = original
          return new Promise((resolve) => {
            window.enrollGate = {
              signal: init.signal,
              release: () =>
                resolve(
                  Response.json({ state: 'online', targetId: 'west', catalogEmpty: false }, { status: 201 }),
                ),
            }
          })
        }
      })
      await submit.click()
      await page.waitForFunction(() => !!window.enrollGate)
      await enrollment.getByText('正在连接设备…', { exact: true }).waitFor()
      await enrollment.getByRole('button', { name: '关闭新增连接' }).click()
      await enrollment.waitFor({ state: 'detached' })
      await panel.getByRole('button', { name: '关闭管理面板' }).click()
      await panel.waitFor({ state: 'detached' })
      assert.equal(await page.evaluate(() => window.enrollGate.signal.aborted), true)
      await openForm('192.0.2.32')
      await page.evaluate(async () => {
        window.enrollGate.release()
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      })
      assert.equal(await address.inputValue(), '192.0.2.32')
      assert.equal(await password.inputValue(), 'synthetic-ssh')
      assert.equal(await panel.getByText('设备已就绪。').count(), 0)
      const ids = []
      await page.route('**/api/v2/enroll-ssh', (r) => {
        const body = r.request().postDataJSON()
        assert.equal(body.address, '192.0.2.32')
        ids.push(body.credential.operationId)
        return ids.length === 1
          ? r.fulfill({ status: 409, json: { detail: '合成认证拒绝' } })
          : r.fulfill({ status: 201, json: { state: 'online', targetId: 'east', catalogEmpty: true } })
      })
      await submit.click()
      await enrollment.getByRole('alert').waitFor()
      assert.equal(await address.inputValue(), '192.0.2.32')
      assert.equal(await user.inputValue(), 'fixture-user')
      assert.equal(await password.inputValue(), '')
      await password.fill('synthetic-retry')
      await submit.click()
      await panel.getByText('设备已就绪。', { exact: true }).waitFor()
      assert.equal(ids.length, 2)
      assert.notEqual(ids[0], ids[1])
      assert.equal(commandWrites.length + lifecycleWrites.length, 0)
    }),
  )

for (const width of [375, 1280])
  test('service update cancels old transcript reads until replacement target versions ' + width, async () => {
    let held = false
    await withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow, controls, publish, versions } = ctx
        page.setDefaultTimeout(9000)
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        await sessionRow('项目 A').click()
        await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
        const editor = page.getByLabel('会话消息输入')
        await editor.fill('升级时的未发送草稿')
        const old = controls.eventSocket
        await page.evaluate(() => {
          const original = window.fetch.bind(window)
          window.historyProbe = { reads: 0 }
          window.fetch = (path, init) => {
            if (!String(path).includes('/threads/shared/transcript?')) return original(path, init)
            const probe = window.historyProbe
            probe.reads++
            if (probe.reads > 1) return original(path, init)
            probe.signal = init.signal
            return new Promise((resolve) => {
              probe.release = () =>
                resolve(
                  Response.json({
                    targetId: 'east',
                    threadId: 'shared',
                    epoch: 'east-epoch',
                    turns: [
                      {
                        id: 'obsolete',
                        status: 'completed',
                        items: [{ id: 'obsolete', type: 'agentMessage', text: '过期的更新前正文' }],
                      },
                    ],
                  }),
                )
            })
          }
        })
        versions.east.revision++
        publish()
        await page.waitForFunction(() => !!window.historyProbe.signal)
        held = true
        const targetsRead = page.waitForResponse('**/targets')
        old.send(JSON.stringify({ type: 'service.updating', schemaVersion: 2 }))
        await page.getByText('服务更新中，正在自动重连…', { exact: true }).waitFor()
        await targetsRead
        assert.equal(await page.evaluate(() => window.historyProbe.signal.aborted), true)
        await page.evaluate(() => window.historyProbe.release())
        const deadline = Date.now() + 7000
        while (controls.eventSocket === old && Date.now() < deadline) await page.waitForTimeout(50)
        assert.notEqual(controls.eventSocket, old)
        assert.equal(await page.evaluate(() => window.historyProbe.reads), 1)
        assert.equal(await page.getByText('过期的更新前正文').count(), 0)
        const resumed = page.waitForResponse('**/threads/shared/transcript*')
        held = false
        publish()
        await resumed
        assert.equal(await editor.inputValue(), '升级时的未发送草稿')
        assert.equal(ctx.commandWrites.length + ctx.lifecycleWrites.length, 0)
      },
      { holdVersions: () => held, viewport: { width, height: 800 } },
    )
  })

for (const width of [375, 1280])
  test('service update suspends message clocks until replacement target versions ' + width, async () => {
    let held = false
    await withWorkspaceFixture(
      async (ctx) => {
        const { page, controls, publish, a2, sessionRow } = ctx
        page.setDefaultTimeout(9000)
        Object.assign(a2, { status: 'notLoaded', attached: false, lastInputAt: null })
        ctx.updateAttention(false, undefined, false)
        await page.addInitScript(() => {
          const original = window.fetch.bind(window)
          window.clockProbe = { reads: 0 }
          window.fetch = (path, init) => {
            if (!String(path).includes('/auxiliary-id/message-time')) return original(path, init)
            const probe = window.clockProbe
            if (++probe.reads > 1) return original(path, init)
            probe.signal = init.signal
            return new Promise((resolve) => {
              probe.release = () =>
                resolve(
                  Response.json({
                    targetId: 'east',
                    threadId: 'auxiliary-id',
                    epoch: 'east-epoch',
                    lastMessageAt: 123,
                  }),
                )
            })
          }
        })
        await loginWorkspace(ctx)
        await page.getByLabel('会话排序', { exact: true }).selectOption('message-recent')
        await page.waitForFunction(() => !!window.clockProbe.signal)
        const old = controls.eventSocket
        held = true
        old.send(JSON.stringify({ type: 'service.updating', schemaVersion: 2 }))
        await page.getByText('服务更新中，正在自动重连…', { exact: true }).waitFor()
        assert.equal(await page.evaluate(() => window.clockProbe.signal.aborted), true)
        await page.evaluate(() => window.clockProbe.release())
        const deadline = Date.now() + 7000
        while (controls.eventSocket === old && Date.now() < deadline) await page.waitForTimeout(50)
        assert.notEqual(controls.eventSocket, old)
        assert.equal(await page.evaluate(() => window.clockProbe.reads), 1)
        held = false
        publish()
        const clock = sessionRow('辅助项目').locator('.time time')
        await clock.waitFor()
        assert.equal(await clock.getAttribute('datetime'), new Date(1700000000 * 1000).toISOString())
        assert.equal(await page.evaluate(() => window.clockProbe.reads), 2)
        assert.equal(ctx.commandWrites.length + ctx.lifecycleWrites.length, 0)
      },
      { holdVersions: () => held, viewport: { width, height: 800 } },
    )
  })

test('NS14 creation loads models on open and discards stale choices on target change', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    await loginWorkspace(ctx)
    await ctx.sessionRow('项目 A').locator('.thread-row').click()
    await page.getByRole('heading', { name: '项目 A', exact: true }).waitFor()
    const requests = []
    let unavailable = true
    await page.route('**/targets/*/models?*', async (route) => {
      const url = new URL(route.request().url())
      requests.push(url.searchParams.get('epoch'))
      if (unavailable) return route.fulfill({ status: 503, json: { detail: 'fixture' } })
      return route.fallback()
    })
    await page.getByRole('button', { name: '新建会话', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: '新建会话' })
    const retry = dialog.getByRole('button', { name: '重试' })
    await retry.waitFor()
    assert.ok(requests.length && requests.every((epoch) => epoch === 'east-epoch'))
    unavailable = false
    requests.length = 0
    await retry.click()
    const model = dialog.getByLabel('初始模型')
    await model.selectOption('fixture-next')
    await dialog.getByLabel('推理强度').selectOption('high')
    await dialog.getByLabel('新建会话连接').selectOption('west')
    await model.waitFor()
    assert.deepEqual(requests, ['east-epoch', 'west-epoch'])
    assert.equal(await model.inputValue(), '')
    assert.ok(await dialog.getByLabel('推理强度').isDisabled())
    assert.equal(ctx.lifecycleWrites.length, 0)
    assert.equal(ctx.settingsWrites.length, 0)
  })
})

test('delivery: a live failure remains a single plain-text bubble after the next turn', () =>
  withWorkspaceFixture(async (ctx) => {
    const { controls, page, sessionRow, commandWrites } = ctx
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.locator('.transcript .message').first().waitFor()
    const failure = {
      id: 'turn',
      status: 'failed',
      failureMessage:
        'upstream failed <b>fixture</b>\n' + '说明'.repeat(170) + ' https://openai.com/example. Continue.',
      items: [],
    }
    sendLiveFrame(controls, true, [failure])
    const bubble = page.locator('.turn-failure')
    await bubble.waitFor()
    assert.equal(await bubble.innerText(), failure.failureMessage)
    assert.equal(await bubble.locator('b').count(), 0)
    sendLiveFrame(controls, false, [
      failure,
      {
        id: 'next',
        status: 'completed',
        items: [{ id: 'answer', type: 'agentMessage', text: '下一轮已完成' }],
      },
    ])
    await page.getByText('下一轮已完成', { exact: true }).waitFor()
    assert.equal(await bubble.count(), 1)
    assert.equal(commandWrites.length, 0)
  }))

test('appearance: desktop and phone share settings without sharing window state', async () => {
  const personal = { revision: 0, settings: null }
  await withWorkspaceFixture(
    async (ctx) => {
      ctx.updateAttention(false, undefined, false)
      const { page } = ctx
      await loginWorkspace(ctx)
      const divider = page.getByRole('separator', { name: '调整会话列表宽度' })
      await divider.press('ArrowRight')
      const width = await divider.getAttribute('aria-valuenow')
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      const dialog = page.getByRole('dialog', { name: '系统设置' })
      await dialog.getByLabel('主题', { exact: true }).selectOption('dark')
      await dialog.getByRole('slider').fill('64')
      await dialog.getByRole('tab', { name: '终端', exact: true }).click()
      await dialog.getByRole('switch', { name: '系统粘贴前提示' }).uncheck()
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      await dialog.getByRole('button', { name: '关闭设置', exact: true }).click()
      await dialog.waitFor({ state: 'detached' })
      assert.deepEqual(Object.keys(personal.settings).sort(), [
        'autoInteractionPopup',
        'chatWidth',
        'confirmSystemPaste',
        'mutedSessions',
        'notifications',
        'popupExceptions',
        'pushFollowsPopup',
        'renderAllMessages',
        'statusFields',
        'syncReading',
        'terminalPasteEnter',
        'theme',
      ])
      await withWorkspaceFixture(
        async (phone) => {
          phone.updateAttention(false, undefined, false)
          await loginWorkspace(phone)
          const p = phone.page
          await p.waitForFunction(() => document.documentElement.dataset.theme === 'dark')
          await p.getByRole('button', { name: '展开导航侧栏', exact: true }).click()
          await p.getByRole('dialog', { name: '导航侧栏' }).getByRole('button', { name: '系统设置' }).click()
          const settings = p.getByRole('dialog', { name: '系统设置' })
          assert.equal(await settings.getByRole('slider').inputValue(), '64')
          await settings.getByLabel('主题', { exact: true }).selectOption('light')
          await settings.getByRole('tab', { name: '终端', exact: true }).click()
          assert.equal(await settings.getByRole('switch', { name: '系统粘贴前提示' }).isChecked(), false)
          await settings.getByRole('button', { name: '保存设置' }).click()
          await settings.getByRole('status').filter({ hasText: '已保存' }).waitFor()
          await settings.getByRole('button', { name: '关闭设置', exact: true }).click()
          await settings.waitFor({ state: 'detached' })
        },
        { personal, terminal: true, viewport: { width: 375, height: 720 }, hasTouch: true },
      )
      await page.evaluate(() => window.dispatchEvent(new Event('focus')))
      await page.waitForFunction(() => document.documentElement.dataset.theme === 'light')
      assert.equal(await divider.getAttribute('aria-valuenow'), width)
      assert.equal(personal.revision, 2)
    },
    { personal, terminal: true },
  )
})

test('appearance: stale dialog cannot replace another device settings', async () => {
  const personal = { revision: 0, settings: null }
  await withWorkspaceFixture(
    async (ctx) => {
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const { page } = ctx
      const open = () => page.getByRole('button', { name: '系统设置', exact: true }).click()
      await open()
      const dialog = page.getByRole('dialog', { name: '系统设置' })
      await dialog.getByRole('slider').fill('64')
      personal.revision = 1
      personal.settings = {
        theme: 'dark',
        chatWidth: 88,
        statusFields: [],
        renderAllMessages: false,
        autoInteractionPopup: false,
        terminalPasteEnter: false,
        confirmSystemPaste: true,
      }
      await page.evaluate(() => window.dispatchEvent(new Event('focus')))
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('alert').filter({ hasText: '其他设备已修改设置' }).waitFor()
      assert.equal(personal.revision, 1)
      assert.equal(personal.settings.chatWidth, 88)
      await dialog.getByRole('button', { name: '关闭设置' }).click()
      await open()
      assert.equal(await dialog.getByRole('slider').inputValue(), '88')
    },
    { personal },
  )
})

test('catalog search: partial names, paths, devices, IDs and paged message results', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await page.getByRole('button', { name: '搜索会话', exact: true }).click()
    const input = page.getByRole('textbox', { name: '搜索会话' })
    const search = async (text) => {
      await input.fill(text)
      await input.press('Enter')
    }
    const rows = page.locator('.thread-row')
    const history = []
    await page.route('**/threads/*/history-search', async (route) => {
      const body = route.request().postDataJSON()
      history.push(body)
      const east = route.request().url().includes('/east/threads/shared/')
      await route.fulfill({
        json: {
          matches:
            east && body.cursor
              ? [{ turnId: 't', itemId: 'i', role: 'agent', excerpt: 'NETWORK：连接异常' }]
              : [],
          scanned: 1,
          partialCount: 0,
          nextCursor: east && !body.cursor ? 'older' : null,
        },
      })
    })
    for (const [term, count, title] of [
      ['辅助', 1, '辅助项目'],
      ['LIARY', 1, '辅助项目'],
      ['FIXT proj', 3, '项目 B'],
      ['WeS', 1, '项目 B'],
      ['A 项', 1, '项目 A'],
    ]) {
      await search(term)
      await page.waitForFunction((n) => document.querySelectorAll('.thread-row').length === n, count)
      await rows.filter({ hasText: title }).first().waitFor()
    }
    await search('network 异常')
    await page.getByText('没有匹配的会话', { exact: true }).waitFor()
    assert.equal(history.length, 0)
    await page.getByRole('button', { name: '搜索历史消息', exact: true }).click()
    await page.getByRole('button', { name: '继续搜索', exact: true }).click()
    await rows.filter({ hasText: 'NETWORK：连接异常' }).waitFor()
    assert.equal(await rows.count(), 1)
    assert.ok(history.every((q) => q.keywords && q.query === 'network 异常'))
    await search('LIARY')
    await rows.filter({ hasText: '辅助项目' }).waitFor()
    assert.equal(await rows.filter({ hasText: 'NETWORK：连接异常' }).count(), 0)
  })
})

test('catalog search: mobile pagination and delayed history stay scoped to the query', async () => {
  await withWorkspaceFixture(
    async (ctx) => {
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const { page } = ctx
      const input = page.getByRole('textbox', { name: '搜索会话' })
      const search = async (text) => {
        await input.fill(text)
        await input.press('Enter')
      }
      const rows = page.locator('.thread-row')
      const continuations = []
      page.on('request', (req) => {
        const url = new URL(req.url())
        if (url.pathname.endsWith('/threads') && url.searchParams.has('cursor'))
          continuations.push(url.searchParams.get('search'))
      })
      await search('历史')
      await page.getByText('没有匹配的会话', { exact: true }).waitFor()
      await page.getByRole('button', { name: /加载更多会话/ }).click()
      await rows.filter({ hasText: '历史项目' }).waitFor()
      assert.deepEqual(continuations.sort(), ['', '历史'])
      let release, started
      const gate = new Promise((resolve) => (release = resolve))
      const seen = new Promise((resolve) => (started = resolve))
      await page.route('**/threads/*/history-search', async (route) => {
        started()
        await gate
        await route
          .fulfill({
            json: { matches: [{ excerpt: '过期的搜索片段' }], scanned: 1, nextCursor: null, partialCount: 0 },
          })
          .catch(() => {})
      })
      try {
        await page.getByRole('button', { name: '搜索历史消息', exact: true }).click()
        await seen
        await search('LIARY')
        await rows.filter({ hasText: '辅助项目' }).waitFor()
      } finally {
        release()
      }
      await page.waitForFunction(() => document.querySelectorAll('.thread-row').length === 1)
      assert.equal(await page.getByText(/过期的搜索片段/).count(), 0)
      assert.ok(await page.locator('.catalog-search-info').evaluate((el) => el.scrollWidth <= el.clientWidth))
    },
    { viewport: { width: 375, height: 670 }, hasTouch: true },
  )
})

test('catalog: empty new session comes first until another message arrives', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, a, a2, b, versions } = ctx
    ctx.updateAttention(false, undefined, false)
    Object.assign(a, { lastMessageAt: 1700000001, lastInputAt: 1700000001 })
    Object.assign(a2, { lastMessageAt: 1700000002, lastInputAt: 1700000002 })
    Object.assign(b, {
      initialCreatedAt: 1700000003,
      lastMessageAt: null,
      lastInputAt: null,
      lastMessage: null,
    })
    await loginWorkspace(ctx)
    const first = (name) =>
      page.waitForFunction(
        (text) => document.querySelector('.thread-entry .session-title-text')?.textContent.trim() === text,
        name,
        { timeout: 5000 },
      )
    await page.getByLabel('会话排序', { exact: true }).selectOption('message-recent')
    await first(b.title)
    await page.setViewportSize({ width: 375, height: 680 })
    await first(b.title)
    a.lastMessageAt = 1700000004
    versions.east.revision++
    ctx.publish()
    await first(a.title)
  })
})

for (const width of [375, 1280])
  test('MCP consent shows native scopes and waits for an explicit answer ' + width, async () => {
    await withWorkspaceFixture(
      async (ctx) => {
        const { page, b, controls, windowWrites } = ctx
        const consent = {
          key: 'mcp-confirm',
          method: 'mcpServer/elicitation/request',
          approvalKind: 'mcpTool',
          title: 'MCP 工具审批 · fixture.run_demo',
          reason: 'Allow tool?\n{"project":"sample"}',
          submitted: false,
          options: ['accept', 'acceptForSession', 'acceptAlways', 'cancel'],
        }
        controls.windowFixtures = { west: [consent], east: [] }
        b.pendingKeys = [consent.key]
        b.pendingCount = 1
        await loginWorkspace(ctx)
        await ctx.sessionRow('项目 A').locator('.thread-row').click()
        await page.locator('.composer textarea').waitFor({ timeout: 5000 })
        await page.locator('.interaction-banner-main').first().click({ timeout: 4000 })
        const card = page.locator('.request-card').filter({ hasText: 'fixture.run_demo' }).first()
        await card.waitFor({ timeout: 5000 })
        await card
          .getByText(/sample/)
          .first()
          .waitFor({ timeout: 3000 })
        assert.equal(await card.locator('button.option:enabled').count(), 4)
        assert.equal(windowWrites.length, 0)
        await card.getByRole('button', { name: '本会话内允许', exact: true }).click()
        await page.waitForFunction(
          () => !document.querySelector('.request-card button.option:enabled'),
          null,
          { timeout: 5000 },
        )
        assert.deepEqual(
          windowWrites.map((w) => [w.target, w.key, w.body.choice]),
          [['west', consent.key, 'acceptForSession']],
        )
      },
      { viewport: { width, height: 740 } },
    )
  })

for (const width of [375, 1280])
  test('notifications: opt-in, fallback, disable and shared event types ' + width, async () => {
    const personal = { revision: 0, settings: null }
    await withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        page.setDefaultTimeout(6500)
        ctx.updateAttention(false, undefined, false)
        const state = { enabled: false, bark: false, publicKey: 'BAAA' }
        const changes = []
        await page.addInitScript(() => {
          Object.defineProperty(window, 'PushManager', { value: class {} })
          Object.defineProperty(window, 'Notification', {
            value: { permission: 'default', requestPermission: async () => 'granted' },
          })
          Object.defineProperty(navigator, 'serviceWorker', {
            value: {
              register: async () => {},
              controller: {
                postMessage: (message) => {
                  if (message === 'rc-clear') window.clearCount = (window.clearCount || 0) + 1
                },
              },
              getRegistration: async () => ({
                active: true,
                pushManager: {
                  getSubscription: async () => null,
                  subscribe: async () => ({
                    endpoint: 'https://web.push.apple.com/fixture',
                    toJSON: () => ({ keys: { auth: 'fixture', p256dh: 'fixture' } }),
                  }),
                },
              }),
            },
          })
        })
        await page.route('**/api/v2/notifications**', async (route) => {
          const req = route.request()
          if (req.method() === 'PUT') {
            const body = req.postDataJSON()
            changes.push(body)
            if ('subscription' in body) state.enabled = !!body.subscription
            if ('barkKey' in body) state.bark = !!body.barkKey
          }
          await route.fulfill({ json: req.method() === 'POST' ? { channel: 'web' } : state })
        })
        await loginWorkspace(ctx)
        await page.waitForFunction(() => window.clearCount > 0)
        await page.evaluate(() => {
          const count = window.clearCount
          for (const state of ['hidden', 'visible']) {
            Object.defineProperty(document, 'visibilityState', { configurable: true, value: state })
            document.dispatchEvent(new Event('visibilitychange'))
            if (window.clearCount !== count + Number(state === 'visible')) throw Error(state)
          }
          delete document.visibilityState
        })
        if (width < 760) await page.getByRole('button', { name: '展开导航侧栏' }).click()
        await page.getByRole('button', { name: '系统设置', exact: true }).click()
        const dialog = page.getByRole('dialog', { name: '系统设置' })
        await dialog.getByRole('tab', { name: '通知', exact: true }).click()
        const button = (name) => dialog.getByRole('button', { name, exact: true })
        await button('开启推送').waitFor()
        assert.equal(changes.length, 0)
        await button('开启推送').click()
        await button('发送测试通知').click()
        await dialog.getByText(/系统推送服务已接收/).waitFor()
        await dialog.getByLabel('Bark 设备密钥').fill('fixture-only')
        await button('启用 Bark').click()
        await button('移除 Bark').click()
        await button('关闭推送').click()
        await button('开启推送').waitFor()
        assert.equal(changes.length, 4)
        assert.deepEqual(changes.slice(1), [
          { barkKey: 'fixture-only' },
          { barkKey: null },
          { subscription: null },
        ])
        await dialog.getByLabel('任务完成').uncheck()
        await button('保存设置').click()
        await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
        await dialog.getByRole('button', { name: '关闭设置', exact: true }).click()
        await dialog.waitFor({ state: 'detached' })
        assert.deepEqual(personal.settings.notifications, ['approval', 'question', 'failure'])
      },
      { personal, viewport: { width, height: 740 }, hasTouch: width < 760 },
    )
  })

test('notifications: click resolves an authorized session link and removes the ticket', async () => {
  await withWorkspaceFixture(async (ctx) => {
    ctx.updateAttention(false, undefined, false)
    const { page, origin } = ctx
    page.setDefaultTimeout(7000)
    await loginWorkspace(ctx)
    const token = 'a'.repeat(32)
    await page.route('**/api/v2/notifications/open/' + token, (route) =>
      route.fulfill({ json: { target: 'east', thread: 'auxiliary-id' } }),
    )
    await page.goto(origin + '/?notification-test#notice=' + token)
    await page.locator('.chat-header').filter({ hasText: '辅助项目' }).waitFor()
    assert.equal(new URL(page.url()).hash, '')
  })
})

test('notifications: service worker verifies device before display and opens only this installation', async () => {
  const { runInNewContext } = await import('node:vm')
  const { readFile } = await import('node:fs/promises')
  const handlers = {},
    shown = [],
    opened = []
  let allowed = false
  const scope = 'https://fixture.invalid/central/'
  const self = {
    registration: { scope, showNotification: (title, options) => shown.push({ title, ...options }) },
    clients: { matchAll: async () => [], openWindow: (url) => opened.push(url) },
    addEventListener: (name, listener) => {
      handlers[name] = listener
    },
  }
  const ticket = 'q'.repeat(32)
  runInNewContext(await readFile(new URL('../public/sw.js', import.meta.url), 'utf8'), {
    URL,
    self,
    fetch: async (path, init) => {
      assert.equal(path, '/api/v2/notifications/open/' + ticket)
      assert.equal(init.headers['X-RC-Device'], 'fixture-device')
      return { ok: allowed }
    },
  })
  let pending
  const waitUntil = (p) => {
    pending = p
  }
  const closed = []
  self.registration.getNotifications = async () =>
    ['Codex RC', 'Other', 'Codex RC'].map((title) => ({ title, close: () => closed.push(title) }))
  handlers.message({ data: 'rc-clear', waitUntil })
  await pending
  assert.deepEqual(closed, ['Codex RC', 'Codex RC'])
  const event = {
    data: { json: () => ({ ticket, device: 'fixture-device', body: '任务已完成' }) },
    waitUntil,
  }
  handlers.push(event)
  await pending
  assert.equal(shown.length, 0)
  allowed = true
  handlers.push(event)
  await pending
  assert.equal(shown[0].body, '任务已完成')
  handlers.notificationclick({ notification: { ...shown[0], close() {} }, waitUntil })
  await pending
  assert.deepEqual(opened, [scope + '#notice=' + ticket])
  const calls = []
  const client = {
    url: scope + '?app=1',
    focus: async () => calls.push('focus'),
    postMessage: ({ type, ticket }) => calls.push(type, ticket),
  }
  self.clients.matchAll = async () => [
    { ...client, url: scope + 'other', focus: async () => calls.push('wrong') },
    {
      ...client,
      focus: async () => {
        throw new Error('closed')
      },
    },
    client,
    client,
  ]
  handlers.notificationclick({ notification: { ...shown[0], close() {} }, waitUntil })
  await pending
  assert.deepEqual(calls, ['focus', 'rc-open-notice', ticket])
  handlers.notificationclick({ notification: { data: { ticket: '' }, close() {} }, waitUntil })
  await pending
  assert.deepEqual(calls, ['focus', 'rc-open-notice', ticket, 'focus'])
  assert.equal(opened.length, 1)
})

test('notifications: reuse the running workspace and preserve the active draft', async () => {
  await withWorkspaceFixture(async (ctx) => {
    ctx.updateAttention(false, undefined, false)
    const { page } = ctx
    page.setDefaultTimeout(7000)
    await loginWorkspace(ctx)
    const token = 'b'.repeat(32)
    const path = '/api/v2/notifications/open/' + token
    await page.route('**' + path, (route) =>
      route.fulfill({ json: { target: 'east', thread: 'auxiliary-id' } }),
    )
    const notify = async () => {
      const response = page.waitForResponse((r) => r.url().endsWith(path))
      await page.evaluate(
        (ticket) =>
          navigator.serviceWorker.dispatchEvent(
            new MessageEvent('message', { data: { type: 'rc-open-notice', ticket } }),
          ),
        token,
      )
      await response
    }
    const workspace = await page.locator('.workspace').elementHandle()
    await notify()
    await page.locator('.chat-header').filter({ hasText: '辅助项目' }).waitFor()
    const input = page.locator('main.chat textarea:visible').first()
    await input.fill('draft preserved')
    await notify()
    await page.waitForTimeout(150)
    assert.equal(await input.inputValue(), 'draft preserved')
    assert.ok(await workspace.evaluate((el) => el.isConnected))
    assert.equal(page.context().pages().length, 1)
  })
})

test('catalog pressure: slow opening with pending approval leaves a free target slot', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    page.setDefaultTimeout(9000)
    const active = new Set(),
      seen = new Set()
    let peak = 0
    await page.route('**/targets/west/**', async (route) => {
      const view = new URL(route.request().url()).pathname.split('/').pop()
      if (!['threads', 'interactions', 'transcript', 'control', 'limits'].includes(view))
        return route.fallback()
      active.add(route)
      seen.add(view)
      peak = Math.max(peak, active.size)
      await new Promise((resolve) => setTimeout(resolve, 550))
      active.delete(route)
      await route.fallback()
    })
    const limits = page.waitForResponse('**/targets/west/limits')
    await loginWorkspace(ctx)
    await sessionRow('项目 B').click()
    await limits
    assert.equal(seen.size, 5)
    assert.ok(peak <= 3, 'ordinary reads should leave a spare slot, peak ' + peak)
    await page.getByRole('button', { name: '同意本次', exact: true }).first().waitFor()
  })
})

test('catalog pressure: hidden live changes pause reads and resume verification on focus', async () => {
  await loggedIn(async ({ page, versions, publish, sessionRow }) => {
    await sessionRow('项目 A').click()
    const editor = page.getByLabel('会话消息输入')
    await editor.fill('keep draft')
    const visible = (state) =>
      page.evaluate((state) => {
        Object.defineProperty(document, 'visibilityState', { value: state, configurable: true })
        document.dispatchEvent(new Event('visibilitychange'))
      }, state)
    await visible('hidden')
    await page.waitForTimeout(900)
    const reads = []
    page.on('request', (req) => {
      const path = new URL(req.url()).pathname
      if (/\/(pending|threads|interactions|transcript|active-threads|limits|message-time)$/.test(path))
        reads.push(path)
    })
    for (let i = 0; i < 16; i++) {
      versions.east.revision++
      versions.west.revision++
      publish()
      await page.waitForTimeout(210)
    }
    assert.deepEqual(reads, [])
    const checked = page.waitForResponse('**/targets/east/pending', { timeout: 6500 })
    await visible('visible')
    await checked
    assert.equal(await editor.inputValue(), 'keep draft')
  })
})

test('chat: reading position survives a switch, reload and upgraded connection with new replies', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, versions, showSessionList, updateAttention } = ctx
    updateAttention(false, undefined, false)
    await page.setViewportSize({ width: 390, height: 800 })
    let added = false
    let older = 0
    let limited = false
    await page.route('**/targets/east/threads/shared/transcript?*', async (route) => {
      const cursor = new URL(route.request().url()).searchParams.get('cursor')
      if (cursor) {
        assert.equal(cursor, 'previous')
        older++
        if (limited) return route.fulfill({ status: 429, json: { detail: 'busy' } })
      }
      const recent = added && !cursor
      await route.fulfill({
        json: {
          targetId: 'east',
          epoch: versions.east.epoch,
          threadId: 'shared',
          turns: [
            {
              id: recent ? 'new' : 'long',
              status: 'completed',
              items: [
                {
                  type: 'agentMessage',
                  id: 'reply',
                  text: recent ? '新增回复' : '接着读这段内容。\n\n'.repeat(60),
                },
              ],
            },
          ],
          nextCursor: recent ? 'previous' : null,
        },
      })
    })
    await loginWorkspace(ctx)
    const open = async () => {
      await sessionRow('项目 A').locator('.thread-row').click()
      await page
        .getByText(/接着读这段内容/)
        .first()
        .waitFor()
    }
    const writes = []
    page.on('request', (r) => {
      if (r.method() === 'PATCH' && r.url().includes('/reading?')) writes.push(r.postDataJSON().mark)
    })
    await open()
    await page.waitForFunction(() => history.state?.codexRcOpenSession?.account)
    const pane = page.locator('.transcript')
    await page.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 600)
    assert.deepEqual(writes, [])
    await pane.evaluate((el) => {
      el.dispatchEvent(new WheelEvent('wheel', { deltaY: -100 }))
      el.scrollTop = 420
      el.dispatchEvent(new Event('scroll'))
    })
    const check = async () => {
      await page.waitForFunction(
        () => Math.abs((document.querySelector('.transcript')?.scrollTop ?? 0) - 420) < 3,
      )
    }
    await showSessionList()
    await sessionRow('项目 B').locator('.thread-row').click()
    await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
    await showSessionList()
    await open()
    await check()
    await page.evaluate(() => history.replaceState({ ...history.state, codexRcReadingPositions: [] }, ''))
    await page.reload()
    await check()
    await page.waitForFunction(() => history.state?.codexRcOpenSession?.account)
    added = true
    versions.east.epoch = 'upgrade-reading'
    await page.reload()
    await check()
    assert.equal(older, 1)
    limited = true
    await page.reload()
    await page.getByText('新增回复', { exact: true }).waitFor()
    assert.equal(older, 2)
    limited = false
    await page.reload()
    await check()
    await page.getByRole('button', { name: '跳到最新消息' }).click()
    await page.reload()
    await page.getByText('新增回复', { exact: true }).waitFor()
    assert.equal(older, 3)
    assert.equal(writes.length, 2)
    assert.equal(writes[0].item, 'reply')
    assert.equal(writes[1], null)
    added = false
    await page.reload()
    await page.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 600)
    await pane.evaluate((el) => {
      el.dispatchEvent(new WheelEvent('wheel', { deltaY: -100 }))
      el.scrollTop = 420
      el.dispatchEvent(new Event('scroll'))
    })
    await page.waitForFunction(() => history.state?.codexRcReadingPositions?.length)
    await page.getByLabel('会话消息输入').fill('合成消息')
    const clear = page.waitForRequest(
      (r) => r.method() === 'PATCH' && r.url().includes('/reading?') && r.postDataJSON().mark === null,
    )
    await page.getByRole('button', { name: '发送', exact: true }).click()
    await clear
    added = true
    await page.reload()
    await page.getByText('新增回复', { exact: true }).waitFor()
    assert.equal(older, 3)
  })
})

test('chat: native reconnect progress follows the current turn without resending', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, controls, a, commandWrites } = ctx
    ctx.updateAttention(false, undefined, false)
    a.status = 'active'
    a.activeTurnId = 'turn'
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.locator('.transcript .message').first().waitFor()
    const working = page.locator('.working')
    await working.getByText(/Codex 正在处理/).waitFor()
    const frame = (retryProgress, reset = false) =>
      sendLiveFrame(controls, reset, [{ id: 'turn', status: 'inProgress', retryProgress, items: [] }])
    frame('1/5', true)
    await working.getByText('Reconnecting… 1/5', { exact: true }).waitFor()
    frame('2/5')
    await working.getByText('Reconnecting… 2/5', { exact: true }).waitFor()
    frame('')
    await working.getByText('Reconnecting…', { exact: true }).waitFor()
    frame(null)
    await working.getByText(/Codex 正在处理/).waitFor()
    assert.equal(await page.locator('.turn-failure').count(), 0)
    assert.equal(commandWrites.length, 0)
  }))

test('session touch: swipe from avatar scrolls, hold text to reorder', async (t) => {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow } = ctx
      if (page.context().browser().browserType().name() !== 'chromium') return t.skip('Chromium CDP')
      page.setDefaultTimeout(5000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const client = await page.context().newCDPSession(page)
      const touch = (type, x, y) =>
        client.send('Input.dispatchTouchEvent', { type, touchPoints: x ? [{ x, y }] : [] })
      const source = sessionRow('项目 A')
      await source.waitFor()
      const avatar = source.locator('.avatar')
      const list = page.getByRole('complementary', { name: '会话列表' })
      const scroll = await avatar.evaluateHandle((el) => {
        while (el && !/auto|scroll/.test(getComputedStyle(el).overflowY)) el = el.parentElement
        el.style.maxHeight = '125px'
        return el
      })
      await avatar.scrollIntoViewIfNeeded()
      const pos = await avatar.boundingBox()
      const top = await scroll.evaluate((el) => el.scrollTop)
      await touch('touchStart', pos.x + 10, pos.y + 20)
      await touch('touchMove', pos.x + 10, pos.y - 25)
      await touch('touchMove', pos.x + 10, pos.y - 55)
      await touch('touchEnd')
      await page.waitForFunction(([el, y]) => el.scrollTop > y, [scroll, top])
      await list.waitFor()
      assert.equal(await page.locator('.session-dragging').count(), 0)
      const drawer = page.getByRole('dialog', { name: '导航侧栏' })
      const middle = await scroll.evaluate((el) => el.getBoundingClientRect().top + 60)
      await touch('touchStart', 75, middle)
      await touch('touchMove', 140, middle)
      await touch('touchMove', 230, middle)
      await touch('touchEnd')
      await drawer.waitFor()
      await page.locator('.rail-scrim').click({ position: { x: 345, y: 220 } })
      await drawer.waitFor({ state: 'hidden' })
      assert.ok((await scroll.evaluate((el) => el.scrollTop)) > 0)
      await scroll.evaluate((el) => {
        el.style.maxHeight = ''
        el.scrollTop = 0
      })
      const text = await source.locator('.thread-text').boundingBox()
      const dest = await sessionRow('辅助项目').boundingBox()
      await touch('touchStart', text.x + 15, text.y + 10)
      await page.locator('.session-dragging').waitFor()
      const preview = page.locator('.drag-preview')
      const start = await preview.boundingBox()
      const y = dest.y + dest.height - 10
      await touch('touchMove', text.x + 23, y)
      await page.waitForFunction(
        ([x, y]) => {
          const box = document.querySelector('.drag-preview').getBoundingClientRect()
          return Math.abs(box.x - x) < 2 && Math.abs(box.y - y) < 2
        },
        [start.x + 8, start.y + y - text.y - 10],
      )
      assert.ok((await page.locator('[data-drag-slot]').boundingBox()).y > start.y)
      await page.waitForFunction(
        (top) =>
          [...document.querySelectorAll('.thread-entry')]
            .find((el) => el.textContent.includes('辅助项目'))
            .getBoundingClientRect().top <
          top - 10,
        dest.y,
      )
      await touch('touchEnd')
      await page.waitForFunction(
        () => document.querySelector('select[aria-label="会话排序"]').value === 'manual',
      )
      await list.waitFor()
      await source.locator('.thread-row').tap()
      await page.getByLabel('会话消息输入', { exact: true }).waitFor()
    },
    { hasTouch: true, viewport: { width: 390, height: 740 } },
  )
})

test('session slots: neighbours move successively on drag and reversal', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, b, created, deviceFilter } = ctx
    page.setDefaultTimeout(5000)
    ctx.updateAttention(false, undefined, false)
    for (let i = 1; i <= 3; i++)
      created.push({ target: 'west', thread: { ...b, id: 'drag-' + i, title: '排序 ' + i } })
    await loginWorkspace(ctx, { expectedRows: 6 })
    await deviceFilter.selectOption('west')
    const rows = page.locator('.thread-list .thread-entry')
    await rows.nth(3).waitFor()
    const boxes = await rows.evaluateAll((nodes) =>
      nodes.slice(0, 4).map((n) => n.getBoundingClientRect().toJSON()),
    )
    const ids = await rows.evaluateAll((nodes) => nodes.slice(0, 4).map((n) => n.dataset.threadId))
    const x = boxes[0].x + 75
    await page.mouse.move(x, boxes[0].y + 20)
    await page.mouse.down()
    for (const to of [1, 2, 1, 0, 1, 2]) {
      await page.mouse.move(x, boxes[to].y + 18, { steps: 4 })
      await page.locator('[data-drag-slot]').waitFor()
      await page.evaluate(() =>
        Promise.all(
          document
            .querySelector('.sorting-rows')
            .getAnimations({ subtree: true })
            .filter((a) => a.effect.getTiming().duration === 190)
            .map((a) => a.finished),
        ),
      )
      const order = await rows.evaluateAll((nodes) =>
        nodes
          .slice(0, 4)
          .sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top)
          .map((n) => n.dataset.threadId),
      )
      const expected = ids.slice()
      expected.splice(to, 0, expected.shift())
      assert.deepEqual(order, expected)
    }
    const gate = Promise.withResolvers()
    await page.route('**/targets/west/preferences', async (route) => {
      if (route.request().method() === 'PATCH') await gate.promise
      await route.fallback()
    })
    await page.route('**/targets/west/threads/*/transcript?*', (route) => {
      const threadId = new URL(route.request().url()).pathname.split('/')[6]
      return route.fulfill({
        json: {
          targetId: 'west',
          epoch: ctx.versions.west.epoch,
          threadId,
          nextCursor: null,
          turns: [
            {
              id: 'turn',
              status: 'completed',
              items: [{ id: 'reply', type: 'agentMessage', text: '正文 ' + threadId }],
            },
          ],
        },
      })
    })
    const titles = await rows.locator('.session-title-text').allTextContents()
    const verify = async (i) => {
      const row = rows.nth(i)
      const id = await row.getAttribute('data-thread-id')
      await row.locator('.thread-row').click()
      await page.getByRole('heading', { name: titles[ids.indexOf(id)], exact: true }).waitFor()
      await page.getByText('正文 ' + id, { exact: true }).waitFor()
      assert.equal(await page.locator('.transcript .message.agent').count(), 1)
    }
    try {
      await page.mouse.up()
      assert.equal(await rows.nth(2).getAttribute('data-thread-id'), ids[0])
      await verify(2)
      await verify(0)
    } finally {
      gate.resolve()
    }
    await page.waitForFunction(() => document.querySelector('.thread-row.row-reorderable'))
    await verify(1)
    await verify(2)
  })
})

test('chat: first execution panel follows a snapshot arriving before the lazy component', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, controls, a } = ctx
    ctx.updateAttention(false, undefined, false)
    a.status = 'active'
    a.activeTurnId = 'turn'
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.locator('.transcript .message').first().waitFor()
    const gate = Promise.withResolvers()
    await page.route('**/TurnActivity-*.js', async (route) => {
      await gate.promise
      await route.continue()
    })
    const output = Array.from({ length: 60 }, (_, i) => '合成执行输出 ' + i).join('\n')
    try {
      await page.getByRole('switch', { name: '实时执行记录' }).click()
      for (let i = 0; !controls.liveSelection?.activity && i < 60; i++) await page.waitForTimeout(50)
      assert.ok(controls.liveSelection?.activity)
      sendLiveFrame(
        controls,
        true,
        [
          {
            id: 'turn',
            status: 'inProgress',
            items: [{ id: 'first-stream', type: 'agentMessage', status: 'inProgress', text: '首帧已到达' }],
          },
        ],
        {
          turnId: 'turn',
          items: [
            { id: 'live-command', type: 'commandExecution', text: '合成命令', status: 'inProgress', output },
          ],
        },
      )
      await page.getByText('首帧已到达', { exact: true }).waitFor({ timeout: 5000 })
    } finally {
      gate.resolve()
    }
    const panel = page.locator('.activity-scroll')
    await panel.getByText(/合成执行输出 59/).waitFor({ timeout: 5000 })
    await panel.getByText('完整合成输出', { exact: true }).waitFor({ timeout: 5000 })
    const remaining = await panel.evaluate((el) => el.scrollHeight - el.clientHeight - el.scrollTop)
    assert.ok(remaining <= 2, 'distance from newest output: ' + remaining)
  })
})

test('session slots: dragging across another device keeps its slot and opens the correct shared ID', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, b } = ctx
    page.setDefaultTimeout(5000)
    ctx.updateAttention(false, undefined, false)
    b.lastInputAt = 20
    await loginWorkspace(ctx)
    const row = (name) => sessionRow(name).locator('.thread-row')
    const center = async (name) => {
      const box = await row(name).boundingBox()
      return [box.x + 60, box.y + box.height / 2]
    }
    const start = await center('项目 A')
    const middle = await center('项目 B')
    const end = await center('辅助项目')
    assert.ok(start[1] < middle[1] && middle[1] < end[1])
    await page.mouse.move(...start)
    await page.mouse.down()
    await page.mouse.move(...end, { steps: 8 })
    await page.evaluate(() =>
      Promise.all(
        document
          .querySelector('.sorting-rows')
          .getAnimations({ subtree: true })
          .filter((a) => a.effect.getTiming().duration === 190)
          .map((a) => a.finished),
      ),
    )
    assert.deepEqual(await center('项目 B'), middle)
    await page.mouse.up()
    assert.deepEqual(await center('项目 B'), middle)
    for (const name of ['项目 B', '项目 A']) {
      await row(name).click()
      await page.getByRole('heading', { name, exact: true }).waitFor()
      await page.getByText(name + ' 最近消息', { exact: true }).waitFor()
    }
  })
})
