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
