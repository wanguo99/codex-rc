import assert from 'node:assert/strict'
import { lastSessionTap } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const button = (panel, name) => panel.getByRole('button', { name, exact: true })
const field = (panel) => panel.getByPlaceholder('输入其他操作或答案')

export function presentQuestions(
  { a, controls, versions, publish },
  questions,
  blocking,
  dismissible = false,
) {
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
    : questions.map((q, i) => ({
        ...base,
        key: 'card-' + q.id,
        questions: [q],
        ...(dismissible ? { dismissVersion: String(i + 1).repeat(64), contextVersion: 'a'.repeat(64) } : {}),
      }))
  controls.windowFixtures = { east: requests, west: [] }
  Object.assign(a, {
    needsAttention: true,
    blockingAttention: blocking,
    pendingKeys: requests.map((request) => request.key),
    pendingCount: requests.length,
  })
  versions.east.revision++
  publish()
  return requests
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
  const close = (i) => button(inline ? card(i) : panel, blocking ? '关闭待处理交互' : '收起异步提问').click()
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
  // A blocking form and an older service without a signed dismissal are local-only.
  assert.equal(await button(panel, '关闭异步提问').count(), 0)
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

const interactions = '**/targets/east/threads/shared/interactions'
const asyncQuestions = () =>
  ['确认范围', '确认日期'].map((question, i) => ({
    id: 'q' + i,
    header: '问题 ' + (i + 1),
    question,
    isOther: true,
    options: [],
  }))

export async function assertLastRowWithQuestions(ctx) {
  const { page, statusFilter, windowWrites, commandWrites, lifecycleWrites } = ctx
  page.setDefaultTimeout(8000)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await statusFilter.selectOption('loaded')
  presentQuestions(ctx, asyncQuestions(), false, true)
  await page.locator('.interaction-stack-preview').filter({ hasText: '确认日期' }).waitFor()
  await page.setViewportSize({ width: 320, height: 390 })
  const { x, y, title } = await lastSessionTap(page)
  await page.touchscreen.tap(x, y)
  await page.getByRole('heading', { name: title, exact: true }).waitFor()
  assert.deepEqual(windowWrites, [])
  assert.deepEqual(commandWrites, [])
  assert.deepEqual(lifecycleWrites, [])
}

export async function assertAsyncDismissal(ctx, inline) {
  const { page, sessionRow, windowWrites, commandWrites, interactionWrites } = ctx
  page.setDefaultTimeout(8000)
  if (inline)
    await page.addInitScript(() =>
      localStorage.setItem('codex-rc.appearance.v1', JSON.stringify({ autoInteractionPopup: false })),
    )
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  const row = sessionRow('项目 A')
  const badge = row.locator('.red-dot.big')
  const composer = page.getByLabel('会话消息输入')
  if (inline) {
    await row.locator('.thread-row').tap()
    await composer.fill('保留主会话草稿')
  }
  const questions = asyncQuestions()
  const [first, second] = presentQuestions(ctx, questions, false, true)
  // The answer context can be unavailable while the individual question
  // still has a valid dismissal token.
  if (!inline) Object.assign(second, { contextVersion: null, responseDisabled: true })
  const panel = page.locator(inline ? '.reader-inline-interaction' : '.interaction-window-stack')
  const card = (i) => panel.locator('.request-card').filter({ hasText: questions[i].question })
  const dismiss = (i) => button(inline ? card(i) : panel, '关闭异步提问')
  if (inline) {
    await field(card(0)).fill('不提交这个答案')
    await field(card(1)).fill('保留另一题草稿')
  } else {
    await badge.waitFor()
    await panel.locator('.interaction-banner').filter({ hasText: '确认范围' }).waitFor()
    const input = button(panel, '输入')
    const summary = panel.locator('.interaction-banner-copy')
    assert.equal(await input.getAttribute('aria-describedby'), await summary.getAttribute('id'))
    assert.equal(await input.innerText(), '输入')
    const rect = await summary.boundingBox()
    await page.touchscreen.tap(rect.x + 8, rect.y + rect.height / 2)
    await field(card(0)).fill('不提交这个答案')
    await button(panel, '收起交互面板').tap()
    await panel.locator('.interaction-banner').waitFor()
    await button(panel, '输入').tap()
    await field(card(0)).press('Escape')
    await panel.locator('.interaction-banner').filter({ hasText: '确认日期' }).waitFor()
    await button(panel, '收起异步提问').tap()
    await panel.waitFor({ state: 'detached' })
    await badge.waitFor()
    await button(page, '快捷处理 项目 A').tap()
    await panel.locator('.interaction-banner').filter({ hasText: '确认范围' }).waitFor()
    assert.ok(await row.isVisible())
    assert.equal(await dismiss(0).innerText(), '关闭')
    // A programmatic click can succeed on a control hidden behind mobile navigation.
    assert.ok(
      await dismiss(0).evaluate((el) => {
        const r = el.getBoundingClientRect()
        return (
          r.left >= 0 &&
          r.right <= innerWidth &&
          r.bottom <= innerHeight &&
          el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2))
        )
      }),
    )
  }
  assert.deepEqual(windowWrites, [])
  await Promise.all([page.waitForResponse(interactions + '/card-q0/responses'), dismiss(0).tap()])
  if (inline) {
    await card(0).waitFor({ state: 'detached' })
    assert.equal(await field(card(1)).inputValue(), '保留另一题草稿')
    // A double tap can land on the next card as it moves into place.
    await dismiss(1).click({ trial: true })
    await dismiss(1).dispatchEvent('click', { detail: 2 })
    assert.ok(await dismiss(1).isEnabled())
  } else {
    await panel.locator('.interaction-banner').filter({ hasText: '确认日期' }).waitFor()
    await badge.waitFor()
    await button(panel, '输入').tap()
    await card(1).waitFor()
    assert.ok(await field(card(1)).isDisabled())
  }
  assert.deepEqual(
    windowWrites.map((w) => w.key),
    [first.key],
  )
  await Promise.all([page.waitForResponse(interactions + '/card-q1/responses'), dismiss(1).click()])
  await panel.waitFor({ state: 'detached' })
  if (inline) {
    assert.equal(await composer.inputValue(), '保留主会话草稿')
    assert.equal(await page.locator('.message.user:not([data-message-key])').count(), 0)
    await ctx.showSessionList()
  }
  await row.waitFor()
  await badge.waitFor({ state: 'detached' })
  assert.deepEqual(
    windowWrites.map(({ key, body }) => [key, body.dismiss, body.contextVersion]),
    [
      [first.key, true, first.dismissVersion],
      [second.key, true, second.dismissVersion],
    ],
  )
  assert.notEqual(windowWrites[0].body.operationId, windowWrites[1].body.operationId)
  assert.deepEqual(commandWrites, [])
  assert.deepEqual(interactionWrites, [])
}

