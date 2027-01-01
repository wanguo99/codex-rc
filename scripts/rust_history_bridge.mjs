// P2-10 F16-056. Empty recovery then a disjoint nonempty tail. The stock
// frontend may bridge once. Exercise the optional second read separately.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../frontend/tests/workspace/login.mjs'

const row = (n, text = '消息 ' + n) => ({
  id: 'turn-' + n,
  status: n === 4 ? 'inProgress' : 'completed',
  items: [{ type: 'agentMessage', id: 'item-' + n, text }],
})

async function overBudget(pane, reset, reads, paint) {
  // Build a continuous tail with no HTTP page that can safely be evicted.
  // Each pair fits the normal live window. No oversized fixture response.
  const filler = '读'.repeat(29000)
  let previous = row(1)
  for (let seq = 4; seq <= 52; seq++) {
    const next = {
      id: 'full-' + seq,
      status: 'completed',
      items: [{ id: 'text-' + seq, type: 'userMessage', text: filler }],
    }
    assert.ok(Buffer.byteLength(JSON.stringify([previous, next])) <= 208 * 1024)
    reset(seq, 'window', [previous, next])
    previous = next
  }
  assert.ok(49 * Buffer.byteLength(filler) > 4 * 1024 * 1024)
  const limited = pane.getByText('历史较长，已暂停自动加载。', { exact: true })
  await limited.waitFor()
  reset(53, 'gap', [row(4)])
  await pane.getByText('消息 4', { exact: true }).waitFor()
  reset(54, 'reattach', [row(4, '超出预算后继续')])
  await pane.getByText('超出预算后继续', { exact: true }).waitFor()
  await paint()
  await limited.waitFor()
  assert.deepEqual(reads, [null])
}

