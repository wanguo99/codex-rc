import assert from 'node:assert/strict'
import { sendLiveFrame } from '../live-transcript.mjs'
import { loginWorkspace } from './login.mjs'

const east = '**/targets/east/threads/shared/'
const byText = (page, text) => page.locator('.message.user').filter({ hasText: text })
const status = (bubble, name) => bubble.getByRole('status', { name, exact: true })
const button = (root, name) => root.getByRole('button', { name, exact: true })

// Hold the real fixture read/write until the UI has been observed. There is
// no race against a guessed network latency or a post-render sleep.
async function hold(page, path) {
  const gate = Promise.withResolvers()
  const reached = page.waitForRequest(path)
  await page.route(
    path,
    async (route) => {
      await gate.promise
      await route.fallback()
    },
    { times: 1 },
  )
  return { reached, release: gate.resolve }
}

async function open(ctx) {
  const { page, sessionRow } = ctx
  page.setDefaultTimeout(8000)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await sessionRow('项目 A').locator('.thread-row').click()
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  await page.locator('.attach-button:enabled').waitFor()
  return { input: page.getByLabel('会话消息输入'), send: page.locator('button.send') }
}

async function fits(bubble) {
  await bubble.page().waitForFunction(() => {
    const marker = document.querySelector('.message-delivery[data-state=submitting]')
    const chat = marker?.closest('.transcript')
    if (!chat) return false
    const bounds = chat.getBoundingClientRect()
    const row = marker.getBoundingClientRect()
    const body = marker.nextElementSibling.getBoundingClientRect()
    return (
      row.left >= bounds.left &&
      row.right < body.left &&
      row.top >= bounds.top &&
      row.bottom <= bounds.bottom &&
      body.right <= bounds.right &&
      chat.scrollWidth <= chat.clientWidth + 1
    )
  })
  assert.equal(await status(bubble, '发送中').count(), 1)
}

export async function assertImmediateSend(ctx) {
  const { page, controls, commandWrites } = ctx
  const { input, send } = await open(ctx)
  await page.setViewportSize({ width: 375, height: 720 })
  const text = '即时消息'
  await input.fill(text)
  const preflight = await hold(page, east + 'control')
  const write = await hold(page, east + 'messages')
  const bubble = byText(page, text)
  try {
    const firstFrame = await send.evaluate(async (node) => {
      node.click()
      await Promise.resolve()
      const current = document.querySelector('.message.user:last-child')
      return [
        current?.querySelector('.bubble')?.textContent,
        current?.querySelector('[role=status]')?.ariaLabel,
      ]
    })
    assert.deepEqual(firstFrame, [text, '发送中'])
    await preflight.reached
    await fits(bubble)
    assert.equal(commandWrites.length, 0)
    assert.equal(await input.inputValue(), '')
    await input.fill('下一条草稿')
    preflight.release()
    const request = await write.reached
    await fits(bubble)
    assert.equal(await page.locator('.receipt-id').count(), 0)
    assert.equal(await send.isDisabled(), true)
    assert.equal(await bubble.count(), 1)
    const op = request.postDataJSON().operationId
    // Native record is already visible before POST resolves. Some snapshots
    // omit the client ID, then add it with the next patch.
    const echo = (clientId) =>
      sendLiveFrame(controls, true, [
        {
          id: 'turn',
          status: 'inProgress',
          items: [{ id: 'sent-' + op, type: 'userMessage', text, clientId }],
        },
      ])
    echo(null)
    await page.locator('.message.user[data-message-key]').filter({ hasText: text }).waitFor()
    await status(bubble, '发送中').waitFor()
    assert.equal(await bubble.count(), 1)
    echo(op.replaceAll('-', '').toUpperCase())
    await status(bubble, '发送中').waitFor({ state: 'detached' })
    assert.equal(await bubble.count(), 1)
    assert.equal(await input.inputValue(), '下一条草稿')
  } finally {
    preflight.release()
    write.release()
  }
  await page.locator('button.send:enabled').waitFor()
  assert.equal(commandWrites.length, 1)
  assert.equal(await bubble.count(), 1)
  // Identical text in the active turn is a separate explicit user action.
  await input.fill(text)
  await Promise.all([page.waitForResponse(east + 'messages'), input.press('Enter')])
  await bubble.locator('.message-delivery').waitFor({ state: 'detached' })
  assert.equal(commandWrites[1].body.expectedTurnId, 'fixture-active')
  assert.equal(await bubble.count(), 2)
}