export async function assertRevisedQuestionAfterDismissal(ctx, inline) {
  const { page, sessionRow, windowWrites, commandWrites } = ctx
  page.setDefaultTimeout(8000)
  if (inline)
    await page.addInitScript(() =>
      localStorage.setItem('codex-rc.appearance.v1', JSON.stringify({ autoInteractionPopup: false })),
    )
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  if (inline) await sessionRow('项目 A').locator('.thread-row').click()
  const [request] = presentQuestions(ctx, asyncQuestions().slice(0, 1), false, true)
  if (!inline) Object.assign(request, { contextVersion: null, responseDisabled: true })
  const panel = page.locator(inline ? '.reader-inline-interaction' : '.interaction-window-stack')
  const dismiss = button(panel, '关闭异步提问')
  if (inline) await field(panel).fill('旧题的答案')
  // Simulate an upstream edit before the next index read. The native item ID
  // and index never change. Only the new signed question should be actionable.
  await page.route(
    interactions + '/card-q0/responses',
    (route) => {
      const body = route.request().postDataJSON()
      assert.equal(body.dismiss, true)
      assert.equal(body.contextVersion, request.dismissVersion)
      request.questions = [{ ...request.questions[0], question: '请重新确认范围' }]
      request.dismissVersion = 'f'.repeat(64)
      if (inline) request.contextVersion = 'b'.repeat(64)
      const record = {
        targetId: 'east',
        threadId: 'shared',
        action: 'interaction',
        operationId: body.operationId,
        state: 'confirmed',
        reviewed: false,
        updatedAt: 1,
        accepted: true,
      }
      ctx.commandRecords.push(record)
      return route.fulfill({ json: record })
    },
    { times: 1 },
  )
  await dismiss.click()
  await panel
    .getByText(/请重新确认范围/)
    .first()
    .waitFor()
  if (inline) assert.equal(await field(panel).inputValue(), '')
  await Promise.all([page.waitForResponse(interactions + '/card-q0/responses'), dismiss.click()])
  await panel.waitFor({ state: 'detached' })
  assert.equal(windowWrites.length, 1)
  assert.equal(windowWrites[0].body.contextVersion, request.dismissVersion)
  assert.deepEqual(commandWrites, [])
}

