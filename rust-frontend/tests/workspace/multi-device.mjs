import assert from 'node:assert/strict'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

export async function assertDelayedConfirmation() {
  await withWorkspaceFixture(
    async (desktop) => {
      await withWorkspaceFixture(
        async (phone) => {
          const clients = [desktop, phone]
          const key = 'same-request'
          const approval = {
            key,
            method: 'item/commandExecution/requestApproval',
            title: '合成审批',
            command: 'echo fixture',
            reason: '',
            submitted: false,
            options: ['accept', 'decline'],
          }
          const trace = []
          const origin = performance.now()
          for (const [i, ctx] of clients.entries()) {
            const { page, controls } = ctx
            page.setDefaultTimeout(8000)
            controls.windowFixtures = { east: [], west: [approval] }
            page.on('response', (response) => {
              const path = new URL(response.url()).pathname
              const label = path.endsWith('/interactions')
                ? 'detail'
                : path.endsWith('/threads')
                  ? 'catalog'
                  : path.endsWith('/responses')
                    ? 'receipt'
                    : path.endsWith('/pending')
                      ? 'index'
                      : null
              if (label) trace.push([i, label, Math.round(performance.now() - origin)])
            })
          }
          await Promise.all(clients.map((ctx) => loginWorkspace(ctx)))
          const { page } = desktop
          await desktop.sessionRow('项目 A').click()
          const editor = page.getByLabel('会话消息输入')
          await editor.fill('合成草稿')
          const banner = page.locator('.interaction-banner-summary')
          await banner.getByRole('button', { name: /展开待处理交互/ }).click()
          await page.locator('.request-card').waitFor()
          const pending = Promise.withResolvers(),
            release = Promise.withResolvers()
          const writes = []
          await phone.page.route('**/targets/west/threads/shared/interactions/*/responses', async (route) => {
            const body = route.request().postDataJSON()
            writes.push(body)
            pending.resolve()
            await release.promise
            await route.fulfill({
              json: {
                targetId: 'west',
                threadId: 'shared',
                epoch: 'west-epoch',
                operationId: body.operationId,
                action: 'interaction',
                state: 'confirmed',
                reviewed: false,
              },
            })
          })
          const mobile = phone.page.getByRole('button', { name: '同意本次', exact: true })
          await Promise.all([phone.page.waitForRequest('**/responses'), mobile.click()])
          await pending.promise
          assert.equal(writes.length, 1)
          assert.equal(writes[0].choice, 'accept')
          assert.equal(await page.locator('.request-card').count(), 1)
          await editor.focus()
          await page.locator('.request-card').waitFor({ state: 'detached' })
          await banner.getByText(/项目 B/).waitFor()
          // The desktop should not need the slower full catalogue to update badges.
          const resumeCatalog = Promise.withResolvers()
          await page.route(
            (url) => /\/(active-)?threads$/.test(url.pathname),
            async (route) => {
              await resumeCatalog.promise
              await route.fallback()
            },
          )
          desktop.controls.windowFixtures.east = [{ ...approval, key: 'another', title: '其他待办' }]
          Object.assign(desktop.a, {
            pendingKeys: ['another'],
            pendingCount: 1,
            needsAttention: true,
            blockingAttention: true,
          })
          desktop.versions.east.revision++
          desktop.publish()
          await page.locator('.interaction-stack-preview').waitFor()
          const checkDraft = async () => {
            assert.equal(await editor.inputValue(), '合成草稿')
            assert.ok(await editor.evaluate((el) => el === document.activeElement))
          }
          await checkDraft()
          trace.push(['native', 'resolved', Math.round(performance.now() - origin)])
          const start = performance.now()
          const receipt = phone.page.waitForResponse('**/responses')
          for (const ctx of clients) {
            ctx.controls.windowFixtures.west = []
            ctx.updateAttention(false)
          }
          release.resolve()
          await page.locator('.interaction-stack-preview').waitFor({ state: 'detached' })
          await banner.getByText(/项目 A/).waitFor()
          const cardMs = Math.round(performance.now() - start)
          await desktop.sessionRow('项目 A').locator('.red-dot.big').waitFor()
          assert.equal(await desktop.sessionRow('项目 B').locator('.red-dot.big').count(), 0)
          resumeCatalog.resolve()
          const elapsed = Math.round(performance.now() - start)
          await receipt
          await checkDraft()
          assert.equal(writes.length, 1)
          assert.equal(desktop.windowWrites.length, 0)
          console.log('MD0', { cardMs, listMs: elapsed }, JSON.stringify(trace))
        },
        { deviceId: 'fixture-mobile', hasTouch: true, viewport: { width: 390, height: 812 } },
      )
    },
    { deviceId: 'fixture-desktop' },
  )
}

