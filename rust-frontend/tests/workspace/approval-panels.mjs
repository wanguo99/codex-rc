import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { presentQuestions } from './question-cards.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const tick = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
async function details(stack, project) {
  await stack.locator('.dialog-header').waitFor()
  assert.equal(await stack.locator('.dialog-header p').innerText(), project)
  assert.match(await stack.locator('.dialog-footer').innerText(), /仅手动操作才会提交响应.*Esc 收起/)
}

for (const [id, entry] of [
  [288, '输入'],
  [289, '摘要'],
  [290, '查看'],
]) {
  test('W18-' + id + ' keyboard focus and panel mode after opening ' + entry, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, windowWrites } = ctx
        page.setDefaultTimeout(8000)
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        const fixed = entry === '查看'
        const question = '选择后再提交'
        presentQuestions(
          ctx,
          [{ id: 'q', question, ...(fixed ? { options: [{ label: '回答甲' }, { label: '回答乙' }] } : {}) }],
          true,
        )
        const stack = page.locator('.interaction-window-stack')
        const summary = stack.locator('.interaction-banner-copy')
        await summary.waitFor()
        assert.equal(await summary.locator('small').innerText(), question)
        assert.equal(await stack.locator('.interaction-question-action').innerText(), fixed ? '查看' : '输入')
        if (entry === '摘要') {
          const box = await summary.boundingBox()
          await page.touchscreen.tap(box.x + 8, box.y + box.height / 2)
        } else await button(stack, entry).click()
        await details(stack, 'east · 项目 A')
        const field = stack.locator(fixed ? '.option-list' : '.question input')
        await field.waitFor()
        await tick(page)
        assert.equal(await field.evaluate((el) => document.activeElement === el), true)
        assert.equal(await stack.locator('.interaction-approval').count(), 0)
        assert.equal(
          await stack.evaluate((el) => el.classList.contains('interaction-answer-in-workspace')),
          !fixed,
        )
        assert.deepEqual(windowWrites, [])
      },
      { hasTouch: true, viewport: { width: 390, height: 780 } },
    ),
  )
}

const cases = [
  [851, {}],
  [852, { contextVersion: null }],
  [853, { contextVersion: null, method: 'item/fileChange/requestApproval' }],
  [854, { contextVersion: null, contextIssue: 'oversize' }],
  [851, { contextIssue: 'missing' }, 'command'],
  [853, { method: 'item/fileChange/requestApproval', contextIssue: 'missing' }, 'file'],
  [854, { contextIssue: 'oversize' }, 'command'],
  [854, { method: 'item/fileChange/requestApproval', contextIssue: 'oversize' }, 'file'],
]
for (const [id, overrides, signed] of cases) {
  test(
    'W18-' +
      id +
      (signed ? ' signed incomplete ' + signed : ' missing context') +
      ' offers only a verified negative decision',
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { page, controls, windowWrites } = ctx
        page.setDefaultTimeout(8000)
        const request = {
          key: 'same-request',
          title: '待核对命令',
          method: 'item/commandExecution/requestApproval',
          submitted: false,
          options: ['accept', 'acceptForSession', 'decline', 'cancel'],
          contextIncomplete: true,
          contextVersion: 'a'.repeat(64),
          ...overrides,
        }
        controls.windowFixtures = { west: [request], east: [] }
        await loginWorkspace(ctx)
        const stack = page.locator('.interaction-window-stack')
        const actions = stack.locator('.interaction-banner-actions')
        await actions.waitFor()
        assert.equal(
          await actions.locator('.interaction-banner-context').innerText(),
          '审批上下文不完整，不能同意。',
        )
        assert.equal(await stack.locator('.interaction-tone-label').innerText(), '高风险')
        assert.equal(await button(actions, '同意本次').isEnabled(), false)
        assert.equal(await button(actions, '拒绝').isEnabled(), id === 851)
        if (id !== 851) {
          const status = await stack.locator('.interaction-submit-status').innerText()
          assert.match(status, signed ? /无法核验|原终端/ : /版本|刷新/)
        }
        await button(actions, '查看详情').click()
        await details(stack, 'west · 项目 B')
        assert.equal(await stack.locator('.interaction-approval').count(), 1)
        assert.equal(await stack.locator('.request-approval-details[open]').count(), 1)
        assert.equal(await stack.locator('.option-list button').count(), 2)
        assert.equal(await stack.locator('.option-list button.chosen').count(), 0)
        for (const choice of ['拒绝', '拒绝并中断'])
          assert.equal(await button(stack, choice).isEnabled(), id === 851)
        assert.deepEqual(windowWrites, [])
        if (id === 851) {
          await Promise.all([
            page.waitForResponse('**/interactions/same-request/responses'),
            button(stack, '拒绝').click(),
          ])
          assert.equal(windowWrites.length, 1)
          assert.equal(windowWrites[0].body.choice, 'decline')
          assert.equal(windowWrites[0].body.contextVersion, request.contextVersion)
        }
      }),
  )
}
