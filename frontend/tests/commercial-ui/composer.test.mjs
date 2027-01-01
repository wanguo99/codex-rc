import assert from 'node:assert/strict'
import test from 'node:test'
import { fixtureDeployment } from '../fixture-deployment.mjs'
import { onNextMessagePreflight } from '../workspace/message-preflight.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

async function chat(run, beforeLogin) {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, updateAttention } = ctx
    page.setDefaultTimeout(6000)
    updateAttention(false, undefined, false)
    beforeLogin?.(ctx)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    const editor = page.getByLabel('会话消息输入')
    const send = page.locator('button.send')
    await page.locator('.attach-button:enabled').waitFor()
    await run({ ...ctx, editor, send })
  })
}

async function attachFile(page) {
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    page.getByRole('button', { name: '添加附件', exact: true }).click(),
  ])
  await chooser.setFiles({ name: 'fixture.txt', mimeType: 'text/plain', buffer: Buffer.from('模拟文本') })
}

async function attachImage(editor, mixed = false, dimensions) {
  const { url, handled } = await editor.evaluate(
    (el, { includeFiles, dimensions }) => {
      const canvas = document.createElement('canvas')
      if (dimensions) Object.assign(canvas, dimensions)
      const url = canvas.toDataURL('image/png')
      const bytes = Uint8Array.from(atob(url.split(',')[1]), (c) => c.charCodeAt(0))
      const data = new DataTransfer()
      data.items.add(new File([bytes], 'fixture.png', { type: 'image/png' }))
      if (includeFiles) {
        data.items.add(new File(['日志'], '测试.log'))
        data.items.add(new File(['abc'], 'fixture.txt', { type: 'text/plain' }))
        data.items.add('file:///fixture.txt', 'text/plain')
      }
      // Firefox drops files passed to the synthetic ClipboardEvent constructor.
      // Supply a real DataTransfer on this event only, leaving the editor's paste handler intact.
      const event = new ClipboardEvent('paste', { bubbles: true, cancelable: true })
      Object.defineProperty(event, 'clipboardData', { value: data })
      el.dispatchEvent(event)
      return { url, handled: event.defaultPrevented }
    },
    { includeFiles: mixed, dimensions },
  )
  assert.equal(handled, true, 'The composer must handle the image paste')
  return url
}

for (const outcome of ['confirmed', 'preflight', 'rejected', 'unknown']) {
  test('composer freezes text and attachments before delayed preflight · ' + outcome, async () => {
    await chat(async ({ page, editor, send, commandWrites, a }) => {
      await attachFile(page)
      await page.locator('.attached-file').waitFor()
      const image = await attachImage(editor)
      await page.locator('.attachment-thumb').waitFor()
      await editor.fill('第一条')
      await onNextMessagePreflight(page, async (route) => {
        await new Promise((resolve) => setTimeout(resolve, 650))
        if (outcome === 'preflight') {
          return route.fulfill({
            json: {
              targetId: 'east',
              threadId: 'shared',
              epoch: 'east-epoch',
              thread: { ...a, canSend: false },
            },
          })
        }
        return route.fallback()
      })
      if (outcome === 'rejected' || outcome === 'unknown') {
        await page.route('**/targets/east/threads/shared/messages', (route) => {
          commandWrites.push({ body: route.request().postDataJSON() })
          return route.fulfill(
            outcome === 'unknown'
              ? { status: 404, json: { detail: '无法披露' } }
              : {
                  status: 422,
                  json: {
                    detail: '写前拒绝',
                    code: 'INVALID_REQUEST',
                    phase: 'before_dispatch',
                    nextAction: 'correct',
                  },
                },
          )
        })
      }
      await send.click()
      const bubble = page.locator('.message.user').filter({ hasText: '第一条' })
      await bubble.getByRole('status', { name: '发送中' }).waitFor()
      assert.match(await bubble.locator('.bubble').textContent(), /文件附件 fixture.txt\n模拟文本/)
      assert.ok(!(await bubble.locator('.bubble').textContent()).includes('[image]'))
      await bubble.getByAltText('会话图片', { exact: true }).waitFor()
      assert.equal(commandWrites.length, 0)
      assert.equal(await editor.inputValue(), '')
      assert.equal(await page.locator('.composer .attached-file,.composer .attachment-thumb').count(), 0)
      await editor.focus()
      await page.keyboard.insertText('第二条')
      await page.locator('button.send[aria-busy=false]').waitFor()
      assert.equal(await editor.inputValue(), '第二条')
      assert.equal(commandWrites.length, outcome === 'preflight' ? 0 : 1)
      if (commandWrites.length) {
        const { body } = commandWrites[0]
        assert.equal(body.text, '第一条')
        assert.equal(body.connectionEpoch, 'east-epoch')
        assert.equal(body.expectedTurnId, null)
        assert.deepEqual(body.files, [{ name: 'fixture.txt', content: '模拟文本' }])
        assert.equal(body.images.length, 1)
        assert.match(body.images[0], /^data:image\/png;base64,/)
        assert.equal(body.images[0], image)
      }
      const recover = page.getByRole('button', { name: '找回未发送草稿' })
      if (outcome === 'rejected' || outcome === 'preflight') {
        await bubble.getByRole('status', { name: '发送失败' }).waitFor()
        assert.equal(await bubble.count(), 1)
        assert.equal(await recover.count(), 0)
        assert.equal(await editor.inputValue(), '第二条')
        assert.equal(await page.locator('.composer .attached-file,.composer .attachment-thumb').count(), 0)
        if (outcome === 'rejected') {
          await bubble.getByRole('button', { name: '发送失败' }).click()
          const next = page.waitForRequest('**/targets/east/threads/shared/messages')
          await page.getByRole('button', { name: '重新发送', exact: true }).click()
          const { operationId, ...payload } = (await next).postDataJSON()
          const { operationId: first, ...original } = commandWrites[0].body
          assert.notEqual(operationId, first)
          assert.deepEqual(payload, original)
          assert.equal(await editor.inputValue(), '第二条')
          await bubble.getByRole('button', { name: '发送失败' }).waitFor()
          await page.clock.setFixedTime(new Date(Date.now() + 16 * 60_000))
          await bubble.getByRole('button', { name: '发送失败' }).click()
          await page.getByRole('button', { name: '重新发送', exact: true }).click()
          await page.getByText(/附件已过期/).waitFor()
          assert.equal(commandWrites.length, 2)
        }
      } else {
        assert.equal(await recover.count(), 0)
        if (outcome === 'unknown') {
          await bubble.getByRole('status', { name: '发送结果待核对' }).waitFor()
          await page
            .locator('.composer')
            .getByText(commandWrites[0].body.operationId, { exact: true })
            .waitFor()
          assert.equal(await send.isEnabled(), false)
          const storage = await page.evaluate(() => JSON.stringify({ ...sessionStorage }))
          for (const content of ['第一条', '第二条', '模拟文本', 'fixture.txt', 'data:image/'])
            assert.ok(!storage.includes(content))
        } else {
          await bubble.locator('.message-delivery').waitFor({ state: 'detached' })
          assert.equal(await bubble.count(), 1)
        }
      }
    })
  })
}

