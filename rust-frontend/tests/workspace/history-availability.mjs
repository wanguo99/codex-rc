import assert from 'node:assert/strict'
import test from 'node:test'
import { sendLiveFrame } from '../live-transcript.mjs'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const path = '**/targets/east/threads/shared/transcript*'
const trace = (i) => '00000000-0000-4000-8000-' + String(i).padStart(12, '0')
const reply = { id: 'realtime', type: 'agentMessage', text: '先到达的实时正文' }
const liveTurn = { id: 'recent', status: 'inProgress', items: [reply] }
const older = {
  id: 'earlier',
  status: 'completed',
  items: [{ ...reply, id: 'earlier', text: '更早的历史正文' }],
}
const recent = { ...liveTurn, items: [{ id: 'input', type: 'userMessage', text: '已保存的输入' }, reply] }
const waitWindow = 1800 // One ~1.5s recovery budget plus loopback and browser scheduling.

async function withFailure(status, run, returning = false, shortBusy = false) {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, controls, sessionRow } = ctx
      page.setDefaultTimeout(6000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      if (returning) {
        await sessionRow('项目 A').locator('.thread-row').click()
        await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
        await sessionRow('项目 B').locator('.thread-row').click()
        await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
      }
      const initial = Promise.withResolvers()
      const calls = []
      let failure = status
      const writes = []
      page.on('request', (r) => {
        if (
          r.method() !== 'GET' &&
          /\/(messages|interrupt|resume|responses)$/.test(new URL(r.url()).pathname)
        )
          writes.push(r.method())
      })
      await page.route(path, async (route) => {
        const cursor = new URL(route.request().url()).searchParams.get('cursor')
        const attempt = calls.push(cursor)
        const result = attempt === 1 ? status : failure
        if (attempt === 1) await initial.promise
        if (result)
          return route.fulfill({
            status: result,
            headers: shortBusy && result === 429 ? { 'Retry-After': '1' } : {},
            json: {
              code: result === 503 ? 'TARGET_READ_UNAVAILABLE' : 'HTTP_' + result,
              detail: '合成读取失败',
              requestId: trace(attempt),
            },
          })
        return route.fulfill({
          json: {
            targetId: 'east',
            threadId: 'shared',
            epoch: ctx.versions.east.epoch,
            turns: [cursor ? older : recent],
            nextCursor: cursor ? null : 'previous',
          },
        })
      })
      const pane = page.locator('.transcript')
      const live = pane.getByText(reply.text, { exact: true })
      const retry = pane.getByRole('button', { name: '重试读取', exact: true })
      const recovered = async () => {
        await pane.getByText(recent.items[0].text, { exact: true }).waitFor()
        await pane.getByRole('alert').waitFor({ state: 'detached' })
        assert.equal(await retry.count(), 0)
        assert.equal(await live.count(), 1)
        assert.equal(controls.liveSelection.scope.target, 'east')
        assert.equal(await page.evaluate(() => window.readInterrupted), false)
      }
      try {
        const sent = page.waitForRequest(path)
        await sessionRow('项目 A').locator('.thread-row').click()
        await sent
        await controls.waitForLiveSelection('east', 'shared')
        sendLiveFrame(controls, true, [liveTurn])
        await live.waitFor()
        // Observe from before the first HTTP failure through the success merge.
        await pane.evaluate((root, text) => {
          window.readInterrupted = false
          const watch = new MutationObserver(() => {
            if (!root.isConnected || !root.textContent.includes(text)) window.readInterrupted = true
          })
          watch.observe(document.querySelector('main.chat'), {
            childList: true,
            subtree: true,
            characterData: true,
          })
        }, reply.text)
        const release = async (next) => {
          failure = next
          const failed = page.waitForResponse(path)
          initial.resolve()
          assert.equal((await failed).status(), status)
        }
        await run({
          page,
          controls,
          sessionRow,
          calls,
          pane,
          retry,
          live,
          release,
          recovered,
          allow: () => {
            failure = 0
          },
        })
        assert.equal(writes.length, 0)
        assert.equal(ctx.commandWrites.length + ctx.lifecycleWrites.length + ctx.interactionWrites.length, 0)
      } finally {
        initial.resolve()
      }
    },
    { assets: process.env.CODEX_RC_HISTORY_ASSETS || undefined },
  )
}

test('history: one initial 503 recovers automatically without dropping live text or the older cursor', () =>
  withFailure(503, async ({ page, pane, calls, release, recovered }) => {
    await release(0)
    await pane.getByText(recent.items[0].text, { exact: true }).waitFor({ timeout: waitWindow })
    await recovered()
    assert.deepEqual(calls, [null, null])
    await pane.getByRole('button', { name: '加载更早消息' }).click()
    await pane.getByText(older.items[0].text, { exact: true }).waitFor()
    await page.waitForTimeout(waitWindow)
    assert.deepEqual(calls, [null, null, 'previous'])
    await recovered()
  }))

for (const status of [503, 429]) {
  test('history: bounded opening reads and explicit recovery after ' + status, () =>
    withFailure(status, async ({ page, pane, calls, retry, release, allow, recovered }) => {
      const attempts = status === 503 ? 2 : 1
      await release(status)
      const warning = pane.getByRole('alert')
      await warning.filter({ hasText: trace(attempts) }).waitFor({ timeout: waitWindow })
      await retry.waitFor()
      if (status === 503) {
        const details = warning.locator('details')
        await details.locator('summary').click()
        assert.ok((await details.innerText()).includes(trace(attempts)))
      }
      await page.waitForTimeout(waitWindow)
      assert.equal(calls.length, attempts)
      allow()
      await retry.click()
      await recovered()
      assert.equal(calls.length, attempts + 1)
    }),
  )
}

