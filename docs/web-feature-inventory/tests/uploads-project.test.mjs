import { test, assert, button, component, fixtureDeployment } from './harness.mjs'
import { workbench, tick, gone, phone } from './workbench.mjs'

const file = (name = '测试.bin', size = 4) => ({
  name,
  mimeType: 'application/octet-stream',
  buffer: Buffer.alloc(size, 97),
})
const more = (p) => button(p, '更多附件选项')
const project = (p) => button(p, '上传到工程目录')
const add = (p) => button(p, '添加附件')
const ready = async (p, open) => {
  await open()
  await p.locator('.attachment-upload-toggle:enabled').waitFor()
}
const choose = async (p, isInline = false) => {
  if (!isInline) await more(p).click()
  const [picker] = await Promise.all([
    p.waitForEvent('filechooser'),
    (isInline ? add(p) : project(p)).click(),
  ])
  return picker
}
const limited = {
  deployment: () => fixtureDeployment({ messageLimits: { textFileBytes: 5, projectFileBytes: 24 } }),
}

test('project options toggle on the phone, close by Escape, outside press or selection, and do not require a sendable thread', () =>
  workbench(async ({ page: p, controls, open, input, commandWrites }) => {
    controls.controlStatusOverride = { canSend: false, needsAttention: true, blockingAttention: true }
    await ready(p, open)
    const trigger = more(p),
      upload = project(p)
    // CHECK project-separate
    assert.ok(await add(p).isDisabled())
    assert.ok(await trigger.isEnabled())
    for (const action of ['toggle', 'Escape', 'outside', 'picker']) {
      await trigger.tap()
      await upload.waitFor()
      // CHECK project-toggle
      assert.equal(await trigger.getAttribute('aria-expanded'), 'true')
      if (action === 'toggle') await trigger.tap()
      if (action === 'Escape') await upload.press('Escape')
      if (action === 'outside') await input.tap({ position: { x: 10, y: 12 } })
      if (action === 'picker') {
        const [picker] = await Promise.all([p.waitForEvent('filechooser'), upload.tap()])
        // CHECK project-picker
        assert.ok(picker.isMultiple())
        assert.equal(await picker.element().getAttribute('accept'), null)
        await picker.setFiles([])
      }
      await gone(upload)
      // CHECK project-dismiss
      assert.equal(await trigger.getAttribute('aria-expanded'), 'false')
    }
    assert.equal(commandWrites.length, 0)
  }, phone))

test('direct uploads reject the whole selection if any item is empty or too large and clear the file input', () =>
  workbench(async ({ page: p, open, input, commandWrites }) => {
    let posts = 0
    await p.route('**/project-files?*', (r) => {
      posts++
      return r.abort()
    })
    await ready(p, open)
    await input.fill('上传与消息分开')
    for (const size of [0, 25]) {
      const picker = await choose(p)
      const name = 'bad' + size + '.bin'
      await picker.setFiles([file(), file(name, size)])
      await p.getByText('文件为空或超过工程上传限制，未上传 · ' + name, { exact: true }).waitFor()
      // CHECK project-invalid
      assert.equal(await picker.element().inputValue(), '')
      assert.equal(posts, 0)
      assert.ok(await more(p).isEnabled())
    }
    assert.equal(await input.inputValue(), '上传与消息分开')
    assert.equal(commandWrites.length, 0)
  }, limited))

test('direct upload verifies the octet stream, encoded filename, target, connection and successful receipt', () =>
  workbench(async ({ page: p, open, input, versions, commandWrites }) => {
    const received = []
    const name = '合成 名称%1.zip'
    await p.route('**/project-files?*', (r) => {
      const q = r.request(),
        headers = q.headers(),
        url = new URL(q.url())
      received.push([
        q.method(),
        url.pathname,
        url.searchParams.get('connectionEpoch'),
        headers['x-rc-file-name'],
        headers['content-type'],
        !!headers['x-rc-device'],
        q.postDataBuffer().length,
      ])
      return r.fulfill({ status: 201, json: { name, size: 24 } })
    })
    await ready(p, open)
    await input.fill('不随文件提交')
    await (await choose(p)).setFiles(file(name, 24))
    await p.getByText('已上传到工程目录 · ' + name).waitFor()
    // CHECK project-wire
    assert.deepEqual(received, [
      [
        'POST',
        '/api/v2/targets/east/threads/shared/project-files',
        versions.east.epoch,
        encodeURIComponent(name),
        'application/octet-stream',
        true,
        24,
      ],
    ])
    assert.equal(await input.inputValue(), '不随文件提交')
    assert.equal(commandWrites.length, 0)
    await open('项目 B')
    await p.getByText('项目 B 最近消息', { exact: true }).waitFor()
    assert.equal(await p.getByText('已上传到工程目录 · ' + name).count(), 0)
  }, limited))