test('composer arrows follow reflow and edit a recalled multiline message until Escape', async () => {
  await chat(async ({ page, editor, commandWrites }) => {
    const lines = '第一行\n第二行\n第三行'
    await editor.fill(lines)
    await Promise.all([page.waitForRequest('**/targets/east/threads/shared/messages'), editor.press('Enter')])
    await page.locator('button.send[aria-busy=false]').waitFor()

    const draft = '这段文字在手机上折行，在宽屏上只占一行。'.repeat(2)
    await page.setViewportSize({ width: 360, height: 760 })
    await editor.fill(draft)
    await editor.evaluate((el) => el.setSelectionRange(0, 0))
    await editor.press('ArrowUp')
    assert.equal(await editor.inputValue(), draft)
    await page.setViewportSize({ width: 1600, height: 900 })
    await page.waitForFunction(() => {
      const input = document.querySelector('.composer-editor textarea')
      return input.clientHeight < 2 * parseFloat(getComputedStyle(input).lineHeight)
    })
    await editor.press('ArrowUp')
    assert.equal(await editor.inputValue(), lines)
    await editor.evaluate((el) => el.setSelectionRange(1, 1))
    await editor.press('ArrowDown')
    assert.equal(await editor.inputValue(), lines)
    assert.equal(await editor.evaluate((el) => el.selectionStart), 5)
    await editor.press('ArrowUp')
    assert.equal(await editor.evaluate((el) => el.selectionStart), 1)
    await editor.press('Escape')
    assert.equal(await editor.inputValue(), draft)
    assert.equal(commandWrites.length, 1)
  })
})

test('composer and prompt library use trimmed Unicode code points, IME, paste and mobile recall', async () => {
  await chat(async ({ page, editor, send, commandWrites, promptLibraries }) => {
    const count = page.locator('.composer .draft-count')
    await editor.fill('\u0085 \t\n　')
    assert.equal(await send.isEnabled(), false)
    await editor.fill('  ' + '汉'.repeat(64000) + '\u0085')
    await count.getByText(/64000/).waitFor()
    assert.equal(await send.isEnabled(), true)
    await editor.fill('汉'.repeat(64001))
    assert.equal(await send.isEnabled(), false)
    await page
      .locator('.composer')
      .getByText(/超出 1 字/)
      .waitFor()
    await editor.press('Enter')
    assert.equal(commandWrites.length, 0)
    await editor.fill('e\u0301')
    assert.match(await count.innerText(), /^2\s/)
    await editor.dispatchEvent('compositionstart')
    await editor.press('Enter')
    assert.equal(await send.isEnabled(), false)
    await editor.dispatchEvent('compositionend')
    assert.equal(commandWrites.length, 0)
    const emoji = '😀'.repeat(8001)
    await editor.fill('')
    await page.evaluate((text) => {
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: { readText: async () => text },
      })
    }, emoji)
    await page.getByRole('button', { name: '粘贴文字、图片或文件' }).click()
    await count.getByText(/8001/).waitFor()
    assert.equal((await editor.inputValue()).length, 16002)
    await Promise.all([page.waitForRequest('**/targets/east/threads/shared/messages'), editor.press('Enter')])
    await page.locator('button.send[aria-busy=false]').waitFor()
    assert.equal(commandWrites.length, 1)
    assert.equal(commandWrites[0].body.text === emoji, true)
    await page.setViewportSize({ width: 390, height: 844 })
    await editor.fill('未发送的内容')
    await editor.evaluate((el) => el.setSelectionRange(1, 4, 'backward'))
    await page.getByRole('button', { name: '上一条历史输入' }).click()
    assert.equal((await editor.inputValue()) === emoji, true)
    await page.setViewportSize({ width: 375, height: 480 })
    await page.getByRole('button', { name: '下一条历史输入' }).click()
    assert.deepEqual(
      await editor.evaluate((el) => [el.selectionStart, el.selectionEnd, el.selectionDirection]),
      [1, 4, 'backward'],
    )
    await page.setViewportSize({ width: 390, height: 844 })
    assert.equal(await editor.inputValue(), '未发送的内容')
    await page.getByRole('button', { name: '常用提示词', exact: true }).click()
    await page.locator('.template-add').click()
    const prompt = page.getByLabel('新的常用提示词')
    await prompt.fill('🥳'.repeat(2001))
    const add = page.getByRole('button', { name: '添加', exact: true })
    assert.equal(await add.isEnabled(), false)
    await prompt.fill('  ' + '🥳'.repeat(2000) + '  ')
    assert.equal(await add.isEnabled(), true)
    await add.click()
    await prompt.waitFor({ state: 'detached' })
    assert.equal(promptLibraries[0].items.at(-1) === '🥳'.repeat(2000), true)
    await page.locator('.template-choice').last().click()
    await page.locator('button.send[aria-busy=false]').waitFor()
    assert.equal(commandWrites.at(-1).body.text === '🥳'.repeat(2000), true)
    assert.equal(await editor.inputValue(), '未发送的内容')
  })
})