export async function assertFailedSend(ctx) {
  const { page, controls, commandWrites, commandRecords, sessionRow } = ctx
  const { input, send } = await open(ctx)
  await page.setViewportSize({ width: 320, height: 610 })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const text = '长消息验证'.repeat(110)
  const bubble = byText(page, text)
  controls.rejectNext = true
  await input.fill(text)
  const write = await hold(page, east + 'messages')
  try {
    await send.click()
    await write.reached
    await fits(bubble)
    assert.equal(
      await status(bubble, '发送中').evaluate((node) => getComputedStyle(node).animationName),
      'none',
    )
  } finally {
    write.release()
  }
  const failed = status(bubble, '发送失败')
  await failed.waitFor()
  assert.equal(await failed.innerText(), '!')
  assert.equal(await input.inputValue(), '')
  await button(bubble, '发送失败').click()
  await button(page.getByRole('dialog', { name: '重新发送消息？' }), '取消').click()
  assert.equal(commandWrites.length, 1)
  await page.setViewportSize({ width: 1280, height: 800 })
  await sessionRow('项目 B').locator('.thread-row').click()
  await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
  assert.equal(await bubble.count(), 0)
  assert.equal(await input.inputValue(), '')
  await sessionRow('项目 A').locator('.thread-row').click()
  await failed.waitFor()
  const next = '新消息'
  await input.fill(next)
  await send.click()
  await page.locator('.message.user[data-message-key]').filter({ hasText: next }).waitFor()
  const history = await page.locator('.message.user .bubble').allTextContents()
  assert.deepEqual(history.slice(-2), [text, next])
  controls.loseNext = true
  await input.fill('回执丢失')
  await send.click()
  const unknown = byText(page, '回执丢失')
  await status(unknown, '发送结果待核对').waitFor()
  assert.equal(await status(unknown, '发送失败').count(), 0)
  assert.equal(await input.inputValue(), '')
  assert.equal(await send.isDisabled(), true)
  await button(unknown, '发送结果待核对').click()
  assert.equal(commandWrites.length, 3)
  assert.equal(await button(page, '重新发送').count(), 0)
  commandRecords.at(-1).state = 'rejected'
  await status(unknown, '发送失败').waitFor()
  assert.equal(await input.inputValue(), '')
  assert.equal(commandWrites.length, 3)
  await input.fill('独立草稿')
  const retry = button(unknown, '发送失败')
  await retry.press('Enter')
  const modal = page.getByRole('dialog', { name: '重新发送消息？' })
  await button(modal, '取消').click()
  assert.ok(await retry.evaluate((el) => document.activeElement === el))
  assert.equal(commandWrites.length, 3)
  await retry.click()
  await button(modal, '重新发送').evaluate((el) => {
    el.click()
    el.click()
  })
  await page.locator('.message.user[data-message-key]').filter({ hasText: '回执丢失' }).waitFor()
  assert.equal(await unknown.count(), 1)
  assert.equal(await status(unknown, '发送失败').count(), 0)
  assert.equal(commandWrites.length, 4)
  assert.equal(await input.inputValue(), '独立草稿')
  assert.notEqual(commandWrites[2].body.operationId, commandWrites[3].body.operationId)
  assert.equal(commandWrites[2].body.expectedTurnId, commandWrites[3].body.expectedTurnId)
}

