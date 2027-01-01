import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

for (const inline of [false, true]) {
  test(
    'W18-619/625/643 a verified detail outside the pending keys cannot enable a reply · ' +
      (inline ? 'inline' : 'dock'),
    () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page, sessionRow, versions } = ctx
          page.setDefaultTimeout(11000)
          const writes = []
          page.on('request', (request) => {
            if (request.url().endsWith('/responses')) writes.push(request.method())
          })
          const index = '**/west/pending'
          const hold = async (route) => {
            const { epoch, revision } = versions.west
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
                    pendingKeys: ['sibling'],
                    pendingCount: 1,
                    pendingUncertain: false,
                    blockingAttention: true,
                    attached: true,
                  },
                ],
              },
            })
          }
          await page.route(index, hold)
          await loginWorkspace(ctx)
          const badge = sessionRow('项目 B').locator('.red-dot.big')
          await badge.waitFor()
          if (inline) await sessionRow('项目 B').locator('.thread-row').click()
          const panel = page.locator(
            inline ? '.reader-inline-interaction .request-card' : '.interaction-dock',
          )
          const decline = panel.getByRole('button', { name: '拒绝', exact: true })
          await decline.waitFor()
          assert.ok(await decline.isDisabled())
          await page.unroute(index, hold)
          const next = page.waitForResponse(
            async (response) =>
              response.url().endsWith('/west/pending') &&
              response.ok() &&
              (await response.json()).items[0]?.pendingKeys.includes('same-request'),
          )
          ctx.updateAttention(true)
          await next
          await decline.and(page.locator(':enabled')).waitFor()
          assert.ok(await badge.isVisible())
          assert.deepEqual(writes, [])
        },
        inline ? { personal: { revision: 1, settings: { autoInteractionPopup: false } } } : {},
      ),
  )
}
