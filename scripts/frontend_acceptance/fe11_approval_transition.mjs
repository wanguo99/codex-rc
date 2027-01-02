// W18-556/557. Restoring east does not also verify west, even with matching request keys.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const focused = (item) => item.evaluate((el) => document.activeElement === el)
const acceptName = { name: '同意本次', exact: true }
const tick = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))

for (const key of ['Enter', 'Space']) {
  test('W18 approval waits for its own index and keeps the other draft · ' + key, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, updateAttention, sessionRow, controls, a, b, versions, publish } = ctx
      page.setDefaultTimeout(8000)
      updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').click()
      const editor = page.getByLabel('会话消息输入')
      await editor.fill('保留草稿')
      const shared = { key: 'same-key', submitted: false, reason: '' }
      controls.windowFixtures = {
        east: [
          {
            ...shared,
            method: 'item/tool/requestUserInput',
            title: '东区问答',
            questions: [{ id: 'q', header: '说明', question: '填写东区说明', isOther: true }],
            options: [],
          },
        ],
        west: [
          {
            ...shared,
            method: 'item/commandExecution/requestApproval',
            title: '西区审批',
            options: ['accept', 'decline'],
          },
        ],
      }
      for (const thread of [a, b]) {
        thread.needsAttention = true
        thread.pendingCount = 1
        thread.pendingKeys = [shared.key]
      }
      function notify() {
        versions.east.revision++
        versions.west.revision++
        publish()
      }
      notify()
      const east = page.getByRole('region', { name: '东区问答 · 项目 A · east', exact: true })
      const west = page.getByRole('region', { name: '西区审批 · 项目 B · west', exact: true })
      const back = page.getByRole('button', { name: /^显示 填写东区说明/ })
      const preview = page.getByRole('button', { name: /^显示 西区审批/ })
      await page.locator('.interaction-stack-preview').waitFor()
      if (await back.isVisible()) await back.click()
      await east.getByRole('button', { name: '输入', exact: true }).click()
      const draft = east.getByRole('textbox', { name: '说明：其他操作或答案' })
      await draft.fill('东区独立答案')
      const request = (target, complete) =>
        page.waitForResponse(async (r) => {
          if (!r.url().endsWith('/targets/' + target + '/pending') || !r.ok()) return false
          const value = await r.json()
          return (
            value.targetId === target &&
            value.complete === complete &&
            value.revision === versions[target].revision &&
            value.items[0]?.pendingKeys?.[0] === shared.key
          )
        })
      controls.incompletePending = true
      const disabled = Promise.all([request('east', false), request('west', false)])
      notify()
      await disabled
      await east.getByText('请求状态待核对，暂时无法提交。').waitFor()
      assert.ok(await draft.isDisabled())
      const hold = Promise.withResolvers()
      let held = false
      await page.route('**/targets/west/pending', async (route) => {
        held = true
        await hold.promise
        await route.fallback()
      })
      try {
        controls.incompletePending = false
        const ready = request('east', true)
        const pending = page.waitForRequest('**/targets/west/pending')
        notify()
        await Promise.all([ready, pending])
        await east.getByRole('button', { name: '提交答案', exact: true, disabled: false }).waitFor()
        await east.getByRole('button', { name: '收起交互面板', exact: true }).click()
        await page.setViewportSize({ width: 320, height: 690 })
        await preview.waitFor()
        await page.setViewportSize({ width: 1280, height: 800 })
        await preview.press(key)
        await west.waitFor()
        await west.getByText('请求状态待核对，暂时无法提交。').waitFor()
        const accept = west.getByRole('button', acceptName)
        assert.ok(held)
        assert.ok(await accept.isDisabled())
        assert.ok(await focused(west))
        assert.equal(await focused(accept), false)
        const protect = key === 'Space'
        if (protect) {
          await editor.focus()
          await editor.selectText()
        }
        const recovered = request('west', true)
        hold.resolve()
        await recovered
        await west.getByRole('button', { ...acceptName, disabled: false }).waitFor()
        assert.ok(await focused(protect ? editor : accept))
        await tick(page)
        assert.ok(await focused(protect ? editor : accept))
        if (protect)
          assert.deepEqual(await editor.evaluate((e) => [e.selectionStart, e.selectionEnd]), [0, 4])
        assert.equal(await editor.inputValue(), '保留草稿')
        await back.press(key)
        await east.getByRole('button', { name: '输入', exact: true }).click()
        assert.equal(await draft.inputValue(), '东区独立答案')
        assert.deepEqual([ctx.windowWrites, ctx.interactionWrites, ctx.commandWrites], [[], [], []])
      } finally {
        hold.resolve()
      }
    }),
  )
}
