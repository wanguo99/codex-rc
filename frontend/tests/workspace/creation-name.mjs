import assert from 'node:assert/strict'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

export async function assertCreationName(outcome) {
  await withWorkspaceFixture(async (ctx) => {
    const { page, lifecycleWrites, commandWrites } = ctx
    page.setDefaultTimeout(7500)
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    if (outcome !== 'confirmed') await page.setViewportSize({ width: 390, height: 812 })
    const attempts = []
    await page.route('**/threads/*/rename', (route) => {
      const body = route.request().postDataJSON()
      attempts.push(body)
      assert.equal(new URL(route.request().url()).pathname.split('/').at(-2), 'created-1')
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
    await page.getByRole('button', { name: '新建会话', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
    await dialog.getByLabel('新建会话连接').selectOption('west')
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
    if (outcome === 'unknown') await page.getByText(/名称待核对/).waitFor()
    if (outcome === 'rejected') await page.getByText(/会话已创建，名称未设置/).waitFor()
    await page
      .getByRole('heading', { name: outcome === 'confirmed' ? '合成会话名称' : '空白会话 1', exact: true })
      .waitFor()
    assert.equal(lifecycleWrites.filter((w) => w.path.endsWith('/threads')).length, 1)
    assert.equal(attempts.length, outcome === 'blank' ? 0 : 1)
    if (attempts.length) {
      assert.equal(attempts[0].name, '合成会话名称')
      assert.notEqual(attempts[0].operationId, lifecycleWrites[0].body.operationId)
      assert.equal(attempts[0].connectionEpoch, 'west-epoch')
    }
    assert.equal(commandWrites.length, 0)
  })
}
