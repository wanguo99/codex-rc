// Run only in the private FE pair harness. Reuse its real login, request guards,
// upload instrumentation and receipt matcher. Never synthesize success or write a token.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { api, button, check, fixture, narrow, pair, report } from './registry_fixture.mjs'
import { base, epoch, firstText, matches, open, permit, selected } from './delivery_fixture.mjs'
import { until } from './interaction_pair.mjs'
import { capture } from './upload_capture.mjs'

const scenario = process.env.RC_TASK_SCENARIO
const settled = scenario.startsWith('settled-')
const ready = settled || scenario.startsWith('ready-')
const scoped = ready || scenario.startsWith('scoped-')
const variant = scenario.replace(/^(scoped|ready|settled)-/, 'expired-')
const expiry = variant.startsWith('expired-')
const denied = variant.startsWith('denied-')
const enter = variant.endsWith('-enter')
const file = (name) => ({ name, mimeType: 'application/octet-stream', buffer: Buffer.from('fixture bytes') })
let device,
  control,
  upload,
  expectedFile,
  dispatched = false
const version = (value) => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value)

// serialMessages gates followCurrent, not the independent permission to type or send.
function ordinary(body) {
  return (
    body.text === firstText &&
    body.expectedTurnId === null &&
    body.inputVersion === control.inputVersion &&
    body.followCurrent === (control.serialMessages === true ? true : undefined)
  )
}

function allowed(req) {
  if (req.method() !== 'POST') return permit(req)
  const h = req.headers()
  if (!device || h['x-rc-device'] !== device) return false
  if (
    req.url() === upload &&
    expectedFile &&
    h['x-rc-file-name'] === expectedFile &&
    h['content-type'] === 'application/octet-stream' &&
    h['x-rc-project-directory-version'] === control.projectDirectoryVersion
  ) {
    expectedFile = null
    return true
  }
  if (
    expiry ||
    denied ||
    dispatched ||
    req.url() !== selected + '/messages' ||
    !permit(req) ||
    !ordinary(req.postDataJSON())
  )
    return false
  dispatched = true
  return true
}

// Remove only this synthetic browser's cookie immediately before the selected
// transport call. The service owns every 401, H027 and upload response.
function intercept({ variant, urls, upload }) {
  const state = window.uploadProbe
  state.reads = []
  const fetch = window.fetch
  const send = XMLHttpRequest.prototype.send
  let choosing = false,
    submitting = false
  document.addEventListener(
    'change',
    (event) => {
      if (event.target.files?.[0]?.name === 'expired.bin') choosing = true
    },
    true,
  )
  document.addEventListener(
    'click',
    (event) => {
      if (event.target.closest('button.send')) submitting = true
    },
    true,
  )
  document.addEventListener(
    'keydown',
    (event) => {
      if (event.key === 'Enter') submitting = true
    },
    true,
  )
  window.fetch = async function (input, options) {
    const url = new URL(input, location.href).href
    const route = urls.indexOf(url)
    const follow = submitting && options?.method === 'GET' && route >= 0 && route < 3
    const read = route === 0 && options?.method === 'GET'
    const targetRead = read && choosing && variant === 'expired-control' && !state.expiring
    if (targetRead) {
      state.expiring = 'H086'
      await window.expireUploadLogin()
    }
    const preflight = read && submitting && !state.preflight
    if (preflight) state.preflight = true
    const response = await Reflect.apply(fetch, this, arguments)
    if (targetRead) state.expiredRead = response.status
    if (follow && response.status === 200) state.reads[route] = true
    if (preflight && response.status === 200 && response.headers.get('X-RC-Stub') !== 'true') {
      const data = await response.clone().json()
      state.current = data
      if (variant.startsWith('denied-') && data.thread.canSend === true) {
        data.thread.canSend = false
        state.restricted = true
        return Response.json(data)
      }
    }
    return response
  }
  if (variant === 'expired-upload') {
    const open = XMLHttpRequest.prototype.open
    const urls = new WeakMap()
    XMLHttpRequest.prototype.open = function (method, url) {
      if (method === 'POST') urls.set(this, new URL(url, location.href).href)
      return Reflect.apply(open, this, arguments)
    }
    XMLHttpRequest.prototype.send = function (body) {
      if (choosing && !state.expiring && body?.name === 'expired.bin' && urls.get(this) === upload) {
        state.expiring = 'H101'
        window.expireUploadLogin().then(() => Reflect.apply(send, this, [body]))
      } else return Reflect.apply(send, this, arguments)
    }
  }
}

// Both 017 clients coalesce catalog refreshes for 250 ms. Only the explicit
// settled control waits for the preceding reads to drain for a full turn.
function observeCatalog(page) {
  let last = performance.now()
  const pending = new Set()
  page.on('request', (r) => {
    if (r.method() === 'GET' && r.url().startsWith(api)) pending.add(r)
  })
  function finish(r) {
    if (pending.delete(r)) last = performance.now()
  }
  page.on('requestfinished', finish)
  page.on('requestfailed', finish)
  return () => !pending.size && performance.now() - last >= 250
}

