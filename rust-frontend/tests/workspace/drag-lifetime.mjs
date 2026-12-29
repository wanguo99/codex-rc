import test from 'node:test'
import assert from 'node:assert/strict'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

for (const prompt of [false, true]) {
  test(`dragging a ${prompt ? 'prompt' : 'session'} cannot leave a preview on another account`, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, sessionRow, promptLibraries, controls } = ctx
      page.setDefaultTimeout(6000)
      ctx.updateAttention(false, undefined, false)
      promptLibraries[0].items = ['草稿甲', '草稿乙', '草稿丙']
      await loginWorkspace(ctx)
      const row = sessionRow('项目 A').locator('.thread-row.row-reorderable')
      if (prompt) {
        await row.click()
        await page.getByRole('button', { name: '常用提示词', exact: true }).click()
      }
      const source = prompt ? page.locator('.template-choice').first() : row
      const box = await source.boundingBox()
      await page.mouse.move(box.x + 12, box.y + 10)
      await page.mouse.down()
      await page.mouse.move(box.x + 12, box.y + box.height)
      const ghost = page.locator('.drag-preview')
      await ghost.waitFor()
      assert.ok((await ghost.textContent()).includes(prompt ? '草稿甲' : '项目 A'))
      // Keep the pointer down. Firefox can defer lostpointercapture until
      // the next pointer event, even after the source has been unmounted.
      const retained = []
      if (prompt) {
        await page.keyboard.press('Escape')
        await page.locator('.template-dialog').waitFor({ state: 'detached' })
        retained.push(await ghost.count())
      }
      await page.getByRole('button', { name: /用户账户菜单$/ }).press('Enter')
      await page.getByRole('menuitem', { name: '退出登录', exact: true }).press('Enter')
      await page.getByRole('heading', { name: '登录工作台' }).waitFor()
      retained.push(await ghost.count())
      controls.secondAccount = true
      await page.getByLabel('用户名', { exact: true }).fill('fixture')
      await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
      await page.getByRole('button', { name: '登录', exact: true }).press('Enter')
      await page.getByText('暂无连接可用，请前往连接管理配置。', { exact: true }).waitFor()
      retained.push(await ghost.count())
      await page.mouse.up()
      assert.deepEqual(retained, prompt ? [0, 0, 0] : [0, 0])
      assert.equal(await page.locator('.drag-preview,.sorting-rows,[data-drag-slot]').count(), 0)
      assert.equal(ctx.sessionOrderWrites.length, 0)
      assert.equal(ctx.commandWrites.length, 0)
      assert.deepEqual(
        promptLibraries.map(({ revision }) => revision),
        [0, 0],
      )
    }))
}

test('W15-178/186 reconnect replaces a dragged prompt without applying its text or order', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, promptLibraries, commandWrites } = ctx
    const data = promptLibraries[0]
    data.items = ['旧提示', '保留提示']
    await loginWorkspace(ctx)
    await page.getByRole('button', { name: '常用提示词', exact: true }).click()
    const choices = page.locator('.template-choice')
    const from = await choices.first().boundingBox()
    const to = await choices.last().boundingBox()
    await page.mouse.move(from.x + 10, from.y + 10)
    await page.mouse.down()
    await page.mouse.move(to.x + 10, to.y + 10)
    const ghost = page.locator('.drag-preview')
    assert.match(await ghost.textContent(), /旧提示/)
    data.revision++
    data.items = ['远端更新', '保留提示']
    const loaded = page.waitForResponse('**/api/v2/prompts')
    await page.evaluate(() => window.dispatchEvent(new Event('online')))
    assert.equal((await loaded).request().method(), 'GET')
    await choices.filter({ hasText: '远端更新' }).waitFor()
    assert.equal(await page.locator('.drag-preview,.sorting-rows,[data-drag-slot]').count(), 0)
    await page.mouse.up()
    assert.deepEqual(await choices.allTextContents(), ['远端更新', '保留提示'])
    assert.equal(data.revision, 1)
    const saved = page.waitForResponse(
      (reply) => reply.url().endsWith('/prompts') && reply.request().method() === 'PUT',
    )
    await page.mouse.move(from.x + 10, from.y + 10)
    await page.mouse.down()
    await page.mouse.move(to.x + 10, to.y + 10)
    assert.match(await ghost.textContent(), /远端更新/)
    await page.mouse.up()
    assert.ok((await saved).ok())
    assert.deepEqual(data.items, ['保留提示', '远端更新'])
    assert.equal(data.revision, 2)
    assert.deepEqual(commandWrites, [])
  }))

for (const phase of ['armed', 'moving']) {
  test(`W09-251: changing sort cancels the ${phase} pointer even when its row stays mounted`, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, sessionRow, sessionOrderWrites } = ctx
      page.setDefaultTimeout(6000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const sort = page.getByLabel('会话排序', { exact: true })
      const row = sessionRow('项目 A').locator('.thread-row.row-reorderable')
      const box = await row.boundingBox()
      await page.mouse.move(box.x + 10, box.y + 10)
      await page.mouse.down()
      if (phase === 'moving') {
        await page.mouse.move(box.x + 10, box.y + box.height)
        await page.locator('.drag-preview').waitFor()
      }
      const mode = (await sort.inputValue()) === 'title-asc' ? 'title-desc' : 'title-asc'
      await sort.selectOption(mode)
      assert.equal(await sort.inputValue(), mode)
      const target = await page
        .locator('.thread-entry:not(.drag-preview) .row-reorderable')
        .filter({ hasNotText: '项目 A' })
        .first()
        .boundingBox()
      await page.mouse.move(target.x + 20, target.y + target.height / 2)
      const previews = await page
        .locator('.drag-preview,.sorting-rows,[data-drag-slot],[data-session-key][style*="order:"]')
        .count()
      await page.mouse.up()
      await page.evaluate(
        () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
      )
      assert.equal(previews, 0)
      assert.equal(await sort.inputValue(), mode)
      assert.deepEqual(sessionOrderWrites, [])
    }))
}
