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

test('W02-028 confirmed foreground identity survives History throttling on the same device', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.getByLabel('会话消息输入', { exact: true }).fill('返回前保留草稿')
    const read = page.waitForResponse('**/api/v2/auth/session')
    await page.evaluate(() => {
      const visible = (state) => {
        Object.defineProperty(document, 'visibilityState', { value: state, configurable: true })
        document.dispatchEvent(new Event('visibilitychange'))
      }
      visible('hidden')
      const original = history.replaceState
      window.restoreHistory = () => {
        history.replaceState = original
      }
      history.replaceState = () => {
        throw new DOMException('throttled', 'SecurityError')
      }
      visible('visible')
    })
    try {
      const response = await read
      assert.equal(response.status(), 200)
      const confirmed = await response.json()
      assert.equal(confirmed.authenticated, true)
      assert.equal(await page.evaluate(() => history.state?.rcDevice), confirmed.deviceId)
      await page.waitForFunction(() => !document.querySelector('#app').inert, undefined, { timeout: 3000 })
      assert.equal(await page.getByRole('button', { name: '重新连接', exact: true }).count(), 0)
      assert.equal(await page.getByLabel('会话消息输入', { exact: true }).inputValue(), '返回前保留草稿')
    } finally {
      await page.evaluate(() => window.restoreHistory())
    }
  }))