export async function assertIndependentReadRetry() {
  await withWorkspaceFixture(
    async (desktop) => {
      await withWorkspaceFixture(
        async (phone) => {
          const clients = [desktop, phone]
          for (const ctx of clients) {
            ctx.page.setDefaultTimeout(8000)
            ctx.updateAttention(false, undefined, false)
          }
          await Promise.all(clients.map((ctx) => loginWorkspace(ctx)))
          const times = []
          await phone.page.evaluate(() => {
            const original = window.fetch.bind(window)
            window.mobileClock = { reads: 0 }
            window.fetch = (path, init) => {
              if (!String(path).includes('/older-id/message-time')) return original(path, init)
              const probe = window.mobileClock
              probe.reads++
              probe.signal = init.signal
              return new Promise((resolve) => {
                probe.release = () =>
                  resolve(
                    Response.json({
                      targetId: 'west',
                      threadId: 'older-id',
                      epoch: 'west-epoch',
                      lastMessageAt: 123,
                    }),
                  )
              })
            }
          })
          await desktop.page.route('**/threads/older-id/message-time?*', (route) => {
            times.push(performance.now())
            if (times.length > 1) return route.fallback()
            return route.fulfill({ status: 429, headers: { 'retry-after': '1' }, json: { code: 'HTTP_429' } })
          })
          const throttled = desktop.page.waitForResponse(
            (response) => response.url().includes('/older-id/message-time') && response.status() === 429,
          )
          for (const ctx of [phone, desktop]) {
            await ctx.page.getByLabel('会话排序', { exact: true }).selectOption('message-recent')
            await ctx.page.getByRole('button', { name: /加载更多会话/ }).click()
            await ctx.sessionRow('历史项目').waitFor()
            if (ctx === phone) await ctx.page.waitForFunction(() => !!window.mobileClock.signal)
          }
          await throttled
          await phone.deviceFilter.selectOption('east')
          await phone.page.waitForFunction(() => window.mobileClock.signal.aborted)
          await phone.page.evaluate(() => window.mobileClock.release())
          const clock = desktop.sessionRow('历史项目').locator('.time time')
          await clock.waitFor()
          assert.equal(await clock.getAttribute('datetime'), new Date(1700000000 * 1000).toISOString())
          assert.equal(times.length, 2)
          assert.ok(times[1] - times[0] >= 950)
          assert.equal(await phone.page.evaluate(() => window.mobileClock.reads), 1)
          assert.equal(await phone.sessionRow('历史项目').count(), 0)
          for (const ctx of clients)
            assert.equal(
              ctx.lifecycleWrites.length + ctx.commandWrites.length + ctx.interactionWrites.length,
              0,
            )
        },
        { deviceId: 'fixture-mobile', hasTouch: true, viewport: { width: 390, height: 812 } },
      )
    },
    { deviceId: 'fixture-desktop', viewport: { width: 1280, height: 800 } },
  )
}

export async function assertForegroundScopeChange(width, change) {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow, publish, versions } = ctx
      page.setDefaultTimeout(7000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').click()
      const original = page.getByText('项目 A 最近消息', { exact: true })
      await original.waitFor()
      const editor = page.getByLabel('会话消息输入')
      await editor.fill('仅属于旧设备的草稿')
      await page.evaluate(() => {
        const fetch = window.fetch.bind(window)
        window.fetch = (path, init) => {
          if (window.oldSignal || !String(path).includes('/east/threads/shared/transcript?'))
            return fetch(path, init)
          window.oldSignal = init.signal
          return new Promise((resolve) => {
            window.finishOldRead = () =>
              resolve(
                Response.json({
                  targetId: 'east',
                  threadId: 'shared',
                  epoch: 'east-epoch',
                  turns: [
                    {
                      id: 'late',
                      status: 'completed',
                      items: [{ id: 'late', type: 'agentMessage', text: '撤权后迟到的正文' }],
                    },
                  ],
                }),
              )
          })
        }
      })
      // A catalog revision alone no longer fetches the selected transcript.
      // Start a genuine, cancellable read before the foreground authority change.
      await page.getByRole('button', { name: '加载更早消息', exact: true }).click()
      await page.waitForFunction(() => !!window.oldSignal)
      const visible = (value) =>
        page.evaluate((state) => {
          Object.defineProperty(document, 'visibilityState', { value: state, configurable: true })
          document.dispatchEvent(new Event('visibilitychange'))
        }, value)
      await visible('hidden')
      if (change === 'revocation') {
        const index = ctx.targets.findIndex((target) => target.id === 'east')
        assert.notEqual(index, -1)
        ctx.targets.splice(index, 1)
        // A stale target list must not be needed to clear a rejected scope.
        const catalog = Promise.withResolvers()
        await page.route('**/targets', async (route) => {
          await catalog.promise
          await route.fallback()
        })
        await page.route('**/targets/east/pending', (route) =>
          route.fulfill({ status: 403, json: { code: 'HTTP_403', detail: 'fixture' } }),
        )
        const denied = page.waitForResponse(
          (response) => response.url().endsWith('/targets/east/pending') && response.status() === 403,
        )
        try {
          await visible('visible')
          await denied
          await original.waitFor({ state: 'detached', timeout: 1500 })
        } finally {
          catalog.resolve()
        }
      } else {
        // A replacement binding must not be treated as a same-account upgrade
        // (which may legitimately restore the chat before switching rows).
        ctx.targets.find((target) => target.id === 'east').configRevision++
        versions.east.epoch = 'replacement-connection'
        versions.east.revision++
        await visible('visible')
        publish()
      }
      await original.waitFor({ state: 'detached' })
      await page.waitForFunction(() => window.oldSignal.aborted)
      await sessionRow('项目 B').click()
      await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
      await page.evaluate(() => window.finishOldRead())
      await page.evaluate(
        () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
      )
      assert.equal(await page.getByText('撤权后迟到的正文').count(), 0)
      assert.equal(await original.count(), 0)
      assert.equal(await editor.inputValue(), '')
      assert.equal(ctx.lifecycleWrites.length + ctx.commandWrites.length + ctx.interactionWrites.length, 0)
    },
    { viewport: { width, height: 800 } },
  )
}
