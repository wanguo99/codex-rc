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

for (const reason of ['revoked', 'offline', 'epoch'])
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

test('INT-004: detached preflight hides all previews until reverified, without replay', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a, sessionRow, commandWrites, controls, versions } = ctx
    page.setDefaultTimeout(8000)
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    const input = page.getByLabel('会话消息输入')
    const retry = page.getByRole('button', { name: '发送失败', exact: true })
    const send = page.locator('button.send:enabled')
    const dialog = page.getByRole('dialog', { name: '重新发送消息？' })
    controls.rejectNext = true
    await input.fill('第一次明确被拒')
    await send.click()
    await retry.waitFor()
    const resume = Promise.withResolvers()
    const next = Promise.withResolvers()
    await input.fill('第二次预检已脱离')
    await onNextMessagePreflight(page, async (route) => {
      await page.route('**/targets/east/threads/shared/control', async (read) => {
        next.resolve()
        await resume.promise
        await read.fallback()
      })
      await route.fulfill({
        json: {
          targetId: 'east',
          epoch: versions.east.epoch,
          thread: { ...a, attached: false },
          attachmentPending: false,
        },
      })
    })
    try {
      await send.click()
      await page.getByText('会话状态已变化，请刷新后重新操作。', { exact: true }).waitFor()
      await next.promise
      assert.equal(await retry.count(), 0)
      assert.equal(
        await page
          .locator('.message.user')
          .filter({ hasText: /第一次明确被拒|第二次预检已脱离/ })
          .count(),
        0,
      )
      assert.equal(await dialog.count(), 0)
      assert.equal(commandWrites.length, 1)
    } finally {
      resume.resolve()
    }
    await retry.nth(1).waitFor()
    await input.fill('独立草稿')
    await retry.nth(1).click()
    await dialog.getByRole('button', { name: '取消' }).click()
    assert.equal(await input.inputValue(), '独立草稿')
    assert.equal(await retry.count(), 2)
    assert.equal(commandWrites.length, 1)
  }))

test('INT-005: same operation and thread on two targets have independent automatic receipt checks', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, commandRecords } = ctx
    page.setDefaultTimeout(8000)
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    const id = 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee'
    const submits = []
    const review = []
    await page.route('**/targets/*/threads/shared/messages', async (route) => {
      const req = route.request()
      const targetId = new URL(req.url()).pathname.split('/')[4]
      const body = req.postDataJSON()
      assert.equal(body.operationId, id)
      assert.equal(body.connectionEpoch, targetId + '-epoch')
      submits.push(targetId)
      const op = {
        targetId,
        threadId: 'shared',
        operationId: id,
        action: 'message',
        state: 'unknown',
        reviewed: false,
        updatedAt: 1,
        accepted: true,
      }
      commandRecords.push(op)
      await route.fulfill({ json: op })
    })
    await page.route('**/operations/' + id + '/review', async (route) => {
      review.push(new URL(route.request().url()).pathname.split('/')[4])
      await route.fallback()
    })
    await page.evaluate((id) => {
      const fetch = window.fetch
      const latch = Promise.withResolvers()
      const state = (window.heldReceipt = { release: latch.resolve })
      window.fetch = async (input, options) => {
        const response = await fetch(input, options)
        if (response.url.endsWith('/east/operations/' + id) && !state.first) {
          state.first = options.signal
          await latch.promise
        }
        return response
      }
    }, id)
    try {
      const input = page.getByLabel('会话消息输入')
      for (const [target, title] of [
        ['east', '项目 A'],
        ['west', '项目 B'],
      ]) {
        await sessionRow(title).locator('.thread-row').click()
        await input.fill(target + ' message')
        const send = page.locator('button.send:enabled')
        await send.waitFor()
        await page.evaluate((id) => {
          const next = crypto.randomUUID
          crypto.randomUUID = () => {
            crypto.randomUUID = next
            return id
          }
        }, id)
        await Promise.all([page.waitForResponse('**/' + target + '/operations/' + id), send.click()])
        if (target === 'east') await page.waitForFunction(() => window.heldReceipt.first)
      }
      await input.fill('独立草稿')
      await page.getByRole('button', { name: '核对上次操作', exact: true }).click()
      page.once('dialog', (d) => d.accept())
      const dialog = page.getByRole('dialog', { name: '会话操作记录', exact: true })
      await dialog.getByRole('button', { name: '已在原终端核对', exact: true }).click()
      await dialog.getByText(/已人工核对/).waitFor()
      assert.deepEqual(submits, ['east', 'west'])
      assert.deepEqual(review, ['west'])
      assert.equal(await page.evaluate(() => window.heldReceipt.first.aborted), false)
      assert.equal(await input.inputValue(), '独立草稿')
    } finally {
      await page.evaluate(() => window.heldReceipt.release())
    }
  }))

test('INT-061: failed control hides unknown preview but keeps receipt and independent draft', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, controls, commandWrites, commandRecords } = ctx
    page.setDefaultTimeout(8000)
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    const input = page.getByLabel('会话消息输入')
    const send = page.locator('button.send')
    const bubble = page.locator('.message.user').filter({ hasText: '未决内容' })
    const refresh = page.getByRole('button', { name: '核对操作', exact: true })
    controls.loseNext = true
    await input.fill('未决内容')
    await send.click()
    await bubble.getByRole('button', { name: '发送结果待核对' }).waitFor()
    await input.fill('独立草稿')
    const control = '**/targets/east/threads/shared/control'
    const deny = (route) => route.fulfill({ status: 403, json: { detail: '合成控制读取失败' } })
    await page.route(control, deny)
    await refresh.click()
    await page.locator('.composer').getByText('合成控制读取失败').waitFor()
    assert.equal(await bubble.count(), 0)
    assert.equal(await send.isDisabled(), true)
    assert.equal(await input.inputValue(), '独立草稿')
    const operation = commandRecords.at(-1)
    assert.equal(await page.locator('.receipt-id').innerText(), operation.operationId)
    assert.equal(commandWrites.length, 1)
    await page.unroute(control, deny)
    operation.state = 'rejected'
    await refresh.click()
    await bubble.getByRole('button', { name: '发送失败' }).waitFor()
    assert.equal(await page.locator('.receipt-id').count(), 0)
    assert.equal(await input.inputValue(), '独立草稿')
    await sessionRow('项目 B').locator('.thread-row').click()
    await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
    assert.equal(await bubble.count(), 0)
    assert.equal(await input.inputValue(), '')
    assert.equal(commandWrites.length, 1)
  }))
