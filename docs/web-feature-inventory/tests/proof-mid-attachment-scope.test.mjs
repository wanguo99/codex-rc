import { assert, button, component, test } from './harness.mjs'
import { gone, tick, workbench } from './workbench.mjs'

async function choose(p, control, items) {
  const [picker] = await Promise.all([p.waitForEvent('filechooser'), button(p, control).click()])
  await picker.setFiles(items.map((name) => ({ name, mimeType: 'text/plain', buffer: Buffer.from('合成') })))
}

test('W16 草稿出现附件错误后仍能明确发送有效文字，清除旧错误且不提交无效文件', () =>
  workbench(async ({ page: p, input, open, commandWrites }) => {
    await open()
    const add = button(p, '添加附件')
    const more = button(p, '更多附件选项')
    await p.locator('.attach-button:enabled').waitFor()
    // CHECK proof-mid-upload-help
    assert.equal(await add.getAttribute('title'), '添加图片或 UTF-8 文本文件')
    assert.equal(await more.getAttribute('title'), '更多附件选项')
    await more.click()
    const upload = button(p, '上传到工程目录')
    await upload.waitFor()
    await p.evaluate(() => {
      window.escaped = 0
      window.addEventListener('keydown', (ev) => {
        if (ev.key === 'Escape') escaped++
      })
    })
    await upload.press('Escape')
    await gone(upload)
    // CHECK proof-mid-upload-escape
    assert.equal(await p.evaluate(() => escaped), 0)
    assert.equal(await more.getAttribute('aria-expanded'), 'false')
    await input.fill('只发正文')
    const [picker] = await Promise.all([p.waitForEvent('filechooser'), add.click()])
    await picker.setFiles({ name: 'empty.txt', mimeType: 'text/plain', buffer: Buffer.alloc(0) })
    const error = p.locator('.composer .attachment-error')
    await error.waitFor()
    assert.match(await error.innerText(), /非空/)
    const sent = p.waitForRequest('**/east/threads/shared/messages')
    await p.locator('button.send:enabled').click()
    const body = (await sent).postDataJSON()
    await gone(error)
    // CHECK proof-mid-upload-send
    assert.equal(body.text, '只发正文')
    assert.equal(body.files, undefined)
    assert.equal(body.images, undefined)
    assert.equal(commandWrites.length, 1)
  }))

test('W16 工程上传与消息读取并行，账号更新取消两者，迟到的结果不能恢复旧附件', () =>
  workbench(async ({ page: p, open, input, commandWrites, versions, preferences, publish }) => {
    await open()
    await p.locator('.attach-button:enabled').waitFor()
    await p.waitForFunction(
      (account) => history.state?.codexRcOpenSession?.account === account,
      preferences.east.scope,
    )
    await input.fill('旧范围文字')
    await choose(p, '添加附件', ['before.txt'])
    await p.locator('.attached-file').waitFor()
    await p.evaluate(() => {
      window.transfers = []
      window.XMLHttpRequest = class {
        upload = {}
        open() {}
        setRequestHeader() {}
        send(file) {
          this.file = file
          transfers.push(this)
        }
        abort() {
          this.aborted = true
          this.onabort()
        }
      }
      const read = File.prototype.arrayBuffer
      File.prototype.arrayBuffer = function () {
        if (this.name !== 'late.txt') return read.call(this)
        return new Promise((resolve) => {
          window.returnFile = () => resolve(new TextEncoder().encode('迟到').buffer)
        })
      }
    })
    await button(p, '更多附件选项').click()
    await choose(p, '上传到工程目录', ['upload.txt', 'later.txt'])
    const panel = p.locator('.project-upload-progress')
    await panel.waitFor()
    await input.evaluate((el) => {
      const data = new DataTransfer()
      data.items.add(new File(['示例'], 'late.txt', { type: 'text/plain' }))
      el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true }))
    })
    await p.waitForFunction(() => typeof window.returnFile === 'function')
    await p.getByText('正在处理附件…').waitFor()
    const changed = p.waitForResponse(
      (r) => r.url().endsWith('/targets/east/preferences') && r.request().method() === 'GET',
      { timeout: 9000 },
    )
    preferences.east.scope = 'c'.repeat(64)
    versions.east.preferencesRevision = 1
    versions.east.revision++
    publish()
    await (await changed).finished()
    await gone(panel)
    await p.evaluate(() => returnFile())
    await tick(p)
    // CHECK proof-mid-account-transfer
    assert.deepEqual(await p.evaluate(() => transfers.map((r) => [r.file.name, r.aborted])), [
      ['upload.txt', true],
    ])
    // CHECK proof-mid-account-attachments
    assert.equal(await p.locator('.composer .attached-file').count(), 0)
    assert.equal(await p.getByText('正在处理附件…').count(), 0)
    assert.equal(await input.inputValue(), '')
    assert.equal(commandWrites.length, 0)
  }))

