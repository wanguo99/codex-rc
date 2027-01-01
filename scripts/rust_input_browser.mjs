// Exercise the stock composer through the real deployment, auth, catalog and control APIs.
// Only the synthetic project upload may reach SFTP. Never dispatch a turn.
import assert from 'node:assert/strict'
import { unlink, writeFile } from 'node:fs/promises'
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
  const { url, password, base, epoch, limits, moveMarker, delayControl, lastControl } = await json(stdin)
  assert.match(url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
  const { origin, port, host } = new URL(url)
  assert.ok(origin === url && Number(port) >= 1024 && !['7002', '8001'].includes(port))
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
    // INT-078: Playwright installs a wildcard for a function matcher. Removing
    // it can redispatch an unrelated request still owned by the context guard.
    const control = origin + base + '/control'
    const endpoint = origin + base + '/project-files?' + new URLSearchParams({ connectionEpoch: epoch })
    async function interceptUpload(handle) {
      await page.route(endpoint, (route) => {
        assert.equal(route.request().method(), 'POST')
        assert.equal(route.request().url(), endpoint)
        return handle(route)
      })
    }
    // A similar GET must reach the context, never the page handler or server.
    async function checkMiss(address) {
      let hits = 0
      await context.route(
        address,
        (route) => {
          assert.equal(route.request().method(), 'GET')
          hits++
          return route.fulfill({ status: 204 })
        },
        { times: 1 },
      )
      assert.equal(await page.evaluate(async (url) => (await fetch(url)).status, address), 204)
      assert.equal(hits, 1)
    }
    let heldVersion
    async function delaySnapshot() {
      await page.route(
        control,
        async (route) => {
          assert.equal(route.request().method(), 'GET')
          assert.equal(route.request().url(), control)
          const response = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
          const snapshot = await response.json()
          assert.equal(snapshot.thread.cwd, '/workspace')
          heldVersion = snapshot.projectDirectoryVersion
          // The server has completed H086, but the page has not consumed it yet.
          await writeFile(moveMarker, '', { flag: 'wx' })
          await route.fulfill({ response })
        },
        { times: 1 },
      )
      await checkMiss(control + '?extra=1')
    }
    if (delayControl && !lastControl) await delaySnapshot()
    const snapshot = page.waitForResponse(control)
    await page.locator('.thread-row').filter({ hasText: 'History fixture' }).first().click()
    const { projectDirectoryVersion: selected, thread } = await (await snapshot).json()
    assert.equal(thread.cwd, '/workspace')
    assert.match(selected, /^[0-9a-f]{64}$/)
    const editor = page.getByLabel('会话消息输入')
    await editor.waitFor()
    async function rejectMove() {
      const attempts = []
      await interceptUpload(async (route) => {
        const request = route.request()
        attempts.push(decodeURIComponent(request.headers()['x-rc-file-name']))
        if (delayControl) assert.ok(heldVersion === selected)
        assert.ok(request.headers()['x-rc-project-directory-version'] === selected)
        assert.ok(!request.url().includes(selected))
        // In the second scenario H101 has left the page but not reached the service.
        if (!delayControl) await writeFile(moveMarker, '', { flag: 'wx' })
        const response = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
        assert.equal(response.status(), 409)
        assert.equal((await response.json()).code, 'PROJECT_DIRECTORY_CHANGED')
        await route.fulfill({ response })
      })
      if (delayControl) {
        stage = 'INT-055 delayed control and overflow confirmation'
        await pick(file('moved.txt', 'b'.repeat(4096)))
        await offer.getByText('/workspace', { exact: true }).waitFor()
        // The newer stock client reads H086 again for this file, after confirmation.
        if (lastControl) await delaySnapshot()
        await offer.getByRole('button', { name: '上传原文件' }).click()
        await page.getByText('已完成 0/1，已停止 · moved.txt').waitFor()
      } else {
        stage = 'INT-055 delayed batch upload'
        await button('更多附件选项').click()
        await pick([file('moved.txt', 'sent'), file('queued.txt', 'queued')], '上传到工程目录')
        await page.getByText('已完成 0/2，已停止 · moved.txt').waitFor()
      }
      assert.deepEqual(attempts, ['moved.txt'])
      await page.unroute(endpoint)
      await unlink(moveMarker)
    }
    if (delayControl) {
      await rejectMove()
      assert.equal(submissions.length, 0)
      assert.equal(blocked, false)
      return
    }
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
        page.waitForEvent('requestfailed', (r) => r.url() === endpoint),
        action(),
      ])
      assert.equal(request.method(), 'POST')
      assert.equal(new URL(request.url()).searchParams.get('connectionEpoch'), epoch)
      assert.equal(request.headers()['x-rc-file-name'], encodeURIComponent(file.name))
      assert.ok(request.headers()['x-rc-project-directory-version'] === selected)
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

    stage = 'F11-024 cancel and confirm'
    const sent = []
    const received = []
    const denied = []
    const revoked = file('revoked.txt', 'first')
    const queued = file('never.txt', 'second')
    const detail = '授权已变化，请重新登录。'
    await interceptUpload(async (route) => {
      const req = route.request()
      const name = decodeURIComponent(req.headers()['x-rc-file-name'])
      assert.ok(req.headers()['x-rc-project-directory-version'] === selected)
      assert.equal(req.url().includes(selected), false)
      // One handler owns H101 throughout this phase. Only the synthetic
      // denied selection is intercepted before SFTP, including any replay.
      if (name === revoked.name || name === queued.name) {
        denied.push([name, req.method(), new URL(req.url()).searchParams.get('connectionEpoch')])
        return route.fulfill({ status: 403, json: { code: 'HTTP_403', detail } })
      }
      sent.push([name, new URL(req.url()).searchParams.get('connectionEpoch'), req.postDataBuffer().length])
      const response = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
      received.push([response.status(), await response.json()])
      // Only perturb the return trip, after the real backend published the file.
      if (name === 'lost.txt') return route.abort('failed')
      if (name === 'bad-size.txt')
        return route.fulfill({ response, json: { ...received.at(-1)[1], size: 4095 } })
      if (name === 'bad-version.txt')
        return route.fulfill({
          response,
          json: { name, size: 4096, projectDirectoryVersion: '0'.repeat(64) },
        })
      return route.fulfill({ response })
    })
    await checkMiss(endpoint + '&extra=1')
    await checkMiss(origin + base + '/project-files?connectionEpoch=stale')
    await pick(overflow)
    await cancel(/文本最多 2 个/)
    assert.equal(sent.length, 0)
    stage = 'INT-070 denied queue and manual reselection'
    await button('更多附件选项').click()
    await pick([revoked, queued], '上传到工程目录')
    await page.getByText('已完成 0/2，已停止 · ' + revoked.name + ' · ' + detail, { exact: true }).waitFor()
    assert.deepEqual(denied, [[revoked.name, 'POST', epoch]])
    await page.evaluate(() => window.dispatchEvent(new Event('online')))
    assert.equal(await editor.inputValue(), exact)
    assert.deepEqual(await files.allTextContents(), ['a.txt', '字.txt'])
    await button('更多附件选项').click()
    assert.equal(sent.length, 0)
    await pick(max, '上传到工程目录')
    await page.getByText('已上传到工程目录 · 工程.txt', { exact: true }).waitFor()
    for (const [name, note] of [
      ['转存.txt', '已上传到工程目录 · 转存.txt'],
      ['bad-size.txt', '上传回执不匹配，请核对目标目录。'],
      ['bad-version.txt', '上传回执不匹配，请核对目标目录。'],
      ['lost.txt', '上传连接异常，请核对目标目录后重试。'],
    ]) {
      stage = 'F11-035 confirmation ' + name
      await pick(file(name, 'b'.repeat(4096)))
      await offer.getByText(/Loopback fixture/).waitFor()
      await offer.getByText('/workspace', { exact: true }).waitFor()
      await offer.getByText(name + ' · 文本最多 2 个').waitFor()
      await offer.getByRole('button', { name: '上传原文件' }).click()
      stage = 'F11-035 receipt ' + name
      await page.getByText(note).waitFor()
      if (name !== '转存.txt') {
        await page.getByText('已完成 0/1，已停止 · ' + name).waitFor()
        assert.equal(await page.getByText('已上传到工程目录 · ' + name).count(), 0)
      }
    }
    const names = ['工程.txt', '转存.txt', 'bad-size.txt', 'bad-version.txt', 'lost.txt']
    assert.deepEqual(
      sent,
      names.map((name) => [name, epoch, 4096]),
    )
    assert.deepEqual(
      received,
      names.map((name) => [201, { name, size: 4096, projectDirectoryVersion: selected }]),
    )
    assert.deepEqual(denied, [[revoked.name, 'POST', epoch]])
    await page.unroute(endpoint)

    await rejectMove()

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