test('a file read cannot reach another selected thread or send a message', async () => {
  await chat(async ({ page, editor, sessionRow, commandWrites }) => {
    await page.evaluate(() => {
      const read = File.prototype.arrayBuffer
      File.prototype.arrayBuffer = async function () {
        await new Promise((resolve) => {
          window.finishRead = resolve
        })
        return read.call(this)
      }
    })
    await editor.fill('原稿')
    const paneHeight = () => page.locator('.transcript').evaluate((el) => el.clientHeight)
    // This desktop fixture folds the status strip after the quota and fonts arrive.
    await page.evaluate(() => document.fonts.ready)
    await page.getByRole('button', { name: '展开会话状态', exact: true }).waitFor()
    const height = await paneHeight()
    await attachFile(page)
    await page.waitForFunction(() => !!window.finishRead)
    const status = page.getByText('正在处理附件…', { exact: true })
    await status.waitFor()
    assert.equal(await paneHeight(), height, 'pending attachment must keep the transcript stable')
    assert.equal(await page.locator('.attach-button').isEnabled(), false)
    await sessionRow('项目 B').click()
    await page.getByRole('heading', { name: '项目 B', exact: true }).waitFor()
    await status.waitFor({ state: 'detached' })
    await page.evaluate(() => window.finishRead())
    await editor.fill('新稿')
    assert.equal(await page.locator('.attached-file').count(), 0)
    await sessionRow('项目 A').click()
    await page.getByRole('heading', { name: '项目 A', exact: true }).waitFor()
    // The heading switches before the restored draft's account is verified.
    await editor.and(page.locator(':enabled')).waitFor()
    assert.equal(await editor.inputValue(), '原稿')
    assert.equal(await page.locator('.attached-file').count(), 0)
    assert.equal(commandWrites.length, 0)
  })
})

test('overflow offers only excess originals, respects cancel and uploads in order without sending', async () => {
  await chat(async ({ page, editor, assetServer, commandWrites }) => {
    await editor.fill('保留的指令')
    const uploads = []
    assetServer.serveApi(async (route) => {
      const req = route.request()
      const name = decodeURIComponent(req.headers()['x-rc-file-name'])
      uploads.push([name, req.postDataBuffer().length])
      assert.equal(req.headers()['x-rc-project-directory-version'], 'a'.repeat(64))
      await route.fulfill({
        status: 201,
        json: { name, size: req.postDataBuffer().length, projectDirectoryVersion: 'a'.repeat(64) },
      })
    })
    await page.route('**/project-files?*', (route) => route.continue())
    const pick = async (files) => {
      const picker = page.waitForEvent('filechooser')
      await page.getByRole('button', { name: '添加附件', exact: true }).click()
      await (await picker).setFiles(files)
    }
    const large = { name: 'fixture.log', mimeType: 'text/plain', buffer: Buffer.alloc(1024 * 1024, 97) }
    await pick([large])
    const offer = page.getByRole('dialog', { name: '附件超限' })
    await offer.getByRole('button', { name: '取消' }).click()
    assert.equal(uploads.length, 0)
    await pick([
      { ...large, name: 'small.txt', buffer: Buffer.from('ok') },
      large,
      { ...large, name: 'second.txt' },
    ])
    await offer.getByText(/second.txt/).waitFor()
    assert.equal(await offer.getByText(/small.txt/).count(), 0)
    await offer.getByRole('button', { name: '上传原文件' }).click()
    await page.getByText(/已上传到工程目录 2\/2/).waitFor()
    assert.deepEqual(uploads, [
      ['fixture.log', 1048576],
      ['second.txt', 1048576],
    ])
    await page.locator('.attached-file').getByText('small.txt').waitFor()
    assert.equal(await editor.inputValue(), '保留的指令')
    assert.equal(commandWrites.length, 0)
  })
})

