import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const detail = '**/targets/west/threads/shared/interactions'
const refused = { status: 503, json: { code: 'HTTP_503', detail: 'fixture' } }

for (const mobile of [false, true]) {
  for (const dock of [false, true]) {
    for (const question of [false, true]) {
      const label = [
        mobile ? 'phone' : 'desktop',
        dock ? 'dock' : 'inline',
        question ? 'question' : 'approval',
      ]
      test('INT-069 H091 unavailable · ' + label.join(' · '), () =>
        withWorkspaceFixture(
          async (ctx) => {
            const { page, controls, versions, sessionRow } = ctx
            page.setDefaultTimeout(7500)
            controls.questionMode = question
            if (dock) ctx.updateAttention(false, undefined, false)
            await loginWorkspace(ctx)
            await sessionRow('项目 B').locator('.thread-row').click()
            const text = page.locator('.chat').getByText('项目 B 最近消息', { exact: true })
            await text.waitFor()
            await controls.waitForLiveSelection('west', 'shared')
            const input = page.getByLabel('会话消息输入', { exact: true })
            const draft = '保留普通会话草稿'
            await input.fill(draft)
            if (dock) ctx.updateAttention(true)
            const panel = page.locator(dock ? '.interaction-window-stack' : '.reader-inline-interaction')
            const card = panel.locator('.request-card')
            const expand = async () => {
              if (!dock) return
              const button = panel.locator('.interaction-banner-main')
              await button.or(card).first().waitFor()
              if (await button.isVisible()) await (mobile ? button.tap() : button.click())
            }
            await expand()
            await card.waitFor()
            const action = card.getByRole('button', { name: question ? /^继续测试/ : /^拒绝$/ })
            await action.waitFor()
            assert.ok(await action.isEnabled())
            let available = false
            await page.route(detail, (route) => (available ? route.fallback() : route.fulfill(refused)))
            const denied = page.waitForResponse(
              (r) => r.url().endsWith('/west/threads/shared/interactions') && r.status() === 503,
            )
            // Verify both a passive refresh and the H091 check immediately before H092.
            if (mobile) await action.tap()
            else {
              versions.west.revision++
              ctx.publish()
            }
            await denied
            await panel
              .getByRole('alert')
              .filter({ hasText: /暂时无法作答/ })
              .waitFor()
            assert.equal(await card.count(), 0)
            assert.equal(await panel.getByText(/请选择合成选项|echo fixture|继续测试|模拟交互/).count(), 0)
            assert.equal(await panel.getByRole('button', { name: /拒绝|允许|批准|结束测试/ }).count(), 0)
            assert.equal(await text.count(), 1)
            assert.equal(await input.inputValue(), draft)
            await expand()
            const retry = panel.getByRole('button', { name: '重新核验', exact: true })
            await retry.waitFor()
            const fresh = page.waitForResponse(
              (r) => r.url().endsWith('/west/threads/shared/interactions') && r.ok(),
            )
            controls.questionMode = !question
            available = true
            await (mobile ? retry.tap() : retry.click())
            await fresh
            await expand()
            const updated = card.getByRole('button', { name: question ? /^拒绝$/ : /^继续测试/ })
            await updated.waitFor()
            assert.ok(await updated.isEnabled())
            assert.equal(await action.count(), 0)
            assert.equal(await panel.getByText(/暂时无法作答/).count(), 0)
            assert.equal(await input.inputValue(), draft)
            assert.deepEqual(
              [ctx.windowWrites, ctx.commandWrites, ctx.interactionWrites, ctx.lifecycleWrites],
              [[], [], [], []],
            )
          },
          {
            personal: { revision: 1, settings: { autoInteractionPopup: dock } },
            ...(mobile ? { hasTouch: true, viewport: { width: 390, height: 820 } } : {}),
          },
        ),
      )
    }
  }
}
