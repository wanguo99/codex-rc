import assert from 'node:assert/strict'
import test from 'node:test'
import { setTimeout as delay } from 'node:timers/promises'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

for (const inline of [false, true]) {
  test(
    'F09-023/F15-005 W18-811/820/821 delayed index under continuous updates · ' +
      (inline ? 'inline' : 'dock'),
    async (t) => {
      const key = 'burst-approval'
      let stream = false,
        versions,
        lagging = 0
      await withWorkspaceFixture(
        async (ctx) => {
          const { page, sessionRow, reads, api, publish, updateAttention, interactionWrites } = ctx
          page.setDefaultTimeout(10000)
          versions = ctx.versions
          updateAttention(false, undefined, false)
          await loginWorkspace(ctx)
          await sessionRow(inline ? '项目 B' : '项目 A')
            .locator('.thread-row')
            .click()
          const draft = page.getByLabel('会话消息输入', { exact: true })
          await draft.fill('尚未发送')
          const approval = page.getByRole('button', { name: inline ? '允许本次' : '同意本次', exact: true })
          await approval.waitFor({ state: 'detached' })
          const offset = reads.length
          const start = performance.now()
          stream = true
          updateAttention(true, key)
          const visible = approval.waitFor({ timeout: 2500 }).then(
            async () => ({
              elapsed: Math.round(performance.now() - start),
              disabled: await approval.isDisabled(),
              focus: await draft.evaluate((element) => element === document.activeElement),
            }),
            (error) => {
              if (error.name === 'TimeoutError') return null
              throw error
            },
          )
          for (let i = 0; i < 32; i++) {
            versions.east.revision++
            versions.west.revision++
            publish()
            await delay(125)
          }
          const early = await visible
          assert.ok(lagging > 0)
          assert.ok(early, 'approval did not appear during the stream')
          assert.equal(early.disabled, true)
          assert.equal(early.focus, true)
          assert.ok(await approval.isDisabled())
          assert.ok(await draft.evaluate((element) => element === document.activeElement))
          assert.equal(await draft.inputValue(), '尚未发送')
          const burst = reads.slice(offset)
          const environments = burst.filter((p) => p === api + '/targets').length
          const pending = burst.filter((p) => p.endsWith('/pending')).length
          const details = burst.filter((p) => p.endsWith('/west/threads/shared/interactions')).length
          assert.ok(environments <= 6 && pending <= 20 && burst.length <= 40)
          assert.ok(details >= 1 && details <= 2)
          assert.equal(interactionWrites.length, 0)
          stream = false
          const caught = page.waitForResponse(
            async (response) =>
              response.url().endsWith('/west/pending') &&
              response.ok() &&
              (await response.json()).revision === versions.west.revision,
          )
          updateAttention(true, key)
          await caught
          await approval.and(page.locator(':enabled')).waitFor()
          assert.equal(await draft.inputValue(), '尚未发送')
          assert.ok(await draft.evaluate((element) => element === document.activeElement))
          assert.equal(interactionWrites.length, 0)
          updateAttention(false)
          await approval.waitFor({ state: 'detached' })
          assert.equal(interactionWrites.length, 0)
          t.diagnostic(
            JSON.stringify({ early, lagging, environments, pending, details, total: burst.length }),
          )
        },
        {
          ...(inline ? { personal: { revision: 1, settings: { autoInteractionPopup: false } } } : {}),
          async beforePendingResponse(json) {
            if (!stream || json.targetId !== 'west') return
            await delay(180)
            if (json.revision < versions.west.revision && json.items[0]?.pendingKeys.includes(key)) lagging++
          },
        },
      )
    },
  )
}
