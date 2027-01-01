// An isolated upload uses the browser's real XHR. Never override a backend
// rejection with success. The Python parent verifies all delivered file bytes.
import assert from 'node:assert/strict'
import { api, mode, narrow, button, fixture, pair, check } from './registry_fixture.mjs'
import { open, permit, base, selected, epoch, message, matches, firstText } from './delivery_fixture.mjs'
import { until } from './interaction_pair.mjs'
const variant = process.env.RC_TASK_SCENARIO
const sending = variant === 'button' || variant === 'enter'
const python = mode === 'python'
const file = (name) => ({ name, mimeType: 'application/octet-stream', buffer: Buffer.from('fixture bytes') })
let name,
  device,
  url,
  sent = false
function allowed(request) {
  if (request.method() !== 'POST') return permit(request)
  const headers = request.headers()
  if (!device || headers['x-rc-device'] !== device) return false
  if (
    request.url() === url &&
    name &&
    headers['x-rc-file-name'] === name &&
    headers['content-type'] === 'application/octet-stream'
  ) {
    name = null
    return true
  }
  if (
    !sending ||
    sent ||
    request.url() !== selected + '/messages' ||
    !permit(request) ||
    !message(request.postDataJSON(), firstText, null)
  )
    return false
  sent = true
  return true
}

