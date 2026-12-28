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

for (const inflight of [false, true])
  test('W16-193/195/196 · discard upload UI on a replacement config · inflight=' + inflight, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, versions, targets, commandWrites, preferences, controls } = ctx
      preferences.east.scope = null
      preferences.east.writable = false
      page.setDefaultTimeout(8000)
      const hold = Promise.withResolvers()
      const posts = []
      await page.route('**/project-files?*', async (r) => {
        posts.push(r.request().headers()['x-rc-file-name'])
        if (inflight) await hold.promise
        return r.fulfill({ status: 201, json: { name: 'private.bin', size: 3 } })
      })
      const input = await open(ctx)
      await controls.waitForLiveSelection('east', 'shared')
      const picker = await choose(page)
      const toggle = page.getByLabel('更多附件选项')
      const done = page.getByText(/private\.bin/)
      try {
        await Promise.all([page.waitForRequest('**/project-files?*'), picker.setFiles(file('private.bin'))])
        if (inflight) await page.locator('.project-upload-progress').waitFor()
        else await page.getByText('已上传到工程目录 · private.bin').waitFor()
        const target = targets.find((t) => t.id === 'east')
        target.configRevision++
        versions.west.epoch = 'peer-2'
        ctx.publish()
        await page.waitForFunction(
          (value) => history.state?.codexRcOpenSession?.revision === value,
          target.configRevision,
        )
      } finally {
        hold.resolve()
      }
      await toggle.and(page.locator(':enabled')).waitFor()
      assert.equal(await input.inputValue(), '')
      assert.equal(await page.locator('.project-upload-progress').count(), 0)
      assert.equal(await done.count(), 0, 'filename from the previous config should disappear')
      assert.deepEqual(posts, ['private.bin'])
      assert.deepEqual(commandWrites, [])
    }),
  )
