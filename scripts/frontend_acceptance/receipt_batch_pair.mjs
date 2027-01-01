// One fixture-only archive. Never issue a second POST, an update or a delete.
// Every delivered variant starts with the original, verified server receipt.
import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'
import {
  api,
  origin,
  mode,
  narrow,
  password,
  button,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { until } from './interaction_pair.mjs'

let base, epoch, ids, batch, device
function allow(req) {
  if (
    batch ||
    !ids ||
    req.url() !== base + '/batch' ||
    req.method() !== 'POST' ||
    req.headers()['x-rc-device'] !== device
  )
    return false
  const data = req.postDataJSON()
  if (
    data.confirmed !== true ||
    data.action !== 'archive' ||
    data.connectionEpoch !== epoch ||
    !data.batchId ||
    data.items.length !== ids.length ||
    !ids.every((id) =>
      data.items.some((item) => item.threadId === id && !item.archived && item.operationId),
    ) ||
    new Set(data.items.map((x) => x.operationId)).size !== ids.length
  )
    return false
  batch = data
  return true
}
function observe({ base, list, target, epoch, batch }) {
  const reload = !!batch
  const s = (window.batchTrace = { reads: [], timers: [], active: 0, parallel: false })
  const ready = Promise.withResolvers(),
    manual = Promise.withResolvers()
  s.authorize = ready.resolve
  const timeout = AbortSignal.timeout,
    any = AbortSignal.any,
    add = AbortSignal.prototype.addEventListener
  const limits = new WeakMap()
  let owner, inside, applying
  // A workspace refresh first awaits identity revalidation. Follow its real
  // cancellation signal across this await to tie H045 to the scheduled job.
  const roots = new WeakMap()
  window.AbortController = new Proxy(AbortController, {
    construct(original, args, target) {
      const result = Reflect.construct(original, args, target)
      if (inside?.ms === 250) roots.set(result.signal, inside)
      return result
    },
  })
  AbortSignal.timeout = function (ms) {
    const result = Reflect.apply(timeout, this, arguments)
    limits.set(result, ms)
    return result
  }
  AbortSignal.any = function (signals) {
    const result = Reflect.apply(any, this, arguments)
    if (signals.some((item) => limits.get(item) === 12000)) limits.set(result, 12000)
    const source = signals.find((item) => roots.has(item))
    if (source) roots.set(result, roots.get(source))
    return result
  }
  AbortSignal.prototype.addEventListener = function (name, fn, options) {
    if (name === 'abort' && options?.once && (limits.get(this) === 12000 || roots.has(this))) {
      owner = this
      queueMicrotask(() => {
        if (owner === this) owner = null
      })
    }
    return Reflect.apply(add, this, arguments)
  }
  const delay = window.setTimeout
  window.setTimeout = function (fn, ms, ...args) {
    if (typeof fn !== 'function' || ![250, 1000, 3000, 8000, 20000].includes(ms))
      return Reflect.apply(delay, this, arguments)
    const row = { fn, ms, planned: performance.now() }
    s.timers.push(row)
    if (applying && ms === 250) applying.refresh = row
    return delay(
      function (...args) {
        const call = () => {
          const prior = inside
          inside = row
          row.at = performance.now()
          try {
            const ret = Reflect.apply(fn, this, args)
            Promise.resolve(ret).then(() => {
              row.done = true
            })
            return ret
          } finally {
            inside = prior
          }
        }
        // Before reload only, hold the first foreground timer behind the
        // user's in-flight check. After reload all browser timers run naturally.
        if (!reload && ms === 1000 && s.lost) return manual.promise.then(call)
        return call()
      },
      ms,
      ...args,
    )
  }
  s.overlap = () =>
    s.timers.some((t) => t.ms === 1000 && t.done && s.timers.some((u) => u.fn === t.fn && u.ms === 3000))
  const read = window.fetch
  const matches = (value) =>
    value.targetId === target &&
    value.epoch === epoch &&
    value.batchId === batch.batchId &&
    value.action === 'archive' &&
    value.items?.length === 5 &&
    value.items.every(
      (v, i) =>
        v.threadId === batch.items[i].threadId &&
        v.operationId === batch.items[i].operationId &&
        v.state === 'confirmed' &&
        v.reviewed === false,
    )
  window.fetch = async function (input, opts) {
    const url = new URL(input, location.href).href
    if (!reload && url === base + '/batch' && opts.method === 'POST') {
      batch = JSON.parse(opts.body)
      const response = await Reflect.apply(read, this, arguments)
      s.lost = response.ok && matches(await response.clone().json())
      if (s.lost) throw new TypeError('synthetic lost reply')
      return response
    }
    if (reload && url === list && opts.method === 'GET') {
      const timer = roots.get(owner)
      const response = await Reflect.apply(read, this, arguments)
      const value = await response.clone().json()
      const valid =
        response.ok &&
        value.items.length === 1 &&
        value.items[0].id === target &&
        value.items[0].manageable &&
        value.items[0].connectionState === 'online'
      if (timer) timer.refresh = valid
      if (!s.authorized && valid) {
        s.held = true
        await ready.promise
        s.authorized = performance.now()
      }
      return response
    }
    if (!batch || url !== base + '/batches/' + encodeURIComponent(batch.batchId))
      return Reflect.apply(read, this, arguments)
    const row = { at: performance.now(), limit: limits.get(owner), timer: inside }
    const n = s.reads.push(row)
    if (s.active++) s.parallel = true
    const response = await Reflect.apply(read, this, arguments)
    const body = await response.clone().json()
    row.valid =
      opts.method === 'GET' && response.ok && matches(body) && !!new Headers(opts.headers).get('X-RC-Device')
    if (!row.valid) return response
    row.ready = true
    if (!reload) manual.resolve()
    await new Promise((resolve) => {
      row.deliver = resolve
    })
    const variant = reload ? n : 0
    const states = [
      ['unknown', 'unknown', 'unknown', 'unknown', 'unknown'],
      ['pending', 'submitting', 'awaiting_confirmation', 'unknown', 'unknown'],
      ['skipped', 'unknown', 'confirmed', 'rejected', 'pending'],
      ['unknown', 'unknown', 'unknown', 'unknown', 'awaiting_confirmation'],
      ['pending', 'unknown', 'confirmed', 'rejected', 'submitting'],
      ['skipped', 'unknown', 'confirmed', 'rejected', 'confirmed'],
    ][variant]
    body.items = body.items.map((v, i) => ({
      ...v,
      state: states[i],
      reviewed: i === 1 && [2, 5].includes(variant),
    }))
    row.end = performance.now()
    s.active--
    const wrapped = new Response(JSON.stringify(body), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })
    const decode = wrapped.json.bind(wrapped)
    wrapped.json = async () => {
      const result = await decode()
      applying = row
      delay(() => {
        if (applying === row) applying = null
      }, 0)
      return result
    }
    return wrapped
  }
}

