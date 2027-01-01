import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { loggedIn } from './logged-in.mjs'
import { sendLiveFrame } from '../live-transcript.mjs'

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

test('INT-060: disconnect cancels the quota read but keeps its first 30 s window', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, controls, commandWrites } = ctx
    page.setDefaultTimeout(9000)
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    const start = Date.now()
    await page.clock.setFixedTime(start)
    await page.evaluate(() => {
      const original = window.fetch
      window.fetch = (url, options) => {
        if (typeof url === 'string' && url.endsWith('/targets/east/limits'))
          window.quotaSignal ??= options.signal
        return original(url, options)
      }
    })
    const path = '**/targets/east/limits'
    const held = Promise.withResolvers()
    let calls = 0
    await page.route(path, async (route) => {
      if (++calls === 1) await held.promise
      await route.fallback()
    })
    try {
      await Promise.all([page.waitForRequest(path), sessionRow('项目 A').locator('.thread-row').click()])
      const input = page.getByLabel('会话消息输入')
      await input.fill('独立草稿')
      await controls.eventSocket.close({ code: 1001 })
      await page.waitForFunction(() => window.quotaSignal?.aborted)
      held.resolve()
      await page.clock.setFixedTime(start + 29_999)
      const east = sessionRow('项目 A').locator('.thread-row')
      const west = sessionRow('项目 B').locator('.thread-row')
      const other = page.getByRole('button', { name: /额度 30% · 60%/ })
      const quota = page.getByRole('button', { name: /额度 75% · 60%/ })
      await west.click()
      await other.waitFor()
      await east.click()
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
      assert.equal(calls, 1)
      assert.equal(await quota.count(), 0)
      assert.equal(await input.inputValue(), '独立草稿')
      await west.click()
      await other.waitFor()
      await page.clock.setFixedTime(start + 30_000)
      const resumed = page.waitForResponse(path)
      await east.click()
      assert.ok((await resumed).ok())
      await quota.waitFor()
      assert.equal(await input.inputValue(), '独立草稿')
      assert.equal(calls, 2)
      assert.deepEqual(commandWrites, [])
    } finally {
      held.resolve()
    }
  }))

for (const status of [401, 403, 409, 503]) {
  test('INT-100: open quota details receive ' + status + ' during a refresh', () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, sessionRow, controls, commandWrites, api } = ctx
      page.setDefaultTimeout(9000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const start = Date.now()
      await page.clock.setFixedTime(start)
      const east = sessionRow('项目 A').locator('.thread-row')
      const quota = page.getByRole('button', { name: /额度 75% · 60%/ })
      const dialog = page.getByRole('dialog', { name: '账户额度', exact: true })
      await east.click()
      await quota.waitFor()
      await sessionRow('项目 B').locator('.thread-row').click()
      await page.getByRole('button', { name: /额度 30% · 60%/ }).waitFor()

      const path = api + '/targets/east/limits'
      const refresh = Promise.withResolvers()
      const verify = Promise.withResolvers()
      let identities = 0
      let calls = 0
      await page.route('**' + path, async (route) => {
        calls++
        await refresh.promise
        if (status === 401) {
          controls.expireOnRead = path
          return route.fallback()
        }
        const code = status === 409 ? 'STALE_SCOPE' : status === 503 ? 'TARGET_READ_UNAVAILABLE' : 'FORBIDDEN'
        await route.fulfill({ status, json: { code, detail: '不可用' } })
      })
      await page.route('**/auth/session', async (route) => {
        identities++
        await verify.promise
        await route.fallback()
      })
      try {
        await page.clock.setFixedTime(start + 30_000)
        await Promise.all([page.waitForRequest('**' + path), east.click()])
        await quota.click()
        await dialog.getByText('合成额度', { exact: true }).waitFor()
        const response = page.waitForResponse('**' + path)
        const verifying = status === 401 ? page.waitForRequest('**/auth/session') : null
        refresh.resolve()
        assert.equal((await response).status(), status)
        if (status === 401) {
          await verifying
          await dialog.waitFor({ state: 'detached' })
          await page.evaluate(() => window.dispatchEvent(new Event('codex-rc:auth-expired')))
          assert.equal(await quota.count(), 0)
          assert.equal(await page.getByLabel('用户名', { exact: true }).count(), 0)
          verify.resolve()
          await page.getByLabel('用户名', { exact: true }).waitFor()
          assert.equal(identities, 1)
        } else if (status === 403) {
          await dialog.getByText(/账户额度不可用/).waitFor()
          assert.equal(await dialog.getByRole('progressbar').count(), 0)
          assert.equal(await quota.count(), 0)
        } else {
          await dialog.getByText(/暂时无法更新/).waitFor()
          assert.equal(await dialog.getByRole('progressbar').count(), 2)
        }
        if (status !== 401) assert.equal(identities, 0)
        assert.equal(calls, 1)
        assert.deepEqual(commandWrites, [])
      } finally {
        refresh.resolve()
        verify.resolve()
      }
    }),
  )
}
