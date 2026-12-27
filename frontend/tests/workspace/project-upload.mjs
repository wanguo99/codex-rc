import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

async function open(ctx) {
  const { page } = ctx
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await ctx.sessionRow('项目 A').locator('.thread-row').click()
  await page.locator('.attachment-upload-toggle:enabled').waitFor()
  const editor = page.getByLabel('会话消息输入')
  await editor.fill('未发送的草稿')
  return editor
}

async function choose(page) {
  await page.getByLabel('更多附件选项').click()
  const [picker] = await Promise.all([
    page.waitForEvent('filechooser'),
    page.getByRole('button', { name: '上传到工程目录' }).click(),
  ])
  return picker
}

const file = (name) => ({ name, mimeType: 'application/octet-stream', buffer: Buffer.from([1, 2, 3]) })

test('W16-160,162,179: direct file selection cannot cross a work-directory update', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, versions, publish, commandWrites } = ctx
    let uploads = 0
    await page.route('**/project-files?*', (route) => {
      uploads++
      return route.abort()
    })
    const editor = await open(ctx)
    const picker = await choose(page)
    controls.controlStatusOverride = { cwd: '/fixture/changed' }
    const check = page.waitForResponse('**/targets/east/threads/shared/control')
    versions.east.revision++
    publish()
    await check
    await page.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
    )
    await picker.setFiles(file('original.bin'))
    await page.getByText(/工作目录已变化，请重新选择/).waitFor()
    assert.equal(uploads, 0)
    assert.equal(await editor.inputValue(), '未发送的草稿')
    assert.deepEqual(commandWrites, [])
  }))

test('W16-186,189,202: stub upload receipts cannot confirm a file or advance the batch', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, commandWrites } = ctx
      const uploads = []
      await page.route('**/project-files?*', async (route) => {
        const name = decodeURIComponent(route.request().headers()['x-rc-file-name'])
        uploads.push(name)
        await route.fulfill({ status: 201, headers: { 'X-RC-Stub': 'true' }, json: { name, size: 3 } })
      })
      const editor = await open(ctx)
      const picker = await choose(page)
      await picker.setFiles([file('first.bin'), file('second.bin')])
      await page.getByText(/已完成 0\/2.*first.bin.*暂不支持/).waitFor()
      assert.equal(await page.locator('.project-upload-progress').count(), 0)
      assert.deepEqual(uploads, ['first.bin'])
      assert.equal(await editor.inputValue(), '未发送的草稿')
      assert.deepEqual(commandWrites, [])
    },
    { hasTouch: true, viewport: { width: 375, height: 812 } },
  ))

async function holdPreview(page) {
  const gate = Promise.withResolvers()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.name))
  const bundle = /\/assets\/AttachmentPreview-[^/]+\.js$/
  const pending = page.waitForRequest(bundle)
  await page.route(bundle, async (route) => {
    await gate.promise
    await route.continue()
  })
  async function release() {
    const loaded = page.waitForResponse(bundle)
    gate.resolve()
    const response = await loaded
    assert.ok(response.ok())
    await response.finished()
  }
  return { pending, release, errors }
}

test('W16-005,083,086: a delayed preview keeps the narrow editor visible until the files mount', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, commandWrites } = ctx
      const { pending, release, errors } = await holdPreview(page)
      const editor = await open(ctx)
      const composer = page.locator('.chat .composer')
      const layout = () => composer.evaluate((el) => getComputedStyle(el).display)
      const initial = await layout()
      const preview = composer.locator('.attachment-preview')
      const name = 'held.txt'
      try {
        const [picker] = await Promise.all([
          page.waitForEvent('filechooser'),
          page.getByRole('button', { name: '添加附件', exact: true }).tap(),
        ])
        const png = Buffer.from(
          'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC',
          'base64',
        )
        await picker.setFiles([
          { name: 'held.png', mimeType: 'image/png', buffer: png },
          { name, mimeType: 'text/plain', buffer: Buffer.from('text') },
        ])
        await pending
        assert.equal(await composer.locator('.attachment-preview,.attached-files').count(), 0)
        assert.equal(await page.locator('.composer.has-attachments').count(), 0)
        assert.ok(await page.getByText('正在处理附件…', { exact: true }).isVisible())
        assert.ok(await composer.locator('button.send').isDisabled())
        assert.equal(await layout(), initial)
        assert.ok(await editor.isVisible())
      } finally {
        await release()
      }
      await preview.waitFor()
      const removeFile = page.getByRole('button', { name: '移除文件 ' + name, exact: true })
      await removeFile.waitFor()
      assert.equal(await layout(), 'flex')
      await preview.getByRole('button', { name: '移除', exact: true }).tap()
      assert.equal(await preview.count(), 0)
      assert.ok(await removeFile.isVisible())
      await removeFile.tap()
      await page.locator('.chat .composer.has-attachments').waitFor({ state: 'detached' })
      assert.equal(await layout(), initial)
      assert.equal(await editor.inputValue(), '未发送的草稿')
      assert.deepEqual(commandWrites, [])
      assert.deepEqual(errors, [])
    },
    { hasTouch: true, viewport: { width: 390, height: 844 } },
  ))

test('W16-012: dismiss a pending preview by changing the selected thread', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, commandWrites } = ctx
      const input = await open(ctx)
      const { pending, release, errors } = await holdPreview(page)
      async function select(name) {
        await ctx.showSessionList()
        await ctx.sessionRow(name).locator('.thread-row').click()
        await page.locator('.chat-heading').getByText(name, { exact: true }).waitFor()
      }
      try {
        const [picker] = await Promise.all([
          page.waitForEvent('filechooser'),
          page.getByRole('button', { name: '添加附件', exact: true }).click(),
        ])
        await picker.setFiles([{ name: 'expired.txt', mimeType: 'text/plain', buffer: Buffer.from('old') }])
        await pending
        await select('辅助项目')
        assert.equal(await input.inputValue(), '')
        await select('项目 A')
      } finally {
        await release()
      }
      await page.evaluate(
        () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
      )
      assert.equal(await page.locator('.chat .attached-file').count(), 0)
      assert.equal(await input.inputValue(), '未发送的草稿')
      assert.ok(await page.locator('.composer button.send').isEnabled())
      assert.deepEqual(commandWrites, [])
      assert.deepEqual(errors, [])
    },
    { holdVersions: () => true },
  ))
