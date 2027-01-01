import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

test('H101: authorization change stops a batch and a verified user reselects explicitly', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, commandWrites } = ctx
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    const composer = page.getByLabel('会话消息输入')
    await composer.fill('普通草稿')
    const files = []
    const lost = '授权已变化，请重新登录。'
    await page.route('**/project-files?*', (route) => {
      const headers = route.request().headers()
      const name = headers['x-rc-file-name']
      files.push(name)
      return files.length === 2
        ? route.fulfill({ status: 403, json: { code: 'HTTP_403', detail: lost } })
        : route.fulfill({
            status: 201,
            json: { name, size: 7, projectDirectoryVersion: headers['x-rc-project-directory-version'] },
          })
    })
    const open = async () => {
      await page.getByRole('button', { name: '更多附件选项', exact: true }).click()
      const picker = page.waitForEvent('filechooser')
      await page.getByRole('button', { name: '上传到工程目录', exact: true }).click()
      return picker
    }
    const file = (name) => ({ name, mimeType: 'application/octet-stream', buffer: Buffer.from('fixture') })
    await (await open()).setFiles(['ok.bin', 'held.bin', 'skip.bin'].map(file))
    await page.getByText('已完成 1/3，已停止 · held.bin · ' + lost).waitFor()
    assert.equal(await composer.inputValue(), '普通草稿')
    const picker = await open()
    assert.deepEqual(files, ['ok.bin', 'held.bin'])
    await picker.setFiles(file('held.bin'))
    await page.getByText('已上传到工程目录 · held.bin').waitFor()
    assert.deepEqual(files, ['ok.bin', 'held.bin', 'held.bin'])
    assert.equal(commandWrites.length, 0)
  }))
