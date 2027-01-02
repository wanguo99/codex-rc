import assert from 'node:assert/strict'
import test from 'node:test'
import { loginWorkspace } from '../workspace/login.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const approval = {
  method: 'item/commandExecution/requestApproval',
  key: 'explicit-approval',
  title: '合成审批',
  command: 'echo fixture',
  options: ['accept', 'decline'],
  reason: '',
  cwd: '/fixture/project',
  submitted: false,
  contextIncomplete: false,
}
const question = {
  method: 'agentMessage/asyncQuestion',
  key: 'follow-up',
  title: '合成异步提问',
  questions: [{ id: 'scope', header: '核对', question: '仍需确认的范围', isOther: true }],
  options: [],
  reason: '',
  blocking: false,
  submitted: false,
  dismissVersion: 'd'.repeat(64),
}

async function scenario(ctx, touch, child) {
  const { page, sessionRow, controls, a, versions, commandWrites, interactionWrites, windowWrites } = ctx
  page.setDefaultTimeout(7200)
  ctx.updateAttention(false, undefined, false)
  const press = (where) => (touch ? where.tap() : where.click())
  const row = sessionRow('项目 A')
  const dot = row.locator('.red-dot.big[aria-label="等待交互"]')
  const dock = page.locator('.interaction-dock')
  const decisions = page.getByRole('button', { name: /^(同意本次|拒绝|提交答案|排队提交)$/ })
  const writePaths = []
  // The fixture already contains an unrelated unknown receipt for another thread.
  const receipts = () =>
    ctx.commandRecords.map(({ targetId, threadId, operationId, state }) => [
      targetId,
      threadId,
      operationId,
      state,
    ])
  const prior = receipts()
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname
    if (
      !['GET', 'HEAD'].includes(request.method()) &&
      /\/(messages|interactions|resume|interrupt)(\/|$)/.test(path)
    )
      writePaths.push(path)
  })
  const address = ctx.api + '/targets/east'
  const thread = address + '/threads/' + a.id
  const version = versions.east
  // A waiting child affects the root without setting the root's own active flags.
  // Both projections have a warning but no request key and no response to offer.
  Object.assign(a, {
    status: child ? 'idle' : 'active',
    flags: child ? [] : ['waitingOnApproval'],
    needsAttention: true,
    blockingAttention: true,
    pendingUncertain: true,
    pendingKeys: [],
    pendingCount: 0,
  })
  controls.windowFixtures = { east: [], west: [] }
  await page.route('**' + address + '/pending', (route) => {
    const { pendingKeys, pendingCount, pendingUncertain, blockingAttention, title, attached } = a
    const item = {
      threadId: a.id,
      title,
      pendingKeys,
      pendingCount,
      pendingUncertain,
      attached,
      blockingAttention,
    }
    return route.fulfill({
      json: {
        targetId: 'east',
        ...version,
        complete: !a.flags.length,
        items: a.needsAttention ? [item] : [],
      },
    })
  })
  await page.route('**' + thread + '/interactions', (route) =>
    a.pendingUncertain
      ? route.fulfill({
          json: {
            targetId: 'east',
            epoch: version.epoch,
            threadId: a.id,
            attached: true,
            needsAttention: true,
            pendingUncertain: true,
            pending: [],
          },
        })
      : route.fallback(),
  )
  function publish(request) {
    controls.windowFixtures = { east: request ? [request] : [], west: [] }
    Object.assign(a, {
      flags: [],
      status: 'idle',
      activeTurnId: null,
      needsAttention: !!request,
      blockingAttention: request === approval,
      pendingUncertain: false,
      pendingKeys: request ? [request.key] : [],
      pendingCount: request ? 1 : 0,
    })
    version.revision++
    ctx.publish()
  }
  const pendingRead = page.waitForResponse('**' + address + '/pending')
  await loginWorkspace(ctx)
  assert.equal((await pendingRead).status(), 200)
  await dot.waitFor()
  assert.equal(await decisions.count(), 0)
  // A root waiting flag makes the initial index incomplete. It still has
  // a visible warning, but cannot be relied upon to open a detail window.
  await press(button(page, '快捷处理 项目 A'))
  assert.ok(await dot.isVisible())
  assert.equal(await decisions.count(), 0)
  assert.deepEqual(writePaths, [])

  if (child) {
    await press(dock.locator('.interaction-banner-main'))
    const empty = dock.locator('.dialog-empty')
    await empty.waitFor()
    assert.match(await empty.innerText(), /后台尚未提供可响应请求.*原终端处理/)
    assert.equal(await dock.locator('.request-card, input, textarea, .option').count(), 0)
    assert.equal(await decisions.count(), 0)
    assert.ok(await dot.isVisible())
    await press(button(dock, '收起交互面板'))
    await press(button(dock, '关闭待处理交互'))
    await dock.waitFor({ state: 'detached' })
    assert.ok(await dot.isVisible())
    assert.deepEqual(writePaths, [])
    publish(null)
    await dot.waitFor({ state: 'detached' })
    assert.equal(await decisions.count(), 0)
    assert.equal(await dock.count(), 0)
    assert.deepEqual(writePaths, [])
    assert.deepEqual(commandWrites, [])
    assert.deepEqual(receipts(), prior)
  } else {
    await press(row.locator('.thread-row'))
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    const editor = page.getByLabel('会话消息输入', { exact: true })
    const send = button(page, '发送')
    const draft = '仅发送本条普通消息'
    assert.equal(await decisions.count(), 0)
    await editor.fill(draft)
    assert.ok(await send.isDisabled())
    // A real callback follows the warning. The other terminal handles it,
    // leaving an independent async question visible during our ordinary send.
    publish(approval)
    await button(dock, '同意本次').and(page.locator(':enabled')).waitFor()
    assert.ok(await button(dock, '拒绝').isEnabled())
    assert.ok(await send.isDisabled())
    assert.equal(await editor.inputValue(), draft)
    assert.deepEqual(writePaths, [])

    publish(question)
    await dock.getByText('仍需确认的范围', { exact: true }).first().waitFor()
    await send.and(page.locator(':enabled')).waitFor()
    assert.equal(await decisions.count(), 0)
    assert.equal(await editor.inputValue(), draft)
    assert.deepEqual(writePaths, [])
    await press(send)
    await page.locator('.message.user[data-message-key]').filter({ hasText: draft }).waitFor()
    assert.equal(await editor.inputValue(), '')
    assert.deepEqual(writePaths, [thread + '/messages'])
    assert.equal(commandWrites.length, 1)
    assert.equal(commandWrites[0].action, 'message')
    assert.equal(commandWrites[0].body.text, draft)
    assert.equal(commandWrites[0].body.expectedTurnId, null)
    assert.deepEqual(receipts(), [...prior, ['east', a.id, commandWrites[0].body.operationId, 'confirmed']])
    assert.ok(await dock.getByText('仍需确认的范围', { exact: true }).first().isVisible())
    await press(button(dock, '收起异步提问'))
    if (touch) await press(button(page, '返回会话列表'))
    await dot.waitFor()
    assert.ok(await dot.isVisible())
    assert.deepEqual(writePaths, [thread + '/messages'])
  }
  assert.deepEqual([windowWrites, interactionWrites, ctx.lifecycleWrites], [[], [], []])
}

for (const touch of [false, true]) {
  for (const child of [true, false]) {
    const name = child
      ? 'F15-063 a projected child warning clears without an approval or a browser resume'
      : 'F15-002 an advisory question leaves ordinary messages independent from approval'
    test(name + (touch ? ' · touch' : ' · desktop'), () =>
      withWorkspaceFixture((context) => scenario(context, touch, child), {
        hasTouch: touch,
        viewport: touch ? { width: 390, height: 844 } : { width: 1360, height: 840 },
      }),
    )
  }
}
