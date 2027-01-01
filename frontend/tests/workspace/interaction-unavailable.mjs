import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

for (const inline of [false, true]) {
  for (const scenario of ['refresh', 'preflight', 'forbidden', 'not-found']) {
    const preflight = scenario !== 'refresh'
    const denied = scenario === 'not-found' || scenario === 'forbidden'
    test(`H091: withdraw stale details (${inline ? 'inline' : 'dock'}, ${scenario})`, () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page, controls, sessionRow, updateAttention, interactionWrites, commandWrites } = ctx
          page.setDefaultTimeout(7500)
          if (inline)
            await page.addInitScript(() =>
              localStorage.setItem('codex-rc.appearance.v1', JSON.stringify({ autoInteractionPopup: false })),
            )
          updateAttention(false, undefined, false)
          await loginWorkspace(ctx)
          await sessionRow('项目 B').locator('.thread-row').click()
          const composer = page.getByLabel('会话消息输入')
          await composer.fill('普通草稿')
          let held = false
          let count = 0
          await page.route('**/targets/west/threads/shared/interactions', (route) => {
            count++
            if (held && denied) {
              held = false
              return route.fulfill({
                status: scenario === 'forbidden' ? 403 : 404,
                json: { detail: 'fixture' },
              })
            }
            return held
              ? route.fulfill({
                  status: 503,
                  json: { code: preflight ? 'HTTP_503' : 'TARGET_READ_UNAVAILABLE', detail: 'fixture' },
                })
              : route.fallback()
          })
          controls.questionMode = preflight
          updateAttention(true)
          const panel = page.getByRole(inline ? 'group' : 'region', { name: '待处理交互', exact: true })
          const expand = panel.locator('.interaction-banner-main')
          const card = panel.locator('.request-card')
          const options = panel.locator('.option')
          if (!inline) await expand.click()
          await card.waitFor()
          await options.first().waitFor()
          held = true
          if (preflight) await panel.getByRole('button', { name: /^继续测试/ }).tap()
          else updateAttention(true)
          if (denied) {
            await composer.waitFor({ state: 'detached' })
            await panel.waitFor({ state: 'detached' })
            assert.equal(await page.locator('.chat').getByText('项目 B 最近消息', { exact: true }).count(), 0)
            assert.equal(count, 2, 'a denied preflight must not re-read stale details')
            assert.equal(interactionWrites.length + commandWrites.length, 0)
            return
          }
          const message = panel.getByText('暂时无法作答，请重新核验。', { exact: true })
          await message.waitFor()
          assert.equal(await card.count(), 0)
          assert.equal(await options.count(), 0)
          assert.equal(await panel.getByRole('button', { name: /提交答案|拒绝|同意本次/ }).count(), 0)
          assert.equal(await composer.inputValue(), '普通草稿')
          assert.ok(await composer.isEditable())
          if (await expand.isVisible()) await expand.click()
          assert.equal(count, 2)
          controls.questionMode = !preflight
          held = false
          await panel.getByRole('button', { name: '重新核验' }).click()
          if (!inline) await expand.click()
          await card.waitFor()
          await message.waitFor({ state: 'detached' })
          assert.equal(await options.count(), 2)
          assert.ok(await options.first().isEnabled())
          assert.match(await card.innerText(), preflight ? /拒绝/ : /请选择合成选项/)
          assert.equal(count, 3)
          assert.equal(interactionWrites.length + commandWrites.length, 0)
        },
        preflight ? { hasTouch: true, viewport: { width: 390, height: 820 } } : {},
      ))
  }
}