async function run(page, writes, activate) {
  const list = api + 'targets'
  const ready = page.waitForResponse(list),
    live = page.waitForResponse((r) => r.url().endsWith('/active-threads') && r.ok())
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  const target = (await (await ready).json()).items[0].id
  const status = await (await live).json()
  epoch = status.epoch
  assert.ok(epoch && status.targetId === target)
  base = list + '/' + encodeURIComponent(target)
  const args = { base, list, target, epoch }
  const rows = [1, 2, 3, 4, 5].map((n) =>
    page.locator('.thread-entry').filter({ has: page.getByText('paired ' + n, { exact: true }) }),
  )
  ids = await Promise.all(rows.map((r) => r.getAttribute('data-thread-id')))
  assert.ok(ids.every(Boolean) && new Set(ids).size === 5)
  const reads = []
  page.on('request', (req) => {
    if (req.url().startsWith(base + '/batches/')) reads.push(req)
  })
  const panel = page.getByRole('region', { name: '批量操作结果' }),
    control = button(panel, '核对批次')
  const statusText = panel.getByRole('status')
  async function show() {
    await activate(button(page, '批量管理'))
    await page.getByRole('combobox', { name: '批量操作', exact: true }).selectOption('archive')
  }
  await show()
  for (const row of rows) await activate(row.locator('.thread-row'))
  if (mode === 'python') await page.evaluate(observe, args)
  const posted = page.waitForResponse(base + '/batch')
  await activate(button(page, '确认归档 5 项'))
  const response = await posted
  if (mode === 'rust') {
    const rejected = await response.json()
    await statusText.filter({ hasText: '已拒绝 5' }).waitFor()
    check(
      'FE4.Rust.batch.receipt.blocked',
      response.status() === 422 &&
        response.headers()['x-rc-stub'] === 'true' &&
        rejected.code === 'NOT_IMPLEMENTED' &&
        rejected.phase === 'before_dispatch' &&
        writes.length === 2 &&
        !reads.length &&
        !(await control.count()),
      'Rust H053 原批次在派发前真实拒绝，未提供 H054 活批次可查。未补造有效结果',
    )
    return
  }
  assert.ok(response.ok() && batch)
  await page.waitForFunction(() => window.batchTrace.lost)
  const saved = async () =>
    page.evaluate(
      ({ target, epoch, batch }) => {
        const keys = Object.keys(sessionStorage).filter((k) => k.startsWith('codex-rc.lifecycle.'))
        if (keys.length !== 1) return -1
        const values = JSON.parse(sessionStorage.getItem(keys[0]))
        if (!Array.isArray(values) || !values.length) return values?.length === 0 ? 0 : -1
        return values.length === 5 &&
          values.every(
            (r, i) =>
              Object.keys(r).sort().join() === 'action,batchId,epoch,id,target,threadId' &&
              r.target === target &&
              r.epoch === epoch &&
              r.id === batch.items[i].operationId &&
              r.threadId === batch.items[i].threadId &&
              r.batchId === batch.batchId &&
              r.action === 'archive',
          )
          ? 5
          : -1
      },
      { target, epoch, batch },
    )
  const observed = async (n) =>
    page.waitForFunction((n) => !!window.batchTrace.reads[n - 1]?.deliver, n, { timeout: 28000 })
  const release = async (n) => page.evaluate((n) => window.batchTrace.reads[n - 1].deliver(), n)
  await statusText.filter({ hasText: '待核对 5' }).waitFor()
  await activate(control)
  await observed(1)
  await page.waitForFunction(() => window.batchTrace.overlap())
  const single = (await control.isDisabled()) && reads.length === 1 && (await saved()) === 5
  await release(1)
  await until(() => control.isEnabled())
  check(
    'W21-138',
    single &&
      reads.length === 1 &&
      (await saved()) === 5 &&
      (await page.evaluate(() => !window.batchTrace.active && !window.batchTrace.parallel)),
    '手动 H054 实读期间，第一轮定时核对受控等到读在途后触发，同一任务继续安排第二轮，只发一个 GET。交付未决状态后按钮恢复，原五个定位仍在',
  )
  await page.addInitScript(observe, { ...args, batch })
  await page.reload()
  await page.waitForFunction(() => window.batchTrace?.held)
  await wait(1250)
  const gated = reads.length === 1 && (await saved()) === 5
  await page.evaluate(() => window.batchTrace.authorize())
  await show()
  await observed(1)
  const ordered = async (labels) => {
    const text = await panel.getByRole('listitem').allTextContents()
    return (
      text.length === 5 && text.every((s, i) => s.includes(batch.items[i].threadId) && s.includes(labels[i]))
    )
  }
  check(
    'W21-100',
    gated &&
      reads.length === 2 &&
      (await ordered(Array(5).fill('结果未知'))) &&
      (await saved()) === 5 &&
      (await page.evaluate(() => window.batchTrace.reads[0].at >= window.batchTrace.authorized + 990)),
    '真实刷新，延迟新设备列表交付超过一秒时未读批次，授权完成才按原目标、批次号和五个原序定位自动读取 H054。仅生命周期清单分支，不含独立命令 H068',
  )
  await release(1)
  await until(() => ordered(['尚未开始', '提交中', '等待确认', '结果未知', '结果未知']))
  check(
    'W21-141',
    (await saved()) === 5 &&
      (await statusText.innerText()).includes('待核对 5') &&
      (await control.isEnabled()),
    '对真实 H054 回包仅在浏览器控制各成员状态。尚未开始、提交中、等待确认和未知均保留批次核对入口及原序定位',
  )
  await observed(2)
  await release(2)
  const same = ['已跳过', '已人工核对', '已确认', '已拒绝']
  await until(() => ordered([...same, '尚未开始']))
  const partial =
    (await saved()) === 5 &&
    (await statusText.innerText()).includes('待核对 1') &&
    (await control.isEnabled())
  await observed(3)
  await release(3)
  await until(() => ordered([...same, '等待确认']))
  const entries = await panel.getByRole('listitem').allTextContents()
  check(
    'W21-142',
    partial && entries[0].includes('已跳过') && !entries[0].includes('结果未知') && (await saved()) === 5,
    '原序首成员已跳过，下一次交付更弱的未知不能恢复为未决。末项仍未决，五项批次清单保留',
  )
  check(
    'W21-143',
    entries[1].includes('结果未知') &&
      entries[1].includes('已人工核对') &&
      !entries[1].includes('已确认') &&
      (await statusText.innerText()).includes('已人工核对 1'),
    '第二项受控交付已人工核对的未知，下一次未核对的未知不能撤回该标记，也不当成确认成功',
  )
  check(
    'W21-144',
    entries[2].includes('已确认') &&
      entries[3].includes('已拒绝') &&
      (await statusText.innerText()).includes('待核对 1') &&
      (await control.isEnabled()),
    '第三项已确认和第四项已拒绝不被后来的未知覆盖，剩下一项未处理时仍可核对整批',
  )
  await observed(4)
  await release(4)
  await until(() => ordered([...same, '提交中']))
  const scheduled = await page.evaluate(() => {
    const t = window.batchTrace
    return (
      !t.parallel &&
      !t.active &&
      t.reads.length === 4 &&
      t.reads.every(
        (r, i) =>
          r.valid &&
          r.limit === 12000 &&
          r.timer?.fn === t.reads[0].timer.fn &&
          r.timer.ms === [1000, 3000, 8000, 20000][i] &&
          r.timer.at - r.timer.planned >= r.timer.ms - 10 &&
          (!i || r.timer.planned >= t.reads[i - 1].end) &&
          r.timer.done,
      ) &&
      t.timers.filter((r) => r.fn === t.reads[0].timer.fn).length === 4
    )
  })
  check(
    'W21-104',
    scheduled && reads.length === 5 && (await saved()) === 5 && (await control.isEnabled()),
    '刷新后的原批次自动核对同一计时回调，真实等待 1、3、8、20 秒，串行四次 H054，各绑定 12 秒上游信号。第四次仍在提交中，未继续排程，也未自动重写',
  )
  await activate(control)
  await observed(5)
  await release(5)
  await until(() => ordered([...same, '已确认']))
  await control.waitFor({ state: 'detached' })
  const fresh = () =>
    page.evaluate(() => {
      const rows = window.batchTrace.reads
      return rows.every((r, i) => (i === 1 || i === 4 ? r.refresh?.refresh === true : !r.refresh))
    })
  await until(fresh)
  check(
    'W21-145',
    (await fresh()) &&
      (await saved()) === 0 &&
      reads.length === 6 &&
      writes.length === 2 &&
      reads.every(
        (r) =>
          r.url() === base + '/batches/' + encodeURIComponent(batch.batchId) &&
          r.method() === 'GET' &&
          r.headers()['x-rc-device'] === device,
      ),
    '仅新增确认的两次受控交付触发 250 毫秒刷新及实际 H045。重复确认和无新增确认均未排刷新。手动核对最后一项后清除整批定位，总计一次 H053、六次同源 H054，没有再次归档',
  )
}
await pair(() => fixture(narrow, run, allow))
