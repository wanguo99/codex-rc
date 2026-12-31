import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

async function login(ctx) {
  ctx.page.setDefaultTimeout(6500)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
}

const hidden = (route, status = 404) => route.fulfill({ status, json: { detail: '暂时无法披露操作' } })
const button = (locator, name) => locator.getByRole('button', { name, exact: true })
async function openPicker(page) {
  await button(page, '新建会话').click()
  const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  await dialog.getByLabel('新建会话连接').selectOption('west')
  await dialog.getByRole('button', { name: '工作目录', exact: true }).click()
  await dialog.getByRole('radio', { name: /west-project/ }).check()
  await dialog.getByRole('button', { name: '选择此目录', exact: true }).click()
  return dialog
}

for (const restore of ['same dialog', 'closed dialog', 'reload recent']) {
  test('a lost create 404 is checked by original ID · ' + restore, async () => {
    await withWorkspaceFixture(async (ctx) => {
      const { page, commandRecords, row, surfaceCreated, created, sessionRow } = ctx
      await login(ctx)
      await sessionRow('项目 A').click()
      await page.getByRole('heading', { name: '项目 A', exact: true }).waitFor()
      const posts = []
      const reads = []
      let reveal = false
      const thread = row('created-1', '已核对的空白会话')
      const record = {
        targetId: 'west',
        action: 'create',
        state: 'confirmed',
        threadId: thread.id,
        reviewed: false,
      }
      await page.route('**/targets/west/threads', (route) => {
        if (route.request().method() !== 'POST') return route.fallback()
        const body = route.request().postDataJSON()
        posts.push(body)
        record.operationId = body.operationId
        surfaceCreated({ target: 'west', thread, record })
        return hidden(route)
      })
      await page.route('**/targets/west/operations/*', (route) => {
        const request = route.request()
        reads.push({ method: request.method(), id: new URL(request.url()).pathname.split('/').at(-1) })
        return reveal && restore !== 'reload recent' ? route.fulfill({ json: record }) : hidden(route)
      })
      await page.route('**/targets/west/operations', (route) =>
        route.fulfill({
          json: {
            items:
              reveal && restore === 'reload recent'
                ? [{ ...record, operationId: record.operationId.replaceAll('-', '') }]
                : [],
          },
        }),
      )
      let dialog = await openPicker(page)
      await button(dialog, '创建会话').evaluate((el) => {
        el.click()
        el.click()
      })
      await dialog.getByText('操作结果待核对', { exact: true }).waitFor()
      assert.equal(posts.length, 1)
      await dialog.getByText(record.operationId, { exact: true }).waitFor()
      assert.equal(await button(dialog, '创建会话').isEnabled(), false)
      assert.equal(
        await page.evaluate(() => JSON.stringify({ ...sessionStorage }).includes('/fixture/west-project')),
        false,
      )
      if (restore === 'closed dialog') {
        await button(dialog, '关闭新建会话').click()
        await sessionRow('辅助项目').click()
      }
      if (restore === 'reload recent') {
        await page.reload()
        dialog = await openPicker(page)
        await dialog.getByText(record.operationId, { exact: true }).waitFor()
        assert.equal(await button(dialog, '创建会话').isEnabled(), false)
        commandRecords.push(record)
      }
      reveal = true
      if (restore === 'reload recent') await button(dialog, '核对新建操作').click()
      await sessionRow('已核对的空白会话').waitFor()
      if (restore === 'closed dialog') {
        await page.getByRole('heading', { name: '辅助项目', exact: true }).waitFor()
      } else {
        await page.getByRole('heading', { name: '已核对的空白会话', exact: true }).waitFor()
      }
      assert.equal(posts.length, 1)
      assert.equal(created.length, 1)
      assert.equal(await sessionRow('已核对的空白会话').count(), 1)
      if (restore !== 'reload recent') assert.ok(reads.length > 0 && reads.length <= 4)
      assert.ok(reads.every(({ id, method }) => id === record.operationId && method === 'GET'))
    })
  })
}

