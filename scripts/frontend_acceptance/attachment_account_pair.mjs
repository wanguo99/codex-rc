import assert from 'node:assert/strict'
import { api, mode, narrow, origin, button, fixture, pair, check } from './registry_fixture.mjs'
import { selected, base, epoch, permit, open } from './delivery_fixture.mjs'
import { until } from './interaction_pair.mjs'

const upload = process.env.RC_TASK_SCENARIO === 'upload'
const file = (name) => ({
  name,
  mimeType: name.endsWith('.txt') ? 'text/plain' : 'application/octet-stream',
  buffer: Buffer.from('12345678'),
})
let pin, first
function allowed(req) {
  if (
    req.method() === 'POST' &&
    first &&
    req.url() === first.url &&
    req.headers()['x-rc-device'] === first.device &&
    req.headers()['x-rc-file-name'] === 'initial.bin' &&
    req.headers()['content-type'] === 'application/octet-stream'
  ) {
    first = null
    return true
  }
  if (req.method() !== 'PATCH') return false
  if (!pin || req.url() !== base + '/preferences' || req.frame().page() !== pin.peer) return permit(req)
  const p = req.postDataJSON()
  if (
    req.headers()['x-rc-device'] !== pin.device ||
    p.connectionEpoch !== epoch ||
    p.scope !== pin.scope ||
    !Number.isSafeInteger(p.revision) ||
    p.data?.pins?.length !== 1 ||
    p.data.pins[0] !== pin.thread ||
    p.data.manualOrder.length
  )
    return false
  pin = null
  return true
}

// Only H073 after the peer's actual pin is altered. Keep all public fields,
// including revision, target and epoch. Do not post the substituted scope.
function observe({ url, target, thread, epoch, scope }) {
  const state = (window.preferenceProbe = { aborts: 0, reads: 0, scoped: false })
  const read = window.fetch
  const next = (scope[0] === '1' ? '2' : '1') + scope.slice(1)
  window.fetch = async function (input, opts) {
    const response = await Reflect.apply(read, this, arguments)
    if (new URL(input, location.href).href !== url || opts?.method !== 'GET' || !response.ok) return response
    const data = await response.clone().json()
    if (
      data.targetId !== target ||
      data.epoch !== epoch ||
      data.scope !== scope ||
      data.data?.pins?.length !== 1 ||
      data.data.pins[0] !== thread
    )
      return response
    state.reads++
    state.revision = data.revision
    state.scoped = !!scope && next !== scope && /^[0-9a-f]{64}$/.test(next)
    return new Response(JSON.stringify({ ...data, scope: next }), {
      status: response.status,
      headers: { 'Content-Type': 'application/json' },
    })
  }
  const bytes = Blob.prototype.arrayBuffer
  Blob.prototype.arrayBuffer = async function () {
    const result = await Reflect.apply(bytes, this, arguments)
    if (this.name === 'prior.txt') {
      state.bytes = result.byteLength
      await new Promise((resolve) => {
        state.release = resolve
      })
      state.returned = true
    }
    return result
  }
  const send = XMLHttpRequest.prototype.send
  XMLHttpRequest.prototype.send = function (file) {
    // Pause only the delivery callback, after the server replied. The
    // cancellation claim is about the client queue, not server rollback.
    if (file?.name === 'initial.bin') {
      const load = this.onload
      this.onload = (event) => {
        const body = this.response
        state.stored =
          this.status === 201 && body?.name === file.name && body.size === file.size && file.size === 8
        state.stub =
          this.status === 422 &&
          this.getResponseHeader('X-RC-Stub') === 'true' &&
          body?.code === 'NOT_IMPLEMENTED' &&
          body.phase === 'before_dispatch'
        const abort = this.abort.bind(this)
        this.abort = () => {
          state.aborts++
          abort()
        }
        state.release = () => load.call(this, event)
      }
    }
    return Reflect.apply(send, this, arguments)
  }
}

