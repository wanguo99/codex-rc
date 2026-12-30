import assert from 'node:assert/strict'
import { check, fixture, pair, button, mode, narrow } from './registry_fixture.mjs'
import { attach, permit } from './status_controls_pair.mjs'
import { stage } from './interaction_pair.mjs'

const s = {}
const variant = process.env.RC_UPLOAD_DIRECTORY
const action = process.env.RC_UPLOAD_ACTION
const published = ['changed', 'stable'].includes(variant)
const late = ['late', 'late-same'].includes(variant)
const moved = variant === 'changed'
const paint = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))
const files = [
  { name: 'fixture.txt', mimeType: 'text/plain', buffer: Buffer.alloc(2 ** 20 + 1, 65) },
  { name: 'other.txt', mimeType: 'text/plain', buffer: Buffer.alloc(2 ** 20 + 2, 66) },
].slice(0, variant === 'batch' ? 2 : 1)
const draft = '保留合成输入'
let armed = false
const uploads = []
const trace = []
function guard(req) {
  if (permit(s, req)) return true
  if (
    !armed ||
    req.method() !== 'POST' ||
    req.url() !== s.path + '/project-files?connectionEpoch=' + encodeURIComponent(s.epoch)
  )
    return false
  const h = req.headers()
  if (
    uploads.length >= files.length ||
    h['x-rc-file-name'] !== files[uploads.length].name ||
    h['content-type'] !== 'application/octet-stream'
  )
    return false
  uploads.push(req)
  return true
}

// Keep the browser unaware of the next target revision until the explicit
// decision. No service response is synthesized or changed.
function deferCatalogue() {
  const Native = window.WebSocket
  window.WebSocket = class extends Native {
    constructor(...args) {
      super(...args)
      this.addEventListener(
        'message',
        (event) => {
          const gate = window.pendingCatalogue
          if (!gate || typeof event.data !== 'string' || JSON.parse(event.data).type !== 'targets.changed')
            return
          event.stopImmediatePropagation()
          gate.messages.push([this, event.data])
        },
        true,
      )
    }
  }
}
// Delay only the delivery of genuine GETs. No response, request body or
// retry is manufactured. Keep the actual signal for the in-flight check.
function observe({ base, path, published, late }) {
  const raw = window.fetch
  const gate = (window.pendingCatalogue = { snapshots: [], messages: [], signals: [] })
  const wait = new Promise((resolve) => {
    gate.release = resolve
  })
  const catalogue = new Promise((resolve) => {
    gate.resume = () => {
      window.pendingCatalogue = null
      window.fetch = raw
      for (const [socket, data] of gate.messages) socket.dispatchEvent(new MessageEvent('message', { data }))
      resolve()
    }
  })
  window.fetch = async (...args) => {
    const r = await raw(...args)
    if (!published && (r.url === base + '/active-threads' || r.url.startsWith(base + '/threads?')))
      await catalogue
    if (r.url === path + '/control' && args[1]?.method === 'GET' && r.ok) {
      const { targetId, epoch, thread } = await r.clone().json()
      gate.signals.push(args[1].signal)
      gate.snapshots.push([targetId, epoch, thread.id, thread.activeTurnId, thread.cwd])
      if ((published || late) && gate.snapshots.length === 1) await wait
    }
    return r
  }
}