test('large raster is resized locally before preview', async () => {
  await chat(async ({ page, editor, commandWrites }) => {
    await editor.evaluate(async (el) => {
      const canvas = document.createElement('canvas')
      canvas.width = 2600
      canvas.height = 2000
      const blob = await new Promise((resolve) => canvas.toBlob(resolve))
      const files = new DataTransfer()
      files.items.add(new File([blob], 'photo.png', { type: 'image/png' }))
      const ev = new ClipboardEvent('paste', { bubbles: true, cancelable: true })
      Object.defineProperty(ev, 'clipboardData', { value: files })
      el.dispatchEvent(ev)
    })
    const img = page.locator('.attachment-thumb img')
    await img.waitFor()
    assert.ok(
      await img.evaluate(async (node) => {
        await node.decode()
        return (
          node.src.startsWith('data:image/jpeg') &&
          node.naturalWidth * node.naturalHeight <= 4000000 &&
          node.src.length < 1350000
        )
      }),
    )
    assert.equal(commandWrites.length, 0)
  })
})

const projectFile = (name) => ({ name, mimeType: 'application/octet-stream', buffer: Buffer.from('abc') })

async function projectPicker(page) {
  await page.getByRole('button', { name: '更多附件选项' }).click()
  const picker = page.waitForEvent('filechooser')
  await page.getByRole('button', { name: '上传到工程目录', exact: true }).click()
  return picker
}

async function recordUploads(page, assetServer, afterUpload) {
  const uploads = []
  // WebKit omits file bodies from intercepted requests. Read the real bytes on loopback.
  assetServer.serveApi(async (route) => {
    const headers = route.request().headers()
    const name = decodeURIComponent(headers['x-rc-file-name'])
    const projectDirectoryVersion = headers['x-rc-project-directory-version']
    uploads.push([name, projectDirectoryVersion])
    afterUpload?.()
    await route.fulfill({
      status: 201,
      json: { name, size: route.request().postDataBuffer().length, projectDirectoryVersion },
    })
  })
  await page.route('**/project-files?*', (route) => route.continue())
  return uploads
}

test('project upload invalidates an open picker on a catalog move despite stale control and permits a new choice', async () => {
  await chat(async ({ page, assetServer, editor, commandWrites, a, versions, publish, controls }) => {
    await editor.fill('保留原草稿')
    const uploads = await recordUploads(page, assetServer)
    const picker = await projectPicker(page)
    controls.controlStatusOverride = { cwd: a.cwd }
    a.cwd = '/fixture/next'
    versions.east.revision++
    publish()
    // Catalog refreshes for the two targets are coalesced for up to six seconds.
    await page.locator('.attachment-upload-toggle:disabled').waitFor({ timeout: 12000 })
    await picker.setFiles([projectFile('stale.bin')])
    await page.getByText(/工作目录已变化.*重新选择/).waitFor()
    assert.deepEqual(uploads, [])
    controls.controlStatusOverride = { projectDirectoryVersion: 'b'.repeat(64) }
    versions.east.revision++
    publish()
    await page.locator('.attachment-upload-toggle:enabled').waitFor({ timeout: 12000 })
    await (await projectPicker(page)).setFiles(projectFile('fresh.bin'))
    await page.getByText('已上传到工程目录 · fresh.bin').waitFor()
    assert.deepEqual(uploads, [['fresh.bin', 'b'.repeat(64)]])
    assert.equal(await editor.inputValue(), '保留原草稿')
    assert.equal(commandWrites.length, 0)
  })
})

test('overflow offer keeps the original directory and cancel focus even when the catalog moves back', async () => {
  await chat(async ({ page, assetServer, editor, a, versions, publish, controls, commandWrites }) => {
    const uploads = await recordUploads(page, assetServer)
    await editor.fill('转存前的草稿')
    const picker = page.waitForEvent('filechooser')
    await page.getByRole('button', { name: '添加附件', exact: true }).click()
    await (
      await picker
    ).setFiles([
      { name: 'inline.txt', mimeType: 'text/plain', buffer: Buffer.from('ok') },
      { name: 'overflow.txt', mimeType: 'text/plain', buffer: Buffer.alloc(1024 * 1024, 97) },
    ])
    const dialog = page.getByRole('dialog', { name: '附件超限' })
    const confirm = dialog.getByRole('button', { name: '上传原文件' })
    const cancel = dialog.getByRole('button', { name: '取消' })
    await confirm.focus()
    const original = a.cwd
    controls.controlStatusOverride = { cwd: original }
    a.cwd = '/fixture/next'
    versions.east.revision++
    publish()
    await dialog.getByRole('alert').waitFor({ timeout: 12000 })
    assert.ok(await confirm.isDisabled())
    assert.ok(await cancel.evaluate((button) => button === document.activeElement))
    assert.equal(await dialog.locator('code').innerText(), original)
    a.cwd = original
    versions.east.revision++
    publish()
    await page.locator('.attachment-upload-toggle:enabled').waitFor({ timeout: 12000 })
    assert.ok(await confirm.isDisabled())
    await cancel.click()
    await page.locator('.attached-file').getByText('inline.txt').waitFor()
    assert.equal(await editor.inputValue(), '转存前的草稿')
    assert.deepEqual(uploads, [])
    assert.equal(commandWrites.length, 0)
  })
})

