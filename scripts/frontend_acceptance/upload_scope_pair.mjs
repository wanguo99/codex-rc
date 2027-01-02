import assert from 'node:assert/strict'
import { api, mode, narrow, menu, button, fixture, pair, check } from './registry_fixture.mjs'
import { open, permit, selected, epoch } from './delivery_fixture.mjs'
const stale = process.env.RC_TASK_SCENARIO === 'stale'
const python = mode === 'python'
const make = (name) => ({ name, mimeType: 'application/octet-stream', buffer: Buffer.from('12345678') })
const name = stale ? 'reply.bin' : 'existing.bin'
let url,
  device,
  one = false
function allow(req) {
  if (req.method() !== 'POST') return permit(req)
  if (
    !one ||
    req.url() !== url ||
    req.headers()['x-rc-device'] !== device ||
    req.headers()['x-rc-file-name'] !== name ||
    req.headers()['content-type'] !== 'application/octet-stream'
  )
    return false
  one = false
  return true
}

// The uploader attaches a finally callback immediately after XHR.send in the
// Promise constructor. Observe that exact promise once, without changing its
// result, installed cleanup, cancellation, or the XHR's real HTTP status.
function observe(stale) {
  const send = XMLHttpRequest.prototype.send
  const state = (window.projectTrace = { records: [], expired: 0 })
  window.addEventListener('codex-rc:auth-expired', () => state.expired++)
  XMLHttpRequest.prototype.send = function (file) {
    if (!(file instanceof File)) return Reflect.apply(send, this, arguments)
    const row = {}
    const attempt = state.records.push(row)
    const load = this.onload
    this.onload = (event) => {
      const data = this.response
      row.stored = this.status === 201 && data?.name === file.name && data.size === file.size
      row.deny = this.status === 409 && data?.detail === '工程目录中已存在同名文件。'
      row.stub =
        this.status === 422 &&
        this.getResponseHeader('X-RC-Stub') === 'true' &&
        data?.code === 'NOT_IMPLEMENTED' &&
        data.phase === 'before_dispatch'
      row.size = file.size
      if (stale) {
        const progress = this.upload.onprogress
        state.report = (loaded) => progress.call(this.upload, { loaded })
        state.release = () => {
          row.delivered = true
          load.call(this, event)
        }
        return
      }
      if (!row.deny && !row.stub) return load.call(this, event)
      const requestId = crypto.randomUUID()
      state.requestId = requestId
      if (attempt === 3) {
        Object.defineProperty(this, 'response', {
          get() {
            throw 'synthetic rejection'
          },
        })
      } else {
        const valid = attempt === 1
        Object.defineProperty(this, 'response', {
          value: {
            ...data,
            detail: '运行环境不可用。',
            code: valid ? 'SYNTHETIC' : 42,
            requestId: valid ? requestId : requestId + '!',
          },
        })
      }
      load.call(this, event)
    }
    const result = Reflect.apply(send, this, arguments)
    const finish = Promise.prototype.finally
    Promise.prototype.finally = function () {
      Promise.prototype.finally = finish
      const original = Reflect.apply(finish, this, arguments)
      original.then(
        () => (row.accepted = true),
        (error) => {
          row.status = error?.status
          row.changed =
            error?.status === 409 &&
            error?.message === '登录会话已变化。' &&
            !error.operationId &&
            !error.requestId
          row.diagnostic =
            error?.code === 'SYNTHETIC' &&
            error?.requestId === state.requestId &&
            error.message === '连接不可用。（请求 ID：' + state.requestId + '）'
          row.filtered =
            error?.code === undefined && error?.requestId === undefined && error?.message === '连接不可用。'
          row.primitive = error === 'synthetic rejection'
          row.rejected = true
        },
      )
      return original
    }
    return result
  }
}

