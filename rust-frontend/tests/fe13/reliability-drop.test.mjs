import assert from 'node:assert/strict'
import { mkdtemp, writeFile, unlink, rmdir } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { engine } from '../fixture-browser.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

async function dropInEditor(run) {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    page.setDefaultTimeout(6000)
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.locator('.attach-button:enabled').waitFor()
    const editor = page.getByLabel('会话消息输入')
    const url = page.url()
    const draft = '仍未发送的草稿'
    await editor.fill(draft)
    const events = []
    page.context().on('page', () => events.push('window'))
    page.on('framenavigated', (frame) => {
      if (frame === page.mainFrame()) events.push('navigation')
    })
    page.on('request', (request) => {
      if (/\/(project-files|messages|queue)(?:[/?]|$)/.test(request.url())) events.push(request.method())
    })
    const result = await run(page, editor)
    assert.equal(page.url(), url)
    assert.equal(await editor.inputValue(), draft)
    assert.equal(await page.locator('.attached-file,.project-upload-progress').count(), 0)
    assert.deepEqual([events, ctx.commandWrites, ctx.lifecycleWrites], [[], [], []])
    assert.equal(page.context().pages().length, 1)
    assert.deepEqual(result, [true, true])
  })
}

test('FE13.6 file drops are blocked only in the editor, native text dragging is preserved', () =>
  dropInEditor(async (_page, editor) => {
    const results = await editor.evaluate((textarea) => {
      function send(target, files) {
        const data = new DataTransfer()
        data.setData('text/plain', '拖放文字')
        if (files) data.items.add(new File(['sample'], 'drag.txt', { type: 'text/plain' }))
        return ['dragover', 'drop'].map((type) => {
          const event = new Event(type, { bubbles: true, cancelable: true })
          Object.defineProperty(event, 'dataTransfer', { value: data })
          target.dispatchEvent(event)
          return event.defaultPrevented
        })
      }
      return [send(textarea, true), send(textarea, false), send(document.body, true)]
    })
    assert.deepEqual(results.slice(1), [
      [false, false],
      [false, false],
    ])
    return results[0]
  }))

if (engine === 'chromium')
  test('FE13.6 a trusted Chromium file drop cannot open a local file in a new tab', async (t) => {
    const dir = await mkdtemp(join(tmpdir(), 'rc-drop-'))
    const file = join(dir, 'synthetic.txt')
    await writeFile(file, 'fixture', { mode: 0o600 })
    t.after(async () => {
      await unlink(file)
      await rmdir(dir)
    })
    await dropInEditor(async (page, editor) => {
      await page.evaluate(() => {
        window.prevented = []
        for (const type of ['dragover', 'drop'])
          window.addEventListener(type, (event) => {
            if (event.isTrusted && event.dataTransfer?.types.includes('Files'))
              window.prevented[type === 'dragover' ? 0 : 1] = event.defaultPrevented
          })
      })
      const session = await page.context().newCDPSession(page)
      const { x, y, width, height } = await editor.boundingBox()
      for (const type of ['dragEnter', 'dragOver', 'drop']) {
        await session.send('Input.dispatchDragEvent', {
          type,
          x: x + width / 2,
          y: y + height / 2,
          data: { items: [], files: [file], dragOperationsMask: 1 },
        })
      }
      await session.detach()
      // Chromium can create the local-file tab after dispatchDragEvent returns.
      await page
        .context()
        .waitForEvent('page', { timeout: 500 })
        .catch((error) => {
          if (error.name !== 'TimeoutError') throw error
        })
      return page.evaluate(() => window.prevented)
    })
  })