test('overflow confirmation rechecks the original directory before an upload', async () => {
  await chat(async ({ page, assetServer, editor, a, versions, commandWrites }) => {
    await editor.fill('保留转存草稿')
    const uploads = await recordUploads(page, assetServer)
    const picker = page.waitForEvent('filechooser')
    await page.getByRole('button', { name: '添加附件', exact: true }).click()
    await (
      await picker
    ).setFiles({ name: 'overflow.txt', mimeType: 'text/plain', buffer: Buffer.alloc(1024 * 1024, 97) })
    const dialog = page.getByRole('dialog', { name: '附件超限' })
    await dialog.locator('code').filter({ hasText: '/fixture/project' }).waitFor()
    // Background refreshes use the same URL. Only change the directory once
    // confirmation has started the per-file check, never while the dialog waits.
    let checked = false
    await page.route('**/targets/east/threads/shared/control', async (route) => {
      if (!(await page.locator('.project-upload-progress').count())) return route.fallback()
      checked = true
      await route.fulfill({
        json: {
          targetId: 'east',
          epoch: versions.east.epoch,
          thread: { ...a, cwd: '/fixture/next' },
          projectDirectoryVersion: 'b'.repeat(64),
        },
      })
    })
    await dialog.getByRole('button', { name: '上传原文件' }).click()
    await page.getByText(/已完成 0\/1.*工作目录已变化.*重新选择/).waitFor()
    assert.ok(checked)
    assert.deepEqual(uploads, [])
    assert.equal(await editor.inputValue(), '保留转存草稿')
    assert.equal(commandWrites.length, 0)
  })
})

test('project upload checks the original version before each item without a catalog notification', async () => {
  await chat(async ({ page, assetServer, editor, controls, commandWrites }) => {
    await editor.fill('保留批量草稿')
    const uploads = await recordUploads(page, assetServer, () => {
      controls.controlStatusOverride = { projectDirectoryVersion: 'b'.repeat(64) }
    })
    await (await projectPicker(page)).setFiles(['one.bin', 'two.bin', 'three.bin'].map(projectFile))
    await page.getByText(/已完成 1\/3，已停止.*工作目录已变化/).waitFor()
    assert.deepEqual(uploads, [['one.bin', 'a'.repeat(64)]])
    assert.equal(await editor.inputValue(), '保留批量草稿')
    assert.equal(commandWrites.length, 0)
  })
})

for (const action of ['cancel', 'move']) {
  test('project upload stops during delayed control · ' + action, async () => {
    await chat(async ({ page, assetServer, a, versions, publish, editor, commandWrites }) => {
      await editor.fill('核对期间的草稿')
      const uploads = await recordUploads(page, assetServer)
      const picker = await projectPicker(page)
      const old = { ...a }
      let release
      const hold = new Promise((resolve) => {
        release = resolve
      })
      const control = '**/targets/east/threads/shared/control'
      const reading = page.waitForRequest(control)
      await page.route(control, async (route) => {
        await hold
        await route.fulfill({
          json: {
            targetId: 'east',
            epoch: versions.east.epoch,
            thread: old,
            attachmentPending: false,
            projectDirectoryVersion: 'a'.repeat(64),
          },
        })
      })
      try {
        await picker.setFiles(projectFile('waiting.bin'))
        const progress = page.locator('.project-upload-progress')
        await progress.waitFor()
        await reading
        if (action === 'cancel') await progress.getByRole('button', { name: '取消' }).click()
        else {
          a.cwd = '/fixture/other'
          versions.east.revision++
          publish()
          await page.getByTitle('无法核验工程目录，请更新或刷新后重试。').waitFor({ timeout: 12000 })
        }
      } finally {
        release()
      }
      await page.getByText(action === 'cancel' ? /已取消上传/ : /工作目录已变化.*重新选择/).waitFor()
      assert.deepEqual(uploads, [])
      assert.equal(await editor.inputValue(), '核对期间的草稿')
      assert.equal(commandWrites.length, 0)
    })
  })
}

test('missing directory version blocks project uploads without disabling message attachments', async () => {
  await chat(
    async ({ page, editor, commandWrites }) => {
      const button = page.getByRole('button', { name: '更多附件选项' })
      assert.ok(await button.isDisabled())
      assert.match(await button.getAttribute('title'), /无法核验工程目录/)
      await editor.fill('保留草稿')
      const picker = page.waitForEvent('filechooser')
      await page.getByRole('button', { name: '添加附件', exact: true }).click()
      await (await picker).setFiles({ name: 'note.txt', mimeType: 'text/plain', buffer: Buffer.from('ok') })
      await page.locator('.attached-file').getByText('note.txt').waitFor()
      assert.equal(await editor.inputValue(), '保留草稿')
      assert.equal(commandWrites.length, 0)
    },
    ({ controls }) => {
      controls.controlStatusOverride = { projectDirectoryVersion: null }
    },
  )
})

test('project upload rejects an unrelated directory receipt and stops the queue', async () => {
  await chat(async ({ page, editor, commandWrites }) => {
    await editor.fill('保留草稿')
    const names = []
    await page.route('**/project-files?*', async (route) => {
      const headers = route.request().headers()
      assert.equal(headers['x-rc-project-directory-version'], 'a'.repeat(64))
      names.push(headers['x-rc-file-name'])
      await route.fulfill({
        status: 201,
        json: { name: names.at(-1), size: 3, projectDirectoryVersion: 'b'.repeat(64) },
      })
    })
    await page.getByRole('button', { name: '更多附件选项' }).click()
    const picker = page.waitForEvent('filechooser')
    await page.getByRole('button', { name: '上传到工程目录', exact: true }).click()
    await (
      await picker
    ).setFiles(
      ['one.bin', 'two.bin'].map((name) => ({
        name,
        mimeType: 'application/octet-stream',
        buffer: Buffer.from('abc'),
      })),
    )
    await page.getByText(/已完成 0\/2，已停止.*上传回执不匹配/).waitFor()
    assert.deepEqual(names, ['one.bin'])
    assert.equal(await editor.inputValue(), '保留草稿')
    assert.equal(commandWrites.length, 0)
  })
})

