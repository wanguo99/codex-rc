import assert from 'node:assert/strict'
import test from 'node:test'
import { once } from 'node:events'
import { tagClickReads } from './action-reads.mjs'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { onNextMessagePreflight } from './message-preflight.mjs'

async function select(ctx, name) {
  await ctx.showSessionList()
  await ctx.sessionRow(name).locator('.thread-row').click()
  await ctx.page.locator('.chat-heading').getByText(name, { exact: true }).waitFor()
}

for (const width of [390, 1280])
  test('W17-010–012: pending, muted and nonblocking input hints at ' + width, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, controls, menu, commandWrites } = ctx
        page.setDefaultTimeout(8000)
        ctx.updateAttention(false, undefined, false)
        controls.controlStatusOverride = {
          canSend: false,
          needsAttention: true,
          blockingAttention: width === 390 ? undefined : true,
        }
        await loginWorkspace(ctx)
        await select(ctx, '项目 A')
        const input = page.getByPlaceholder('等待交互后发送 · Shift+Enter 换行')
        await input.fill('稍后再发送')
        await input.press('Enter')
        assert.equal(await page.locator('button.send').isDisabled(), true)
        await page.getByRole('button', { name: '当前会话更多操作', exact: true }).click()
        await menu.getByRole('button', { name: '会话勿扰', exact: true }).click()
        await page.getByPlaceholder('暂不可发送 · Shift+Enter 换行').waitFor()
        await menu.getByLabel('关闭会话管理').click()
        assert.deepEqual(commandWrites, [])
        controls.controlStatusOverride = { canSend: true, needsAttention: true, blockingAttention: false }
        await select(ctx, '辅助项目')
        await page.getByPlaceholder('Enter 发送 · Shift+Enter 换行').fill('非阻塞待办')
        await page.locator('button.send:enabled').waitFor()
        assert.deepEqual(commandWrites, [])
      },
      { viewport: { width, height: 820 }, hasTouch: width === 390, holdVersions: () => true },
    ),
  )

test('W17-052,083–084,117: reopening the same row never releases a delayed send', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, commandWrites } = ctx
      page.setDefaultTimeout(8000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await select(ctx, '项目 A')
      const release = Promise.withResolvers()
      await onNextMessagePreflight(page, async (route) => {
        await page.evaluate(() => (window.deliveryPreflight = true))
        await release.promise
        await route.fallback()
      })
      try {
        await page.getByLabel('会话消息输入').fill('切换前的输入')
        await page.locator('button.send:enabled').click()
        await page.waitForFunction(() => window.deliveryPreflight)
        await select(ctx, '辅助项目')
        assert.equal(await page.getByText('切换前的输入', { exact: true }).count(), 0)
        await select(ctx, '项目 A')
      } finally {
        release.resolve()
      }
      await page.getByRole('button', { name: '发送失败', exact: true }).waitFor()
      assert.equal(await page.getByText('切换前的输入', { exact: true }).count(), 1)
      assert.deepEqual(commandWrites, [])
    },
    { holdVersions: () => true },
  ))

// Finish an unrelated read of the same URL after the next observer starts.
// This response must never stand in for the control of the next revision.
async function earlierControl(page, status) {
  const target = '/api/v2/targets/east/threads/shared/control'
  const match = '**' + target
  const gate = Promise.withResolvers()
  const caught = new EventTarget()
  const old = (req) => req.url().endsWith(target) && req.headers()['x-fixture-prior'] === 'yes'
  async function delay(route) {
    if (!old(route.request())) return route.fallback()
    caught.dispatchEvent(new Event('captured'))
    await gate.promise
    return route.fulfill({ status, json: { detail: 'earlier' } })
  }
  await page.route(match, delay)
  await Promise.all([
    once(caught, 'captured', { signal: AbortSignal.timeout(8000) }),
    page.evaluate((url) => {
      window.priorControl = fetch(url, { headers: { 'x-fixture-prior': 'yes' } }).then((r) => r.status)
    }, target),
  ])
  return async () => {
    gate.resolve()
    assert.equal(await page.evaluate(() => window.priorControl), status)
    await page.unroute(match, delay)
  }
}