for (const scenario of [
  'first request unavailable',
  'second request throttled',
  'no prefetch permission',
  'history budget exceeded',
  'healed before becoming visible',
]) {
  const firstFails = scenario === 'first request unavailable'
  const hinted = scenario !== 'no prefetch permission'
  test('empty reattach defers bridging until a message · ' + scenario, async (t) => {
    await withWorkspaceFixture(
      async (ctx) => {
        const { controls, page, sessionRow, versions } = ctx
        page.setDefaultTimeout(7000)
        ctx.updateAttention(false, undefined, false)
        const reads = []
        const endpoint = '**/targets/east/threads/shared/transcript?*'
        const paint = () =>
          page.evaluate(
            () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
          )
        let manual = false
        await page.route(endpoint, (route) => {
          const cursor = new URL(route.request().url()).searchParams.get('cursor')
          reads.push(cursor)
          if (firstFails && !manual && reads.length > 1)
            return route.fulfill({
              status: 503,
              json: { detail: '合成读取失败', code: 'TARGET_READ_UNAVAILABLE' },
            })
          if (cursor && !manual)
            return route.fulfill({
              status: 429,
              headers: { 'Retry-After': '1' },
              json: { detail: '合成限流', code: 'HTTP_429' },
            })
          const initial = reads.length === 1
          return route.fulfill({
            json: {
              targetId: 'east',
              threadId: 'shared',
              epoch: versions.east.epoch,
              turns: initial ? [row(1)] : cursor ? [row(1), row(2)] : [row(4)],
              nextCursor: initial || cursor ? null : 'middle',
              prefetchOlder: hinted && !initial && !cursor,
            },
          })
        })
        await loginWorkspace(ctx)
        await t.waitFor(() => assert.ok(controls.eventSocket))
        const send = (obj) => controls.eventSocket.send(JSON.stringify({ schemaVersion: 2, ...obj }))
        send({ type: 'targets.changed', targets: versions, transcriptRecoveryV1: true })
        await sessionRow('项目 A').locator('.thread-row').click()
        const pane = page.locator('.transcript')
        await pane.getByText('消息 1', { exact: true }).waitFor()
        await controls.waitForLiveSelection('east', 'shared')
        const { scope, subscription, transcriptRecoveryV1 } = controls.liveSelection
        assert.equal(transcriptRecoveryV1, true)
        const reset = (seq, resetReason, turns) =>
          send({
            type: 'transcript.live',
            subscription,
            targetId: scope.target,
            epoch: scope.epoch,
            threadId: scope.threadId,
            streamId: 'b'.repeat(32),
            reset: true,
            seq,
            resetReason,
            turns,
          })
        reset(1, 'initial', [row(1)])
        reset(2, 'reattach', [])
        await paint()
        assert.deepEqual(reads, [null])
        if (scenario === 'history budget exceeded') {
          reset(3, 'reattach', [row(1)])
          await overBudget(pane, reset, reads, paint)
          assert.equal(
            ctx.commandWrites.length + ctx.lifecycleWrites.length + ctx.interactionWrites.length,
            0,
          )
          return
        }
        if (scenario === 'healed before becoming visible') {
          const visibility = (state) =>
            page.evaluate((state) => {
              Object.defineProperty(document, 'visibilityState', { value: state, configurable: true })
              document.dispatchEvent(new Event('visibilitychange'))
            }, state)
          await visibility('hidden')
          reset(3, 'gap', [row(4)])
          await pane.getByText('消息 4', { exact: true }).waitFor()
          await paint()
          assert.deepEqual(reads, [null])
          // On foreground verification the old bridge key no longer exists.
          // The stock page merge prioritizes text already displayed if
          // two boundary items disagree. The decoder must still use the
          // new live baseline for the next delta.
          const gap = pane.getByRole('button', { name: /加载中间记录/ })
          await gap.waitFor()
          reset(4, 'reattach', [row(1), row(4, '已衔接')])
          await gap.waitFor({ state: 'detached' })
          const patch = row(4)
          delete patch.items[0].text
          patch.items[0].delta = '后继续'
          send({
            type: 'transcript.live',
            subscription,
            targetId: scope.target,
            epoch: scope.epoch,
            threadId: scope.threadId,
            streamId: 'b'.repeat(32),
            reset: false,
            seq: 5,
            baseSeq: 4,
            turns: [patch],
          })
          await pane.getByText('已衔接后继续', { exact: true }).waitFor()
          const checked = page.waitForResponse('**/targets/east/pending')
          await visibility('visible')
          await checked
          await paint()
          assert.deepEqual(reads, [null])
          assert.equal(await gap.count(), 0)
          assert.equal(
            ctx.commandWrites.length + ctx.lifecycleWrites.length + ctx.interactionWrites.length,
            0,
          )
          return
        }
        const response = page.waitForResponse(endpoint)
        reset(3, 'window', [row(4)])
        await response
        await pane.getByText('消息 4', { exact: true }).waitFor()
        const retry = page.getByRole('button', { name: '重试读取' })
        const gap = pane.getByRole('button', { name: /加载中间记录/ })
        const pending = hinted ? retry : gap
        await pending.waitFor()
        reset(4, 'window', [row(4, '消息 4 继续')])
        await pane.getByText('消息 4 继续', { exact: true }).waitFor()
        // A new recovery signal cannot start a second automatic bridge
        // for a gap already awaiting a manual continuation or a retry.
        reset(5, 'reattach', [row(4, '消息 4 重连后继续')])
        await pane.getByText('消息 4 重连后继续', { exact: true }).waitFor()
        // Wait beyond Retry-After so a hidden adapter retry is observable.
        if (hinted) await page.waitForTimeout(1250)
        else await paint()
        const expected = hinted && !firstFails ? [null, null, 'middle'] : [null, null]
        assert.deepEqual(reads, expected)
        manual = true
        await pending.click()
        await pane.getByText('消息 2', { exact: true }).waitFor()
        await gap.waitFor({ state: 'detached' })
        await pane.getByText('消息 4 重连后继续', { exact: true }).waitFor()
        assert.equal(await pane.getByText('消息 1', { exact: true }).count(), 1)
        assert.deepEqual(reads, [...expected, ...(firstFails ? [null] : []), 'middle'])
        assert.equal(ctx.commandWrites.length + ctx.lifecycleWrites.length + ctx.interactionWrites.length, 0)
      },
      { holdVersions: () => true },
    )
  })
}
