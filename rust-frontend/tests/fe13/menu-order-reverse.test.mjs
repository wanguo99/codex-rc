import assert from 'node:assert/strict'
import test from 'node:test'
import { allSessionActions, commonSessionActions, openSessionMenu } from '../session-inspection.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const keys = (el) =>
  el.locator('[data-action]').evaluateAll((items) => items.map((item) => item.dataset.action))
const full = [
  'pin',
  'rename',
  'mute',
  'copyId',
  'search',
  'details',
  'plan',
  'goal',
  'children',
  'copyResume',
  'unarchive',
  'delete',
]
test('F21-087 entire reverse order persists without altering shortcuts or muted sessions', async () => {
  const favorites = ['goal', 'plan', 'mute']
  const muted = [{ target: 'west', threadId: 'shared' }]
  const personal = {
    revision: 2,
    settings: { sessionMenuActions: [...favorites], mutedSessions: structuredClone(muted) },
  }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow } = ctx
      page.setDefaultTimeout(8000)
      ctx.updateAttention(false, undefined, false)
      const writes = []
      page.on('request', (req) => {
        if (req.method() === 'PUT' && req.url().endsWith('/appearance')) writes.push(req.postDataJSON())
      })
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').click()
      const menu = await openSessionMenu(page)
      assert.deepEqual(await keys(commonSessionActions(menu)), favorites)
      await menu.getByRole('button', { name: '排序全部操作' }).click()
      const editor = menu.locator('.session-menu-editor')
      await editor.waitFor()
      assert.deepEqual(await keys(editor), full)
      for (const [i, id] of full.entries()) {
        const grip = editor.locator('[data-action="' + id + '"] [aria-keyshortcuts="ArrowUp ArrowDown"]')
        for (let n = 0; n < full.length - i - 1; n++) await grip.press('ArrowDown')
      }
      const reverse = full.toReversed()
      assert.deepEqual(await keys(editor), reverse)
      assert.deepEqual(writes, [])
      await editor.getByRole('button', { name: '保存', exact: true }).click()
      await editor.waitFor({ state: 'hidden' })
      assert.equal(writes.length, 1)
      assert.equal(writes[0].revision, 2)
      assert.deepEqual(writes[0].settings.sessionMenuOrder, reverse)
      assert.deepEqual(writes[0].settings.sessionMenuActions, favorites)
      assert.deepEqual(writes[0].settings.mutedSessions, muted)
      assert.deepEqual(personal, { revision: 3, settings: writes[0].settings })
      await page.reload()
      await page.getByRole('heading', { name: '项目 A', exact: true }).waitFor()
      const again = await openSessionMenu(page)
      assert.deepEqual(await keys(commonSessionActions(again)), favorites)
      assert.deepEqual(
        await keys(await allSessionActions(again)),
        reverse.filter((key) => key !== 'unarchive'),
      )
      assert.equal(writes.length, 1)
      assert.deepEqual(ctx.commandWrites, [])
      assert.deepEqual(ctx.lifecycleWrites, [])
    },
    { personal, hasTouch: true, viewport: { width: 390, height: 844 } },
  )
})