test('project multi-select stops at the first failed upload', async () => {
  await chat(async ({ page, commandWrites }) => {
    const names = []
    await page.route(
      (url) => url.pathname.endsWith('/project-files'),
      async (route) => {
        const name = route.request().headers()['x-rc-file-name']
        names.push(name)
        assert.equal(route.request().headers()['x-rc-project-directory-version'], 'a'.repeat(64))
        if (names.length === 2) return route.fulfill({ status: 409, json: { detail: 'fixture conflict' } })
        await route.fulfill({ status: 201, json: { name, size: 3, projectDirectoryVersion: 'a'.repeat(64) } })
      },
    )
    await page.getByRole('button', { name: '更多附件选项' }).click()
    const picker = page.waitForEvent('filechooser')
    await page.getByRole('button', { name: '上传到工程目录', exact: true }).click()
    await (
      await picker
    ).setFiles(
      ['one.bin', 'two.bin', 'three.bin'].map((name) => ({
        name,
        mimeType: 'application/octet-stream',
        buffer: Buffer.from('abc'),
      })),
    )
    await page.getByText(/已完成 1\/3，已停止/).waitFor()
    assert.deepEqual(names, ['one.bin', 'two.bin'])
    assert.equal(commandWrites.length, 0)
  })
})

test('configured limits reach the composer and Escape dismisses the overflow prompt', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, commandWrites, sessionRow } = ctx
    ctx.updateAttention(false, undefined, false)
    await page.route('**/api/v2/deployment', (route) =>
      route.fulfill({
        json: fixtureDeployment({ messageLimits: { messageChars: 12, textFileBytes: 5 } }),
      }),
    )
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    const editor = page.getByLabel('会话消息输入')
    await editor.fill('1234567890123')
    assert.equal(await page.locator('button.send').isEnabled(), false)
    await editor.fill('short')
    await page.locator('button.send:enabled').waitFor()
    await attachFile(page)
    const offer = page.getByRole('dialog', { name: '附件超限' })
    await offer.getByText(/最多 5 字节/).waitFor()
    await page.keyboard.press('Escape')
    await offer.waitFor({ state: 'detached' })
    await sessionRow('项目 B').click()
    assert.equal(await offer.count(), 0)
    assert.equal(commandWrites.length, 0)
  })
})

for (const mode of ['button', 'Enter']) {
  test('image-only message via ' + mode + ' requires an image and sends no placeholder', async () => {
    await chat(async ({ page, editor, send, commandWrites }) => {
      assert.equal(await send.isDisabled(), true)
      await attachImage(editor)
      await page.locator('.attachment-thumb').waitFor()
      await page.locator('button.send:enabled').waitFor()
      await page.locator('.attachment-preview').getByRole('button', { name: '移除', exact: true }).click()
      assert.equal(await send.isDisabled(), true)
      if (mode === 'button') await editor.fill('  ')
      const image = await attachImage(editor)
      await page.locator('button.send:enabled').waitFor()
      assert.equal(await editor.getAttribute('aria-invalid'), 'false')
      const sent = page.waitForRequest('**/targets/east/threads/shared/messages')
      if (mode === 'Enter') await editor.press('Enter')
      else await send.click()
      const body = (await sent).postDataJSON()
      assert.equal(body.text, '')
      assert.deepEqual(body.images, [image])
      await page.locator('button.send[aria-busy=false]').waitFor()
      assert.equal(commandWrites.length, 1)
      assert.equal(await page.locator('.composer .attachment-thumb').count(), 0)
      const thumb = page.locator('.message.user img[src^="data:image/jpeg"]')
      await thumb.waitFor()
      assert.equal(await thumb.evaluate((img) => img.naturalWidth), 8)
      await thumb.click()
      const viewer = page.getByRole('dialog', { name: '会话图片预览' })
      await viewer.getByRole('button', { name: '放大' }).click()
      await viewer.getByRole('button', { name: '关闭图片预览' }).click()
      await page.reload()
      await thumb.waitFor()
      assert.equal(await thumb.count(), 1)
      assert.equal(await send.isDisabled(), true)
    })
  })
}

test('history shows multiple images and preserves literal [image] text', async () => {
  await chat(async ({ page, editor, send }) => {
    await editor.fill('保留这行\n[image]')
    await attachImage(editor)
    await page.locator('.composer .attachment-thumb').waitFor()
    await attachImage(editor)
    await page.locator('.composer .attachment-thumb').nth(1).waitFor()
    await send.click()
    const bubble = page.locator('.message.user .bubble').filter({ hasText: '保留这行' })
    await bubble.locator('img[src^="data:image/jpeg"]').nth(1).waitFor()
    assert.equal((await bubble.textContent()).trim(), '保留这行\n[image]')
    assert.equal(await bubble.getByRole('button', { name: '移除' }).count(), 0)
    await page.setViewportSize({ width: 375, height: 740 })
    assert.ok(await bubble.evaluate((el) => el.scrollWidth <= el.clientWidth + 1))
  })
})

