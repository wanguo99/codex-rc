import assert from 'node:assert/strict'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

export async function assertDelayedConfirmation() {
  await withWorkspaceFixture(
    async (desktop) => {
      await withWorkspaceFixture(
        async (phone) => {
          const clients = [desktop, phone]
          const key = 'same-request'
          const approval = {
            key,
            method: 'item/commandExecution/requestApproval',
            title: '合成审批',
            command: 'echo fixture',
            reason: '',
            submitted: false,
            options: ['accept', 'decline'],
          }
          const trace = []
          const origin = performance.now()
          for (const [i, ctx] of clients.entries()) {
            const { page, controls } = ctx
            page.setDefaultTimeout(8000)
            controls.windowFixtures = { east: [], west: [approval] }
            page.on('response', (response) => {
              const path = new URL(response.url()).pathname
              const label = path.endsWith('/interactions')
                ? 'detail'
                : path.endsWith('/threads')
                  ? 'catalog'
                  : path.endsWith('/responses')
                    ? 'receipt'
                    : path.endsWith('/pending')
                      ? 'index'
                      : null
              if (label) trace.push([i, label, Math.round(performance.now() - origin)])
            })
          }
          await Promise.all(clients.map((ctx) => loginWorkspace(ctx)))
          const { page } = desktop
          await desktop.sessionRow('项目 A').click()
          const editor = page.getByLabel('会话消息输入')
          await editor.fill('合成草稿')
          const banner = page.locator('.interaction-banner-main')
          await banner.click()
          await page.locator('.request-card').waitFor()
          const pending = Promise.withResolvers(),
            release = Promise.withResolvers()
          const writes = []
          await phone.page.route('**/targets/west/threads/shared/interactions/*/responses', async (route) => {
            const body = route.request().postDataJSON()
            writes.push(body)
            pending.resolve()
            await release.promise
            await route.fulfill({
              json: {
                targetId: 'west',
                threadId: 'shared',
                epoch: 'west-epoch',
                operationId: body.operationId,
                action: 'interaction',
                state: 'confirmed',
                reviewed: false,
              },
            })
          })
          const mobile = phone.page.getByRole('button', { name: '同意本次', exact: true })
          await Promise.all([phone.page.waitForRequest('**/responses'), mobile.click()])
          await pending.promise
          assert.equal(writes.length, 1)
          assert.equal(writes[0].choice, 'accept')
          assert.equal(await page.locator('.request-card').count(), 1)
          await editor.focus()
          await page.locator('.request-card').waitFor({ state: 'detached' })
          await banner.getByText(/项目 B/).waitFor()
          // The desktop should not need the slower full catalogue to update badges.
          const resumeCatalog = Promise.withResolvers()
          await page.route(
            (url) => /\/(active-)?threads$/.test(url.pathname),
            async (route) => {
              await resumeCatalog.promise
              await route.fallback()
            },
          )
          desktop.controls.windowFixtures.east = [{ ...approval, key: 'another', title: '其他待办' }]
          Object.assign(desktop.a, {
            pendingKeys: ['another'],
            pendingCount: 1,
            needsAttention: true,
            blockingAttention: true,
          })
          desktop.versions.east.revision++
          desktop.publish()
          await page.locator('.interaction-stack-preview').waitFor()
          const checkDraft = async () => {
            assert.equal(await editor.inputValue(), '合成草稿')
            assert.ok(await editor.evaluate((el) => el === document.activeElement))
          }
          await checkDraft()
          trace.push(['native', 'resolved', Math.round(performance.now() - origin)])
          const start = performance.now()
          const receipt = phone.page.waitForResponse('**/responses')
          for (const ctx of clients) {
            ctx.controls.windowFixtures.west = []
            ctx.updateAttention(false)
          }
          release.resolve()
          await page.locator('.interaction-stack-preview').waitFor({ state: 'detached' })
          await banner.getByText(/项目 A/).waitFor()
          const cardMs = Math.round(performance.now() - start)
          await desktop.sessionRow('项目 A').locator('.red-dot.big').waitFor()
          assert.equal(await desktop.sessionRow('项目 B').locator('.red-dot.big').count(), 0)
          resumeCatalog.resolve()
          const elapsed = Math.round(performance.now() - start)
          await receipt
          await checkDraft()
          assert.equal(writes.length, 1)
          assert.equal(desktop.windowWrites.length, 0)
          console.log('MD0', { cardMs, listMs: elapsed }, JSON.stringify(trace))
        },
        { deviceId: 'fixture-mobile', hasTouch: true, viewport: { width: 390, height: 812 } },
      )
    },
    { deviceId: 'fixture-desktop' },
  )
}
