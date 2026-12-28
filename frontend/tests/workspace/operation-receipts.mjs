import assert from 'node:assert/strict'
import test from 'node:test'
import { onNextMessagePreflight } from './message-preflight.mjs'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { loggedIn } from './logged-in.mjs'
import { assertCreationName } from './creation-name.mjs'
import { assertRetryScope, assertRetryPreflight } from './outgoing.mjs'

for (const outcome of ['confirmed', 'blank', 'rejected', 'unknown', 'model-rejected']) {
  test('NS07 named creation · ' + outcome, () => assertCreationName(outcome))
}

for (const reason of ['revoked', 'offline', 'epoch', 'new-epoch'])
  for (const width of [375, 1280])
    test(`MR06 retry preflight ${reason} at ${width}`, () =>
      withWorkspaceFixture((ctx) => assertRetryPreflight(ctx, reason), { viewport: { width, height: 800 } }))

for (const changed of [false, true])
  test('MR03 MR06 identical failed messages and changed turn ' + changed, () =>
    withWorkspaceFixture((ctx) => assertRetryScope(ctx, changed)),
  )

test('A9: a fast turn between idle snapshots cannot silently start another turn', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, sessionRow, commandWrites } = ctx
    ctx.updateAttention(false, undefined, false)
    controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    const input = page.getByLabel('会话消息输入')
    await input.fill('在旧的空闲画面输入')
    const send = page.locator('button.send:enabled')
    await send.waitFor()
    // Change the boundary only after the click has captured its snapshot.
    await onNextMessagePreflight(page, async (route) => {
      controls.controlStatusOverride = { inputVersion: 'b'.repeat(64), serialMessages: true }
      await route.fallback()
    })
    await send.click()
    await page.getByText(/该会话已有新输入/).waitFor()
    assert.equal(commandWrites.length, 0)
    assert.equal(await input.inputValue(), '在旧的空闲画面输入')
    assert.equal(await page.getByRole('button', { name: '发送失败' }).count(), 0)
    await send.click()
    await page.locator('.message.user[data-message-key]').filter({ hasText: '在旧的空闲画面输入' }).waitFor()
    assert.equal(commandWrites.length, 1)
    assert.equal(commandWrites[0].body.inputVersion, 'b'.repeat(64))
    assert.equal(commandWrites[0].body.expectedTurnId, null)
  }))

test('connections: DB02 opt-in and disable share the current owner policy revision', async () => {
  await loggedIn(async ({ page, commandWrites }) => {
    page.setDefaultTimeout(6000)
    const status = {
      targetId: 'east',
      connectionEpoch: 'epoch',
      state: 'online',
      binding: { linuxUser: 'fixture', address: '192.0.2.42', port: 22 },
      recoveryPolicy: 'legacy',
      recoveryRevision: 0,
    }
    await page.route('**/targets/east/status', (route) => route.fulfill({ json: status }))
    const writes = []
    await page.route('**/targets/east/recovery', (route) => {
      const body = route.request().postDataJSON()
      writes.push(body)
      status.recoveryPolicy = body.policy
      status.recoveryRevision++
      return route.fulfill({ json: status })
    })
    await page.getByRole('button', { name: '连接管理', exact: true }).click()
    await page
      .locator('.environment-card')
      .filter({ hasText: 'east' })
      .getByRole('button', { name: '详情', exact: true })
      .click()
    const diagnostics = page.locator('.connection-diagnostics')
    await diagnostics.locator('summary').click()
    assert.deepEqual(await diagnostics.locator('dt').allTextContents(), [
      'SSH',
      'Codex 后台',
      '实时消息',
      '历史读取',
    ])
    assert.deepEqual(await diagnostics.locator('dd').allTextContents(), [
      '已连接',
      '已就绪',
      '未监测',
      '未监测',
    ])
    await diagnostics.locator('summary').click()
    const policy = page.getByLabel('设备上线后自动恢复')
    assert.equal(await policy.inputValue(), 'legacy')
    assert.equal(writes.length, 0)
    for (const [i, value] of ['enabled', 'disabled'].entries()) {
      if (i) await page.setViewportSize({ width: 375, height: 740 })
      await policy.selectOption(value)
      await page.waitForFunction(
        (v) => document.querySelector('select.recovery-policy')?.value === v,
        value,
        { timeout: 4000 },
      )
      assert.deepEqual(writes[i], { policy: value, expectedRevision: i, connectionEpoch: 'epoch' })
    }
    assert.equal(commandWrites.length, 0)
  })
})

for (const width of [390, 1280])
  for (const outcome of ['refresh-before', 'refresh-confirmed', 'refresh-unknown'])
    test('NS15 ' + outcome + ' ' + width, () => assertCreationName(outcome, width))

