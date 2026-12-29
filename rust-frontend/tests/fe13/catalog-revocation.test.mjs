import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const target = '/api/v2/targets/east/'
const transcript = target + 'threads/shared/transcript'
const denied = { code: 'HTTP_404', detail: '合成的授权变化' }

// A session 404 can be delivered before the parallel active, history or
// pending read. Block later directory refreshes so a retry cannot mask stale UI.
async function race(ctx, endpoint, status) {
  const { page, sessionRow, versions } = ctx
  page.setDefaultTimeout(6500)
  const errors = []
  page.on('pageerror', (e) => errors.push(e.name))
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  const row = sessionRow('项目 A')
  const sibling = sessionRow('辅助项目')
  const peer = sessionRow('项目 B')
  const open = (entry) => entry.locator('.thread-row').click()
  const editor = page.getByLabel('会话消息输入', { exact: true })
  await open(sibling)
  await page.locator('.attach-button:enabled').waitFor()
  await editor.fill('同目标另一会话的草稿')
  await page.evaluate(
    ({ url, transcript, status, denied }) => {
      const send = window.fetch.bind(window)
      const gate = (window.catalogRace = { held: false, returned: false, blocked: 0, details: 0 })
      const resume = new Promise((resolve) => (gate.release = resolve))
      const deferred = new Promise((resolve) => (gate.unblock = resolve))
      const later = new Promise((resolve) => (gate.finish = resolve))
      window.fetch = async (input, init) => {
        const { pathname } = new URL(input, location.href)
        if (pathname === transcript) {
          gate.details++
          return Response.json(denied, { status: 404 })
        }
        if (gate.held && pathname === '/api/v2/targets') {
          gate.blocked++
          await deferred
        }
        if (gate.returned && /^\/api\/v2\/targets\/east\/(active-threads|threads)$/.test(pathname))
          await later
        if (pathname !== url || gate.held) return send(input, init)
        gate.held = true
        const res =
          status === 200
            ? await send(input, init)
            : Response.json({ ...denied, code: 'HTTP_' + status }, { status })
        const result = await res.json()
        gate.ready = true
        await resume
        gate.aborted = init.signal.aborted
        gate.returned = true
        return Response.json(result, { status })
      }
    },
    { url: target + endpoint, transcript, status, denied },
  )
  try {
    // Request a full refresh with the east epoch unchanged.
    versions.west.epoch += '-next'
    ctx.publish()
    await page.waitForFunction(() => window.catalogRace.ready)
    // Rotating west retires its old row. Verify the replacement is present
    // before refusing east, so that absence cannot precede the tested event.
    const key = JSON.stringify(['west', versions.west.epoch, 'shared'])
    await peer.and(page.locator(`[data-session-key='${key}']`)).waitFor()
    await open(row)
    await row.waitFor({ state: 'detached' })
    assert.equal(await sibling.count(), 1)
    assert.equal(await peer.count(), 1)
    assert.equal(await page.evaluate(() => history.state?.codexRcOpenSession?.threadId === 'shared'), false)
    await page.evaluate(() => window.catalogRace.release())
    await page.waitForFunction(() => window.catalogRace.returned && window.catalogRace.blocked > 0)
    const { details, aborted } = await page.evaluate(() => window.catalogRace)
    assert.equal(details, 1)
    assert.equal(aborted, false, 'the target check must still receive its reply')
    if (status !== 200) await sibling.waitFor({ state: 'detached' })
    else {
      assert.equal(await row.count(), 0)
      // The editor needs its own fresh target binding. Keep only the next
      // directory pages on hold while verifying the independent draft.
      await page.evaluate(() => window.catalogRace.unblock())
      await open(sibling)
      await page.waitForFunction(
        () => document.querySelector('[aria-label="会话消息输入"]')?.value === '同目标另一会话的草稿',
      )
    }
    assert.equal(await row.count(), 0)
    assert.equal(await sibling.count(), Number(status === 200))
    assert.equal(await peer.count(), 1)
    assert.deepEqual(
      [ctx.commandWrites, ctx.interactionWrites, ctx.lifecycleWrites, errors],
      [[], [], [], []],
    )
  } finally {
    await page.evaluate(() => {
      window.catalogRace.release()
      window.catalogRace.unblock()
      window.catalogRace.finish()
    })
  }
}

for (const [key, endpoint, status] of [
  ['W08-033', 'active-threads', 403],
  ['W08-034', 'threads', 404],
  ['W08-035', 'pending', 404],
]) {
  for (const result of [status, 200])
    test('FE13.14 ' + key + ' W18-712 session refusal precedes ' + endpoint + ' ' + result, () =>
      withWorkspaceFixture((ctx) => race(ctx, endpoint, result)),
    )
}
