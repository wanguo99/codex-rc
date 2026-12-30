import assert from 'node:assert/strict'
import test from 'node:test'
import { fixtureDeployment } from '../fixture-deployment.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const text = '待发送草稿'
const button = (root, name) => root.getByRole('button', { name, exact: true })
const focused = (element) => element.evaluate((node) => document.activeElement === node)

async function cancelOffer(ctx, action) {
  const { page } = ctx
  page.setDefaultTimeout(6000)
  const uploads = []
  page.on('request', (request) => {
    if (new URL(request.url()).pathname.endsWith('/project-files')) uploads.push(request.method())
  })
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await ctx.sessionRow('项目 A').locator('.thread-row').click()
  await ctx.controls.waitForLiveSelection('east', 'shared')
  await page.locator('.attachment-upload-toggle:enabled').waitFor()
  const editor = page.getByLabel('会话消息输入')
  const trigger = button(page, '添加附件')
  const panel = page.getByRole('dialog', { name: '附件超限' })
  const cancel = button(panel, '取消')
  await editor.fill(text)

  // Resolve an actual file read after the launcher has been disabled for at least a paint.
  await page.evaluate(() => {
    const read = File.prototype.arrayBuffer
    const gate = new Promise((resolve) => (window.resumeAttachmentRead = resolve))
    File.prototype.arrayBuffer = async function () {
      if (this.name === 'a') {
        File.prototype.arrayBuffer = read
        await gate
      }
      return read.call(this)
    }
  })
  if (action === 'paste') {
    await editor.focus()
    await editor.evaluate((element) => {
      const data = new DataTransfer()
      data.items.add(new File(['1'], 'a', { type: 'text/plain' }))
      data.items.add(new File(['123456789'], 'over.txt', { type: 'text/plain' }))
      const event = new Event('paste', { bubbles: true, cancelable: true })
      Object.defineProperty(event, 'clipboardData', { value: data })
      element.dispatchEvent(event)
    })
  } else {
    const [picker] = await Promise.all([page.waitForEvent('filechooser'), trigger.press('Enter')])
    assert.ok(await focused(trigger))
    await picker.setFiles([
      { name: 'a', mimeType: 'text/plain', buffer: Buffer.from('1') },
      { name: 'over.txt', mimeType: 'text/plain', buffer: Buffer.from('123456789') },
    ])
  }
  await page.getByText('正在处理附件…', { exact: true }).waitFor()
  await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
  assert.ok(await trigger.isDisabled())
  if (action === 'refocus') await editor.focus()
  const returnsToEditor = action === 'paste' || action === 'refocus'
  if (returnsToEditor) assert.ok(await focused(editor))
  await page.evaluate(() => window.resumeAttachmentRead())
  await cancel.waitFor()
  assert.ok(await focused(cancel))
  assert.match(await panel.innerText(), /over\.txt/)
  if (action === 'escape') await page.keyboard.press('Escape')
  else if (action === 'backdrop') await page.locator('.modal-scrim').click({ position: { x: 2, y: 2 } })
  else await cancel.click()
  await panel.waitFor({ state: 'detached' })
  assert.ok(await trigger.isEnabled())
  assert.ok(await focused(returnsToEditor ? editor : trigger))
  assert.equal(await editor.inputValue(), text)
  const inline = page.locator('.composer .attached-file')
  assert.equal(await inline.count(), 1)
  assert.ok(await inline.getByText('a', { exact: true }).isVisible())
  assert.deepEqual([uploads, ctx.commandWrites, ctx.interactionWrites, ctx.windowWrites], [[], [], [], []])
}

for (const action of ['cancel', 'escape', 'backdrop', 'refocus', 'paste']) {
  test('W16-175/176/177 · dismissed overflow returns focus to the last launcher · ' + action, () =>
    withWorkspaceFixture((ctx) => cancelOffer(ctx, action), {
      deployment: () => fixtureDeployment({ messageLimits: { textFileBytes: 5, projectFileBytes: 24 } }),
    }),
  )
}