test('ordinary sends may follow a peer submission only with advertised version support', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, commandRecords, commandWrites, sessionRow, a } = ctx
    ctx.updateAttention(false, undefined, false)
    controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
    commandRecords.push({
      threadId: 'shared',
      targetId: 'east',
      operationId: '44444444-4444-4444-9444-444444444444',
      action: 'message',
      state: 'submitting',
      reviewed: false,
    })
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    const input = page.getByLabel('会话消息输入')
    await input.fill('手机端补充内容')
    await onNextMessagePreflight(page, async (route) => {
      a.status = 'active'
      a.activeTurnId = 'from-peer'
      controls.controlStatusOverride = { inputVersion: 'b'.repeat(64), serialMessages: true }
      await route.fallback()
    })
    await Promise.all([
      page.waitForResponse('**/targets/east/threads/shared/messages', { timeout: 7000 }),
      page.locator('button.send:enabled').click({ timeout: 7000 }),
    ])
    assert.equal(commandWrites.length, 1)
    const { body } = commandWrites[0]
    assert.equal(body.followCurrent, true)
    assert.equal(body.expectedTurnId, 'from-peer')
    assert.equal(body.inputVersion, 'b'.repeat(64))
  }))

test('an explicit supplement cannot follow a replacement turn at preflight', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, commandWrites, sessionRow, a } = ctx
    ctx.updateAttention(false, undefined, false)
    a.status = 'active'
    a.activeTurnId = 'initial'
    controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    const input = page.getByLabel('会话消息输入')
    await input.fill('仅补充原来的任务')
    await onNextMessagePreflight(page, async (route) => {
      a.activeTurnId = 'replacement'
      controls.controlStatusOverride = { inputVersion: 'b'.repeat(64), serialMessages: true }
      await route.fallback()
    })
    await page.locator('button.send:enabled').click({ timeout: 7000 })
    await page
      .getByText(/该会话已有新输入或新一轮/)
      .first()
      .waitFor({ timeout: 5000 })
    assert.equal(commandWrites.length, 0)
    assert.equal(await input.inputValue(), '仅补充原来的任务')
  }))

test('lifecycle: a double activation creates one request, preserves the form on refusal and waits for correction', async () => {
  await loggedIn(async ({ page, lifecycleWrites, commandWrites }) => {
    const pending = Promise.withResolvers()
    const writes = []
    let models = 0
    await page.route('**/targets/west/models?*', (route) => {
      if (++models === 1)
        return route.fulfill({
          status: 503,
          json: { code: 'TARGET_READ_UNAVAILABLE', detail: '合成读取失败' },
        })
      return route.fallback()
    })
    await page.route('**/targets/west/threads', async (route) => {
      if (route.request().method() !== 'POST') return route.fallback()
      writes.push(route.request().postDataJSON())
      if (writes.length !== 1) return route.fallback()
      await pending.promise
      return route.fulfill({
        status: 409,
        json: {
          phase: 'before_dispatch',
          code: 'BAD_DIRECTORY',
          nextAction: 'correct',
          detail: '请重新确认工作目录',
        },
      })
    })
    await page.getByRole('button', { name: '新建会话', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
    const button = (name) => dialog.getByRole('button', { name, exact: true })
    const target = dialog.getByLabel('新建会话连接')
    await target.selectOption('west')
    await dialog.getByText(/模型列表不可用/).waitFor()
    assert.equal(models, 1)
    await button('重试').click()
    const model = dialog.getByLabel('初始模型')
    await model.selectOption('fixture-next')
    await model.selectOption('')
    assert.equal(models, 2)
    await button('工作目录').click()
    await button('加载更多目录').click()
    await dialog.getByRole('radio', { name: /west-page-two/ }).check()
    await button('选择此目录').click()
    const name = dialog.getByLabel('会话名（可选）')
    const create = button('创建会话')
    await name.fill('📚'.repeat(121))
    assert.ok(await create.isDisabled())
    await dialog.getByText(/最多 120 个字符/).waitFor()
    await name.fill('📚'.repeat(120))
    assert.ok(await create.isEnabled())
    const post = page.waitForRequest(
      (req) => req.method() === 'POST' && new URL(req.url()).pathname.endsWith('/targets/west/threads'),
    )
    try {
      await create.evaluate((el) => {
        el.click()
        el.click()
      })
      await post
      assert.ok(await button('创建中…').isDisabled())
      assert.ok(await target.isDisabled())
      assert.ok(await button('关闭新建会话').isDisabled())
      await page.keyboard.press('Escape')
      assert.ok(await dialog.isVisible())
    } finally {
      pending.resolve()
    }
    await dialog.getByText('请重新确认工作目录').waitFor()
    assert.equal(writes.length, 1)
    assert.equal(writes[0].cwd, '/fixture/west-page-two')
    assert.equal(await name.inputValue(), '📚'.repeat(120))
    assert.equal(await target.inputValue(), 'west')
    assert.equal(await model.inputValue(), '')
    assert.equal(lifecycleWrites.length, 0)
    assert.ok(await create.isEnabled())
    await name.fill('  修订后的名称  ')
    await create.click()
    await page.getByRole('heading', { name: '修订后的名称', exact: true }).waitFor()
    assert.equal(writes.length, 2)
    assert.notEqual(writes[0].operationId, writes[1].operationId)
    assert.equal(lifecycleWrites.length, 2)
    assert.equal(lifecycleWrites[1].body.name, '修订后的名称')
    assert.equal(commandWrites.length, 0)
  })
})