test('message receipt must match the original action, target, ID and thread', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    await login(ctx)
    await sessionRow('项目 A').click()
    const editor = page.getByLabel('会话消息输入')
    const posts = []
    const record = {
      targetId: 'east',
      threadId: 'shared',
      action: 'message',
      state: 'confirmed',
      reviewed: false,
    }
    let override = { action: 'interrupt' }
    await page.route('**/targets/east/threads/shared/messages', (route) => {
      const body = route.request().postDataJSON()
      posts.push(body)
      record.operationId = body.operationId
      return hidden(route, 409)
    })
    await page.route('**/targets/east/operations/*', (route) =>
      route.fulfill({ json: { ...record, ...override } }),
    )
    await editor.fill('模拟单项消息')
    await button(page, '发送').click()
    const check = button(page, '核对操作')
    await check.waitFor()
    for (const mismatch of [
      { action: 'interrupt' },
      { action: '', state: 'rejected' },
      { action: null, state: 'rejected' },
      { threadId: 'other' },
      { targetId: 'west' },
      { operationId: '0'.repeat(32) },
    ]) {
      override = mismatch
      await Promise.all([page.waitForResponse('**/targets/east/operations/*'), check.click()])
      await check.and(page.locator(':enabled')).waitFor()
      await page.locator('.composer').getByText(record.operationId, { exact: true }).waitFor()
      assert.equal(await editor.inputValue(), '')
      assert.equal(await button(page, '发送失败').count(), 0)
      assert.equal(posts.length, 1)
    }
    // Background reads must still get a mismatch until the manual check actually starts.
    await page.exposeFunction('allowMatchingReceipt', () => {
      override = {}
    })
    await check.evaluate((el) =>
      el.addEventListener('click', window.allowMatchingReceipt, { once: true, capture: true }),
    )
    await check.click()
    await check.waitFor({ state: 'detached' })
    assert.equal(posts.length, 1)
  })
})

for (const [code, phase, released] of [
  ['STALE_SCOPE', 'before_dispatch', true],
  ['STALE_SCOPE', 'unverified', false],
  ['OPERATION_ID_CONFLICT', 'before_dispatch', false],
]) {
  test('a 409 only releases the composer on a definite refusal · ' + code + ' ' + phase, async () => {
    await withWorkspaceFixture(async (ctx) => {
      const { page, sessionRow, commandWrites } = ctx
      await login(ctx)
      await sessionRow('项目 A').click()
      const editor = page.getByLabel('会话消息输入')
      const send = button(page, '发送')
      const path = '**/targets/east/threads/shared/messages'
      const reads = []
      await page.route('**/targets/east/operations/*', (route) => {
        reads.push(new URL(route.request().url()).pathname.split('/').at(-1))
        return hidden(route)
      })
      await page.route(
        path,
        (route) => {
          commandWrites.push({ body: route.request().postDataJSON() })
          return route.fulfill({
            status: 409,
            json: {
              detail: '当前操作无法继续。',
              code,
              phase,
              nextAction: phase === 'before_dispatch' ? 'correct' : 'reconcile',
            },
          })
        },
        { times: 1 },
      )
      await editor.fill('核对旧代次')
      await send.click()
      if (released) {
        await page.getByRole('status', { name: '发送失败' }).waitFor()
        assert.equal(commandWrites.length, 1)
        await editor.fill('重新决定发送的下一条')
        await Promise.all([page.waitForResponse(path), send.click()])
        assert.equal(commandWrites.length, 2)
        assert.equal(commandWrites[1].body.text, '重新决定发送的下一条')
        assert.notEqual(commandWrites[0].body.operationId, commandWrites[1].body.operationId)
        await page.locator('.composer-stop:enabled').waitFor()
        await page.reload()
        await sessionRow('项目 A').click()
        await editor.fill('刷新后仍能继续输入')
        await page.locator('button.send:enabled').waitFor()
        assert.equal(commandWrites.length, 2)
        assert.deepEqual(reads, [])
      } else {
        await page.getByRole('status', { name: '发送结果待核对' }).waitFor()
        assert.equal(await button(page, '发送失败').count(), 0)
        const check = button(page, '核对操作')
        await Promise.all([page.waitForResponse('**/targets/east/operations/*'), check.click()])
        await page.reload()
        await check.waitFor()
        await editor.fill('结果仍然未知')
        assert.equal(await send.isEnabled(), false)
        assert.equal(commandWrites.length, 1)
        assert.ok(reads.length > 0 && reads.every((id) => id === commandWrites[0].body.operationId))
      }
    })
  })
}

