import assert from 'node:assert/strict'
import { mode, narrow, button, fixture, pair, check } from './registry_fixture.mjs'
import { open, permit, selected, base, epoch, turn } from './delivery_fixture.mjs'
import { until } from './interaction_pair.mjs'

function trace(python) {
  const mark = (window.imageTrace = { reads: [], assigned: 0, disconnected: 0, busy: [] })
  const observe = IntersectionObserver.prototype.observe,
    disconnect = IntersectionObserver.prototype.disconnect
  const pending = new WeakSet()
  IntersectionObserver.prototype.observe = function (node) {
    if (node.closest('.message.user') && node.textContent.includes('加载图片')) {
      pending.add(this)
      mark.assigned++
    }
    return Reflect.apply(observe, this, arguments)
  }
  IntersectionObserver.prototype.disconnect = function () {
    if (pending.delete(this)) mark.disconnected++
    return Reflect.apply(disconnect, this, arguments)
  }
  // The HTTP layer uses a separate per-request controller. Observe its
  // immediate owner without modifying its lifetime, delay or cleanup.
  let owner
  // request() composes the getWhenAvailable signal with the device
  // lifetime once more on each attempt. Compare their common parent.
  const parents = new WeakMap()
  const any = AbortSignal.any
  AbortSignal.any = function (signals) {
    const combined = Reflect.apply(any, this, arguments)
    if (signals[0]) parents.set(combined, signals[0])
    return combined
  }
  const add = AbortSignal.prototype.addEventListener
  AbortSignal.prototype.addEventListener = function (event, listener, options) {
    if (event === 'abort' && options?.once) {
      const parent = parents.get(this) ?? this
      owner = parent
      queueMicrotask(() => {
        if (owner === parent) owner = null
      })
    }
    return Reflect.apply(add, this, arguments)
  }
  const delay = window.setTimeout
  window.setTimeout = function (fn, ms) {
    if (mark.wait && ms >= 1000 && ms < 1150) {
      mark.busy.push(ms)
      mark.wait = false
    }
    return Reflect.apply(delay, this, arguments)
  }
  let firstDevice
  const real = window.fetch
  window.fetch = async function (input, options) {
    const path = new URL(input, location.href)
    const read = path.pathname.endsWith('/items/photo') && options?.method === 'GET'
    const row = read
      ? { url: path.href, owner, at: performance.now(), disconnected: mark.disconnected }
      : null
    const n = row ? mark.reads.push(row) : 0
    if (read) {
      const device = new Headers(options.headers).get('X-RC-Device')
      if (n === 1) firstDevice = device
      row.sameDevice = Boolean(device && device === firstDevice)
    }
    const res = await Reflect.apply(real, this, arguments)
    if (read) {
      const value = await res.clone().json()
      row.status = res.status
      row.stub =
        res.status === 422 && res.headers.get('x-rc-stub') === 'true' && value.code === 'NOT_IMPLEMENTED'
      row.types = value.images
        ?.map((v) =>
          typeof v === 'string' && v.startsWith('data:image/jpeg;base64,')
            ? 'jpeg'
            : v === null
              ? 'empty'
              : 'other',
        )
        .join()
      if (python && n >= 2 && n <= 4 && res.ok) {
        row.delivered = performance.now()
        mark.wait = n < 4
        return new Response(JSON.stringify({ detail: 'synthetic read slot' }), {
          status: 429,
          headers: { 'Retry-After': '1', 'Content-Type': 'application/json' },
        })
      }
      if (res.ok) mark.follow = row
    } else if (mark.follow && path.pathname.endsWith('/pending') && res.ok) {
      const current = mark.follow
      mark.follow = null
      const index = await res.clone().json()
      current.pending = path.href
      current.epoch = index.epoch
      current.complete = index.complete
    }
    return res
  }
}
async function run(page, writes, activate) {
  const python = mode === 'python'
  await page.addInitScript(trace, python)
  const ctx = await open(page, activate)
  const url =
    selected +
    '/items/photo?' +
    new URLSearchParams({ turnId: turn, archived: 'false', images: 'true', offset: '0' })
  if (!python) {
    const refusal = await page.evaluate(
      async ({ url, device }) => {
        const r = window.imageTrace
        if (!r.reads.length) await fetch(url, { method: 'GET', headers: { 'X-RC-Device': device } })
        return r.reads.some((row) => row.url === url && row.stub)
      },
      { url, device: ctx.session.deviceId },
    )
    check(
      'FE6.Rust.images.blocked',
      refusal && !ctx.writes.length,
      '对已选合成会话按原条目读 H094，缺少自动入口时显式只读。真实占位拒绝，未伪造 JPEG，也不推断 Python 的图片读取或重试能力',
    )
    return
  }
  const message = page.locator('.message.user').filter({ hasText: 'sample pictures' })
  const retry = button(message, '图片暂不可用 · 重试')
  const images = message.locator('.attachment-thumb img')
  await retry.waitFor()
  const count = () => page.evaluate(() => window.imageTrace.reads.length)
  const size = async (index, w, h) =>
    images
      .nth(index)
      .evaluate(
        (image, { w, h }) =>
          image.src.startsWith('data:image/jpeg;base64,') &&
          image.naturalWidth === w &&
          image.naturalHeight === h,
        { w, h },
      )
  const verified = async (index) =>
    page.evaluate(
      ({ index, url, pending, epoch }) => {
        const r = window.imageTrace.reads[index]
        return r.url === url && r.status === 200 && r.pending === pending && r.epoch === epoch && r.complete
      },
      { index, url, pending: base + '/pending', epoch },
    )
  check(
    'W16-098',
    (await count()) === 1 &&
      (await verified(0)) &&
      (await page.evaluate(
        () => window.imageTrace.assigned === 1 && window.imageTrace.reads[0].disconnected === 1,
      )),
    '当前合成会话第一条图片进入可见区，实际观察器先断开再读 H094。核对会话、条目、轮次、非归档、images 和偏移零，再查本代次 H070',
  )
  check(
    'W16-101',
    (await count()) === 1 &&
      (await verified(0)) &&
      (await page.evaluate(() => window.imageTrace.reads[0].types === 'jpeg,empty')),
    '同一 H094 实际产生三次相同 thread/items/read，前两次空，第三次命中。隔离 SSH 端核验 150 与 400 毫秒两次等待及后续异号非空不重试',
  )
  await until(async () => (await images.count()) === 1 && (await size(0, 1024, 64)))
  check(
    'W16-099',
    (await size(0, 1024, 64)) && (await images.count()) === 1,
    '2048×128 PNG 经服务缩至 1024×64 JPEG，另一处无效 PNG 在原始响应中保留空位，页面只呈现有效缩略图。未测十件上限',
  )
  check(
    'W16-102',
    (await retry.isEnabled()) && (await images.count()) === 1,
    '同一用户消息两处图片，原生存储只提供一个有效 PNG，页面保留一个缩略图和重试入口',
  )
  await activate(retry)
  await page.waitForFunction(() => window.imageTrace.reads.length >= 4)
  await retry.waitFor()
  check(
    'W16-100',
    (await count()) === 4 &&
      (await page.evaluate(() => {
        const t = window.imageTrace
        const [a, b, c] = t.reads.slice(1)
        return (
          [a, b, c].every(
            (r) =>
              r.sameDevice && r.owner && r.owner === a.owner && r.url === t.reads[0].url && r.status === 200,
          ) &&
          !a.owner.aborted &&
          t.busy.length === 2 &&
          b.at - a.delivered >= 995 &&
          c.at - b.delivered >= 995
        )
      })),
    '用户重试 H094，三次真实成功读取只在浏览器交付为 429，Retry-After 一秒。同一设备和读取信号，两次均请求 1000 至 1149 毫秒退避且间隔至少约一秒，第三次后未继续',
  )
  await activate(retry)
  await page.waitForFunction(() => window.imageTrace.reads[4]?.status === 404)
  await retry.waitFor()
  check(
    'W16-104',
    (await count()) === 5 && (await retry.isEnabled()) && (await size(0, 1024, 64)) && !ctx.writes.length,
    '合成原生读取只返回其他条目。真实 H094 拒绝且未重试原生读，原缩略图仍在，支持再次手动重试，无发送',
  )
  await activate(retry)
  await until(async () => (await images.count()) === 2 && (await size(1, 64, 32)))
  check(
    'W16-103',
    (await count()) === 6 &&
      (await verified(5)) &&
      !(await retry.count()) &&
      (await size(0, 1024, 64)) &&
      (await page.evaluate(
        () => window.imageTrace.reads[5].types === 'jpeg,jpeg' && window.imageTrace.reads[4].owner.aborted,
      )) &&
      !ctx.writes.length,
    '手动重试中止上一组信号。真实 H094 同条目两张完整 JPEG 和 H070 同代次，重试入口消失，未再次发送消息',
  )
}
await pair(() => fixture(narrow, run, (req) => req.method() !== 'POST' && permit(req)))
