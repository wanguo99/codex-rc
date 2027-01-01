import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const action = (page, name) => page.getByRole('button', { name, exact: true })
async function paste(editor, names) {
  const prevented = await editor.evaluate((textarea, names) => {
    const data = new DataTransfer()
    data.setData('text/plain', '不要当作消息')
    for (const name of names) data.items.add(new File(['sample'], name, { type: 'text/plain' }))
    const event = new Event('paste', { bubbles: true, cancelable: true })
    Object.defineProperty(event, 'clipboardData', { value: data })
    textarea.dispatchEvent(event)
    return event.defaultPrevented
  }, names)
  assert.ok(prevented)
}
async function open(ctx) {
  const { page } = ctx
  page.setDefaultTimeout(6000)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  const openSession = async (title) => {
    await ctx.sessionRow(title).locator('.thread-row').click()
    await page.locator('.chat-heading').getByText(title, { exact: true }).waitFor()
    await page.locator('.attach-button:enabled').waitFor()
  }
  await openSession('项目 A')
  const editor = page.getByLabel('会话消息输入')
  await editor.fill('草稿甲')
  return { editor, openSession }
}

for (const change of ['session', 'account', 'clear device']) {
  test('W16-012,014–016,021 a delayed paste cannot restore old files after ' + change, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, versions, preferences } = ctx
      const { editor, openSession } = await open(ctx)
      const writes = []
      page.on('request', (request) => {
        if (request.url().includes('/project-files?')) writes.push(request.method())
      })
      await paste(editor, ['kept.txt'])
      const kept = action(page, '移除文件 kept.txt')
      await kept.waitFor()
      await page.evaluate(() => {
        const original = File.prototype.arrayBuffer
        window.reads = []
        File.prototype.arrayBuffer = async function () {
          window.reads.push(this.name)
          const bytes = await original.call(this)
          if (this.name === 'delayed.txt')
            await new Promise((resolve) => {
              window.continueRead = resolve
            })
          return bytes
        }
      })
      await paste(editor, ['delayed.txt', 'never.txt'])
      await page.waitForFunction(() => !!window.continueRead)
      assert.equal(await editor.inputValue(), '草稿甲')
      assert.ok((await kept.isDisabled()) && (await action(page, '添加附件').isDisabled()))
      assert.ok(await page.locator('button.send').isDisabled())
      if (change === 'session') {
        await openSession('项目 B')
        assert.equal(await editor.inputValue(), '')
        assert.equal(await kept.count(), 0)
        await editor.fill('草稿乙')
        await paste(editor, ['peer.txt'])
        await action(page, '移除文件 peer.txt').waitFor()
        await openSession('项目 A')
        assert.equal(await editor.inputValue(), '草稿甲')
        assert.ok(await kept.isVisible())
      } else {
        if (change === 'account') {
          preferences.east.scope = 'c'.repeat(64)
          versions.east.preferencesRevision = 1
          versions.east.revision++
          versions.west.epoch = 'west-renewed'
          ctx.publish()
          await page.waitForFunction(
            (scope) => history.state?.codexRcOpenSession?.account === scope,
            preferences.east.scope,
          )
        } else {
          await page.getByRole('button', { name: /用户账户菜单$/ }).click()
          await page.getByRole('menuitem', { name: '用户资料', exact: true }).click()
          page.once('dialog', (dialog) => dialog.accept())
          await action(page, '清除本设备界面数据').click()
          await page.getByText('已清除本设备的工作区缓存和草稿。').waitFor()
          await page.keyboard.press('Escape')
        }
        await page.locator('.attach-button:enabled').waitFor()
        assert.equal(await kept.count(), 0)
        assert.equal(await editor.inputValue(), '')
      }
      await editor.fill('新的输入')
      await paste(editor, ['current.txt'])
      const current = action(page, '移除文件 current.txt')
      await current.waitFor()
      const reads = await page.evaluate(async () => {
        window.continueRead()
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
        return window.reads
      })
      assert.deepEqual(
        reads,
        change === 'session' ? ['delayed.txt', 'peer.txt', 'current.txt'] : ['delayed.txt', 'current.txt'],
      )
      assert.equal(await editor.inputValue(), '新的输入')
      assert.ok(await current.isVisible())
      assert.equal(await kept.count(), change === 'session' ? 1 : 0)
      assert.equal(await page.locator('.attached-file').count(), change === 'session' ? 2 : 1)
      assert.equal(await page.getByText(/delayed\.txt|never\.txt/).count(), 0)
      assert.deepEqual([writes, ctx.commandWrites, ctx.lifecycleWrites], [[], [], []])
    }),
  )
}

test('W15-101 W16-002: a restored target keeps the saved draft until preferences verify its owner', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, versions, preferences, targets, sessionRow } = ctx
    const { editor, openSession } = await open(ctx)
    const target = targets.find((entry) => entry.id === 'east')
    const add = action(page, '添加附件')
    const kept = action(page, '移除文件 saved.txt')
    await page.waitForFunction(
      (scope) => history.state?.codexRcOpenSession?.account === scope,
      preferences.east.scope,
    )
    await paste(editor, ['saved.txt'])
    await kept.waitFor()
    await openSession('项目 B')
    const row = sessionRow('项目 A').locator('.thread-row')
    // An offline but still manageable target drops out of the live index.
    // A reconnect can restore it with the exact same generation.
    const current = versions.east
    const release = Promise.withResolvers()
    target.connectionState = 'offline'
    delete versions.east
    ctx.publish()
    await row.waitFor({ state: 'detached' })
    await page.route('**/targets/east/preferences*', async (route) => {
      await release.promise
      await route.fallback()
    })
    try {
      const preferencesRead = page.waitForRequest('**/targets/east/preferences*')
      target.connectionState = 'online'
      versions.east = { ...current, revision: current.revision + 1 }
      ctx.publish()
      await preferencesRead
      await row.click()
      await page.locator('.chat-heading').getByText('项目 A', { exact: true }).waitFor()
      // Control is already permitted for this target. The independent project
      // upload entry can open, while the composer must protect retained input.
      await page.locator('.attachment-upload-toggle:enabled').waitFor()
      assert.equal(await editor.isDisabled(), true)
      assert.equal(await editor.inputValue(), '')
      assert.equal(await kept.count(), 0)
      assert.equal(await add.isDisabled(), true)
    } finally {
      release.resolve()
    }
    await kept.waitFor()
    assert.equal(await editor.inputValue(), '草稿甲')
    const picking = page.waitForEvent('filechooser')
    await add.click()
    await (
      await picking
    ).setFiles({
      name: 'new.txt',
      mimeType: 'text/plain',
      buffer: Buffer.from('new file'),
    })
    await action(page, '移除文件 new.txt').waitFor()
    assert.ok(await kept.isVisible())
    assert.equal(await editor.inputValue(), '草稿甲')
    assert.equal(ctx.commandWrites.length, 0)
  }))