async function run(page, changes, activate) {
  const idle = settled && observeCatalog(page)
  let catalog = false
  const afterCatalog = async (element) => {
    if (await element.getAttribute('data-thread-id')) {
      await page.getByText('alpha history', { exact: true }).waitFor()
      catalog = true
    }
    return activate(element)
  }
  const init = await open(page, ready ? afterCatalog : activate)
  const { session, input, send, writes } = init
  control = init.control
  device = session.deviceId
  const { thread, targetId } = control
  upload = selected + '/project-files?connectionEpoch=' + encodeURIComponent(epoch)
  const urls = [
    selected + '/control',
    base + '/operations?' + new URLSearchParams({ threadId: thread.id }),
    api + 'targets',
    selected + '/messages',
  ]
  check(
    'INT.upload.control',
    thread.attached &&
      thread.canSend &&
      version(control.projectDirectoryVersion) &&
      version(control.inputVersion) &&
      [true, false, undefined].includes(control.serialMessages),
    'H086 初始发送和工程目录条件',
  )
  check(control.serialMessages ? 'INT.upload.follow' : 'INT.upload.bound', true, '按当前控制声明核对 H096')
  if (ready) {
    const message = page.locator('.chat .transcript').getByText('alpha paired message', { exact: true })
    await message.waitFor()
    check(
      'INT.upload.ready',
      catalog && (await message.isVisible()),
      '先等历史行可见，打开后核对当前会话正文',
    )
    if (settled) {
      await until(idle)
      check(
        'INT.upload.idle',
        idle() && (await message.isVisible()),
        '本轮读取完成且目录刷新调度窗口内没有新读取',
      )
    }
  }
  await page.evaluate(capture, {
    variant: expiry ? 'expired' : enter ? 'enter' : 'button',
    urls,
    epoch,
    target: targetId,
    thread: thread.id,
  })
  let removals = 0
  if (expiry) {
    await page.exposeFunction('expireUploadLogin', async () => {
      assert.equal(++removals, 1)
      await page.context().clearCookies({ name: '__Host-rc-login-' + new URL(api).port })
    })
  }
  await page.evaluate(intercept, { variant, urls, upload })
  const more = page.locator('.attachment-upload-toggle')
  const progress = page.locator('.project-upload-progress')
  let chosen = 0
  page.on('filechooser', () => chosen++)
  await activate(more)
  const [picker] = await Promise.all([
    page.waitForEvent('filechooser'),
    activate(button(page, '上传到工程目录')),
  ])
  const replies = []
  const requests = new Map()
  const steps = new Map([
    [urls[0], 'H086'],
    [upload, 'H101'],
    [api + 'auth/session', 'H027'],
    [urls[3], 'H096'],
  ])
  const trace = (report.trace = [])
  let foreign401 = 0
  page.on('request', (req) => {
    const op = steps.get(req.url())
    if (!op) return
    const row = { op, index: requests.size }
    trace.push([row.index, op, null])
    requests.set(req, row)
    replies.push(row)
  })
  page.on('response', (res) => {
    const row = requests.get(res.request())
    if (row) {
      Object.assign(row, { status: res.status(), response: res })
      trace.push([row.index, row.op, row.status])
    } else if (res.status() === 401) foreign401++
  })
  const scope = { target: targetId, threadId: thread.id, epoch }
  if (scoped) {
    // Force a genuine, independently observed same-URL read before choosing.
    // Bind every read to its own caller; retain the UI, wire and SFTP checks.
    const { observeUpload } = await import('./upload_observer.mjs')
    await page.evaluate(observeUpload, true)
    await page.evaluate(async (scope) => {
      window.destination.release()
      await window.destination.refresh(scope)
    }, scope)
    report.beforeSelection = requests.size
  }
  expectedFile = expiry ? 'expired.bin' : 'single.bin'
  await picker.setFiles([file(expectedFile), ...(expiry ? [file('never.bin')] : [])])
  const count = (op) => replies.filter((r) => r.op === op).length
  if (expiry) {
    const atUpload = variant === 'expired-upload'
    await button(page, '登录').waitFor()
    await until(() => replies.some((r) => r.op === 'H027' && r.status === 200))
    Object.assign(report, { foreign401, removals })
    let refreshes = 0
    if (scoped) {
      const { checkExpiryOwner } = await import('./upload_observer.mjs')
      const calls = await page.evaluate(() => window.destination.calls)
      const reads = replies.filter((r) => r.op === 'H086').map((r) => r.status)
      refreshes = checkExpiryOwner(calls, reads, [targetId, epoch, thread.id], thread.cwd, atUpload)
      report.refreshes = refreshes
      check(
        'INT.upload.caller',
        refreshes >= report.beforeSelection &&
          (atUpload || (await page.evaluate(() => window.uploadProbe.expiredRead)) === 401),
        '同址独立刷新均为 200，经调用及实际响应双重核对 401 来源',
      )
    }
    const trace = replies.slice(refreshes).map((r) => r.op + '.' + r.status)
    const expected = atUpload ? ['H086.200', 'H101.401', 'H027.200'] : ['H086.401', 'H027.200']
    check(
      'INT.upload.expiryOrder',
      trace.join() === expected.join() && !foreign401 && removals === 1,
      '选件后只允许指定阶段过期，H027 复核匿名',
    )
    const state = await page.evaluate(() => ({
      event: window.uploadProbe.expired,
      target: window.uploadProbe.expiring,
      files: window.uploadProbe.files.map((row) => row.code),
    }))
    check(
      atUpload ? 'INT.upload.H101.401' : 'INT.upload.H086.401',
      state.target === (atUpload ? 'H101' : 'H086') &&
        state.event === 1 &&
        (await replies.at(-1).response.json()).authenticated === false &&
        !(await page.locator('.workspace').count()),
      '一次过期事件，工作台撤下',
    )
    check(
      atUpload ? 'W16-214' : 'INT.upload.beforeH101',
      (atUpload
        ? expectedFile === null && state.files.length === 1 && state.files[0] === 401
        : expectedFile === 'expired.bin' && !state.files.length) &&
        count('H101') === Number(atUpload) &&
        changes.filter((u) => u === upload).length === Number(atUpload) &&
        !count('H096') &&
        !writes.length &&
        chosen === 1,
      '首件计数与实际请求相符，次件未发送',
    )
    return
  }

  await page.waitForFunction(() => !!window.uploadProbe.release)
  check(
    'INT.upload.H101.201',
    !expectedFile &&
      count('H101') === 1 &&
      (await progress.isVisible()) &&
      (await page.evaluate(() => window.uploadProbe.files[0].stored)),
    'H101 已成功，延迟交给页面',
  )
  await input.fill(firstText)
  await send.waitFor()
  assert.ok((await more.isDisabled()) && (await button(page, '添加附件').isDisabled()))
  await (enter ? input.press('Enter') : activate(send))
  if (denied) {
    await page
      .getByRole('alert')
      .filter({ hasText: /^会话状态已变化，请刷新后重新操作。$/ })
      .waitFor()
  } else {
    await page.waitForFunction(() => !!window.uploadProbe.accept)
  }
  const pre = await page.evaluate(() => {
    const p = window.uploadProbe
    return {
      ready: [0, 1, 2].every((i) => p.reads[i] && p.pre[i]),
      restricted: !!p.restricted,
      current: p.current,
      aborts: p.files[0].aborts,
    }
  })
  check(
    'INT.upload.preflight',
    pre.ready &&
      pre.restricted === denied &&
      pre.current.epoch === epoch &&
      pre.current.targetId === targetId &&
      pre.current.thread.id === thread.id &&
      pre.current.thread.canSend === !denied &&
      pre.current.inputVersion === control.inputVersion &&
      pre.current.serialMessages === control.serialMessages,
    '重新核对 H086、H067、H045',
  )
  if (denied) {
    const rejected = page.locator('.message.user').filter({ has: button(page, '发送失败') })
    await rejected.getByText(firstText, { exact: true }).waitFor()
    check(
      'INT.upload.denied',
      (await rejected.count()) === 1 &&
        !writes.length &&
        !count('H096') &&
        !dispatched &&
        (await input.inputValue()) === '',
      '预检收紧 canSend，唯一失败气泡保留原文，禁止派发',
    )
  } else {
    const response = replies.find((r) => r.op === 'H096')?.response
    check(
      'INT.upload.H096',
      pre.aborts === 0 &&
        (await progress.isVisible()) &&
        (await page.locator('button.send').getAttribute('aria-busy')) === 'true' &&
        dispatched &&
        writes.length === 1 &&
        ordinary(writes[0]) &&
        !writes[0].images &&
        !writes[0].files &&
        count('H096') === 1 &&
        response?.ok(),
      createHash('sha256').update(writes[0].operationId).digest('hex'),
    )
    await page.evaluate(() => window.uploadProbe.accept())
    await until(async () => (await input.inputValue()) === '')
    check(
      'INT.upload.receipt',
      matches(await response.json(), writes[0].operationId),
      '目标、会话、消息操作号和 confirmed 回执一致',
    )
  }
  await page.waitForFunction(() => window.uploadProbe.files[0].aborts === 1)
  await page.evaluate(() => window.uploadProbe.release())
  const note = page.getByRole('status').filter({ hasText: /已完成 0\/1，已停止/ })
  await note.waitFor()
  const independent =
    (await note.innerText()) === '已完成 0/1，已停止 · single.bin · 已取消上传，如有需要请核对目标目录。' &&
    chosen === 1 &&
    changes.filter((u) => u === upload).length === 1 &&
    !(await progress.count()) &&
    count('H096') === Number(!denied) &&
    writes.length === Number(!denied) &&
    (await page.evaluate(() => window.uploadProbe.files.length === 1))
  const key = enter ? 'W17-220' : narrow ? 'W17-219' : 'W17-218'
  check(denied ? 'INT.upload.denied.' + key : key, independent, '迟到上传回调须提示核对目录，消息不重发')
}

await pair(() => fixture(narrow, run, allowed))
