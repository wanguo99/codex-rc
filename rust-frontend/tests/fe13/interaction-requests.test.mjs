import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'
import { presentQuestions } from '../workspace/question-cards.mjs'

const button = (panel, name) => panel.getByRole('button', { name, exact: true })
const focused = (item) => item.evaluate((el) => el === document.activeElement)
const frame = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
const variants = [
  ['commandExecution', { command: 'echo fixture' }, 'empty', 'accept', 'a'],
  ['fileChange', { fileChanges: 'fixture.txt', diff: '+ fixture' }, 'draft', 'decline', 'b'],
  ['permissions', { permissions: { fileSystem: { read: ['/fixture'] } } }, 'ime', 'accept', 'c'],
]
for (const [kind, fields, editor, choice, tag] of variants) {
  test('FE13.7 W18-276/277/278/279/280/660 approval and editor focus · ' + kind + ' · ' + editor, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, controls, sessionRow, windowWrites, versions } = ctx
      page.setDefaultTimeout(9000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').click()
      const composer = page.getByLabel('会话消息输入', { exact: true })
      const draft = editor === 'draft' ? '保留的聊天草稿' : ''
      await composer.fill(draft)
      await composer.focus()
      if (editor === 'ime') await composer.dispatchEvent('compositionstart')
      const request = {
        key: 'approval-' + kind,
        method: 'item/' + kind + '/requestApproval',
        title: '合成审批',
        submitted: false,
        options: ['accept', 'decline'],
        contextVersion: tag.repeat(64),
        ...fields,
      }
      controls.windowFixtures = { east: [], west: [request] }
      ctx.updateAttention(true, request.key)
      const accept = button(page, '同意本次')
      const deny = button(page, '拒绝')
      const badge = sessionRow('项目 B').locator('.red-dot.big')
      await accept.waitFor()
      await badge.waitFor()
      await frame(page)
      assert.ok(await focused(editor === 'empty' ? accept : composer))
      assert.equal(await composer.inputValue(), draft)
      if (editor === 'ime') await composer.dispatchEvent('compositionend')
      await deny.focus()
      versions.west.revision++
      const checked = page.waitForResponse(
        (response) => response.url().endsWith('/targets/west/pending') && response.ok(),
      )
      ctx.publish()
      await checked
      await frame(page)
      assert.ok(await focused(deny))
      assert.deepEqual([windowWrites, ctx.interactionWrites, ctx.commandWrites], [[], [], []])
      const target = choice === 'accept' ? accept : deny
      const [receipt] = await Promise.all([
        page.waitForResponse('**/west/threads/shared/interactions/' + request.key + '/responses'),
        target.press('Enter'),
      ])
      await badge.waitFor({ state: 'detached' })
      await accept.waitFor({ state: 'detached' })
      assert.equal(receipt.status(), 200)
      assert.equal(windowWrites.length, 1)
      const { body } = windowWrites[0]
      assert.ok(body.operationId)
      assert.deepEqual(windowWrites, [
        {
          target: 'west',
          key: request.key,
          body: {
            choice,
            operationId: body.operationId,
            connectionEpoch: versions.west.epoch,
            contextVersion: request.contextVersion,
          },
        },
      ])
      const result = await receipt.json()
      assert.equal(result.state, 'confirmed')
      assert.equal(result.operationId, body.operationId)
      assert.equal(result.action, 'interaction')
      assert.equal(await composer.inputValue(), draft)
      assert.deepEqual(ctx.commandWrites, [])
    }),
  )
}

test('FE13.7 W18-393/394/395 single choice, revising multiple questions and a custom answer dispatch once per request', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, windowWrites } = ctx
    page.setDefaultTimeout(9000)
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    const panel = page.locator('.interaction-dock')
    const options = [{ label: '甲' }, { label: '乙' }, { label: '丙' }]
    const question = { id: 'color', header: '阶段', question: '请选阶段', isOther: false, options }
    const response = '**/east/threads/shared/interactions/batch/responses'
    presentQuestions(ctx, [question], true)
    await button(panel, '查看').click()
    const card = panel.locator('.request-card')
    assert.equal(await card.locator('input').count(), 0)
    await button(card, '甲').focus()
    await page.keyboard.press('ArrowDown')
    assert.ok(await focused(button(card, '乙')))
    assert.equal(windowWrites.length, 0)
    await Promise.all([page.waitForResponse(response), page.keyboard.press('Enter')])
    await panel.waitFor({ state: 'detached' })
    assert.equal(windowWrites.length, 1)
    assert.deepEqual(windowWrites[0].body.answers, { color: ['乙'] })
    const form = [
      question,
      { ...question, id: 'region', question: '请选区域' },
      { id: 'details', header: '说明', question: '其他说明', isOther: true },
    ]
    presentQuestions(ctx, form, true)
    await button(panel, '查看').click()
    const first = button(card, '甲')
    const third = button(card, '丙')
    const tick = (option) => option.locator('.option-indicator').textContent()
    const sameQuestion = async () => {
      assert.ok(await card.getByText('请选阶段', { exact: true }).isVisible())
      assert.equal(await card.getByText('请选区域', { exact: true }).count(), 0)
      assert.equal(windowWrites.length, 1)
    }
    assert.notEqual(await tick(first), '✓')
    await first.click()
    await sameQuestion()
    assert.equal(await first.getAttribute('aria-pressed'), 'true')
    assert.equal(await tick(first), '✓')
    assert.notEqual(await tick(third), '✓')
    await third.press('Space')
    await sameQuestion()
    assert.equal(await first.getAttribute('aria-pressed'), 'false')
    assert.notEqual(await tick(first), '✓')
    assert.equal(await third.getAttribute('aria-pressed'), 'true')
    assert.equal(await tick(third), '✓')
    await button(card, '确认本题').click()
    await button(panel, '查看').click()
    await card.getByText('请选区域', { exact: true }).waitFor()
    const second = button(card, '乙')
    assert.notEqual(await tick(second), '✓')
    await second.press('Enter')
    assert.ok(await card.getByText('请选区域', { exact: true }).isVisible())
    assert.equal(await second.getAttribute('aria-pressed'), 'true')
    assert.equal(await tick(second), '✓')
    assert.equal(windowWrites.length, 1)
    await button(card, '确认本题').click()
    await button(panel, '输入').click()
    const field = card.getByPlaceholder('输入其他操作或答案')
    const submit = button(card, '提交全部答案')
    await field.fill('   ')
    assert.ok(await submit.isDisabled())
    await field.fill('  补充说明 🔎  ')
    assert.ok(await submit.isEnabled())
    assert.equal(windowWrites.length, 1)
    await Promise.all([page.waitForResponse(response), field.press('Enter')])
    await panel.waitFor({ state: 'detached' })
    assert.equal(windowWrites.length, 2)
    const [one, two] = windowWrites
    assert.notEqual(one.body.operationId, two.body.operationId)
    assert.notEqual(one.body.contextVersion, two.body.contextVersion)
    assert.deepEqual(two.body.answers, { color: ['丙'], region: ['乙'], details: ['  补充说明 🔎  '] })
    assert.equal(two.target, 'east')
    assert.equal(two.key, 'batch')
    assert.deepEqual(ctx.commandWrites, [])
  }))