for (const [cause, overlap] of [['detached'], [403], [404], [403, true], [404, true]]) {
  test(`W17-086 local previews require a verified control even after first paint · ${cause}${overlap ? ' · stale replies' : ''}`, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, controls, versions } = ctx
        page.setDefaultTimeout(9000)
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        await select(ctx, '项目 A')
        const input = page.getByLabel('会话消息输入')
        const local = '合成未发消息'
        const rejected = page.getByRole('button', { name: '发送失败', exact: true })
        const text = page.locator('.transcript').getByText(local, { exact: true })
        const history = page.locator('.chat').getByText('项目 A 最近消息', { exact: true })
        controls.rejectNext = true
        await input.fill(local)
        await page.locator('button.send:enabled').click()
        await rejected.waitFor()
        await text.waitFor()
        await history.waitFor()
        await page.locator('.attach-button:enabled').waitFor()
        await input.fill('可恢复的合成草稿')
        const writes = ctx.commandWrites.length
        const control = '/targets/east/threads/shared/control'
        const path = '**' + control
        // An earlier read of the same URL can finish after the simulated
        // transition. Check the first fresh reply regardless of status.
        async function refresh(epoch, release) {
          const reads = new WeakSet()
          function started(request) {
            if (request.method() === 'GET' && request.url().endsWith(control)) reads.add(request)
          }
          page.on('request', started)
          try {
            async function publish() {
              if (release) await release()
              versions.west.epoch = epoch
              ctx.publish()
            }
            const [reply] = await Promise.all([
              page.waitForResponse((response) => reads.has(response.request())),
              publish(),
            ])
            return reply
          } finally {
            page.off('request', started)
          }
        }
        const oldSuccess = overlap && (await earlierControl(page, 200))
        if (cause === 'detached') controls.controlStatusOverride = { attached: false }
        else await page.route(path, (route) => route.fulfill({ status: cause, json: { detail: 'denied' } }))
        const check = refresh('west-two', oldSuccess)
        assert.equal((await check).status(), cause === 'detached' ? 200 : cause)
        await rejected.waitFor({ state: 'detached' })
        assert.equal(await text.count(), 0)
        assert.equal(await page.locator('button.send:enabled').count(), 0)
        assert.equal(await history.isVisible(), true)
        // Only the control became unavailable. A newly verified control may
        // restore the preview without sending the operation a second time.
        const oldDenial = overlap && (await earlierControl(page, cause))
        controls.controlStatusOverride = undefined
        if (cause !== 'detached') await page.unroute(path)
        const restored = refresh('west-three', oldDenial)
        assert.equal((await restored).status(), 200)
        await rejected.waitFor()
        await text.waitFor()
        assert.equal(await input.inputValue(), '可恢复的合成草稿')
        assert.equal(ctx.commandWrites.length, writes)
      },
      { personal: { revision: 1, settings: { autoInteractionPopup: false } } },
    ))
}

for (const removed of [false, true])
  test(
    'W17-122/125 directory refusal during retry retires this target before recheck · removed=' + removed,
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { page, targets, commandWrites, controls, sessionRow } = ctx
        page.setDefaultTimeout(8000)
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        await select(ctx, '项目 A')
        const input = page.getByLabel('会话消息输入')
        const rejected = page.getByRole('button', { name: '发送失败', exact: true })
        const history = page.getByText('项目 A 最近消息', { exact: true })
        const attachment = page.locator('.attach-button:enabled')
        const preview = page.locator('.transcript').getByText('授权失效前的消息', { exact: true })
        controls.rejectNext = true
        await input.fill('授权失效前的消息')
        await Promise.all([
          page.waitForResponse('**/targets/east/threads?*'),
          page.locator('button.send:enabled').click(),
        ])
        await rejected.waitFor()
        await attachment.waitFor()
        await input.fill('授权失效前的草稿')
        await rejected.click()
        const retry = page.getByRole('button', { name: '重新发送', exact: true })
        await retry.waitFor()
        const directory = '/api/v2/targets'
        const controlPath = directory + '/east/threads/shared/control'
        const tagged = await tagClickReads(retry, [directory, controlPath])
        const responseFor = (path) => (r) => new URL(r.url()).pathname === path && tagged(r.request())
        const later = Promise.withResolvers()
        let reads = 0
        // Only H045 rejects this binding. H086 and the WebSocket still name the
        // previous epoch. Hold all later reads until the revocation is visible.
        await page.route('**' + directory, async (route) => {
          // A refresh after the rejected send may still be in flight.
          if (!reads && !tagged(route.request())) return route.fallback()
          if (++reads === 1) {
            const items = targets.flatMap((target) =>
              target.id !== 'east' ? [target] : removed ? [] : [{ ...target, manageable: false }],
            )
            return route.fulfill({ json: { items } })
          }
          await later.promise
          await route.fallback()
        })
        try {
          const [directoryRead, control] = await Promise.all([
            page.waitForResponse(responseFor(directory)),
            page.waitForResponse(responseFor(controlPath)),
            retry.click(),
          ])
          assert.equal(directoryRead.status(), 200)
          assert.equal(control.status(), 200)
          for (const reply of [directoryRead, control])
            assert.equal(reply.request().headers()['x-rc-device'], 'fixture-device')
          await sessionRow('项目 A').waitFor({ state: 'detached' })
          assert.equal(await history.count(), 0)
          assert.equal(await preview.count(), 0)
          assert.equal(await page.locator('button.send:enabled').count(), 0)
          assert.equal(await retry.count(), 0)
          assert.equal(commandWrites.length, 1)
        } finally {
          later.resolve()
        }
        await select(ctx, '项目 A')
        await attachment.waitFor()
        await history.waitFor()
        assert.ok(reads >= 2)
        assert.equal(await input.inputValue(), '')
        assert.equal(await preview.count(), 0)
        assert.equal(await rejected.count(), 0)
        assert.equal(await page.getByRole('button', { name: '恢复上次草稿' }).count(), 0)
        assert.equal(commandWrites.length, 1)
      }),
  )
