import assert from 'node:assert/strict'
import { loginWorkspace } from './login.mjs'

const button = (panel, name) => panel.getByRole('button', { name, exact: true })
const field = (panel) => panel.getByPlaceholder('输入其他操作或答案')

function presentQuestions({ a, controls, versions, publish }, questions, blocking) {
  const base = {
    method: blocking ? 'item/tool/requestUserInput' : 'agentMessage/asyncQuestion',
    title: 'Codex 提问',
    options: [],
    reason: '',
    submitted: false,
    blocking,
  }
  const requests = blocking
    ? [{ ...base, key: 'batch', questions }]
    : questions.map((q) => ({ ...base, key: 'card-' + q.id, questions: [q] }))
  controls.windowFixtures = { east: requests, west: [] }
  Object.assign(a, {
    needsAttention: true,
    blockingAttention: blocking,
    pendingKeys: requests.map((request) => request.key),
    pendingCount: requests.length,
  })
  versions.east.revision++
  publish()
}

export async function assertChoiceCards(ctx) {
  const { page, windowWrites } = ctx
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  const questions = Array.from({ length: 4 }, (_, i) => ({
    id: 'choice' + i,
    header: '选择',
    question: '选择方案' + i,
    options: [{ label: '甲' }, { label: '乙' }],
    isOther: false,
  }))
  presentQuestions(ctx, questions, true)
  const stack = page.locator('.interaction-window-stack')
  await stack.getByText('另有 1 项').waitFor()
  const preview = (i) => stack.locator('.interaction-stack-preview').filter({ hasText: '选择方案' + i })
  await preview(2).click()
  await preview(3).click()
  const expected = {}
  for (const i of [3, 0, 1, 2]) {
    await button(stack, '查看').click()
    const card = stack.locator('.request-card')
    await card.getByText(questions[i].question, { exact: true }).waitFor()
    assert.equal(await field(card).count(), 0)
    const submit = button(card, i === 2 ? '提交全部答案' : '确认本题')
    assert.ok(await submit.isDisabled())
    const label = i % 2 ? '甲' : '乙'
    await button(card, label).click()
    assert.equal(await card.locator('.option.chosen .option-indicator').innerText(), '✓')
    assert.equal(windowWrites.length, 0)
    expected[questions[i].id] = [label]
    if (i === 2) await Promise.all([page.waitForResponse('**/interactions/batch/responses'), submit.click()])
    else await submit.click()
    await card.waitFor({ state: 'detached' })
  }
  await stack.waitFor({ state: 'detached' })
  assert.equal(windowWrites.length, 1)
  assert.deepEqual(windowWrites[0].body.answers, expected)
}

export async function assertQuestionCards(ctx, mode, blocking) {
  const { page, publish, versions, windowWrites, sessionRow } = ctx
  page.setDefaultTimeout(8000)
  const inline = mode === 'inline'
  if (inline)
    await page.addInitScript(() =>
      localStorage.setItem('codex-rc.appearance.v1', JSON.stringify({ autoInteractionPopup: false })),
    )
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await sessionRow('项目 A').locator('.thread-row').click()
  const composer = page.getByLabel('会话消息输入')
  await composer.fill('聊天草稿')
  const phone = { width: inline ? 390 : 320, height: 770 }
  await page.setViewportSize(phone)
  const questions = ['选颜色', '选形状'].map((question, index) => ({
    id: 'q' + index,
    header: '问题 ' + (index + 1),
    question,
    isOther: true,
    options: [{ label: index ? '圆形' : '红色', description: '' }],
  }))
  presentQuestions(ctx, questions, blocking)
  const panel = page.locator(inline ? '.reader-inline-interaction' : '.interaction-window-stack')
  const card = (i) => panel.locator('.request-card').filter({ hasText: questions[i].question })
  const close = (i) => button(inline ? card(i) : panel, '关闭待处理交互').click()
  const show = async (i) => {
    if (!inline && !(await card(i).isVisible())) {
      const preview = panel.locator('.interaction-stack-preview').filter({ hasText: questions[i].question })
      if (await preview.isVisible()) await preview.click()
      await button(panel, '输入').click()
    }
    await card(i).waitFor()
    assert.equal(await card(i).locator('.question').count(), 1)
    return card(i)
  }
  if (inline) await card(1).waitFor()
  else await panel.locator('.interaction-stack-preview').filter({ hasText: '选形状' }).waitFor()
  await field(await show(0)).fill('蓝色')
  await field(await show(1)).fill('椭圆')
  assert.equal(await field(await show(0)).inputValue(), '蓝色')
  assert.equal(await field(await show(1)).inputValue(), '椭圆')
  await close(1)
  await card(1).waitFor({ state: 'detached' })
  assert.equal(await field(await show(0)).inputValue(), '蓝色')
  await close(0)
  await panel.waitFor({ state: 'detached' })
  await page.setViewportSize({ width: 1280, height: 800 })
  await sessionRow('项目 A').locator('.red-dot.big').waitFor()
  await button(page, '快捷处理 项目 A').click()
  await panel.waitFor()
  await page.setViewportSize(phone)
  assert.equal(await field(await show(1)).inputValue(), '椭圆')
  assert.equal(windowWrites.length, 0)
  if (blocking) {
    await button(card(1), '确认本题').click()
    await card(1).waitFor({ state: 'detached' })
    await show(0)
    assert.equal(windowWrites.length, 0)
    await button(card(0), '修改已确认答案').click()
    await show(1)
    assert.equal(await field(card(1)).inputValue(), '椭圆')
    await field(card(1)).fill('方形')
    await field(card(1)).press('Enter')
    await card(1).waitFor({ state: 'detached' })
    await show(0)
    // A revised batch cannot reuse a previous confirmation or changed text.
    questions[1] = { ...questions[1], question: '另选形状' }
    versions.east.revision++
    publish()
    await panel
      .getByText(/另选形状/)
      .first()
      .waitFor()
    assert.equal(await panel.getByText(/请求内容已更新/).count(), 0)
    await show(0)
    await button(card(0), '找回之前的答案').click()
    assert.equal(await field(await show(1)).inputValue(), '')
    assert.equal(await button(card(1), '找回之前的答案').count(), 0)
    await field(card(1)).fill('方形')
    await button(card(1), '确认本题').click()
    await card(1).waitFor({ state: 'detached' })
    await show(0)
    assert.equal(windowWrites.length, 0)
  } else {
    await Promise.all([
      page.waitForResponse('**/interactions/card-q1/responses'),
      button(card(1), '提交答案').click(),
    ])
    assert.deepEqual(windowWrites[0].body.answers, { q1: ['椭圆'] })
    await show(0)
  }
  assert.equal(await field(card(0)).inputValue(), '蓝色')
  await Promise.all([
    page.waitForResponse('**/interactions/*/responses'),
    button(card(0), blocking ? '提交全部答案' : '提交答案').click(),
  ])
  assert.equal(windowWrites.length, blocking ? 1 : 2)
  assert.equal(windowWrites.at(-1).key, blocking ? 'batch' : 'card-q0')
  assert.deepEqual(
    windowWrites.at(-1).body.answers,
    blocking ? { q0: ['蓝色'], q1: ['方形'] } : { q0: ['蓝色'] },
  )
  assert.equal(await composer.inputValue(), '聊天草稿')
}