export async function assertDismissalReceipts(ctx) {
  const { page, sessionRow, commandRecords, windowWrites, commandWrites } = ctx
  page.setDefaultTimeout(8000)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  const row = sessionRow('项目 A')
  await row.locator('.thread-row').click()
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  const [request] = presentQuestions(ctx, asyncQuestions().slice(0, 1), false, true)
  const stack = page.locator('.interaction-window-stack')
  const dismiss = button(stack, '关闭异步提问')
  const expand = button(stack, '输入')
  const response = interactions + '/card-q0/responses'
  const attempts = []
  await expand.click()
  await field(stack).fill('关闭失败时仍保留的答案')
  // Keep the ordinary answer version identical while rotating only the
  // displayed dismissal version. The old click must fail during preflight.
  await page.route(
    interactions,
    (route) => {
      request.dismissVersion = 'f'.repeat(64)
      return route.fallback()
    },
    { times: 1 },
  )
  await dismiss.click()
  await stack.getByText(/本次操作未发送/).waitFor()
  assert.deepEqual(windowWrites, [])
  await page.route(response, (route) => {
    const body = route.request().postDataJSON()
    attempts.push(body)
    assert.deepEqual(Object.keys(body).sort(), [
      'connectionEpoch',
      'contextVersion',
      'dismiss',
      'operationId',
    ])
    assert.equal(body.dismiss, true)
    assert.equal(body.connectionEpoch, 'east-epoch')
    assert.equal(body.contextVersion, request.dismissVersion)
    if (attempts.length === 1)
      return route.fulfill({
        status: 409,
        json: { detail: '合成拒绝', code: 'WRITE_REJECTED', phase: 'before_dispatch', nextAction: 'correct' },
      })
    const record = {
      targetId: 'east',
      threadId: 'shared',
      action: 'interaction',
      operationId: body.operationId,
      state: 'unknown',
      reviewed: false,
      updatedAt: 1,
    }
    commandRecords.push(record)
    return route.fulfill({ json: record })
  })
  await dismiss.click()
  await stack.getByText(/合成拒绝|交互请求未执行/).waitFor()
  await expand.click()
  assert.equal(await field(stack).inputValue(), '关闭失败时仍保留的答案')
  const checked = page.waitForRequest('**/targets/east/operations/*')
  await dismiss.evaluate((el) => {
    el.click()
    el.click()
  })
  await stack.getByText(/操作结果待核对，请勿重复提交/).waitFor()
  assert.ok(await dismiss.isDisabled())
  assert.equal(attempts.length, 2)
  assert.notEqual(attempts[0].operationId, attempts[1].operationId)
  const receipt = await checked
  assert.equal(receipt.method(), 'GET')
  assert.ok(receipt.url().endsWith('/' + attempts[1].operationId))
  await row.locator('.red-dot.big').waitFor()
  assert.equal(await page.locator('.message.user:not([data-message-key])').count(), 0)
  assert.equal(attempts.length, 2)
  assert.deepEqual(commandWrites, [])
}