async function run(page, changes, activate) {
  const ctx = await open(page, activate)
  device = ctx.session.deviceId
  url = selected + '/project-files?connectionEpoch=' + encodeURIComponent(epoch)
  let selectedFiles = 0
  page.on('filechooser', () => selectedFiles++)
  await page.evaluate(observe, stale)
  const more = page.locator('.attachment-upload-toggle')
  const progress = page.locator('.project-upload-progress')
  const label = progress.locator('small')
  const bar = progress.getByRole('progressbar')
  const uploads = () => changes.filter((u) => u === url).length
  const pick = async () => {
    await activate(more)
    const [choice] = await Promise.all([
      page.waitForEvent('filechooser'),
      activate(button(page, '上传到工程目录')),
    ])
    one = true
    await choice.setFiles([make(name), make('never.bin')])
  }
  if (stale) {
    await pick()
    await page.waitForFunction(() => !!window.projectTrace.release)
    const stored = await page.evaluate((py) => {
      const r = window.projectTrace.records[0]
      return r.size === 8 && (py ? r.stored : r.stub) && !r.delivered && !r.accepted && !r.rejected
    }, python)
    const view = []
    for (const loaded of [1, 3, 7, 9]) {
      await page.evaluate((n) => window.projectTrace.report(n), loaded)
      view.push([await bar.getAttribute('value'), await label.innerText()])
    }
    check(
      'W16-184',
      stored &&
        !one &&
        uploads() === 1 &&
        JSON.stringify(view) ===
          JSON.stringify([
            ['13', '13%'],
            ['38', '38%'],
            ['88', '88%'],
            ['100', '正在确认'],
          ]),
      'H101 已返回，暂缓完成回调。对当前 8 字节文件的原始进度处理器输入 1、3、7、9，核对四舍五入及封顶。字节序列为受控输入。' +
        (python ? '真实 201 落盘。' : '真实 422 占位，未上传成功。'),
    )
    if (narrow) {
      await activate(button(page, '返回会话列表'))
      await activate(button(page, '展开导航侧栏'))
    }
    await activate(menu(page))
    const logout = page.waitForResponse(api + 'auth/logout')
    await activate(page.getByRole('menuitem', { name: '退出登录', exact: true }))
    assert.ok((await logout).ok())
    await button(page, '登录').waitFor()
    const pending = await page.evaluate(() => {
      const t = window.projectTrace,
        r = t.records[0]
      const held = !r.accepted && !r.rejected && !r.delivered
      t.report(4)
      t.release()
      return held
    })
    await page.waitForFunction(() => window.projectTrace.records[0].rejected)
    check(
      'W16-213',
      pending &&
        uploads() === 1 &&
        selectedFiles === 1 &&
        (await page.evaluate(() => {
          const t = window.projectTrace,
            r = t.records[0]
          return (
            t.expired === 0 && t.records.length === 1 && r.delivered && r.rejected && !r.accepted && r.changed
          )
        })) &&
        (await button(page, '登录').isVisible()) &&
        !(await page.locator('.workspace,.project-upload-progress').count()),
      '真实退出登录后，旧进度和完成回调迟交。原上传 Promise 拒绝为 409 登录会话已变化，无重复失效、无下一文件。未断言未卸载组件的进度。' +
        (python ? 'H101 原始 201 已落盘。' : 'H101 原始 422 占位未落盘。'),
    )
  } else {
    const note = page.getByRole('status').filter({ hasText: '已完成 0/2，已停止 · existing.bin · ' })
    const expected = python ? 409 : 422
    const result = []
    for (const attempt of [1, 2, 3]) {
      await pick()
      await page.waitForFunction((n) => window.projectTrace.records[n - 1]?.rejected, attempt)
      await note.waitFor()
      const ok = await page.evaluate(
        ({ attempt, py, status }) => {
          const t = window.projectTrace,
            r = t.records[attempt - 1]
          return (
            (py ? r.deny : r.stub) &&
            !r.accepted &&
            t.records.length === attempt &&
            (attempt === 3 ? r.primitive : r.status === status && (attempt === 1 ? r.diagnostic : r.filtered))
          )
        },
        { attempt, py: python, status: expected },
      )
      const detail =
        attempt === 1
          ? '连接不可用。（请求 ID：' + (await page.evaluate(() => window.projectTrace.requestId)) + '）'
          : attempt === 2
            ? '连接不可用。'
            : '上传未确认，请核对目标目录。'
      result.push(
        ok &&
          !one &&
          selectedFiles === attempt &&
          uploads() === attempt &&
          !(await progress.count()) &&
          (await more.isEnabled()) &&
          (await note.innerText()).endsWith(detail),
      )
    }
    const source = python ? '同名文件真实拒绝 409。' : 'Rust 真实 422 占位拒绝。'
    check(
      'W16-212',
      result[0] && result[1],
      source +
        '仅在浏览器交付时替换详情、错误码和请求 ID。核对连接文案、合法 ID、非法 ID 和非字符串错误码被过滤。未改状态码',
    )
    check(
      'W16-190',
      result[2],
      source +
        '第三次显式选择后让拒绝回包的正文访问器抛出非标准异常，核对停止位置和目录提示，无下一件或自动重试',
    )
  }
  assert.equal(ctx.writes.length, 0)
}
await pair(() => fixture(narrow, run, allow))