export async function assertAnswerDelivery(ctx, mode) {
  const { page, a, controls, versions, publish, windowWrites } = ctx
  if (mode === 'inline')
    await page.addInitScript(() =>
      localStorage.setItem('codex-rc.appearance.v1', JSON.stringify({ autoInteractionPopup: false })),
    )
  const { input } = await open(ctx)
  await input.fill('我的主输入草稿')
  const question = {
    key: 'synthetic-question',
    title: '异步提问',
    method: 'agentMessage/asyncQuestion',
    reason: '',
    options: [],
    submitted: false,
    blocking: false,
    responseDisabled: false,
    questions: [
      {
        id: 'q',
        header: '选择',
        question: '请选择验证内容',
        isOther: true,
        isSecret: mode === 'secret',
        options: [{ label: '继续验证', description: '' }],
      },
    ],
  }
  if (mode === 'dock') await page.setViewportSize({ width: 390, height: 750 })
  controls.windowFixtures = { east: [question], west: [] }
  Object.assign(a, {
    needsAttention: true,
    blockingAttention: false,
    pendingKeys: [question.key],
    pendingCount: 1,
  })
  versions.east.revision++
  publish()
  const panel = page.locator(mode === 'inline' ? '.reader-inline-interaction' : '.interaction-window-stack')
  await panel.waitFor()
  if (mode !== 'inline') await button(panel, '输入').click()
  const field = panel.getByLabel('选择：其他操作或答案')
  const answer = '选择的自定义答复'
  await field.fill(answer)
  const path = east + 'interactions/' + question.key + '/responses'
  const bubble = byText(page, answer)
  if (mode === 'secret') {
    const write = await hold(page, path)
    const response = page.waitForResponse(path)
    try {
      await button(panel, '提交答案').click()
      await write.reached
      assert.equal(await bubble.count(), 0)
      assert.equal(await page.locator('.message-delivery').count(), 0)
    } finally {
      write.release()
    }
    await response
    await panel.waitFor({ state: 'detached' })
    assert.equal(await bubble.count(), 0)
    assert.equal(windowWrites.length, 1)
    return
  }
  if (mode === 'rejected') {
    await page.route(
      path,
      (route) =>
        route.fulfill({
          status: 409,
          json: {
            detail: '合成拒绝',
            code: 'WRITE_REJECTED',
            phase: 'before_dispatch',
            nextAction: 'correct',
          },
        }),
      { times: 1 },
    )
    await button(panel, '提交答案').click()
    await status(bubble, '发送失败').waitFor()
    assert.equal(await button(bubble, '发送失败').count(), 0)
    await button(panel, '输入').click()
    assert.equal(await field.inputValue(), answer)
    assert.equal(await input.inputValue(), '我的主输入草稿')
    assert.equal(windowWrites.length, 0)
  }
  const preflight = await hold(page, east + 'interactions')
  const write = await hold(page, path)
  try {
    await button(panel, '提交答案').click()
    await preflight.reached
    await status(bubble, '发送中').waitFor()
    assert.equal(await bubble.locator('.bubble').textContent(), '> 请选择验证内容\n\n' + answer)
    if (mode === 'dock') assert.equal(await field.isVisible(), false)
    assert.equal(windowWrites.length, 0)
    preflight.release()
    await write.reached
    await status(bubble, '发送中').waitFor()
    assert.equal(await input.inputValue(), '我的主输入草稿')
    assert.ok(
      !(await page.evaluate(() => JSON.stringify({ ...sessionStorage, ...localStorage }))).includes(answer),
    )
  } finally {
    preflight.release()
    write.release()
  }
  await status(bubble, '发送中').waitFor({ state: 'detached' })
  assert.equal(await bubble.count(), 1)
  assert.equal(windowWrites.length, 1)
  assert.deepEqual(windowWrites[0].body.answers, { q: [answer] })
  sendLiveFrame(controls, true, [
    {
      id: 'turn',
      status: 'inProgress',
      items: [
        {
          id: 'async-reply',
          type: 'userMessage',
          text: '> 请选择验证内容\n\n' + answer,
          clientId: windowWrites[0].body.operationId,
        },
      ],
    },
  ])
  await page.locator('.message.user[data-message-key]').filter({ hasText: answer }).waitFor()
  assert.equal(await bubble.count(), 1)
  assert.equal(await input.inputValue(), '我的主输入草稿')
}

