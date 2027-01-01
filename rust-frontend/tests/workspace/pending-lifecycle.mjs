import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const shared = 'same-request'
function question(target) {
  return {
    key: shared,
    method: 'agentMessage/asyncQuestion',
    title: 'Codex 提问',
    questions: [{ id: 'q', header: '确认', question: '待处理 ' + target, isOther: true, options: [] }],
    blocking: false,
    submitted: false,
    reason: '',
    options: [],
  }
}

test('W18-660/668/680 opening a chat and hiding a card do not acknowledge it; complete indices settle by target', () =>
  withWorkspaceFixture(async (ctx) => {
    const {
      page,
      a,
      b,
      controls,
      sessionRow,
      versions,
      publish,
      windowWrites,
      interactionWrites,
      commandWrites,
      lifecycleWrites,
    } = ctx
    page.setDefaultTimeout(12000)
    assert.equal(a.id, b.id)
    const dot = (title) => sessionRow(title).locator('.red-dot.big')
    const quick = (title) => page.getByRole('button', { name: '快捷处理 ' + title, exact: true })
    const stack = page.locator('.interaction-window-stack')
    const bump = (target) => {
      versions[target].revision++
      publish()
    }
    const advance = async (target) => {
      const revision = versions[target].revision + 1
      const result = page.waitForResponse(
        async (response) =>
          response.url().endsWith('/api/v2/targets/' + target + '/pending') &&
          (await response.json()).revision === revision,
      )
      bump(target)
      const snapshot = await (await result).json()
      return snapshot
    }
    controls.windowFixtures = { east: [question('甲')], west: [question('乙')] }
    for (const row of [a, b])
      Object.assign(row, {
        needsAttention: true,
        pendingCount: 1,
        pendingKeys: [shared],
        blockingAttention: false,
      })
    // Start with authoritative catalog rows. An incomplete index must fall back to that known snapshot.
    await loginWorkspace(ctx)
    await dot('项目 A').waitFor()
    await dot('项目 B').waitFor()
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.locator('.chat-heading').getByText('项目 A', { exact: true }).waitFor()
    assert.ok(await dot('项目 A').isVisible())
    assert.ok(await dot('项目 B').isVisible())
    await quick('项目 B').click()
    await stack.getByText('待处理 乙', { exact: true }).first().waitFor()
    assert.ok(await page.locator('.chat-heading').getByText('项目 A', { exact: true }).isVisible())
    await stack.getByRole('button', { name: '收起异步提问', exact: true }).click()
    assert.ok(await dot('项目 B').isVisible())
    assert.ok(await quick('项目 B').isVisible())
    controls.incompletePending = true
    controls.windowFixtures.east = []
    const incomplete = await advance('east')
    assert.equal(incomplete.complete, false)
    assert.ok(await dot('项目 A').isVisible())
    // Leave stale keyed catalog rows in place. A complete index clears only
    // its own target's badge, without assuming that the other device agreed.
    controls.incompletePending = false
    const complete = await advance('east')
    assert.equal(complete.complete, true)
    assert.equal(complete.items.length, 0)
    await dot('项目 A').waitFor({ state: 'detached' })
    assert.equal(await quick('项目 A').count(), 0)
    assert.ok(await dot('项目 B').isVisible())
    assert.ok(await quick('项目 B').isVisible())
    controls.windowFixtures.west = []
    await advance('west')
    await dot('项目 B').waitFor({ state: 'detached' })
    assert.equal(await quick('项目 B').count(), 0)
    assert.deepEqual(windowWrites, [])
    assert.deepEqual(interactionWrites, [])
    assert.deepEqual(commandWrites, [])
    assert.deepEqual(lifecycleWrites, [])
  }))
