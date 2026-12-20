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
    for (override of [
      { action: 'interrupt' },
      { threadId: 'other' },
      { targetId: 'west' },
      { operationId: '0'.repeat(32) },
    ]) {
      await Promise.all([page.waitForResponse('**/targets/east/operations/*'), check.click()])
      await page.locator('.composer').getByText(record.operationId, { exact: true }).waitFor()
      assert.equal(await editor.inputValue(), '')
    }
    override = {}
    await check.click()
    await check.waitFor({ state: 'detached' })
    assert.equal(posts.length, 1)
  })
})

for (const outcome of ['partial', 'rejected', 'ambiguous']) {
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
          : hidden(route, outcome === 'partial' ? 404 : 422)
      })
      await page.route('**/targets/west/batches/*', (route) => {
        reads.push(route.request().url())
        const { batchId, action, connectionEpoch: epoch, items } = posts[0]
        const outcomes = { accepted: 'confirmed', unknown: 'unknown', skipped: 'skipped' }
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
      assert.equal(posts.length, 1)
      assert.ok(reads.length > 0 && reads.every((url) => url.endsWith('/batches/' + batchId)))
    })
  })
}