async function run(page, writes, activate) {
  let choosers = 0
  page.on('filechooser', () => choosers++)
  const preference = page.waitForResponse(
    (r) => r.request().method() === 'GET' && r.url().endsWith('/preferences') && r.ok(),
  )
  const ctx = await open(page, activate)
  const { input, session, control } = ctx
  const prior = await (await preference).json()
  const url = base + '/preferences'
  const project = selected + '/project-files?connectionEpoch=' + encodeURIComponent(epoch)
  const thread = control.thread.id
  const target = control.targetId
  assert.ok(
    prior.targetId === target &&
      prior.epoch === epoch &&
      prior.scope &&
      prior.writable &&
      !prior.data.pins.length,
  )
  const peer = await page.context().newPage()
  let errors = 0
  peer.on('pageerror', () => errors++)
  const ready = peer.waitForResponse(api + 'auth/session')
  await peer.goto(origin)
  assert.equal((await (await ready).json()).deviceId, session.deviceId)
  const row = peer.locator('.thread-entry').filter({ has: peer.getByText('alpha current', { exact: true }) })
  await row.waitFor()
  await page.bringToFront()
  await page.evaluate(observe, { url, epoch, thread, target, scope: prior.scope })
  const pick = async (control, names) => {
    const [chooser] = await Promise.all([page.waitForEvent('filechooser'), activate(control)])
    await chooser.setFiles(names.map(file))
  }
  const add = button(page, '添加附件')
  const progress = page.locator('.project-upload-progress')
  const draft = 'before synthetic transition'
  await input.fill(draft)
  if (upload) {
    first = { url: project, device: session.deviceId }
    await activate(page.locator('.attachment-upload-toggle'))
    await pick(button(page, '上传到工程目录'), ['initial.bin', 'must-not-start.bin'])
    await progress.waitFor()
    await page.waitForFunction(() => !!window.preferenceProbe.release)
    assert.ok(
      !first &&
        (await page.evaluate(
          (py) => (py ? window.preferenceProbe.stored : window.preferenceProbe.stub),
          mode === 'python',
        )),
    )
  } else {
    await pick(add, ['prior.txt'])
    await page.waitForFunction(() => !!window.preferenceProbe.release)
    await page.getByText('正在处理附件…', { exact: true }).waitFor()
  }
  assert.equal(await input.inputValue(), draft)
  await peer.bringToFront()
  await activate(row.locator('.row-more'))
  pin = { peer, device: session.deviceId, thread, scope: prior.scope }
  const [ack] = await Promise.all([
    peer.waitForResponse((r) => r.request().method() === 'PATCH' && r.url() === url),
    activate(button(row, '置顶')),
  ])
  const actual = await ack.json()
  assert.ok(
    ack.ok() &&
      !pin &&
      actual.epoch === epoch &&
      actual.scope === prior.scope &&
      actual.data.pins[0] === thread &&
      actual.revision > prior.revision,
  )
  await page.bringToFront()
  await page.waitForFunction(() => window.preferenceProbe.reads > 0)
  await until(async () => (await input.inputValue()) === '')
  if (!upload) await page.locator('button.attachment-upload-toggle:enabled').waitFor()
  const valid = await page.evaluate(
    (rev) => window.preferenceProbe.scoped && window.preferenceProbe.revision === rev,
    actual.revision,
  )
  assert.ok(valid && !errors && !ctx.writes.length)
  await input.fill('new synthetic draft')
  if (upload) {
    await page.waitForFunction(() => window.preferenceProbe.aborts === 1)
    await progress.waitFor({ state: 'detached' })
    await page.evaluate(() => window.preferenceProbe.release())
    await page.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
    )
    // The new scope must not see the previous account's status or file name.
    const previous = page
      .getByRole('status')
      .filter({ hasText: /initial\.bin|must-not-start\.bin|已上传到工程目录/ })
    check(
      'W16-015.upload',
      choosers === 1 &&
        writes.filter((u) => u === project).length === 1 &&
        !(await previous.count()) &&
        !(await progress.count()) &&
        !ctx.writes.length &&
        (await input.inputValue()) === 'new synthetic draft' &&
        (await page.evaluate(() => window.preferenceProbe.aborts === 1)),
      '另一标签真实置顶，同目标同代次 H073 实读新修订，仅交付时改变账号范围。旧草稿清空，浏览器调用一次 XHR.abort 后才交付原 H101 回调，不再上传第二件，新草稿不受迟交影响且无旧文件名或成功提示。' +
        (mode === 'python'
          ? '第一件已在隔离 SFTP 保存，不推定回滚。'
          : '第一件真实 422 占位，不能据此确认原件存储。'),
    )
  } else {
    await page.evaluate(() => window.preferenceProbe.release())
    await page.waitForFunction(() => window.preferenceProbe.returned)
    await pick(add, ['current.txt'])
    await button(page, '移除文件 current.txt').waitFor()
    check(
      'W16-015.inline',
      choosers === 2 &&
        !writes.includes(project) &&
        !ctx.writes.length &&
        (await page.locator('.attached-file').count()) === 1 &&
        !(await button(page, '移除文件 prior.txt').count()) &&
        (await input.inputValue()) === 'new synthetic draft' &&
        (await page.evaluate(() => window.preferenceProbe.bytes === 8 && !window.preferenceProbe.aborts)),
      '另一标签真实置顶，同目标同代次 H073 实读新修订，仅交付时改变账号范围。旧读取的八字节在清空后返回，仅当前选择的附件挂到新草稿，无发送或上传',
    )
  }
  assert.ok(!errors)
}
await pair(() => fixture(narrow, run, allowed))
