import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const button = (row, name) => row.getByRole('button', { name, exact: true })
const keys = ['click', 'Enter', 'Space']
async function activate(item, how) {
  if (how === 'click') return item.click()
  if (how === 'tap') return item.tap()
  await item.focus()
  await item.press(how)
}
for (const [surface, start] of [
  ['compact', 427],
  ['expanded', 444],
  ['inline', 461],
]) {
  const inline = surface === 'inline'
  test('W18-' + start + '–' + (start + 16) + ' local hide and signed dismissal · ' + surface, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, a, versions, controls, windowWrites } = ctx
        page.setDefaultTimeout(8500)
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        if (inline) await ctx.sessionRow('项目 A').locator('.thread-row').tap()
        const panel = page.locator(inline ? '.inline-interaction' : '.interaction-dock')
        const active = inline ? panel.locator('.request-card').first() : panel
        async function present(number, kind) {
          const blocking = kind !== 'async'
          const questions = (kind === 'batch' ? ['甲', '乙'] : ['甲']).map((id) => ({
            id,
            question: '问题' + number + id,
            header: '合成问题',
          }))
          const request = {
            key: 'pending-' + number,
            submitted: false,
            title: '测试题',
            method: blocking ? 'item/tool/requestUserInput' : 'agentMessage/asyncQuestion',
            blocking,
            options: [],
            questions,
            contextVersion: 'a'.repeat(64),
            ...(!blocking ? { dismissVersion: number.toString(16).padStart(64, '0') } : {}),
          }
          controls.windowFixtures = { east: [request], west: [] }
          Object.assign(a, {
            needsAttention: true,
            blockingAttention: blocking,
            pendingKeys: [request.key],
            pendingCount: 1,
          })
          versions.east.revision++
          ctx.publish()
          await panel.getByText(questions[0].question, { exact: true }).first().waitFor()
          if (surface === 'expanded') {
            await panel.locator('.interaction-banner-main').click()
            await panel.locator('.dialog-body .request-card').waitFor()
          }
          await active.waitFor()
          await page.evaluate(
            () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
          )
          return request
        }
        for (const [i, kind] of ['single', 'batch', 'async'].entries()) {
          for (const [j, how] of keys.entries()) {
            const request = await present(start + i * 3 + j, kind)
            const name = kind === 'async' ? '收起异步提问' : '关闭待处理交互'
            await activate(button(active, name), how)
            if (kind === 'batch') {
              await panel.getByText(request.questions[1].question, { exact: true }).first().waitFor()
              assert.equal(await panel.getByText(request.questions[0].question, { exact: true }).count(), 0)
              assert.equal(controls.windowFixtures.east[0].questions.length, 2)
              await button(active, name).click()
            }
            await panel.waitFor({ state: 'detached' })
            assert.equal(controls.windowFixtures.east[0].key, request.key)
            assert.deepEqual(windowWrites, [])
          }
        }
        for (const [i, how] of [...keys, 'tap'].entries()) {
          const request = await present(start + 9 + i, 'async')
          const dismiss = button(active, '关闭异步提问')
          assert.equal(await dismiss.isEnabled(), true)
          if (!i) {
            const ignored = await dismiss.evaluate((el) =>
              [{ repeat: true }, { isComposing: true }].map((extra) => {
                const event = new KeyboardEvent('keydown', {
                  key: 'Enter',
                  bubbles: true,
                  cancelable: true,
                  ...extra,
                })
                el.dispatchEvent(event)
                return event.defaultPrevented
              }),
            )
            assert.deepEqual(ignored, [true, true])
            await dismiss.dispatchEvent('click', { detail: 2 })
            assert.deepEqual(windowWrites, [])
          }
          // Keep the next fixture revision out of this action's receipt and index refresh.
          const revision = versions.east.revision
          await Promise.all([
            page.waitForResponse('**/targets/east/threads/shared/interactions/' + request.key + '/responses'),
            page.waitForResponse(async (response) => {
              if (!response.url().endsWith('/targets/east/pending') || !response.ok()) return false
              const index = await response.json()
              return index.revision > revision && index.items.length === 0
            }),
            activate(dismiss, how),
          ]).catch((error) => {
            error.message = request.key + ' · ' + how + ' · ' + error.message
            throw error
          })
          await panel.waitFor({ state: 'detached' })
          assert.equal(windowWrites.length, i + 1)
          const { key, target, body } = windowWrites.at(-1)
          assert.equal(key, request.key)
          assert.equal(target, 'east')
          assert.equal(body.dismiss, true)
          assert.equal(body.contextVersion, request.dismissVersion)
          assert.equal(body.connectionEpoch, versions.east.epoch)
          assert.deepEqual(Object.keys(body).sort(), [
            'connectionEpoch',
            'contextVersion',
            'dismiss',
            'operationId',
          ])
        }
        const batch = await present(start + 16, 'batch')
        await button(active, '关闭待处理交互').focus()
        await page.keyboard.press('Escape')
        if (!inline) {
          await panel.getByText(batch.questions[1].question, { exact: true }).waitFor()
          assert.equal(await panel.evaluate((el) => el === document.activeElement), true)
          await page.keyboard.press('Escape')
        }
        await panel.waitFor({ state: 'detached' })
        assert.equal(controls.windowFixtures.east[0].questions.length, 2)
        assert.equal(windowWrites.length, 4)
        assert.deepEqual(ctx.interactionWrites, [])
        assert.deepEqual(ctx.commandWrites, [])
      },
      { hasTouch: true, personal: { revision: 1, settings: { autoInteractionPopup: !inline } } },
    ),
  )
}
