// Exercise the stock composer through the real deployment, auth, catalog and control APIs.
// Reject both kinds of outgoing submissions locally. No upload or turn is required.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { stdin } from 'node:process'
import { json } from 'node:stream/consumers'
import { crc32 } from 'node:zlib'

let stage = 'input'

// Insert a valid, variable-length tEXt chunk before IEND to vary only source bytes.
async function png(page, color, size) {
  const raw = await page.evaluate((fill) => {
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = 2
    const ctx = canvas.getContext('2d')
    ctx.fillStyle = fill
    ctx.fillRect(0, 0, 2, 2)
    return canvas.toDataURL('image/png').split(',')[1]
  }, color)
  const pixels = Buffer.from(raw, 'base64')
  const chunk = Buffer.alloc(size - pixels.length, 0x61)
  chunk.writeUInt32BE(chunk.length - 12)
  chunk.write('tEXtComment\x00', 4)
  chunk.writeUInt32BE(crc32(chunk.subarray(4, -4)), chunk.length - 4)
  const buffer = Buffer.concat([pixels.subarray(0, -12), chunk, pixels.subarray(-12)])
  return { name: color + '.png', mimeType: 'image/png', buffer }
}

function file(name, contents) {
  return { name, mimeType: 'text/plain', buffer: Buffer.from(contents) }
}