test('W16 清除设备数据结束在途附件读取，页面保留时旧结果不能重新写入', () =>
  workbench(async ({ page: p, open, input, commandWrites }) => {
    await open()
    await p.locator('.attach-button:enabled').waitFor()
    await input.fill('当前草稿')
    await choose(p, '添加附件', ['preserved.txt'])
    await p.locator('.attached-file').waitFor()
    await p.evaluate(() => {
      const read = File.prototype.arrayBuffer
      File.prototype.arrayBuffer = function () {
        if (this.name !== 'late.txt') return read.call(this)
        return new Promise((resolve) => {
          window.releaseRead = () => resolve(new TextEncoder().encode('迟到').buffer)
        })
      }
    })
    await choose(p, '添加附件', ['late.txt'])
    await p.waitForFunction(() => !!window.releaseRead)
    await button(p, /用户账户菜单$/).click()
    await p.getByRole('menuitem', { name: '用户资料', exact: true }).click()
    const profile = p.getByRole('dialog', { name: '用户资料' })
    p.once('dialog', (d) => d.accept())
    await button(profile, '清除本设备界面数据').click()
    await profile.getByRole('status').waitFor()
    await button(profile, '关闭用户资料').click()
    await p.evaluate(() => releaseRead())
    await tick(p)
    // CHECK proof-mid-device-attachments
    assert.equal(await p.locator('.composer .attached-file').count(), 0)
    assert.equal(await p.getByText('正在处理附件…').count(), 0)
    assert.equal(await input.inputValue(), '')
    assert.equal(commandWrites.length, 0)
  }))

test('W16 待确认时换范围清理原件，在途时换代立即撤销，旧进度与回执不影响下一次上传', async (t) => {
  const p = await component(t)
  const flags = await p.evaluate(async () => {
    const { useProjectFileUpload } = await import('/src/workspace/projectFileUpload.ts')
    const scope = Vue.ref({ target: 'fixture', threadId: 'a', epoch: 'one' })
    const files = [new File(['1234'], 'a.txt'), new File(['1234'], 'b.txt')]
    const records = []
    let panel
    const app = Vue.createApp({
      setup() {
        const input = Vue.shallowRef({ click() {} })
        panel = useProjectFileUpload(
          input,
          () => scope.value,
          () => true,
          (ref, file, signal, progress) =>
            new Promise((resolve) => records.push({ file, progress, signal, resolve })),
        )
        return () => Vue.h('div')
      },
    })
    app.mount('#app')
    const result = []
    for (const field of ['threadId', 'target', 'epoch']) {
      panel.options.value = true
      panel.offer.value = { scope: scope.value, items: [{ file: files[0], reason: '超限' }], cwd: '/example' }
      scope.value = { ...scope.value, [field]: 'new-' + field }
      panel.confirm('/example')
      result.push([panel.options.value, panel.offer.value, records.length])
    }
    const upload = (items) => {
      panel.choose()
      panel.selected({ currentTarget: { files: items, value: '选定' } })
    }
    upload(files)
    records[0].progress(2)
    const state = () => [records.length, records[0].signal.aborted, panel.progress.value, panel.note.value]
    result.push(state())
    scope.value = { ...scope.value, epoch: 'after' }
    result.push(state())
    upload(files.slice(1))
    records[1].progress(1)
    records[0].progress(4)
    records[0].resolve({ name: 'a.txt', size: 4 })
    await Vue.nextTick()
    result.push(state())
    records[1].resolve({ name: 'b.txt', size: 4 })
    await Vue.nextTick()
    result.push(state())
    app.unmount()
    return result
  })
  // CHECK proof-mid-transfer-offer
  assert.deepEqual(flags.slice(0, 3), Array(3).fill([false, null, 0]))
  // CHECK proof-mid-transfer-epoch
  assert.deepEqual(flags.slice(3), [
    [1, false, 50, ''],
    [1, true, null, ''],
    [2, true, 25, ''],
    [2, true, null, '已上传到工程目录 · b.txt'],
  ])
})