test('failure responses, mismatched names or sizes, network errors and unconfirmed uploads stop without retry', () =>
  workbench(async ({ page: p, open, input, commandWrites }) => {
    const requestId = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
    const cases = [
      [201, { name: '另一个文件.bin', size: 4 }, '上传回执不匹配'],
      [201, { name: '测试.bin', size: 3 }, '上传回执不匹配'],
      [201, null, '上传未确认，请核对目标目录后重试'],
      [200, { name: '测试.bin', size: 4 }, '上传未确认，请核对目标目录后重试'],
      [409, { detail: '工程目录中已存在同名文件。' }, '工程目录中已存在同名文件'],
      [403, { detail: 'SSH 用户无权写入此工程目录。' }, 'SSH 用户无权写入此工程目录'],
      [
        409,
        { detail: '运行环境连接已变化。', code: 'STALE_SCOPE', requestId },
        '连接已变化。' + '（请求 ID：' + requestId + '）',
      ],
      [422, { detail: '文件名无效，不能包含路径、隐藏名称或系统保留名称。' }, '文件名无效'],
      [429, { detail: '工程文件上传繁忙，请稍后重试。' }, '工程文件上传繁忙'],
      [503, { detail: '工程文件上传未确认，请核对目标目录后重试。' }, '工程文件上传未确认'],
      [0, null, '上传连接异常'],
    ]
    let count = 0
    await p.route('**/project-files?*', (r) => {
      const [status, json] = cases[count++]
      if (!status) return r.abort()
      if (json === null) return r.fulfill({ status, contentType: 'application/json', body: 'null' })
      return r.fulfill({ status, json })
    })
    await ready(p, open)
    await input.fill('保留')
    for (const [i, [, , message]] of cases.entries()) {
      const picker = await choose(p)
      const pending = p.waitForRequest('**/project-files?*')
      await picker.setFiles([file(), file('next.bin')])
      await pending
      const status = p.locator('.composer .error[role=status]').filter({ hasText: message })
      await status.waitFor()
      // CHECK project-server
      assert.match(await status.innerText(), /^已完成 0\/2，已停止 · 测试.bin · /)
      assert.equal(count, i + 1)
      assert.equal(await input.inputValue(), '保留')
    }
    assert.equal(commandWrites.length, 0)
  }))

// Use an in-page transport double for deterministic byte counts, completion and abort.
// Other requests use the workbench's normal fixture adapter.
const syntheticXHR = () => {
  window.records = []
  window.XMLHttpRequest = class {
    upload = {}
    headers = {}
    open(method, path) {
      this.path = path
      this.method = method
    }
    setRequestHeader(key, value) {
      this.headers[key] = value
    }
    send(file) {
      this.file = file
      window.records.push(this)
    }
    abort() {
      this.cancelled = true
      this.onabort()
    }
    finish() {
      this.status = 201
      this.response = { name: this.file.name, size: this.file.size }
      this.onload()
    }
    report(loaded) {
      this.upload.onprogress({ loaded })
    }
  }
}
const current = (p, action, n) => p.evaluate(([action, n]) => window.records.at(-1)[action](n), [action, n])

test('percent rounding, waiting for receipt, cancelling the second file and retrying manually', () =>
  workbench(async ({ page: p, open, input, commandWrites }) => {
    await ready(p, open)
    await p.evaluate(syntheticXHR)
    await input.fill('未发送')
    await (await choose(p)).setFiles([file('第一项.bin', 7), file('第二项.bin'), file('第三项.bin')])
    const panel = p.locator('.project-upload-progress')
    const progress = panel.getByRole('progressbar', { name: '工程文件上传进度' })
    await panel.getByText('1/3 · 第一项.bin').waitFor()
    // CHECK project-start
    assert.equal(await progress.getAttribute('value'), '0')
    assert.ok((await add(p).isDisabled()) && (await more(p).isDisabled()))
    assert.ok(await p.locator('button.send').isEnabled())
    await current(p, 'report', 3)
    await panel.getByText('43%').waitFor()
    // CHECK project-progress
    assert.equal(await progress.getAttribute('value'), '43')
    await current(p, 'report', 9)
    await panel.getByText('正在确认').waitFor()
    // CHECK project-await
    assert.equal(await progress.getAttribute('value'), '100')
    assert.equal(await p.evaluate(() => window.records.length), 1)
    await current(p, 'finish')
    await panel.getByText('2/3 · 第二项.bin').waitFor()
    await p.getByText('已上传到工程目录 1/3 · 第一项.bin').waitFor()
    // CHECK project-next
    assert.equal(await progress.getAttribute('value'), '0')
    await button(panel, '取消').click()
    const cancelled = p.getByText('已完成 1/3，已停止 · 第二项.bin · 已取消上传，如有需要请核对目标目录。')
    await cancelled.waitFor()
    await gone(panel)
    // CHECK project-cancel
    assert.deepEqual(await p.evaluate(() => window.records.map((r) => !!r.cancelled)), [false, true])
    assert.ok(await more(p).isEnabled())
    assert.equal(await p.locator('.composer .error').count(), 0)
    await (await choose(p)).setFiles(file('第二项.bin'))
    await panel.getByText('第二项.bin').waitFor()
    await current(p, 'finish')
    await p.getByText('已上传到工程目录 · 第二项.bin').waitFor()
    // CHECK project-again
    assert.equal(await p.evaluate(() => window.records.length), 3)
    assert.equal(await input.inputValue(), '未发送')
    assert.equal(commandWrites.length, 0)
  }))