function capture({ variant, urls, epoch, target, thread }) {
  const native = XMLHttpRequest.prototype.send
  const state = (window.uploadProbe = { expired: 0, files: [], pre: [] })
  window.addEventListener('codex-rc:auth-expired', () => state.expired++)
  XMLHttpRequest.prototype.send = function (file) {
    if (!(file instanceof File)) return Reflect.apply(native, this, arguments)
    const row = { name: file.name }
    state.files.push(row)
    const load = this.onload
    this.onload = (event) => {
      const data = this.response
      row.code = this.status
      row.stored = this.status === 201 && data?.name === file.name && data.size === file.size
      row.stub =
        this.status === 422 &&
        this.getResponseHeader('X-RC-Stub') === 'true' &&
        data?.code === 'NOT_IMPLEMENTED' &&
        data.phase === 'before_dispatch'
      if (variant === 'malformed' && row.stored) {
        if (file.name === 'status.bin') Object.defineProperty(this, 'status', { value: 200 })
        else {
          const value =
            file.name === 'name.bin'
              ? { ...data, name: 'other.bin' }
              : file.name === 'size.bin'
                ? { ...data, size: file.size + 1 }
                : null
          Object.defineProperty(this, 'response', { value })
        }
      }
      if (row.stored && variant === 'malformed') {
        row.delivered = {
          status: this.status,
          name: this.response?.name,
          size: this.response?.size,
          empty: this.response === null,
        }
      }
      if (variant === 'button' || variant === 'enter') {
        const abort = this.abort.bind(this)
        row.aborts = 0
        this.abort = () => {
          row.aborts++
          abort()
        }
        state.release = () => load.call(this, event)
      } else load.call(this, event)
    }
    return Reflect.apply(native, this, arguments)
  }
  const read = window.fetch
  window.fetch = async function (input, options) {
    const i = urls.indexOf(new URL(input, location.href).href)
    const res = await Reflect.apply(read, this, arguments)
    if (i < 0 || !res.ok || !state.release) return res
    if (i === 3 && options?.method === 'POST') {
      const wait = Promise.withResolvers()
      state.accept = wait.resolve
      await wait.promise
    } else if (i < 3 && options?.method === 'GET') {
      const data = await res.clone().json()
      state.pre[i] =
        i === 0
          ? data.targetId === target && data.thread.id === thread && data.epoch === epoch
          : i === 1
            ? data.items.length === 0
            : data.items.some((t) => t.id === target && t.manageable && t.connectionState === 'online')
    }
    return res
  }
}
async function run(page, changes, activate) {
  const context = await open(page, activate)
  const { session, control, input, send, writes } = context
  device = session.deviceId
  const thread = control.thread.id
  url = selected + '/project-files?connectionEpoch=' + encodeURIComponent(epoch)
  const urls = [
    selected + '/control',
    base + '/operations?' + new URLSearchParams({ threadId: thread }),
    api + 'targets',
    selected + '/messages',
  ]
  await page.evaluate(capture, { variant, urls, epoch, target: control.targetId, thread })
  const more = page.locator('.attachment-upload-toggle')
  const progress = page.locator('.project-upload-progress')
  const note = page.getByRole('status').filter({ hasText: /已上传到工程目录|已完成 \d+\/\d+，已停止/ })
  let chosen = 0
  page.on('filechooser', () => chosen++)
  async function pick(first, batch = false) {
    await activate(more)
    const [selector] = await Promise.all([
      page.waitForEvent('filechooser'),
      activate(button(page, '上传到工程目录')),
    ])
    name = first
    if (variant === 'expired')
      await page.context().clearCookies({ name: '__Host-rc-login-' + new URL(api).port })
    await selector.setFiles([file(first), ...(batch ? [file('never.bin')] : [])])
  }
  const known = (key) => page.evaluate((k) => window.uploadProbe.files.at(-1)?.[k], key)
  const last = async (first) => {
    await note.filter({ hasText: first }).waitFor()
    return (
      (await note.innerText()).startsWith('已完成 0/2，已停止 · ' + first + ' · ') &&
      !(await progress.count()) &&
      (await more.isEnabled())
    )
  }
  if (sending) {
    await pick('single.bin')
    await page.waitForFunction(() => !!window.uploadProbe.release)
    assert.ok(!name && (await known(python ? 'stored' : 'stub')) && (await progress.isVisible()))
    await input.fill(firstText)
    await send.waitFor()
    assert.ok((await more.isDisabled()) && (await button(page, '添加附件').isDisabled()))
    const receipt = page.waitForResponse(urls[3])
    await (variant === 'button' ? activate(send) : input.press('Enter'))
    await page.waitForFunction(() => !!window.uploadProbe.accept)
    const response = await receipt
    const waiting =
      (await known('aborts')) === 0 &&
      (await progress.isVisible()) &&
      (await page.locator('button.send').getAttribute('aria-busy')) === 'true' &&
      (await page.evaluate(() => [0, 1, 2].every((i) => window.uploadProbe.pre[i])))
    assert.ok(
      waiting &&
        sent &&
        writes.length === 1 &&
        message(writes[0], firstText, null) &&
        !writes[0].images &&
        !writes[0].files &&
        response.ok(),
    )
    await page.evaluate(() => window.uploadProbe.accept())
    await until(async () => (await known('aborts')) === 1 && (await input.inputValue()) === '')
    assert.ok(matches(await response.json(), writes[0].operationId))
    await page.evaluate(() => window.uploadProbe.release())
    await note.waitFor()
    const independent =
      (await note.innerText()) === '已完成 0/1，已停止 · single.bin · 已取消上传，如有需要请核对目标目录。' &&
      chosen === 1 &&
      changes.filter((u) => u === url).length === 1 &&
      !(await progress.count())
    const scope =
      '发送纯文字，H086、H067、H045 和单次 H096 实读。消息回执前仍有进度，收尾中止上传一次，迟交后提示已取消并核对目录。' +
      (python ? '真实 H101 201 已落盘，暂缓回调。' : 'Rust H101 真实 422 占位拒绝，暂缓回调。')
    if (variant === 'enter') {
      check('W17-220', independent, '按 Enter' + scope)
    } else if (narrow) {
      check('W17-219', independent, '手机轻点' + scope)
    } else {
      check('W17-218', independent, '桌面点击' + scope)
    }
  } else if (variant === 'expired') {
    const verify = page.waitForResponse(api + 'auth/session')
    await pick('expired.bin', true)
    await button(page, '登录').waitFor()
    check(
      'W16-214',
      !name &&
        (await known('code')) === 401 &&
        !(await (await verify).json()).authenticated &&
        changes.filter((u) => u === url).length === 1 &&
        (await page.evaluate(() => window.uploadProbe.expired === 1)) &&
        !(await page.locator('.workspace').count()),
      '选择合成文件后移除本设备的临时登录 Cookie。真实 H101 401，统一身份事件一次，H027 核实匿名，工作台撤下，第二项未派发',
    )
  } else {
    for (const token of ['name', 'size', 'empty', 'status']) {
      const first = token + '.bin'
      await pick(first, true)
      const stopped = await last(first)
      if (!python) {
        check(
          'FE6.Rust.upload.blocked',
          stopped && !name && (await known('stub')) && chosen === 1,
          '真实 H101 仅返回 422 占位，未构造 201 成功，不声称覆盖四个畸形成功回执',
        )
        break
      }
      const reason = ['name', 'size'].includes(token)
        ? '上传回执不匹配，请核对目标目录。'
        : '上传未确认，请核对目标目录后重试。'
      const refused =
        stopped &&
        !name &&
        (await known('stored')) &&
        (await note.innerText()).endsWith(reason) &&
        changes.filter((u) => u === url).length === chosen
      const data = await known('delivered')
      const bytes = file(first).buffer.length
      const scope = '，原件已在临时 SFTP 落盘。仅交付时改写，提示核对目录且未发送第二项'
      if (token === 'name')
        check(
          'W16-203',
          refused && data.status === 201 && data.name === 'other.bin' && data.size === bytes,
          'H101 201 回执错名' + scope,
        )
      if (token === 'size')
        check(
          'W16-204',
          refused && data.status === 201 && data.name === first && data.size === bytes + 1,
          'H101 201 回执字节数多一' + scope,
        )
      if (token === 'empty')
        check('W16-205', refused && data.status === 201 && data.empty, 'H101 201 空响应' + scope)
      if (token === 'status')
        check(
          'W16-206',
          refused && data.status === 200 && data.name === first && data.size === bytes,
          'H101 改为 HTTP 200，名称大小仍正确' + scope,
        )
    }
    let cut = false
    await page.route(
      url,
      async (route) => {
        const req = route.request()
        cut =
          req.method() === 'POST' &&
          req.headers()['x-rc-device'] === device &&
          req.headers()['x-rc-file-name'] === 'network.bin'
        return route.abort('connectionfailed')
      },
      { times: 1 },
    )
    await pick('network.bin', true)
    check(
      'W16-215',
      (await last('network.bin')) &&
        cut &&
        name === 'network.bin' &&
        (await note.innerText()).endsWith('上传连接异常，请核对目标目录后重试。') &&
        changes.filter((u) => u === url).length === chosen - 1,
      '仅在浏览器路由截断首项 H101，真实 XHR 错误事件触发核对目录提示并撤销进度。未向服务派发该项或下一项，不代表服务端上传能力',
    )
  }
  assert.equal(writes.length, Number(sending))
  assert.equal(await page.evaluate(() => window.uploadProbe.files.length), chosen)
}
await pair(() => fixture(narrow, variant === 'limits' ? limits : run, allowed))

