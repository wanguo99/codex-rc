import assert from 'node:assert/strict'
import { isDeepStrictEqual } from 'node:util'
import { api, button, check, fixture, narrow, pair } from './registry_fixture.mjs'
import { epoch, open, permit, selected } from './delivery_fixture.mjs'

const scenario = process.env.RC_TASK_SCENARIO
const late = scenario === 'transfer' || scenario === 'owned-transfer'
const owned = scenario === 'owned-control' || scenario === 'owned-transfer'
const file = (name) => ({
  name,
  mimeType: 'application/octet-stream',
  buffer: Buffer.from('fixture bytes'),
})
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

// Delay delivery of a successful H086 only. For the owned cases this
// happens at readProjectDirectory, never at an unrelated command refresh.
function observe({ url, late, session }) {
  const original = window.fetch
  const probe = (window.expiryProbe = {
    expiry: 0,
    reads: [],
    files: [],
    events: [],
  })
  const gate = new Promise((resume) => {
    probe.resume = resume
  })
  window.addEventListener(
    'codex-rc:auth-expired',
    () => {
      probe.expiry++
      probe.events.push('expired')
    },
    true,
  )
  window.fetch = async (...args) => {
    const afterExpiry = probe.expiry > 0
    const response = await original(...args)
    if (session && response.url === session && afterExpiry && args[1]?.method === 'GET') {
      const value = response.ok && (await response.clone().json())
      probe.events.push(value.authenticated === false ? 'anonymous' : 'unexpected')
    }
    if (response.url === url && args[1]?.method === 'GET') {
      probe.reads.push(response.status)
      if (response.status === 401) probe.events.push('control401')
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
        if (this.status === 401) probe.events.push('transfer401')
        loaded.call(this, event)
      }
    }
    return Reflect.apply(send, this, arguments)
  }
}

async function checkOwner(page, control, reads, checkExpiryOwner) {
  const { calls, events, bodies } = await page.evaluate(async () => ({
    calls: window.destination.calls,
    events: window.expiryProbe.events,
    bodies: await Promise.all(window.destination.bodies),
  }))
  const scope = [control.targetId, epoch, control.thread.id]
  const refreshes = checkExpiryOwner(calls, reads, scope, control.thread.cwd, late)
  assert.deepEqual(bodies, late ? [['expired.bin', Array.from(Buffer.from('fixture bytes'))]] : [])
  check(
    'FE13.upload.expiryOrder',
    isDeepStrictEqual(events, [late ? 'transfer401' : 'control401', 'expired', 'anonymous']),
    `上传目录核对 1 次，另有控制刷新 ${refreshes} 次。H${late ? '101' : '086'} 返回 401 后触发失效，再发 H027 并确认匿名。`,
  )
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
  // The isolated lab projects the selected Web as its only frontend/.
  const observer = owned && (await import('../../frontend/tests/fe13/upload-observer.mjs'))
  if (observer) await page.evaluate(observer.observeUpload, late)
  await page.evaluate(observe, {
    url: selected + '/control',
    late: late && !owned,
    session: owned && api + 'auth/session',
  })
  if (owned) {
    // Issue a real read on the same endpoint, while the chooser remains open.
    await page.evaluate((scope) => window.destination.refresh(scope), {
      target: control.targetId,
      epoch,
      threadId: control.thread.id,
    })
  }
  const expire = () => page.context().clearCookies({ name: '__Host-rc-login-' + new URL(api).port })
  const sessionReads = new WeakSet()
  const started = (req) => {
    if (req.method() === 'GET' && req.url() === api + 'auth/session') sessionReads.add(req)
  }
  page.on('request', started)
  try {
    const verified = page.waitForResponse((r) => sessionReads.has(r.request()))
    // A failed stage before the identity read still closes the page in pair().
    // Keep the original rejection for the explicit await below.
    verified.catch(() => {})
    if (!late) await expire()
    await picker.setFiles([file('expired.bin'), file('never.bin')])
    if (late) {
      if (owned) {
        await page.waitForFunction(() =>
          window.destination.calls.some((c) => c.name === 'readProjectDirectory' && c.cwd),
        )
      } else {
        await page.waitForFunction(() => !!window.expiryProbe.cwd)
        assert.equal(await page.evaluate(() => window.expiryProbe.cwd), control.thread.cwd)
      }
      assert.equal(dispatched, 0)
      await expire()
      await page.evaluate(
        (owned) => (owned ? window.destination.release() : window.expiryProbe.resume()),
        owned,
      )
    }
    const [identity] = await Promise.all([verified, button(page, '登录').waitFor()])
    const { reads, files, expiry } = await page.evaluate(() => {
      const { reads, files, expiry } = window.expiryProbe
      return { reads, files, expiry }
    })
    if (owned) await checkOwner(page, control, reads, observer.checkExpiryOwner)
    else assert.deepEqual(reads, [late ? 200 : 401])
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
    await page.evaluate(() => {
      window.expiryProbe.resume()
      window.destination?.release()
    })
  }
}

await pair(() => fixture(narrow, run, allowed))
