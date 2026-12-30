import assert from 'node:assert/strict'
import { api, button, check, fixture, narrow, pair } from './registry_fixture.mjs'
import { epoch, open, permit, selected } from './delivery_fixture.mjs'

const late = process.env.RC_TASK_SCENARIO === 'transfer'
const file = (name) => ({ name, mimeType: 'application/octet-stream', buffer: Buffer.from('fixture bytes') })
let device,
  destination,
  dispatched = 0
function allowed(req) {
  if (req.method() !== 'POST') return permit(req)
  const headers = req.headers()
  if (
    !late ||
    dispatched ||
    !device ||
    req.url() !== destination ||
    headers['x-rc-device'] !== device ||
    headers['x-rc-file-name'] !== 'expired.bin' ||
    headers['content-type'] !== 'application/octet-stream'
  )
    return false
  dispatched++
  return true
}

// Only delay delivery of a successful H086. Never fabricate either HTTP status.
function observe({ url, late }) {
  const original = window.fetch
  const probe = (window.expiryProbe = { expiry: 0, reads: [], files: [] })
  const gate = new Promise((resume) => {
    probe.resume = resume
  })
  window.addEventListener('codex-rc:auth-expired', () => probe.expiry++)
  window.fetch = async (...args) => {
    const response = await original(...args)
    if (response.url === url && args[1]?.method === 'GET') {
      probe.reads.push(response.status)
      if (late && response.ok) {
        const { thread } = await response.clone().json()
        probe.cwd = thread.cwd
        await gate
      }
    }
    return response
  }
  const send = XMLHttpRequest.prototype.send
  XMLHttpRequest.prototype.send = function (body) {
    if (body instanceof File) {
      const loaded = this.onload
      this.onload = (event) => {
        probe.files.push(this.status)
        loaded.call(this, event)
      }
    }
    return Reflect.apply(send, this, arguments)
  }
}

async function run(page, changes, activate) {
  const { session, control, writes } = await open(page, activate)
  device = session.deviceId
  destination = selected + '/project-files?connectionEpoch=' + encodeURIComponent(epoch)
  await activate(page.locator('.attachment-upload-toggle'))
  const [picker] = await Promise.all([
    page.waitForEvent('filechooser'),
    activate(button(page, '上传到工程目录')),
  ])
  await page.evaluate(observe, { url: selected + '/control', late })
  const expire = () => page.context().clearCookies({ name: '__Host-rc-login-' + new URL(api).port })
  const sessionReads = new WeakSet()
  const started = (req) => {
    if (req.method() === 'GET' && req.url() === api + 'auth/session') sessionReads.add(req)
  }
  page.on('request', started)
  const verified = page.waitForResponse((r) => sessionReads.has(r.request()))
  try {
    if (!late) await expire()
    await picker.setFiles([file('expired.bin'), file('never.bin')])
    if (late) {
      await page.waitForFunction(() => !!window.expiryProbe.cwd)
      assert.equal(await page.evaluate(() => window.expiryProbe.cwd), control.thread.cwd)
      assert.equal(dispatched, 0)
      await expire()
      await page.evaluate(() => window.expiryProbe.resume())
    }
    const [identity] = await Promise.all([verified, button(page, '登录').waitFor()])
    const { reads, files, expiry } = await page.evaluate(() => {
      const { reads, files, expiry } = window.expiryProbe
      return { reads, files, expiry }
    })
    assert.deepEqual(reads, [late ? 200 : 401])
    assert.deepEqual(files, late ? [401] : [])
    assert.equal(dispatched, Number(late))
    assert.equal(changes.filter((url) => url === destination).length, dispatched)
    check(
      late ? 'W16-214' : 'FE13.upload.control401',
      identity.ok() &&
        (await identity.json()).authenticated === false &&
        expiry === 1 &&
        !(await page.locator('.workspace').count()) &&
        !writes.length,
      (late
        ? '末次目录回读 200 后临时登录失效，唯一原件请求实际收到 401。'
        : '选择后临时登录失效，目录回读实际收到 401，未派发文件请求。') +
        '统一身份事件一次，H027 确认匿名并退回登录，无第二件及消息。',
    )
  } finally {
    page.off('request', started)
    await page.evaluate(() => window.expiryProbe.resume())
  }
}

await pair(() => fixture(narrow, run, allowed))