test('switching threads retires the chooser and cancels old transfers or stale callbacks', () =>
  workbench(async ({ page: p, open, commandWrites }) => {
    await ready(p, open)
    await p.evaluate(syntheticXHR)
    const picker = await choose(p)
    await open('项目 B')
    await p.getByText('项目 B 最近消息', { exact: true }).waitFor()
    await picker.setFiles(file())
    await tick(p)
    // CHECK project-old-chooser
    assert.equal(await p.evaluate(() => window.records.length), 0)
    await (await choose(p)).setFiles([file('B.bin'), file('B2.bin')])
    await p.locator('.project-upload-progress').waitFor()
    await open()
    await p.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await p.evaluate(() => {
      window.records[0].report(1)
      window.records[0].finish()
    })
    await tick(p)
    // CHECK project-retire
    assert.deepEqual(await p.evaluate(() => window.records.map((r) => !!r.cancelled)), [true])
    assert.equal(await p.locator('.project-upload-progress').count(), 0)
    assert.equal(await p.getByText(/B.bin/).count(), 0)
    assert.equal(commandWrites.length, 0)
  }))

test('overflow goes through a separate scope check, and may only transfer once in its original directory', async (t) => {
  const p = await component(t)
  const states = await p.evaluate(async () => {
    const { useProjectFileUpload } = await import('/src/workspace/projectFileUpload.ts')
    const scope = Vue.ref({ target: 't', epoch: 'e', threadId: 's' })
    const allowed = Vue.ref(true)
    const chosen = new File(['bytes'], 'f')
    const records = []
    let panel,
      clicks = 0
    const picker = Vue.shallowRef({
      click() {
        clicks++
      },
    })
    const app = Vue.createApp({
      setup() {
        panel = useProjectFileUpload(
          picker,
          () => scope.value,
          () => allowed.value,
          (ref, file, signal, progress) =>
            new Promise((resolve, reject) => records.push({ ref, file, signal, progress, resolve, reject })),
        )
        return () => Vue.h('div')
      },
    })
    app.mount('#app')
    const offer = () => {
      panel.offer.value = {
        scope: scope.value,
        items: [{ file: chosen, reason: 'over' }],
        cwd: '/fixture/source',
      }
    }
    const confirm = () => panel.confirm('/fixture/source')
    const select = () => panel.selected({ currentTarget: { files: [chosen], value: 'picked' } })
    const log = []
    for (const path of [undefined, '/fixture/other']) {
      offer()
      panel.confirm(path)
      confirm()
      log.push([panel.offer.value, records.length])
    }
    offer()
    panel.options.value = true
    allowed.value = false
    panel.choose()
    log.push([panel.offer.value, panel.options.value, clicks])
    allowed.value = true
    offer()
    confirm()
    confirm()
    panel.choose()
    log.push([records.length, clicks, panel.progress.value])
    allowed.value = false
    log.push(records[0].signal.aborted)
    records[0].reject('cancelled')
    await Vue.nextTick()
    log.push([panel.error.value, panel.progress.value])
    allowed.value = true
    panel.choose()
    scope.value = { ...scope.value, epoch: 'new' }
    select()
    log.push([clicks, records.length, panel.note.value])
    panel.choose()
    select()
    records.at(-1).reject(null)
    await Vue.nextTick()
    log.push([panel.error.value, panel.note.value])
    panel.choose()
    select()
    app.unmount()
    log.push([records.length, records.at(-1).signal.aborted])
    return log
  })
  // CHECK project-path
  assert.deepEqual(states.slice(0, 2), [
    [null, 0],
    [null, 0],
  ])
  // CHECK project-permission
  assert.deepEqual(states.slice(2, 6), [[null, false, 0], [1, 0, 0], true, [false, null]])
  // CHECK project-epoch
  assert.deepEqual(states[6], [1, 1, ''])
  // CHECK project-unknown
  assert.deepEqual(states[7], [true, '已完成 0/1，已停止 · f · 上传未确认，请核对目标目录。'])
  // CHECK project-unmount
  assert.deepEqual(states[8], [3, true])
})

