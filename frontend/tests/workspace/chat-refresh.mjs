import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { loggedIn } from './logged-in.mjs'
import { assertLiveMarkdown } from '../live-transcript.mjs'
import { assertStreamingChart, assertHistoryCharts, assertChartCancellation } from './flowcharts.mjs'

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

test('chat: batched visibility changes keep the visible history block and diagram rendered', () =>
  loggedIn(async ({ page, sessionRow, updateAttention, commandWrites }) => {
    updateAttention(false)
    await page.evaluate(() => {
      // A layout change followed by a scroll can queue opposite records together.
      // Keep the final, native geometry for every block, including offscreen ones.
      window.IntersectionObserver = class extends IntersectionObserver {
        constructor(notify, options) {
          super((entries, observer) => {
            const entry = entries.at(-1)
            if (entry?.target.matches('.turn, .code-block')) {
              entry.target.dataset.batched = String(entry.isIntersecting)
              return notify(
                [{ target: entry.target, isIntersecting: !entry.isIntersecting }, entry],
                observer,
              )
            }
            notify(entries, observer)
          }, options)
        }
      }
    })
    const items = Array.from({ length: 120 }, (_, i) => ({
      type: 'agentMessage',
      id: 'older-' + i,
      text: '较早的消息 ' + i,
    }))
    await page.route('**/targets/east/threads/shared/transcript?*', (route) =>
      route.fulfill({
        json: {
          targetId: 'east',
          threadId: 'shared',
          epoch: 'east-epoch',
          nextCursor: null,
          turns: [
            { id: 'history', status: 'completed', items },
            {
              id: 'diagram',
              status: 'completed',
              items: [
                { id: 'flow', type: 'agentMessage', text: '~~~flowchart LR\nA[开始] --> B[完成]\n~~~' },
              ],
            },
            {
              id: 'latest',
              status: 'completed',
              items: [{ id: 'end', type: 'agentMessage', text: '最新消息' }],
            },
          ],
        },
      }),
    )
    await sessionRow('项目 A').click()
    await page.locator('.turn-placeholder[data-batched="false"]').first().waitFor({ state: 'attached' })
    const diagram = page.locator('.turn[data-batched="true"] .code-block[data-batched="true"]')
    const graph = diagram.getByRole('img', { name: 'Mermaid 流程图' })
    await graph.waitFor({ timeout: 7000 })
    assert.match(await graph.textContent(), /完成/)
    assert.equal(commandWrites.length, 0)
  }))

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

async function checkNoticeTheme(notice, inline) {
  assert.ok(
    await notice.evaluate((el, inline) => {
      const sample = document.createElement('span')
      sample.style.backgroundColor = inline ? 'var(--surface-soft)' : 'var(--floating-bg)'
      sample.style.color = inline ? 'var(--accent)' : 'var(--text)'
      el.append(sample)
      const style = getComputedStyle(el)
      const expected = getComputedStyle(sample)
      const matches = style.backgroundColor === expected.backgroundColor && style.color === expected.color
      sample.remove()
      return matches && style.pointerEvents === 'none' && el.getAttribute('role') === 'status'
    }, inline),
  )
}

test('chat: mobile list keeps update status inside the header and preserves it across layouts', async () => {
  let held = false
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, controls } = ctx
      page.setDefaultTimeout(6000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await page.emulateMedia({ reducedMotion: 'reduce' })
      const filters = page.locator('.session-filters')
      const before = await filters.boundingBox()
      held = controls.interruptRead = true
      controls.eventSocket.send(JSON.stringify({ type: 'service.updating', schemaVersion: 2 }))
      const inline = page.locator('.list-header .service-notice')
      await inline.waitFor()
      const original = await inline.elementHandle()
      assert.deepEqual(await filters.boundingBox(), before)
      for (const [width, height, theme] of [
        [375, 812, 'light'],
        [320, 568, 'dark'],
        [844, 390, 'light'],
      ]) {
        await page.setViewportSize({ width, height })
        await page.evaluate((theme) => (document.documentElement.dataset.theme = theme), theme)
        await page.waitForFunction((w) => document.querySelector('.list-header')?.offsetWidth === w, width)
        await checkNoticeTheme(inline, true)
        assert.ok(
          await inline.evaluate((el) => {
            const r = el.getBoundingClientRect()
            const box = (selector) => document.querySelector(selector).getBoundingClientRect()
            return (
              r.left >= box('.list-heading h2').right &&
              r.right <= box('.list-header .header-actions').left &&
              r.bottom <= box('.session-filters').top &&
              r.height <= 40 &&
              el.scrollWidth <= el.clientWidth &&
              getComputedStyle(el, '::before').animationName === 'none'
            )
          }),
        )
      }
      await page.setViewportSize({ width: 1280, height: 800 })
      const floating = page.locator('.workspace > .service-notice')
      await floating.waitFor()
      await checkNoticeTheme(floating, false)
      await page.setViewportSize({ width: 375, height: 812 })
      await inline.waitFor()
      assert.ok(await original.evaluate((node) => node === document.querySelector('.service-notice')))
      assert.equal(await page.locator('.service-notice').count(), 1)
      assert.deepEqual(ctx.commandWrites, [])
    },
    { holdVersions: () => held, hasTouch: true, viewport: { width: 375, height: 812 } },
  )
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
      await checkNoticeTheme(notice, false)
      const box = await notice.boundingBox()
      assert.ok(box.width < 300 && box.height >= 32 && box.height <= 44)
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
