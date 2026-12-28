import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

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

const control = '**/targets/east/threads/shared/control'
const operations = '**/targets/east/operations?threadId=shared'
const message = '未发送的草稿'
const success = '已上传到工程目录 · original.bin'

for (const destination of ['changed', 'stable', 'revoked', 'cancelled', 'switched']) {
  test('W16-154/162/179/191/193/195 · hold the last part of a read before upload · ' + destination, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, controls, versions, commandWrites, sessionRow } = ctx
      page.setDefaultTimeout(8000)
      const posts = []
      await page.route('**/project-files?*', (r) => {
        posts.push([r.request().method(), r.request().headers()['x-rc-file-name']])
        return r.fulfill({ status: 201, json: { name: 'original.bin', size: 3 } })
      })
      const editor = await open(ctx)
      await controls.waitForLiveSelection('east', 'shared')
      const picker = await choose(page)
      const hold = Promise.withResolvers()
      if (destination === 'changed') controls.controlStatusOverride = { cwd: '/fixture/replacement' }
      await page.route(operations, async (r) => {
        await hold.promise
        return r.fallback()
      })
      try {
        const [current, query] = await Promise.all([
          page.waitForResponse(control),
          page.waitForRequest(operations),
          Promise.resolve().then(() => {
            versions.west.epoch = 'peer-replaced'
            ctx.publish()
          }),
        ])
        assert.equal(query.method(), 'GET')
        const { thread } = await current.json()
        assert.equal(thread.id, 'shared')
        if (destination === 'changed') assert.equal(thread.cwd, '/fixture/replacement')
        await picker.setFiles(file('original.bin'))
        await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
        const upload = page.getByRole('progressbar', { name: '工程文件上传进度' })
        assert.deepEqual(posts, [], 'no upload using the earlier control while its replacement is incomplete')
        assert.ok(await upload.isVisible(), 'the selected file must remain cancellable')
        await page.getByText('正在核对工作目录…', { exact: true }).waitFor()
        if (destination === 'revoked') {
          ctx.targets.find((t) => t.id === 'east').manageable = false
          versions.west.epoch = 'peer-revoked'
          ctx.publish()
          await sessionRow('项目 A').waitFor({ state: 'detached' })
        } else if (destination === 'cancelled') {
          await page.locator('.project-upload-progress').getByRole('button', { name: '取消' }).click()
          await page.getByText(/已完成 0\/1.*已取消上传/).waitFor()
        } else if (destination === 'switched') {
          await sessionRow('项目 B').locator('.thread-row').click()
          await page.locator('.chat-heading').getByText('项目 B', { exact: true }).waitFor()
          assert.equal(await upload.count(), 0)
        }
      } finally {
        hold.resolve()
      }
      if (destination === 'revoked') {
        await sessionRow('项目 A').waitFor({ state: 'detached' })
        assert.equal(await page.getByText(success).count(), 0)
      } else if (destination === 'switched') {
        await page.locator('.attachment-upload-toggle:enabled').waitFor()
        assert.equal(await page.getByText(/original\.bin/).count(), 0)
      } else {
        const expected =
          destination === 'changed'
            ? /工作目录已变化，请重新选择/
            : destination === 'cancelled'
              ? /已完成 0\/1.*已取消上传/
              : success
        await page.getByText(expected).waitFor()
        assert.equal(await editor.inputValue(), message)
        assert.ok(await page.getByLabel('更多附件选项').isEnabled())
      }
      assert.deepEqual(posts, destination === 'stable' ? [['POST', 'original.bin']] : [])
      assert.deepEqual(commandWrites, [])
    }),
  )
}