test('a rejected receipt after preflight requires explicit retry against the newly visible turn', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, controls, commandWrites, a } = ctx
    controls.controlStatusOverride = { inputVersion: 'a'.repeat(64) }
    await login(ctx)
    await sessionRow('项目 A').click()
    const editor = page.getByLabel('会话消息输入')
    const path = '**/targets/east/threads/shared/messages'
    await page.route(
      path,
      (route) => {
        const body = route.request().postDataJSON()
        commandWrites.push({ body })
        // A peer starts a turn after the last control read. The server returns
        // a valid operation receipt over HTTP 200, but rejected the write.
        Object.assign(a, { status: 'active', activeTurnId: 'peer-turn' })
        controls.controlStatusOverride = { inputVersion: 'b'.repeat(64) }
        return route.fulfill({
          json: {
            targetId: 'east',
            threadId: 'shared',
            operationId: body.operationId,
            action: 'message',
            state: 'rejected',
            reviewed: false,
          },
        })
      },
      { times: 1 },
    )
    await editor.fill('原空闲轮次的消息')
    await button(page, '发送').click()
    const failed = button(page, '发送失败')
    await failed.waitFor()
    await page.locator('.composer-stop:enabled').waitFor()
    assert.equal(commandWrites.length, 1)
    const original = commandWrites[0].body
    assert.equal(original.expectedTurnId, null)
    assert.equal(original.inputVersion, 'a'.repeat(64))
    await editor.fill('独立草稿')
    await failed.click()
    await page.getByText(/将原消息和附件追加到当前轮次/).waitFor()
    await Promise.all([page.waitForResponse(path), button(page, '重新发送').click()])
    assert.equal(commandWrites.length, 2)
    const retry = commandWrites[1].body
    assert.notEqual(retry.operationId, original.operationId)
    assert.equal(retry.text, original.text)
    assert.equal(retry.expectedTurnId, 'peer-turn')
    assert.equal(retry.inputVersion, 'b'.repeat(64))
    assert.equal(await editor.inputValue(), '独立草稿')
  })
})

test('a lost reply after dispatch stays locked until a matching receipt, without another POST', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    await login(ctx)
    await sessionRow('项目 A').click()
    const editor = page.getByLabel('会话消息输入')
    const posts = []
    const reads = []
    let available = false
    await page.route('**/targets/east/threads/shared/messages', (route) => {
      posts.push(route.request().postDataJSON())
      return route.abort('failed')
    })
    const lookup = '**/targets/east/operations/*'
    await page.route(lookup, (route) => {
      const request = route.request()
      const id = new URL(request.url()).pathname.split('/').at(-1)
      reads.push({ id, method: request.method() })
      if (!available) return hidden(route)
      return route.fulfill({
        json: {
          targetId: 'east',
          threadId: 'shared',
          operationId: posts[0].operationId,
          action: 'message',
          state: 'confirmed',
          reviewed: false,
        },
      })
    })
    await editor.fill('服务端已接收，客户端未收到响应')
    await button(page, '发送').click()
    const unknown = button(page, '发送结果待核对')
    await unknown.waitFor()
    await Promise.all([page.waitForResponse(lookup), unknown.click()])
    assert.equal(await button(page, '重新发送').count(), 0)
    assert.equal(posts.length, 1)
    await page.reload()
    const check = button(page, '核对操作')
    await check.waitFor()
    await editor.fill('尚未发送的独立草稿')
    await editor.press('Enter')
    const draft = await editor.inputValue()
    assert.equal(draft.trim(), '尚未发送的独立草稿')
    assert.equal(await button(page, '发送').isEnabled(), false)
    available = true
    await Promise.all([page.waitForResponse(lookup), check.click()])
    await page.locator('button.send:enabled').waitFor()
    assert.equal(await editor.inputValue(), draft)
    assert.equal(posts.length, 1)
    assert.ok(
      reads.length >= 2 && reads.every(({ id, method }) => id === posts[0].operationId && method === 'GET'),
    )
  })
})

