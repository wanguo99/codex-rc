// W08-032. Switching a verified account to temporary preferences retires
// even an open menu with identical target, epoch and session identifiers.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'
import { sessionActionList } from '../../frontend/tests/session-inspection.mjs'

const notice = '会话偏好仅在本次连接中保留。'
const preferences = '**/targets/east/preferences'

test('retire a menu opened before a temporary account replaces a verified account', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, menu, openFullManagement, versions, preferenceWrites, commandWrites } = ctx
    page.setDefaultTimeout(8000)
    ctx.updateAttention(false, undefined, false)
    const loaded = page.waitForResponse(preferences)
    await loginWorkspace(ctx)
    assert.equal((await (await loaded).json()).scope, ctx.preferences.east.scope)
    const gate = Promise.withResolvers()
    await page.route(preferences, async (route) => {
      await gate.promise
      return route.fallback()
    })
    const changed = page.waitForRequest(preferences)
    const result = page.waitForResponse(preferences)
    ctx.preferences.east = { ...ctx.preferences.east, scope: null, writable: false }
    versions.east.preferencesRevision = 1
    ctx.publish()
    try {
      await changed
      await openFullManagement('项目 A', 'east')
      await menu.waitFor()
      assert.equal(await menu.getByText(notice, { exact: true }).count(), 0)
    } finally {
      gate.resolve()
    }
    assert.equal((await (await result).json()).scope, null)
    await menu.waitFor({ state: 'detached' })
    await ctx.sessionRow('项目 A').waitFor()
    await openFullManagement('项目 A', 'east')
    await menu.getByText(notice, { exact: true }).waitFor()
    await sessionActionList(menu).getByRole('button', { name: '置顶会话', exact: true }).waitFor()
    assert.equal(preferenceWrites.length, 0)
    assert.equal(commandWrites.length, 0)
  }))