test('file paste adds mixed attachments once and keeps path metadata out of the draft', async () => {
  await chat(async ({ page, editor, send, commandWrites }) => {
    await editor.fill('分析')
    const image = await attachImage(editor, true)
    await page.locator('.composer .attached-file').nth(1).waitFor()
    assert.equal(await editor.inputValue(), '分析')
    assert.equal(commandWrites.length, 0)
    const sent = page.waitForRequest('**/targets/east/threads/shared/messages')
    await send.click()
    const body = (await sent).postDataJSON()
    assert.equal(body.text, '分析')
    assert.deepEqual(body.images, [image])
    assert.deepEqual(body.files, [
      { name: '测试.log', content: '日志' },
      { name: 'fixture.txt', content: 'abc' },
    ])
  })
})

test('file paste via button keeps named text files and native items-only overflow needs confirmation', async () => {
  await chat(async ({ page, editor, commandWrites }) => {
    await page.evaluate(() => {
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: {
          read: async () => [
            {
              types: ['text/plain'],
              getType: async () => new File(['text'], 'sample.txt', { type: 'text/plain' }),
            },
          ],
        },
      })
    })
    await page.getByRole('button', { name: '粘贴文字、图片或文件' }).click()
    await page.locator('.attached-file').filter({ hasText: 'sample.txt' }).waitFor()
    await editor.evaluate((el) => {
      const event = new ClipboardEvent('paste', { bubbles: true, cancelable: true })
      Object.defineProperty(event, 'clipboardData', {
        value: {
          items: [{ kind: 'file', getAsFile: () => new File([new Uint8Array(1048577)], 'large.log') }],
        },
      })
      el.dispatchEvent(event)
    })
    const offer = page.getByRole('dialog', { name: '附件超限' })
    await offer
      .getByText(/large.log/)
      .first()
      .waitFor()
    await page.keyboard.press('Escape')
    await offer.waitFor({ state: 'detached' })
    assert.equal(await editor.inputValue(), '')
    assert.equal(await page.locator('.attached-file').count(), 1)
    assert.equal(commandWrites.length, 0)
  })
})