for (const reviewed of [false, true]) {
  test('an exact redacted receipt clears only the manually reviewed operation · ' + reviewed, async () => {
    await withWorkspaceFixture(async (ctx) => {
      const { page, sessionRow, controls, commandRecords, commandWrites, versions } = ctx
      await login(ctx)
      await sessionRow('项目 A').click()
      const editor = page.getByLabel('会话消息输入')
      controls.loseNext = true
      await editor.fill('仅查询原操作')
      await button(page, '发送').click()
      await button(page, '核对操作').waitFor()
      const op = commandRecords.at(-1)
      assert.equal(op.state, 'unknown')
      // After reconnection an accountless receipt is only visible by exact ID.
      Object.assign(op, { threadId: null, lookupOnly: true, reviewed })
      versions.east.epoch = 'replacement'
      await page.reload()
      await sessionRow('项目 A').click()
      await button(page, '核对上次操作').click()
      const panel = page.getByRole('dialog', { name: '会话操作记录' })
      const row = panel.locator('.operation-history-item').filter({ hasText: op.operationId })
      await panel.getByLabel('操作 ID', { exact: true }).fill(op.operationId)
      await button(panel, '按 ID 查询').click()
      if (!reviewed) {
        await row.getByText('结果未知', { exact: true }).waitFor()
        page.once('dialog', (dialog) => dialog.accept())
        await button(row, '已在原终端核对').click()
      }
      await row.getByText('结果未知 · 已人工核对', { exact: true }).waitFor()
      assert.doesNotMatch(await row.innerText(), /shared/)
      assert.equal(op.state, 'unknown')
      assert.equal(op.reviewed, true)
      await button(panel, '关闭操作记录').click()
      await button(page, '核对操作').waitFor({ state: 'detached' })
      await page.reload()
      await sessionRow('项目 A').click()
      await editor.fill('新草稿')
      await page.locator('button.send:enabled').waitFor()
      assert.equal(commandWrites.length, 1)
    })
  })
}