// The real deployment supplies all six defaults. Tighter numbers apply to
// this browser only. Use tiny files and make every actual upload fail closed.
async function limits(page, changes, activate) {
  const defaults = {
    messageChars: 64000,
    imageCount: 10,
    imageSourceBytes: 20_000_000,
    fileCount: 10,
    textFileBytes: 1048576,
    projectFileBytes: 1073741824,
  }
  const messageLimits = {
    messageChars: 4,
    imageCount: 1,
    imageSourceBytes: 100,
    fileCount: 1,
    textFileBytes: 8,
    projectFileBytes: 256,
  }
  let original
  await page.route(
    api + 'deployment',
    async (route) => {
      if (route.request().method() !== 'GET') return route.abort()
      const real = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
      const data = await real.json()
      if (!real.ok() || data.apiVersion !== 2 || real.headers()['x-rc-stub'] === 'true') return route.abort()
      original = data.messageLimits
      return route.fulfill({ json: { ...data, messageLimits } })
    },
    { times: 1 },
  )
  let chosen = 0
  page.on('filechooser', () => chosen++)
  const { input, send, session } = await open(page, activate)
  device = session.deviceId
  assert.deepEqual(original, defaults)
  await input.fill('A🙂中B')
  await send.waitFor()
  await input.fill('A🙂中BC')
  const disabled = page.locator('button.send:disabled')
  await disabled.waitFor()
  check(
    'W15-013',
    original.messageChars === 64000 && (await disabled.getAttribute('title')) === '上限 4 字，已超出 1 字。',
    'H028 原始正文上限 64000，交付时改为 4，含非 BMP 的四码点可发，五码点禁用且超出一字。未测无效上限回退',
  )
  await input.fill('abc')
  await send.waitFor()
  const png = Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC',
    'base64',
  )
  const image = (name, buffer = png) => ({ name, mimeType: 'image/png', buffer })
  const text = (name, value) => ({ name, mimeType: 'text/plain', buffer: Buffer.from(value) })
  const choose = async (control, files) => {
    const [picker] = await Promise.all([page.waitForEvent('filechooser'), activate(control)])
    await picker.setFiles(files)
  }
  await choose(button(page, '添加附件'), [
    image('large.png', Buffer.concat([png, Buffer.alloc(101 - png.length)])),
    image('first.png'),
    image('second.png'),
    text('over.txt', 'a'),
    text('a.txt', '中'),
    text('b.txt', 'a'),
  ])
  const offer = page.getByRole('dialog', { name: '附件超限' })
  await offer.waitFor()
  const notes = await offer.locator('li').allTextContents()
  assert.deepEqual(notes, [
    'large.png · 原图超过大小限制（0.0001 MB）',
    'second.png · 图片最多 1 张',
    'over.txt · 文本附件合计超限（含文件名，最多 8 字节）',
    'b.txt · 文本最多 1 个',
  ])
  await activate(button(offer, '取消'))
  await activate(page.locator('.attachment-upload-toggle'))
  await choose(button(page, '上传到工程目录'), [{ ...file('big.bin'), buffer: Buffer.alloc(257) }])
  await page.getByText('文件为空或超过工程上传限制，未上传 · big.bin', { exact: true }).waitFor()
  check(
    'W16-001',
    chosen === 2 &&
      (await button(page, '预览图片 1').isVisible()) &&
      (await button(page, '移除文件 a.txt').isVisible()) &&
      changes.every((u) => !u.includes('/messages') && !u.includes('/project-files')),
    '真实 H028 图片、文本、工程默认值核对。受控收紧图片数和原图字节、文本数和含名称的 UTF-8 字节、工程单件字节。仅第一图和恰好八字节的文本可见，超限文件未派发',
  )
}
