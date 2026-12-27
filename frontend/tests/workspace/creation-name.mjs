import assert from 'node:assert/strict'
import { openSessionMenu, sessionActionList } from '../session-inspection.mjs'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

export async function assertCreationName(outcome, width) {
  await withWorkspaceFixture(async (ctx) => {
    const { page, lifecycleWrites, commandWrites } = ctx
    page.setDefaultTimeout(7500)
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    if (outcome !== 'confirmed') await page.setViewportSize({ width: width ?? 390, height: 812 })
    const refresh = outcome.startsWith('refresh')
    if (refresh) {
      await page.evaluate((before) => {
        const fetch = window.fetch.bind(window)
        window.fetch = async (url, init) => {
          const route = new URL(url, location.href)
          if (
            before &&
            route.pathname.endsWith('/operations') &&
            route.searchParams.get('threadId') === 'created-1'
          ) {
            window.waitingForRefresh = true
            return new Promise(() => {})
          }
          const response = await fetch(url, init)
          if (!before && route.pathname.endsWith('/created-1/rename')) {
            window.waitingForRefresh = true
            return new Promise(() => {})
          }
          return response
        }
      }, outcome === 'refresh-before')
    }
    const attempts = []
    await page.route('**/threads/*/rename', (route) => {
      const body = route.request().postDataJSON()
      attempts.push(body)
      assert.equal(new URL(route.request().url()).pathname.split('/').at(-2), 'created-1')
      if (outcome === 'refresh-unknown' && attempts.length === 1) {
        ctx.commandRecords.push({
          targetId: 'west',
          threadId: 'created-1',
          operationId: body.operationId,
          action: 'rename',
          state: 'unknown',
          reviewed: false,
        })
        return route.fulfill({ status: 503, json: { detail: '合成回执丢失' } })
      }
      if (outcome === 'unknown') return route.fulfill({ status: 503, json: { detail: '合成回执丢失' } })
      if (outcome === 'rejected')
        return route.fulfill({
          json: {
            targetId: 'west',
            threadId: 'created-1',
            operationId: body.operationId,
            action: 'rename',
            state: 'rejected',
            reviewed: false,
          },
        })
      return route.fallback()
    })
    const configure = outcome === 'confirmed' || outcome === 'model-rejected'
    const initialWrites = []
    await page.route('**/west/threads/created-1/settings', async (route) => {
      const body = route.request().postDataJSON()
      assert.equal(attempts.length, 1, 'name must be submitted before settings')
      initialWrites.push(body)
      const receipt = {
        targetId: 'west',
        threadId: 'created-1',
        action: 'settings',
        operationId: body.operationId,
        state: outcome === 'model-rejected' ? 'rejected' : 'confirmed',
        accepted: true,
        reviewed: false,
        updatedAt: 1,
      }
      ctx.commandRecords.push(receipt)
      await route.fulfill({ json: receipt })
    })
    await page.getByRole('button', { name: '新建会话', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
    await dialog.getByLabel('新建会话连接').selectOption('west')
    const model = dialog.getByLabel('初始模型')
    const effort = dialog.getByLabel('推理强度')
    await model.locator('option[value="fixture-next"]').waitFor({ state: 'attached' })
    assert.equal(await model.inputValue(), '')
    assert.ok(await effort.isDisabled())
    if (configure) {
      await model.selectOption('fixture-model')
      await effort.selectOption('medium')
      await model.selectOption('fixture-next')
      assert.equal(await effort.inputValue(), '')
      assert.equal(await effort.locator('option[value="medium"]').count(), 0)
      await effort.selectOption('high')
    }
    const name = dialog.getByLabel('会话名（可选）')
    await name.fill('例'.repeat(121))
    await dialog.getByRole('button', { name: '工作目录', exact: true }).click()
    await dialog.getByRole('button', { name: '加载更多目录' }).click()
    await dialog.getByRole('radio', { name: /west-page-two/ }).check()
    await dialog.getByRole('button', { name: '选择此目录', exact: true }).click()
    const create = dialog.getByRole('button', { name: '创建会话', exact: true })
    assert.ok(await create.isDisabled())
    await dialog.getByText(/120/).waitFor()
    await name.fill(outcome === 'blank' ? '   ' : '  合成会话名称  ')
    await create.evaluate((el) => {
      el.click()
      el.click()
    })
    if (refresh) {
      await page.waitForFunction(() => window.waitingForRefresh)
      const before = outcome === 'refresh-before'
      const unknown = outcome === 'refresh-unknown'
      assert.equal(attempts.length, before ? 0 : 1)
      await page.reload()
      const title = before || unknown ? '空白会话 1' : '合成会话名称'
      await page.getByRole('heading', { name: title, exact: true }).waitFor()
      assert.equal(attempts.length, before ? 0 : 1)
      if (!before) {
        const receipt = page.locator('.receipt-id').filter({ hasText: attempts[0].operationId })
        const inspect = page.getByRole('button', { name: '核对命名操作' })
        if (unknown) {
          await receipt.first().waitFor()
          const checked = page.waitForResponse((r) => r.url().includes('/operations?threadId=created-1'))
          await inspect.click()
          const response = await checked
          assert.ok(
            (await response.json()).items.some(
              (item) => item.operationId === attempts[0].operationId && item.state === 'unknown',
            ),
          )
          await receipt.first().waitFor()
          assert.equal(attempts.length, 1)
          ctx.commandRecords.find((item) => item.operationId === attempts[0].operationId).state = 'rejected'
        }
        if (await inspect.isVisible()) await inspect.click()
        await receipt.first().waitFor({ state: 'detached' })
      }
      if (before || unknown) {
        const actions = sessionActionList(await openSessionMenu(page))
        await actions.getByRole('button', { name: '重命名', exact: true }).click()
        const rename = page.getByRole('dialog', { name: '重命名会话' })
        await rename.getByLabel('新名称').fill('合成会话名称')
        await rename.getByRole('button', { name: '重命名会话' }).click()
        await page.getByRole('heading', { name: '合成会话名称', exact: true }).waitFor()
      }
      assert.equal(attempts.length, unknown ? 2 : 1)
      if (unknown) assert.notEqual(attempts[0].operationId, attempts[1].operationId)
      assert.equal(lifecycleWrites.filter((w) => w.path.endsWith('/threads')).length, 1)
      assert.equal(commandWrites.length, 0)
      return
    }
    if (outcome === 'unknown') await page.getByText(/名称待核对/).waitFor()
    if (outcome === 'rejected') await page.getByText(/会话已创建，名称未设置/).waitFor()
    await page
      .getByRole('heading', { name: configure ? '合成会话名称' : '空白会话 1', exact: true })
      .waitFor()
    assert.equal(lifecycleWrites.filter((w) => w.path.endsWith('/threads')).length, 1)
    if (configure) {
      if (outcome === 'model-rejected') await page.getByText(/会话已创建，模型设置未确认/).waitFor()
      assert.equal(initialWrites.length, 1)
      assert.ok(initialWrites[0].operationId)
      assert.notEqual(initialWrites[0].operationId, lifecycleWrites[0].body.operationId)
      assert.deepEqual(initialWrites[0], {
        connectionEpoch: 'west-epoch',
        operationId: initialWrites[0].operationId,
        model: 'fixture-next',
        effort: 'high',
      })
    } else assert.equal(initialWrites.length, 0)
    assert.equal(attempts.length, outcome === 'blank' ? 0 : 1)
    if (attempts.length) {
      assert.equal(attempts[0].name, '合成会话名称')
      assert.notEqual(attempts[0].operationId, lifecycleWrites[0].body.operationId)
      assert.equal(attempts[0].connectionEpoch, 'west-epoch')
    }
    assert.equal(commandWrites.length, 0)
  })
}