for (const outcome of ['partial', 'rejected', 'ambiguous', 'history before 404', 'history after 404']) {
  test('one batch ID survives a missing receipt · ' + outcome, async () => {
    await withWorkspaceFixture(async (ctx) => {
      const { page, created, row, versions, publish } = ctx
      await login(ctx)
      for (const kind of ['accepted', 'unknown', 'skipped'])
        created.push({ target: 'west', thread: row('batch-' + kind, '待归档 ' + kind) })
      versions.west.revision++
      publish()
      await page.locator('.thread-entry').filter({ hasText: '待归档 accepted' }).waitFor()
      const posts = [],
        reads = []
      let reveal = false
      let heldRead
      let memberState = 'unknown'
      await page.route('**/targets/west/batch', (route) => {
        posts.push(route.request().postDataJSON())
        return outcome === 'rejected'
          ? route.fulfill({
              status: 422,
              json: {
                detail: '批次未受理',
                code: 'INVALID_REQUEST',
                phase: 'before_dispatch',
                nextAction: 'correct',
              },
            })
          : hidden(route, outcome === 'ambiguous' ? 422 : 404)
      })
      await page.route('**/targets/west/batches/*', async (route) => {
        reads.push(route.request().url())
        const { batchId, action, connectionEpoch: epoch, items } = posts[0]
        const outcomes = { accepted: 'confirmed', unknown: memberState, skipped: 'skipped' }
        if (heldRead) await heldRead.promise
        if (!reveal) return hidden(route)
        return route.fulfill({
          json: {
            targetId: 'west',
            batchId,
            action,
            epoch,
            items: items.map(({ operationId, threadId }) => ({
              operationId,
              threadId,
              state: outcomes[threadId.split('-').at(-1)],
              reviewed: false,
              deleteBlock: null,
            })),
          },
        })
      })
      await button(page, '批量管理').click()
      await page.getByLabel('批量操作', { exact: true }).selectOption('archive')
      const select = (kind) => page.getByLabel('选择会话 待归档 ' + kind, { exact: true })
      for (const kind of ['accepted', 'unknown', 'skipped']) await select(kind).check()
      await button(page, '确认归档 3 项').click()
      const region = page.getByRole('region', { name: '批量操作结果' })
      await region.waitFor()
      assert.equal(posts.length, 1)
      const { batchId, items } = posts[0]
      assert.match(batchId, /^[0-9a-f-]{36}$/)
      assert.equal(new Set([batchId, ...items.map((item) => item.operationId)]).size, 4)
      await region.getByText(batchId, { exact: true }).waitFor()
      if (outcome === 'rejected') {
        assert.equal(await select('skipped').isEnabled(), true)
        assert.equal(
          await region
            .locator('li')
            .filter({ hasText: /已拒绝/ })
            .count(),
          3,
        )
        assert.equal(reads.length, 0)
        return
      }
      assert.equal(await select('skipped').isEnabled(), false)
      if (outcome === 'ambiguous') {
        await page.reload()
        await button(page, '批量管理').click()
        await page.getByLabel('批量操作', { exact: true }).selectOption('archive')
        assert.equal(await select('skipped').isEnabled(), false)
      }
      reveal = true
      await button(page, '核对批次').click()
      await region.getByText(/待归档 accepted · 已确认/).waitFor()
      await region.getByText(/待归档 skipped · 已跳过/).waitFor()
      await region.getByText(/待归档 unknown · 结果未知/).waitFor()
      await region.getByText(/已确认 1.*已跳过 1.*待核对 1/).waitFor()
      assert.equal(await select('skipped').isEnabled(), true)
      assert.equal(await select('skipped').isChecked(), false)
      assert.equal(await select('unknown').isEnabled(), false)
      // INT-042: a later 404 cannot promote the last accepted subset to a trusted receipt.
      reveal = false
      const missing = region.getByRole('alert')
      if (outcome === 'history before 404') heldRead = Promise.withResolvers()
      try {
        await Promise.all([
          page.waitForRequest('**/targets/west/batches/' + batchId),
          button(region, '核对批次').click(),
        ])
        if (outcome.startsWith('history')) {
          if (!heldRead) await missing.waitFor()
          const member = items.find((item) => item.threadId === 'batch-unknown')
          memberState = 'confirmed'
          ctx.commandRecords.push({
            targetId: 'west',
            threadId: member.threadId,
            operationId: member.operationId,
            action: 'archive',
            state: memberState,
            reviewed: false,
          })
          await button(page, '关闭批量管理').click()
          await ctx.openFullManagement('待归档 unknown')
          await button(ctx.menu, '核对管理操作').click()
          const history = page.getByRole('dialog', { name: '会话操作记录' })
          const record = history.locator('.operation-history-item').filter({ hasText: member.operationId })
          await record.getByText('已确认', { exact: true }).waitFor()
          await button(history, '关闭操作记录').click()
          await button(page, '批量管理').click()
          await page.getByLabel('批量操作', { exact: true }).selectOption('archive')
        }
      } finally {
        heldRead?.resolve()
        heldRead = undefined
      }
      await missing.waitFor()
      assert.equal(await missing.innerText(), '无法核实批次，请人工核对')
      assert.equal(await region.locator('li,[role=status]').count(), 0)
      assert.equal(await select('unknown').isEnabled(), false)
      assert.equal(await button(region, '核对批次').isEnabled(), true)
      reveal = true
      await button(region, '核对批次').click()
      await region.getByText(/待归档 accepted · 已确认/).waitFor()
      if (memberState === 'confirmed') {
        await region.getByText(/已确认 2.*已跳过 1.*待核对 0/).waitFor()
        assert.equal(await select('unknown').isEnabled(), true)
      } else {
        await region.getByText(/已确认 1.*已跳过 1.*待核对 1/).waitFor()
      }
      assert.equal(await missing.count(), 0)
      assert.equal(posts.length, 1)
      assert.ok(reads.length > 0 && reads.every((url) => url.endsWith('/batches/' + batchId)))
    })
  })
}