test('XHR adapter rejects missing or changed identity, pre-cancelled uploads and malformed responses', async (t) => {
  const p = await component(t)
  await p.evaluate(syntheticXHR)
  const info = await p.evaluate(async () => {
    const { ApiV2Adapter } = await import('/src/adapters/apiV2.ts')
    const api = await import('/src/api.ts')
    const file = new File(['abc'], '合成.zip')
    const ref = { target: 't', threadId: 's', epoch: 'e' }
    let ready = false,
      expired = 0
    const adapter = new ApiV2Adapter()
    const progress = []
    const read = (controller = new AbortController()) =>
      adapter
        .uploadProjectFile(ref, file, controller.signal, (x) => progress.push(x))
        .catch((e) => [e.status ?? null, e.message, e.code ?? null, e.requestId ?? null])
    const out = []
    const ctrl = new AbortController()
    ctrl.abort(new Error('已主动取消'))
    api.bindMutationReadiness(() => ready)
    out.push(await read())
    api.bindSessionDevice('fixture')
    out.push(await read())
    ready = true
    out.push(await read(ctrl))
    out.push(window.records.length)
    const stale = read()
    api.bindSessionDevice('new-fixture')
    window.records.at(-1).report(1)
    window.records.at(-1).finish()
    out.push(await stale)
    window.addEventListener(api.AUTH_EXPIRED, () => expired++)
    for (const status of [401, 409]) {
      const res = read()
      const xhr = window.records.at(-1)
      xhr.status = status
      xhr.response = { detail: '合成错误', code: 'FIXTURE', requestId: 'not-a-request-id' }
      xhr.onload()
      out.push(await res)
    }
    const prev = window.XMLHttpRequest.prototype.send
    window.XMLHttpRequest.prototype.send = () => {
      throw new Error('模拟发送异常')
    }
    out.push(await read())
    window.XMLHttpRequest.prototype.send = prev
    return { out, progress, expired }
  })
  // CHECK project-identity
  assert.deepEqual(info.out.slice(0, 4), [
    [409, '登录会话已变化。', null, null],
    [403, '连接状态待核对，请恢复后重新操作。', null, null],
    [null, '已主动取消', null, null],
    0,
  ])
  // CHECK project-stale
  assert.deepEqual(info.out[4], [409, '登录会话已变化。', null, null])
  assert.deepEqual(info.progress, [])
  // CHECK project-expired
  assert.equal(info.expired, 1)
  assert.deepEqual(info.out.slice(5, 7), [
    [401, '合成错误', 'FIXTURE', null],
    [409, '合成错误', 'FIXTURE', null],
  ])
  // CHECK project-throw
  assert.equal(info.out[7][1], '模拟发送异常')
})

test('a changed cwd while the overflow dialog is open disables original-file upload', () =>
  workbench(async ({ page: p, open, controls, versions, publish, commandWrites }) => {
    let posts = 0
    await p.route('**/project-files?*', (r) => {
      posts++
      return r.abort()
    })
    await ready(p, open)
    await (await choose(p, true)).setFiles(file('overflow.txt', 9))
    const panel = p.getByRole('dialog', { name: '附件超限' })
    const yes = button(panel, '上传原文件')
    await yes.waitFor()
    assert.ok(await yes.isEnabled())
    controls.controlStatusOverride = { cwd: '/fixture/replaced' }
    // Live workspace refresh coalesces changes for up to six seconds.
    const check = p.waitForResponse('**/targets/east/threads/shared/control', { timeout: 11500 })
    versions.east.revision++
    publish()
    await check
    // CHECK project-path-change
    await panel.locator('button.primary:disabled').waitFor()
    await button(panel, '取消').click()
    assert.equal(posts + commandWrites.length, 0)
  }, limited))

test('while project upload is active, paste keeps an inline draft but cannot launch an overflow upload', () =>
  workbench(async ({ page: p, open, input, commandWrites }) => {
    await ready(p, open)
    await p.evaluate(syntheticXHR)
    await (await choose(p)).setFiles(file())
    const panel = p.locator('.project-upload-progress')
    await panel.waitFor()
    await input.evaluate((el) => {
      const data = new DataTransfer()
      data.items.add(new File(['abc'], 'f'))
      data.items.add(new File(['too long'], 'larger.txt'))
      el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true }))
    })
    await p.getByText(/暂时无法上传到工程目录/).waitFor()
    // CHECK project-inline
    assert.equal(await p.locator('.attached-file span').innerText(), 'f')
    assert.equal(await p.getByRole('dialog', { name: '附件超限' }).count(), 0)
    assert.equal(await p.evaluate(() => window.records.length), 1)
    await button(panel, '取消').click()
    await gone(panel)
    assert.equal(commandWrites.length, 0)
  }, limited))