async function probe() {
  const { url, password, base, epoch, limits } = await json(stdin)
  assert.match(url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
  const { origin, port, host } = new URL(url)
  assert.ok(origin === url && Number(port) >= 1024 && port !== '7002')
  stage = 'chromium'
  const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  try {
    const context = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
    let blocked = false
    const submissions = []
    await context.route('**/*', (route) => {
      const request = route.request()
      const target = new URL(request.url())
      if (target.origin === origin) {
        if (target.pathname.endsWith('/messages') || target.pathname.endsWith('/project-files')) {
          submissions.push(request)
          return route.abort()
        }
        return route.continue()
      }
      blocked = true
      return route.abort()
    })
    await context.routeWebSocket(
      (target) => target.href !== 'wss://' + host + '/api/v2/events',
      (socket) => {
        blocked = true
        return socket.close()
      },
    )
    const page = await context.newPage()
    page.setDefaultTimeout(10000)
    const button = (name) => page.getByRole('button', { name, exact: true })
    async function pick(files, action = '添加附件') {
      const [chooser] = await Promise.all([page.waitForEvent('filechooser'), button(action).click()])
      await chooser.setFiles(files)
    }
    const offer = page.getByRole('dialog', { name: '附件超限' })
    async function cancel(reason) {
      await offer.getByText(reason).waitFor()
      await offer.getByRole('button', { name: '取消' }).click()
      await offer.waitFor({ state: 'detached' })
    }
    stage = 'login'
    const discovery = page.waitForResponse(url + '/api/v2/deployment')
    await page.goto(url + '/login')
    await page.fill('#login-name', 'admin')
    await page.fill('#login-password', password)
    await page.locator('button[type=submit]').click()
    stage = 'deployment'
    assert.deepEqual((await (await discovery).json()).messageLimits, limits)
    stage = 'idle fixture'
    await page.locator('.thread-row').filter({ hasText: 'History fixture' }).first().click()
    const editor = page.getByLabel('会话消息输入')
    await editor.waitFor()
    stage = 'F01-040 text boundary'
    const text = '文📋'.repeat(6)
    const exact = '　' + text + '　'
    await editor.fill(exact)
    const send = page.locator('button.send:enabled')
    await send.waitFor()
    await editor.fill(text + 'x')
    await page.locator('button.send:disabled[title="上限 12 字，已超出 1 字。"]').waitFor()
    await editor.press('Enter')
    assert.equal(await editor.inputValue(), text + 'x')
    await editor.fill(exact)
    await send.waitFor()

    stage = 'F01-042 source boundary'
    const first = await png(page, 'red', 510)
    const next = await png(page, 'blue', 510)
    const huge = await png(page, 'blue', 511)
    const preview = page.getByAltText('待发送图片')
    const src = (image) => 'data:image/png;base64,' + image.buffer.toString('base64')
    await pick(huge)
    await cancel(/原图超过大小限制/)
    assert.equal(await preview.count(), 0)
    await pick(first)
    await preview.waitFor()
    assert.equal(await preview.getAttribute('src'), src(first))
    stage = 'F01-041 capacity and replacement'
    await pick(next)
    await cancel(/图片最多 1 张/)
    await pick(huge, '替换')
    await cancel(/原图超过大小限制/)
    assert.equal(await preview.getAttribute('src'), src(first))
    await pick(next, '替换')
    await page.locator('.attachment-thumb img[src="' + src(next) + '"]').waitFor()
    assert.equal(await preview.count(), 1)

    stage = 'F01-044 aggregate UTF-8 budget'
    await pick(file('bad.txt', [255]))
    await page.getByText('请选择 UTF-8 文本文件。', { exact: true }).waitFor()
    const files = page.locator('.attached-files li span')
    await pick(file('a.txt', '文')) // 5 + 3
    await files.waitFor()
    await pick(file('字x.txt', 'hello')) // 8 + 5 => 21, extra byte in the name only
    await cancel(/含文件名，最多 20 字节/)
    assert.deepEqual(await files.allTextContents(), ['a.txt'])
    await pick(file('字.txt', 'hello'))
    await files.nth(1).waitFor()
    stage = 'F01-043 independent count'
    await pick(file('c', 'x'))
    await cancel(/文本最多 2 个/)
    assert.deepEqual(await files.allTextContents(), ['a.txt', '字.txt'])
    assert.equal(await preview.count(), 1)

    stage = 'F01-045 direct preflight'
    const max = file('工程.txt', 'a'.repeat(4096))
    const over = file('over.txt', 'a'.repeat(4097))
    for (const invalid of [file('empty.txt', ''), over]) {
      await button('更多附件选项').click()
      await pick([max, invalid], '上传到工程目录')
      await page.getByText('文件为空或超过工程上传限制，未上传 · ' + invalid.name).waitFor()
    }
    async function verifyUpload(file, action) {
      const [request] = await Promise.all([
        page.waitForEvent('requestfailed', (r) => new URL(r.url()).pathname === base + '/project-files'),
        action(),
      ])
      assert.equal(request.method(), 'POST')
      assert.equal(new URL(request.url()).searchParams.get('connectionEpoch'), epoch)
      assert.equal(request.headers()['x-rc-file-name'], encodeURIComponent(file.name))
      assert.deepEqual(request.postDataBuffer(), file.buffer)
      await page.getByText('已完成 0/1，已停止 · ' + file.name).waitFor()
    }
    assert.equal(submissions.length, 0)
    await button('更多附件选项').click()
    await verifyUpload(max, () => pick(max, '上传到工程目录'))
    stage = 'F01-045 overflow preflight'
    await pick(over)
    await page.getByText('文件超过工程上传上限。', { exact: true }).waitFor()
    assert.equal(await offer.count(), 0)
    const overflow = file('转存.txt', 'b'.repeat(4096))
    await pick(overflow)
    await offer.waitFor()
    assert.equal(submissions.length, 1)
    await verifyUpload(overflow, () => offer.getByRole('button', { name: '上传原文件' }).click())

    stage = 'outgoing message boundary'
    const message = page.waitForEvent('requestfailed', (r) => r.url() === url + base + '/messages')
    await send.click()
    const submitted = await message
    assert.equal(submitted.method(), 'POST')
    const body = submitted.postDataJSON()
    assert.equal(body.connectionEpoch, epoch)
    stage = 'outgoing text'
    assert.equal(body.text, text)
    stage = 'outgoing images'
    assert.deepEqual(body.images, [src(next)])
    stage = 'outgoing files'
    assert.deepEqual(body.files, [
      { name: 'a.txt', content: '文' },
      { name: '字.txt', content: 'hello' },
    ])
    stage = 'request isolation'
    assert.equal(submissions.length, 3)
    assert.equal(blocked, false)
  } finally {
    await browser.close()
  }
}

try {
  await probe()
} catch (error) {
  // Avoid logging request data, generated credentials or private paths.
  console.log(stage, error.name)
  process.exitCode = 1
}