async function shift() {
  await stage('silent')
  if (variant === 'silent' || variant === 'late') await stage('scanned')
}
async function run(page, writes, activate) {
  assert.equal(mode, 'python')
  assert.ok(['overflow', 'confirmed', 'picker'].includes(action))
  if (!published) await page.addInitScript(deferCatalogue)
  await attach(s, page, writes, activate)
  const { base, path, id, epoch } = s
  const editor = page.getByLabel('会话消息输入', { exact: true })
  await editor.fill(draft)
  const direct = action === 'picker'
  if (direct) await activate(button(page, '更多附件选项'))
  const [picker] = await Promise.all([
    page.waitForEvent('filechooser'),
    activate(button(page, direct ? '上传到工程目录' : '添加附件')),
  ])
  const panel = page.getByRole('dialog', { name: '附件超限' })
  const confirm = button(panel, '上传原文件')
  const cancel = button(panel, '取消')
  const waiting = page.getByText('正在核对工作目录…', { exact: true })
  const unchangedOffer = async () =>
    (await panel.isVisible()) &&
    (await panel.locator('code').innerText()) === '/workspace' &&
    (await cancel.isEnabled()) &&
    (await confirm.isVisible())
  if (!direct) {
    await picker.setFiles(files)
    await confirm.waitFor()
    assert.equal(await panel.locator('li').count(), files.length)
    check(
      'FE13.offer',
      (await unchangedOffer()) && (await confirm.isEnabled()),
      '超限对话框绑定初始工作目录，确认可用',
    )
  }
  const scope = [base.split('/').at(-1), epoch, id, null]

  const record = (req) => {
    if (req.url() === path + '/control' && req.method() === 'GET') trace.push('H086')
    if (req.url().startsWith(base + '/operations')) trace.push('operations')
    if (req.url().startsWith(path + '/project-files?')) trace.push('H101')
  }
  page.on('request', record)
  await page.evaluate(observe, { base, path, published, late })
  const held = async () => {
    await page.waitForFunction(() => window.pendingCatalogue.snapshots.length > 0, undefined, {
      timeout: 14500,
    })
    assert.deepEqual(await page.evaluate(() => window.pendingCatalogue.snapshots[0]), [
      ...scope,
      '/workspace',
    ])
    check(
      'FE13.held',
      await page.evaluate(() => !window.pendingCatalogue.signals[0].aborted),
      '同会话旧目录响应已收到，在浏览器内延迟交付',
    )
  }
  let early = 0
  let disabled = false
  try {
    if (!published) {
      if (!late) await shift()
      check(
        'FE13.unchanged',
        (await unchangedOffer()) && (await confirm.isEnabled()) && !s.writesOnly().length,
        '确认仍显示旧目录，合成端未发目录事件，页面尚未收到目录变更',
      )
      armed = true
      await activate(confirm)
      if (late) {
        await held()
        await shift()
      }
    } else {
      await stage('older')
      await held()
      if (action === 'confirmed') {
        armed = true
        await activate(confirm)
        await waiting.waitFor()
        assert.equal(uploads.length, 0)
      }
      const current = page.waitForResponse(
        async (r) => {
          if (!r.url().startsWith(base + '/threads?') || !r.ok() || r.request().method() !== 'GET')
            return false
          const d = await r.json()
          return (
            d.epoch === epoch &&
            d.threads.some(
              (t) =>
                t.id === id &&
                t.title === 'publish current' &&
                t.cwd === (moved ? '/workspace/example' : '/workspace') &&
                t.activeTurnId === null,
            )
          )
        },
        { timeout: 12500 },
      )
      await stage('publish')
      await current
      await page.locator('.chat-heading').getByText('publish current', { exact: true }).waitFor()
      await page.evaluate(paint)
      check(
        'FE13.published',
        !uploads.length,
        '同一作用域、同一空闲轮次，目录响应及可见标题已更新，未提前上传',
      )
      if (direct) {
        armed = true
        await picker.setFiles(files)
        assert.equal(await picker.element().evaluate((el) => el.files.length), 0)
      } else if (action === 'overflow') {
        assert.ok(await unchangedOffer())
        disabled = await confirm.isDisabled()
        if (!disabled) {
          armed = true
          await activate(confirm)
        }
      }
    }
    if (published || late) {
      await page.evaluate(paint)
      early = uploads.length
    }
  } finally {
    await page.evaluate(() => window.pendingCatalogue.release())
  }
  if (moved && disabled) {
    await page.waitForFunction(() => window.pendingCatalogue.snapshots.length > 1)
    await page.evaluate(paint)
    assert.ok((await unchangedOffer()) && (await confirm.isDisabled()))
    await activate(cancel)
    await panel.waitFor({ state: 'detached' })
  } else {
    await page.getByText(/已上传到工程目录|工作目录已变化|已完成.*已停止/).waitFor()
  }
  await page.locator('.project-upload-progress').waitFor({ state: 'detached' })
  await page.evaluate(paint)
  await stage('inspect')
  assert.equal(await editor.inputValue(), draft)

  armed = false
  page.off('request', record)
  const { snapshots, signals } = await page.evaluate(() => {
    const gate = window.pendingCatalogue
    const signals = gate.signals.map((s) => s instanceof AbortSignal && !s.aborted)
    gate.resume()
    return { snapshots: gate.snapshots, signals }
  })
  const receipts = []
  for (const [i, req] of uploads.entries()) {
    const response = await req.response()
    receipts.push(response.status())
    if (response.status() === 201)
      assert.deepEqual(await response.json(), { name: files[i].name, size: files[i].buffer.length })
  }
  for (const snapshot of snapshots) assert.deepEqual(snapshot.slice(0, -1), scope)
  const directories = snapshots.map((a) =>
    a[4] === '/workspace' ? '原' : a[4] === '/workspace/example' ? '新' : '未知',
  )
  check(
    'FE13.upload.trace',
    uploads.length === s.writesOnly().length &&
      trace.filter((a) => a === 'H101').length === receipts.length &&
      trace.filter((a) => a === 'H086').length === snapshots.length &&
      !directories.includes('未知'),
    '请求 ' +
      trace.join('/') +
      '，H086 目录 ' +
      (directories.join('/') || '无') +
      '，延迟交付前上传 ' +
      early +
      '，H101 回执 ' +
      (receipts.join('/') || '无'),
  )
  if (published || late) check('FE13.upload.waiting', !early, '旧控制交付前未提交原件')
  if (moved) {
    check(
      action === 'overflow' ? 'W16-179' : 'FE13.upload.' + action,
      !uploads.length &&
        (action === 'overflow' ? disabled : await page.getByText(/工作目录已变化，请重新选择/).isVisible()) &&
        directories.join() === '原,新',
      action === 'overflow'
        ? '目录变化后弹窗仍在，禁用原件确认且可取消，未提交原件，草稿保留'
        : '目录变化后停止本次操作并提示重新选择，未提交原件，草稿保留',
    )
  } else if (variant === 'silent') {
    check(
      'FE13.upload.silent',
      signals[0] &&
        trace.join() === 'H086' &&
        directories.join() === '新' &&
        (await page.getByText(/工作目录已变化，请重新选择/).isVisible()),
      '合成端未发事件，服务扫描已核对新目录，确认仅补读一次控制，未提交原件',
    )
  } else if (variant === 'native') {
    check(
      'FE13.upload.nativeConflict',
      signals[0] && trace.join() === 'H086,H101' && directories.join() === '原' && receipts.join() === '409',
      '合成端变化尚未进入控制，提交时服务重查原生目录并拒绝',
    )
  } else if (variant === 'late') {
    check(
      'FE13.upload.late',
      signals[0] &&
        trace.join() === 'H086' &&
        directories.join() === '原' &&
        !uploads.length &&
        (await page.getByText(/工作目录已变化，请重新选择/).isVisible()),
      '最终复查返回后服务才同步目录，禁止把原件投至变化目录',
    )
  } else {
    check(
      direct ? 'W16-162' : 'W16-178',
      receipts.length === files.length &&
        receipts.every((c) => c === 201) &&
        !disabled &&
        (await page.getByText(/已上传到工程目录/).isVisible()),
      '同目录逐件上传原件，每件一次 HTTP 201，核对名称与字节数，保留草稿',
    )
    const prefix = published ? ['H086', 'operations'] : []
    const suffix = files.flatMap(() => ['H086', 'H101'])
    check(
      'FE13.upload.preflight',
      trace.slice(0, prefix.length).sort().join() === prefix.join() &&
        trace.slice(prefix.length).join() === suffix.join() &&
        directories.every((c) => c === '原') &&
        signals.slice(-files.length).every(Boolean),
      '每件提交前各新增一次同作用域 H086，携带有效中止信号，未并读操作列表',
    )
  }
}
await pair(() => fixture(narrow, run, guard))
