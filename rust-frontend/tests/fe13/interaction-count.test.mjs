import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

// Python clears the signature. Also exercise a synthetic signed copy, which
// must not be confused with a new question while it is marked submitted.
for (const version of [null, 'b'.repeat(64)]) {
  test(
    'W18-625/629/643 submitted detail before count-only index · ' + (version ? 'signed' : 'unsigned'),
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { page, controls, sessionRow, commandRecords, versions } = ctx
        page.setDefaultTimeout(12000)
        const key = 'same-request'
        const details = '/west/threads/shared/interactions'
        const request = {
          key,
          method: 'item/commandExecution/requestApproval',
          title: '合成审批',
          reason: '模拟交互',
          submitted: false,
          options: ['accept', 'decline'],
          command: 'echo fixture',
          cwd: '/fixture/project',
          contextIncomplete: false,
          contextVersion: 'a'.repeat(64),
        }
        controls.windowFixtures = { east: [], west: [request] }
        await loginWorkspace(ctx)
        const badge = sessionRow('项目 B').locator('.red-dot.big')
        await badge.waitFor()
        const dock = page.locator('.interaction-dock')
        const decline = dock.getByRole('button', { name: '拒绝', exact: true })
        await decline.waitFor()
        const writes = []
        const release = Promise.withResolvers()
        const post = '**' + details + '/' + key + '/responses'
        const index = '**/west/pending'
        let completed = false
        await page.route(index, async (route) => {
          if (!writes.length || completed) return route.fallback()
          const { epoch, revision } = versions.west
          await release.promise
          await route.fulfill({
            json: {
              targetId: 'west',
              epoch,
              revision,
              complete: true,
              items: [
                {
                  threadId: 'shared',
                  title: '项目 B',
                  pendingKeys: [],
                  pendingCount: 1,
                  pendingUncertain: false,
                  blockingAttention: true,
                  attached: true,
                },
              ],
            },
          })
        })
        await page.route(post, async (route) => {
          const body = route.request().postDataJSON()
          writes.push(body)
          controls.windowFixtures.west = [{ ...request, submitted: true, contextVersion: version }]
          const receipt = {
            targetId: 'west',
            threadId: 'shared',
            operationId: body.operationId,
            action: 'interaction',
            state: 'awaiting_confirmation',
            reviewed: false,
            updatedAt: 1,
          }
          commandRecords.push(receipt)
          await route.fulfill({ json: receipt })
        })
        await page.evaluate(() => {
          const trace = []
          const observer = new MutationObserver(() => {
            const state = document.querySelector('.interaction-dock') ? 'present' : 'hidden'
            if (trace.at(-1) !== state) trace.push(state)
          })
          observer.observe(document.body, { childList: true, subtree: true })
          window.stopDockTrace = () => {
            observer.disconnect()
            return trace
          }
        })
        const countOnly = () =>
          page.waitForResponse(async (response) => {
            if (!response.url().endsWith('/west/pending') || !response.ok()) return false
            const { items } = await response.json()
            return items[0]?.pendingKeys.length === 0 && items[0].pendingCount === 1
          })
        const submitted = () =>
          page.waitForResponse(
            async (r) => r.url().endsWith(details) && r.ok() && (await r.json()).pending[0]?.submitted,
          )
        try {
          const [observed] = await Promise.all([
            submitted(),
            page.waitForResponse(post),
            page.waitForRequest((r) => writes.length > 0 && r.url().endsWith('/west/pending')),
            decline.click(),
          ])
          const [item] = (await observed.json()).pending
          assert.equal(item.key, key)
          assert.equal(item.contextVersion, version)
          assert.equal(item.submitted, true)
          await dock.waitFor({ state: 'detached' })
          assert.ok(await badge.isVisible())
          const first = countOnly()
          release.resolve()
          await first
          const again = countOnly()
          ctx.updateAttention(true, key)
          await again
          await page.evaluate(
            () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
          )
          const trace = await page.evaluate(() => window.stopDockTrace())
          const at = trace.indexOf('hidden')
          assert.notEqual(at, -1)
          assert.deepEqual(trace.slice(at), ['hidden'])
          assert.equal(await dock.count(), 0)
          assert.ok(await badge.isVisible())
          await Promise.all([
            submitted(),
            page.getByRole('button', { name: '快捷处理 项目 B', exact: true }).click(),
          ])
          await dock.locator('.interaction-submit-status').filter({ hasText: '已提交，等待确认' }).waitFor()
          assert.ok(await decline.isDisabled())
          assert.ok(await badge.isVisible())
          completed = true
          commandRecords.at(-1).state = 'confirmed'
          controls.windowFixtures.west = []
          ctx.updateAttention(false)
          await badge.waitFor({ state: 'detached' })
          await dock.waitFor({ state: 'detached' })
          assert.equal(writes.length, 1)
          assert.equal(writes[0].choice, 'decline')
        } finally {
          release.resolve()
        }
      }),
  )
}
