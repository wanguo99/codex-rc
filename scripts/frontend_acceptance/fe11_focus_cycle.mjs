// Alternate a question and an approval. Do not respond to either request.
import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'
const focused = (node) => node.evaluate((el) => el === document.activeElement)
const settle = (page) =>
  page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
  )

for (const [id, key] of [
  ['W18-555', 'click'],
  ['W18-556', 'Enter'],
  ['W18-557', 'Space'],
]) {
  test(
    [
      id,
      'W18-561/562/563',
      engine,
      key,
      'question draft survives approval promotion and focus returns without page scroll',
    ].join(' · '),
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { page, a, versions, controls, sessionRow } = ctx
        page.setDefaultTimeout(6000)
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        const item = sessionRow('项目 A')
        await item.locator('.thread-row').click()
        await controls.waitForLiveSelection('east', a.id)
        const editor = page.getByLabel('会话消息输入', { exact: true })
        await editor.fill('Message draft')
        const approval = {
          key: 'verify',
          title: '核对申请',
          method: 'item/commandExecution/requestApproval',
          reason: '',
          options: ['accept', 'decline'],
          submitted: false,
          command: 'echo verify',
          cwd: '/fixture/project',
          contextIncomplete: false,
        }
        const question = {
          key: 'reply',
          title: '填写说明',
          method: 'agentMessage/asyncQuestion',
          reason: '',
          options: [],
          submitted: false,
          blocking: false,
          questions: [{ id: 'answer', header: '说明', question: '请填写说明', isOther: true }],
        }
        controls.windowFixtures = { east: [approval, question], west: [] }
        Object.assign(a, {
          needsAttention: true,
          blockingAttention: true,
          pendingKeys: [approval.key, question.key],
          pendingCount: 2,
        })
        versions.east.revision++
        ctx.publish()
        const dock = page.locator('.interaction-dock')
        const stack = page.locator('.interaction-window-stack')
        const preview = page.locator('.interaction-stack-preview')
        const accept = dock.getByRole('button', { name: '同意本次', exact: true })
        const open = stack.getByRole('button', { name: '输入', exact: true })
        const field = stack.getByPlaceholder('输入其他操作或答案')
        const origin = item.locator('.quick-key')
        const swap = async () => {
          assert.equal(await preview.count(), 1)
          if (key === 'click') await preview.click()
          else await preview.press(key)
          await settle(page)
          assert.equal(await stack.locator('.interaction-expanded').count(), 0)
          assert.equal(await dock.locator('.interaction-banner-main').getAttribute('aria-expanded'), 'false')
        }
        const front = async () => {
          await dock.locator('.interaction-banner-context').filter({ hasText: 'echo verify' }).waitFor()
          assert.ok(await accept.isEnabled())
          assert.ok(await focused(accept))
        }
        const unanswered = async () => {
          assert.deepEqual(
            controls.windowFixtures.east.map((req) => [req.key, req.submitted]),
            [
              ['verify', false],
              ['reply', false],
            ],
          )
          assert.equal(await editor.inputValue(), 'Message draft')
          for (const writes of [ctx.commandWrites, ctx.interactionWrites, ctx.windowWrites])
            assert.deepEqual(writes, [])
        }
        await preview.waitFor()
        assert.ok(await focused(editor))
        await origin.press('Enter')
        await settle(page)
        await front()
        await swap()
        await dock.getByText('请填写说明', { exact: true }).waitFor()
        assert.ok(await focused(dock))
        await open.click()
        await field.fill('Unsent answer')
        await swap()
        await front()
        await unanswered()
        await swap()
        await open.waitFor()
        assert.ok(await focused(dock))
        await open.click()
        assert.equal(await field.inputValue(), 'Unsent answer')
        await swap()
        await front()
        // Supply a nonzero document offset after activation, before either Escape.
        await page.evaluate(() => {
          document.documentElement.style.overflow = 'auto'
          Object.assign(document.body.style, { overflow: 'visible', height: '220vh' })
          window.scrollTo(0, 32)
        })
        await settle(page)
        assert.equal(await page.evaluate(() => scrollY), 32)
        assert.ok((await origin.boundingBox()).y > 0)
        await page.keyboard.press('Escape')
        await settle(page)
        await open.waitFor()
        assert.ok(await focused(dock))
        assert.equal(await page.evaluate(() => scrollY), 32)
        await page.keyboard.press('Escape')
        await dock.waitFor({ state: 'detached' })
        await settle(page)
        assert.ok(await focused(origin))
        assert.equal(await page.evaluate(() => scrollY), 32)
        await unanswered()
      }),
  )
}
