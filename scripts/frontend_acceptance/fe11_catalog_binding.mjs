// Keep the target, epoch and raw IDs constant. Only H045 or H073 changes.
// A retained history page cannot authorize its own reuse on the new binding.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

async function verify(ctx, change) {
  const { page, versions, targets, preferences, controls, a, b, sessionRow } = ctx
  page.setDefaultTimeout(8000)
  ctx.updateAttention(false, undefined, false)
  await page.clock.install()
  await loginWorkspace(ctx)
  const load = page.getByRole('button', { name: /加载更多会话/ })
  const alert = page.getByRole('alert').filter({ hasText: 'west · 历史目录暂不可用' })
  const old = sessionRow('历史项目')
  const fresh = sessionRow('换绑后历史项目')
  const west = targets.find((value) => value.id === 'west')
  const epoch = versions.west.epoch
  const bound = () =>
    page.waitForFunction(
      ({ account, revision, epoch }) => {
        const row = history.state?.codexRcOpenSession
        return (
          row?.target === 'west' &&
          row.account === account &&
          row.revision === revision &&
          row.epoch === epoch
        )
      },
      { account: preferences.west.scope, revision: west.configRevision, epoch },
    )
  const continuations = []
  let switched = false
  await page.route('**/targets/west/threads?*cursor=*', async (route) => {
    const url = new URL(route.request().url())
    continuations.push([route.request().method(), url.searchParams.get('cursor')])
    if (!switched) return route.fallback()
    return route.fulfill({
      json: {
        targetId: 'west',
        epoch,
        loadedIds: [],
        loadedComplete: true,
        nextCursor: null,
        threads: [{ ...b, id: 'older-id', title: '换绑后历史项目', status: 'notLoaded', attached: false }],
      },
    })
  })
  await sessionRow(b.title).locator('.thread-row').click()
  await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
  await bound()
  // Let opening the chat finish its own refresh before we request page two.
  // No clock time elapses between the click and replacing the binding.
  await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 1000)
  await load.click()
  await old.waitFor()
  assert.deepEqual(continuations, [['GET', 'older']])
  const same = change === 'unchanged'
  if (change === 'configuration') west.configRevision++
  if (change === 'account') {
    preferences.west.scope = 'e'.repeat(64)
    versions.west.preferencesRevision = 1
  }
  switched = !same
  controls.westUnavailable = true
  versions.west.revision++
  b.title = '当前活跃项目'
  const failed = page.waitForResponse(
    (res) => res.url().includes('/targets/west/threads?') && res.status() === 503,
  )
  ctx.publish()
  await page.clock.runFor(7200)
  await failed
  await bound()
  await sessionRow(b.title).waitFor()
  await alert.waitFor()
  await page.clock.runFor(500)
  assert.equal(await old.count(), Number(same))
  assert.equal(await fresh.count(), 0)
  assert.equal(await sessionRow(a.title).count(), 1)
  assert.equal(await load.count(), 0)
  assert.deepEqual(continuations, [['GET', 'older']])

  controls.westUnavailable = false
  versions.west.revision++
  const ready = page.waitForResponse((res) => res.url().includes('/targets/west/threads?') && res.ok())
  ctx.publish()
  await page.clock.runFor(7200)
  await ready
  await alert.waitFor({ state: 'detached' })
  await page.clock.runFor(500)
  if (!same) {
    await load.waitFor()
    assert.deepEqual(continuations, [['GET', 'older']])
    assert.equal(await old.count(), 0)
    assert.equal(await fresh.count(), 0)
    await load.click()
    await fresh.waitFor()
  } else {
    await old.waitFor()
  }
  assert.deepEqual(continuations, [
    ['GET', 'older'],
    ['GET', 'older'],
  ])
  assert.equal(await old.count(), Number(same))
  assert.equal(await fresh.count(), Number(!same))
  assert.equal(await load.count(), 0)
  assert.deepEqual(
    [ctx.commandWrites, ctx.interactionWrites, ctx.windowWrites, ctx.lifecycleWrites],
    [[], [], [], []],
  )
}
for (const change of ['account', 'configuration', 'unchanged']) {
  test('W08-015/032/069 native history and completed depth after H080 fails · ' + change, () =>
    withWorkspaceFixture((ctx) => verify(ctx, change)),
  )
}