for (const [first, next] of [
  [429, 503],
  [503, 429],
]) {
  test('history: mixed ' + first + ' then ' + next + ' does not stack retries', () =>
    withFailure(
      first,
      async ({ page, pane, calls, retry, release, allow, recovered }) => {
        await release(next)
        await pane
          .getByRole('alert')
          .filter({ hasText: trace(2) })
          .waitFor({ timeout: 3000 })
        await page.waitForTimeout(waitWindow)
        assert.deepEqual(calls, [null, null])
        allow()
        await retry.click()
        await recovered()
        assert.equal(calls.length, 3)
      },
      false,
      true,
    ),
  )
}

test('history: switching targets with the same thread ID cancels pending recovery', () =>
  withFailure(503, async ({ page, controls, sessionRow, calls, live, release }) => {
    await release(0)
    await sessionRow('项目 B').locator('.thread-row').click()
    await controls.waitForLiveSelection('west', 'shared')
    const replacement = page.getByText('项目 B 最近消息', { exact: true })
    await replacement.waitFor()
    await page.waitForTimeout(waitWindow)
    assert.deepEqual(calls, [null])
    assert.equal(await live.count(), 0)
    assert.equal(await replacement.isVisible(), true)
    assert.equal(controls.liveSelection.scope.target, 'west')
  }))

test('history: reopening a previously loaded thread retries a transient failure once', () =>
  withFailure(
    503,
    async ({ pane, calls, release, recovered }) => {
      await release(0)
      await pane.getByText(recent.items[0].text, { exact: true }).waitFor({ timeout: waitWindow })
      await recovered()
      assert.deepEqual(calls, [null, null])
    },
    true,
  ))

test('history: permission denial during the one automatic retry clears the live view', () =>
  withFailure(
    503,
    async ({ page, calls, live, release }) => {
      await release(403)
      await live.waitFor({ state: 'detached', timeout: waitWindow })
      await page.getByText('你的远程工作台', { exact: true }).waitFor()
      await page.waitForTimeout(waitWindow)
      assert.deepEqual(calls, [null, null])
      assert.equal(await live.count(), 0)
    },
    true,
  ))

for (const failure of ['JSON 500', 'gateway HTML 502', '30s timeout']) {
  test('history: local recovery budget and manual retry after ' + failure, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, controls, sessionRow } = ctx
        page.setDefaultTimeout(6000)
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        const timeout = failure === '30s timeout'
        await page.evaluate(() => {
          window.historyDisconnects = 0
          window.addEventListener('codex-rc:read-connection-lost', () => window.historyDisconnects++)
        })
        const first = Promise.withResolvers()
        const calls = []
        let manual = false
        await page.route(path, async (route) => {
          const request = route.request()
          assert.equal(request.method(), 'GET')
          const count = calls.push(new URL(request.url()).searchParams.get('cursor'))
          if (count === 1) await first.promise
          if (count === 1 && timeout) return route.abort()
          if (manual)
            return route.fulfill({
              json: {
                targetId: 'east',
                threadId: 'shared',
                epoch: ctx.versions.east.epoch,
                turns: [recent],
                nextCursor: null,
              },
            })
          if (failure === 'JSON 500')
            return route.fulfill({
              status: 500,
              json: { code: 'HTTP_500', detail: '合成历史读取异常', requestId: trace(count) },
            })
          return route.fulfill({
            status: 502,
            contentType: 'text/html',
            body: '<html>synthetic gateway response</html>',
          })
        })
        try {
          const started = page.waitForRequest(path)
          await sessionRow('项目 A').locator('.thread-row').click()
          await started
          const checkAt = performance.now() + 25_500
          await controls.waitForLiveSelection('east', 'shared')
          sendLiveFrame(controls, true, [liveTurn])
          const pane = page.locator('.transcript')
          const live = pane.getByText(reply.text, { exact: true })
          const original = await live.elementHandle()
          const input = page.getByLabel('会话消息输入')
          const draft = '未发送的历史恢复草稿'
          await input.fill(draft)
          const retained = async () => {
            assert.ok(await original.evaluate((el) => el.isConnected))
            assert.equal(await live.count(), 1)
            assert.equal(await input.inputValue(), draft)
            assert.equal(controls.liveSelection.scope.target, 'east')
            assert.equal(await page.evaluate(() => window.historyDisconnects), 0)
          }
          const warning = pane.getByRole('alert')
          const retry = warning.getByRole('button', { name: '重试读取', exact: true })
          const second = page.waitForRequest(path, timeout ? { timeout: 40_000 } : {})
          if (timeout) {
            // Check between the 25s server and 30s client deadlines in real time.
            // Advancing the page clock also expires unrelated workspace reads.
            await page.waitForTimeout(Math.max(0, checkAt - performance.now()))
            assert.equal(await warning.count(), 0)
            assert.deepEqual(calls, [null])
          } else first.resolve()
          await second
          await retry.waitFor()
          await page.waitForTimeout(waitWindow)
          assert.deepEqual(calls, [null, null])
          await retained()
          if (failure === 'JSON 500') {
            const details = warning.locator('details')
            await details.locator('summary').click()
            assert.ok((await details.innerText()).includes(trace(2)))
          }
          assert.doesNotMatch(await warning.textContent(), /synthetic gateway response/)
          manual = true
          await retry.click()
          await pane.getByText(recent.items[0].text, { exact: true }).waitFor()
          await warning.waitFor({ state: 'detached' })
          await retained()
          assert.deepEqual(calls, [null, null, null])
          assert.equal(
            ctx.commandWrites.length + ctx.lifecycleWrites.length + ctx.interactionWrites.length,
            0,
          )
        } finally {
          first.resolve()
        }
      },
      { assets: process.env.CODEX_RC_HISTORY_ASSETS || undefined },
    ),
  )
}