test('image viewer fits the viewport, zooms around pointers and resets', async () => {
  await chat(async ({ page, editor }) => {
    await page.setViewportSize({ width: 375, height: 740 })
    await attachImage(editor, false, { width: 600, height: 1600 })
    await page.locator('.composer .attachment-thumb').click()
    const viewer = page.getByRole('dialog', { name: '待发送图片预览' })
    const image = viewer.locator('img')
    await image.evaluate((img) => img.decode())
    const initial = await image.boundingBox()
    assert.ok(Math.abs(initial.x + initial.width / 2 - 187.5) < 2)
    assert.ok(Math.abs(initial.y + initial.height / 2 - 370) < 2)
    assert.ok(initial.height <= 740 && initial.height > 500 && initial.width <= 375)
    assert.ok(Math.abs(initial.width / initial.height - 0.375) < 0.01)
    const percent = viewer.getByRole('button', { name: '重置缩放' })
    if (page.context().browser().browserType().name() === 'chromium') {
      const cdp = await page.context().newCDPSession(page)
      await cdp.send('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 2 })
      const touch = (type, ys) =>
        cdp.send('Input.dispatchTouchEvent', { type, touchPoints: ys.map((y, id) => ({ x: 185, y, id })) })
      await touch('touchStart', [320, 420])
      await touch('touchMove', [270, 470])
      await touch('touchEnd', [])
      await viewer.getByText('200%', { exact: true }).waitFor()
      await cdp.send('Emulation.setTouchEmulationEnabled', { enabled: false })
      await cdp.detach()
      await percent.click()
    }
    await page.setViewportSize({ width: 1280, height: 800 })
    await image.hover()
    await page.mouse.wheel(0, -300)
    await page.waitForFunction(
      () => document.querySelector('.image-viewer .percent')?.textContent.trim() !== '100%',
    )
    const zoomed = await image.boundingBox()
    await page.mouse.down()
    await page.mouse.move(640, 300, { steps: 5 })
    await page.mouse.up()
    assert.ok((await image.boundingBox()).y < zoomed.y - 50)
    await percent.click()
    assert.equal((await percent.innerText()).trim(), '100%')
    await page.keyboard.press('Escape')
    await viewer.waitFor({ state: 'hidden' })
  })
})

test('idle to active restores the draft, and a replacement turn stops a confirmed retry', async () => {
  await chat(async ({ page, editor, send, controls, a, commandWrites }) => {
    await attachFile(page)
    await page.locator('.composer .attached-file').waitFor()
    const image = await attachImage(editor)
    await page.locator('.composer .attachment-thumb').waitFor()
    controls.rejectNext = true
    await editor.fill('向当前轮次追加图片')
    await onNextMessagePreflight(page, async (route) => {
      a.status = 'active'
      a.activeTurnId = 'new-active'
      controls.controlStatusOverride = { inputVersion: 'c'.repeat(64) }
      await route.fallback()
    })
    await send.click()
    await page.getByText(/该会话已有新输入/).waitFor()
    await page.locator('.composer-stop:enabled').waitFor()
    assert.equal(commandWrites.length, 0)
    assert.equal(await editor.inputValue(), '向当前轮次追加图片')
    assert.equal(await page.locator('.composer .attachment-thumb').count(), 1)
    assert.equal(await page.locator('.composer .attached-file').count(), 1)
    assert.equal(await page.locator('.message.user').filter({ hasText: '向当前轮次追加图片' }).count(), 0)

    // The user has now seen the active turn and explicitly asks to steer it.
    await send.click()
    const failed = page.getByRole('button', { name: '发送失败' })
    await failed.waitFor()
    await page.locator('.attach-button:enabled').waitFor()
    assert.equal(commandWrites.length, 1)
    const body = commandWrites[0].body
    assert.equal(body.expectedTurnId, 'new-active')
    assert.equal(body.inputVersion, 'c'.repeat(64))
    assert.equal(body.text, '向当前轮次追加图片')
    assert.deepEqual(body.images, [image])
    assert.deepEqual(body.files, [{ name: 'fixture.txt', content: '模拟文本' }])
    await editor.fill('另一条未发送的草稿')
    await failed.click()
    await page.getByText(/将原消息和附件追加到当前轮次/).waitFor()
    a.activeTurnId = 'next-turn'
    controls.controlStatusOverride = { inputVersion: 'd'.repeat(64) }
    await page.getByRole('button', { name: '重新发送', exact: true }).click()
    await page.getByText(/该会话已有新输入/).waitFor()
    await page.locator('.attach-button:enabled').waitFor()
    assert.equal(commandWrites.length, 1)
    assert.equal(await editor.inputValue(), '另一条未发送的草稿')
    await failed.click()
    const retried = page.waitForResponse('**/targets/east/threads/shared/messages')
    await page.getByRole('button', { name: '重新发送', exact: true }).click()
    await retried
    assert.equal(commandWrites.length, 2)
    const retry = commandWrites[1].body
    assert.notEqual(retry.operationId, body.operationId)
    assert.equal(retry.expectedTurnId, 'next-turn')
    assert.equal(retry.inputVersion, 'd'.repeat(64))
    assert.equal(retry.text, body.text)
    assert.deepEqual(retry.images, [image])
    assert.deepEqual(retry.files, body.files)
    assert.equal(await editor.inputValue(), '另一条未发送的草稿')
  })
})

for (const [change, nextTurn, version] of [
  ['replacement', 'other-active', 'a'],
  ['finished', null, 'b'],
  ['another input', 'current-active', 'b'],
  ['version unavailable', 'current-active', null],
]) {
  test('an active send requires the same turn and input boundary · ' + change, async () => {
    await chat(
      async ({ page, editor, send, controls, a, commandWrites }) => {
        const text = '确认后再发送'
        await page.locator('.composer-stop:enabled').waitFor()
        await editor.fill(text)
        await onNextMessagePreflight(page, async (route) => {
          if (!version)
            return route.fulfill({
              json: {
                targetId: 'east',
                epoch: 'east-epoch',
                attachmentPending: false,
                thread: a,
                inputVersion: null,
              },
            })
          a.status = nextTurn ? 'active' : 'idle'
          a.activeTurnId = nextTurn
          controls.controlStatusOverride = { inputVersion: version.repeat(64) }
          return route.fallback()
        })
        await editor.press('Enter')
        await page.getByText(version ? /该会话已有新输入/ : /无法核对输入版本/).waitFor()
        await page.locator('button.send:enabled').waitFor()
        assert.equal(commandWrites.length, 0)
        assert.equal(await editor.inputValue(), text)
        assert.equal(await page.locator('.message.user').filter({ hasText: text }).count(), 0)
        assert.equal(await page.locator('.composer-stop:enabled').count(), nextTurn ? 1 : 0)
        await Promise.all([page.waitForResponse('**/targets/east/threads/shared/messages'), send.click()])
        assert.equal(commandWrites.length, 1)
        const { body } = commandWrites[0]
        assert.equal(body.text, text)
        assert.equal(body.expectedTurnId, nextTurn)
        assert.equal(body.inputVersion, (version ?? 'a').repeat(64))
      },
      ({ a, controls }) => {
        a.status = 'active'
        a.activeTurnId = 'current-active'
        controls.controlStatusOverride = { inputVersion: 'a'.repeat(64) }
      },
    )
  })
}

test('a changed preflight never replaces edits made while checking the first draft', async () => {
  await chat(async ({ page, editor, send, a, commandWrites }) => {
    const image = await attachImage(editor)
    await page.locator('.composer .attachment-thumb').waitFor()
    await editor.fill('第一条有附件')
    const gate = Promise.withResolvers()
    await onNextMessagePreflight(page, async (route) => {
      await gate.promise
      a.status = 'active'
      a.activeTurnId = 'replacement'
      await route.fallback()
    })
    try {
      await Promise.all([page.locator('button.send[aria-busy=true]').waitFor(), send.click()])
      await editor.fill('正在编辑的下一条')
    } finally {
      gate.resolve()
    }
    const bubble = page.locator('.message.user').filter({ hasText: '第一条有附件' })
    await bubble.getByRole('status', { name: '发送失败' }).waitFor()
    await page.locator('.composer-stop:enabled').waitFor()
    assert.equal(commandWrites.length, 0)
    assert.equal(await editor.inputValue(), '正在编辑的下一条')
    assert.equal(await page.locator('.composer .attachment-thumb').count(), 0)
    await bubble.getByRole('button', { name: '发送失败' }).click()
    const sent = page.waitForResponse('**/targets/east/threads/shared/messages')
    await page.getByRole('button', { name: '重新发送', exact: true }).click()
    await sent
    assert.equal(commandWrites.length, 1)
    assert.equal(commandWrites[0].body.text, '第一条有附件')
    assert.equal(commandWrites[0].body.expectedTurnId, 'replacement')
    assert.deepEqual(commandWrites[0].body.images, [image])
    assert.equal(await editor.inputValue(), '正在编辑的下一条')
  })
})