export async function assertRetryScope(ctx, changed) {
  const { page, controls, a, commandWrites } = ctx
  a.status = 'active'
  a.activeTurnId = 'turn-original'
  controls.controlStatusOverride = { inputVersion: 'a'.repeat(64) }
  const { input, send } = await open(ctx)
  const text = '相同文本的两次尝试'
  const failed = button(byText(page, text), '发送失败')
  for (let n = 0; n < 2; n++) {
    controls.rejectNext = true
    await input.fill(text)
    await send.click()
    await failed.nth(n).waitFor()
    await page.locator('.attach-button:enabled').waitFor()
  }
  assert.equal(commandWrites.length, 2)
  await input.fill('未发送的草稿')
  await failed.first().click()
  if (changed) a.activeTurnId = 'turn-other'
  controls.controlStatusOverride = { inputVersion: 'b'.repeat(64) }
  await button(page, '重新发送').click()
  await page.getByText(/该会话已有新输入/).waitFor()
  await page.locator('.attach-button:enabled').waitFor()
  assert.equal(commandWrites.length, 2)
  assert.equal(await failed.count(), 2)
  assert.equal(await input.inputValue(), '未发送的草稿')
  await failed.first().click()
  await button(page, '重新发送').click()
  await page.locator('.message.user[data-message-key]').filter({ hasText: text }).waitFor()
  assert.equal(commandWrites.length, 3)
  assert.equal(commandWrites.at(-1).body.expectedTurnId, changed ? 'turn-other' : 'turn-original')
  assert.equal(commandWrites.at(-1).body.inputVersion, 'b'.repeat(64))
  assert.equal(new Set(commandWrites.map((w) => w.body.operationId)).size, 3)
  assert.equal(await failed.count(), 1)
  assert.equal(await byText(page, text).count(), 2)
  assert.equal(await input.inputValue(), '未发送的草稿')
}

export async function assertRetryPreflight(ctx, reason) {
  const { page, controls, commandWrites, targets, versions } = ctx
  const { input, send } = await open(ctx)
  const text = '确认重发前重新核验'
  controls.rejectNext = true
  await input.fill(text)
  await send.click()
  const failed = button(byText(page, text), '发送失败')
  await failed.waitFor()
  await page.locator('.attach-button:enabled').waitFor()
  await input.fill('独立未发送草稿')
  await failed.click()
  const confirm = button(page, '重新发送')
  await confirm.waitFor()
  const target = targets.find((item) => item.id === 'east')
  if (reason === 'revoked') target.manageable = false
  if (reason === 'offline') target.connectionState = 'offline'
  const previous = versions.east.epoch
  const changing = reason === 'epoch' || reason === 'new-epoch'
  const catalog = Promise.withResolvers()
  if (changing) {
    // Separate a mismatched H086 response from confirmation of a new
    // connection. Keep the directory read pending until the first check.
    await page.route('**/api/v2/targets', async (route) => {
      await catalog.promise
      await route.fallback()
    })
    versions.east.epoch = 'replacement'
  }
  // A target refresh may invalidate the selection before the control read completes.
  await confirm.evaluate((el) => el.click())
  if (changing) {
    try {
      await page.getByText('会话连接已变化。', { exact: true }).first().waitFor()
      await failed.waitFor({ state: 'detached' })
      assert.equal(await byText(page, text).count(), 0)
      assert.equal(await page.locator('button.send:enabled').count(), 0)
      assert.equal(commandWrites.length, 1)
      if (reason === 'epoch') versions.east.epoch = previous
    } finally {
      catalog.resolve()
    }
    const verified = page.waitForResponse(east + 'control')
    versions.west.epoch = 'reconnected'
    ctx.publish()
    const response = await verified
    assert.equal(response.status(), 200)
    assert.equal((await response.json()).epoch, versions.east.epoch)
  }
  if (reason === 'new-epoch') {
    // Only a manual restore may transfer the independent text draft.
    await page.locator('.attach-button:enabled').waitFor()
    const restore = button(page, '恢复上次草稿')
    await restore.waitFor()
    assert.equal(await input.inputValue(), '')
    assert.equal(await byText(page, text).count(), 0)
    await restore.click()
    await restore.waitFor({ state: 'detached' })
    assert.equal(await input.inputValue(), '独立未发送草稿')
    assert.equal(await failed.count(), 0)
  } else if (reason === 'epoch') {
    // The original control has to be valid again before showing the marker.
    await failed.waitFor()
    assert.equal(await input.inputValue(), '独立未发送草稿')
  } else {
    // Revocation and offline snapshots remove the old selection entirely.
    await ctx.sessionRow('项目 A').waitFor({ state: 'detached' })
    await ctx.sessionRow('项目 B').locator('.thread-row').click()
    await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
    assert.equal(await byText(page, text).count(), 0)
    assert.equal(await input.inputValue(), '')
  }
  assert.equal(commandWrites.length, 1)
}
