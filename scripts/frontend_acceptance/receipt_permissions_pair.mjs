// The outer registry blocks every workspace mutation. Test the actual UI
// permissions read, do not send even a synthetic deletion to the server.
import assert from 'node:assert/strict'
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
import { sessionFilter } from '../../frontend/tests/session-filter.mjs'

function observe({ list, pending, target, epoch }) {
  const records = (window.permissionChecks = [])
  const tagged = new WeakMap()
  let armed, current
  window.armPermission = (kind) => {
    armed = { kind, path: [], ok: true }
    records.push(armed)
  }
  const timeout = AbortSignal.timeout,
    any = AbortSignal.any
  AbortSignal.timeout = function (ms) {
    const signal = Reflect.apply(timeout, this, arguments)
    if (armed && ms === 12000) {
      tagged.set(signal, armed)
      armed = null
    }
    return signal
  }
  AbortSignal.any = function (signals) {
    const signal = Reflect.apply(any, this, arguments)
    const row = signals.map((s) => tagged.get(s)).find(Boolean)
    if (row) tagged.set(signal, row)
    return signal
  }
  const add = AbortSignal.prototype.addEventListener
  AbortSignal.prototype.addEventListener = function (name, listener, options) {
    if (name === 'abort' && options?.once && tagged.has(this)) {
      current = tagged.get(this)
      queueMicrotask(() => {
        current = null
      })
    }
    return Reflect.apply(add, this, arguments)
  }
  const read = window.fetch
  window.fetch = async function (input, opts) {
    const url = new URL(input, location.href).href
    const row = current
    const response = await Reflect.apply(read, this, arguments)
    if (!row) return response
    const route = url === list ? 'H045' : url === pending ? 'H070' : 'other'
    row.path.push(route)
    row.ok &&= response.ok && opts.method === 'GET' && !!new Headers(opts.headers).get('X-RC-Device')
    if (!row.ok || route === 'other') return response
    const body = await response.clone().json()
    const delivered = () =>
      new Response(JSON.stringify(body), {
        status: response.status,
        headers: { 'Content-Type': 'application/json' },
      })
    if (route === 'H045') {
      const env = body.items.find((v) => v.id === target)
      row.ok &&= body.items.length === 1 && env?.manageable === true && env.connectionState === 'online'
      if (!row.ok || row.kind === 'stale') return response
      if (row.kind === 'offline') env.connectionState = 'offline'
      else env.manageable = false
      return delivered()
    }
    row.ok &&=
      body.targetId === target && body.epoch === epoch && body.complete === true && Array.isArray(body.items)
    if (!row.ok) return response
    body.epoch += '-stale'
    return delivered()
  }
}

async function run(page, writes, activate) {
  const row = (title) => page.locator('.thread-entry').filter({ has: page.getByText(title, { exact: true }) })
  const filter = sessionFilter(page, 'status')
  const list = api + 'targets'
  const ready = page.waitForResponse(list)
  const live = page.waitForResponse((r) => r.url().endsWith('/active-threads') && r.ok())
  await page.goto(origin)
  await login(page, 'admin', password, activate)
  const target = (await (await ready).json()).items[0].id
  const { epoch, targetId } = await (await live).json()
  assert.ok(epoch && target === targetId)
  const base = list + '/' + encodeURIComponent(target)
  await page.evaluate(observe, { list, target, epoch, pending: base + '/pending' })
  const saved = row('alpha history')
  await saved.waitFor()
  const id = await saved.getAttribute('data-thread-id')
  assert.ok(id)
  // Tag the 12 s operation lifetime only from the actual click. Background
  // catalog traffic, reconnects and visibility polls are not evidence.
  async function probe(submit, kind, batch) {
    const before = await page.evaluate(() => window.permissionChecks.length)
    await submit.evaluate(
      (element, kind) =>
        element.addEventListener('click', () => window.armPermission(kind), { capture: true, once: true }),
      kind,
    )
    await activate(submit)
    const warning =
      kind === 'stale' ? '会话连接已变化。' : batch ? '权限、会话或连接已变化。' : '当前设备没有此操作权限。'
    await page.getByText(warning, { exact: true }).waitFor()
    const record = await page.evaluate(() => ({
      count: window.permissionChecks.length,
      last: window.permissionChecks.at(-1),
    }))
    return (
      writes.length === 1 &&
      record.count === before + 1 &&
      record.last.kind === kind &&
      record.last.ok &&
      record.last.path.join() === (kind === 'stale' ? 'H045,H070' : 'H045')
    )
  }
  await activate(saved.locator('.row-more'))
  await activate(button(saved.locator('.row-quick-actions'), '重命名'))
  const dialog = page.getByRole('dialog', { name: '重命名会话', exact: true })
  const title = dialog.getByLabel('新名称')
  await title.fill('not submitted')
  const rename = button(dialog, '重命名会话')
  const deny = await probe(rename, 'deny', false)
  const stale = await probe(rename, 'stale', false)
  check(
    'W21-133',
    deny && stale && (await title.inputValue()) === 'not submitted' && (await rename.isEnabled()),
    '单项改名。真实 H045 返回后仅浏览器交付不可管理，阻断且不读待办。再按真实在线管理条件读取 H070，交付异代次索引后同样阻断，原输入保留',
  )
  await activate(button(dialog, '取消'))
  await dialog.waitFor({ state: 'detached' })
  async function batch(entry, action, label, reason) {
    await activate(button(page, '批量管理'))
    const options = page.getByRole('combobox', { name: '批量操作', exact: true })
    await options.selectOption(action)
    const valid = []
    for (const kind of [reason, 'stale']) {
      await activate(entry.locator('.thread-row'))
      const selected = await entry.getByRole('checkbox').isChecked()
      const submit = button(page, '确认' + label + ' 1 项')
      valid.push((await probe(submit, kind, true)) && selected && (await options.inputValue()) === action)
      await submit.waitFor({ state: 'detached' })
    }
    await activate(button(page, '关闭批量管理'))
    await options.waitFor({ state: 'detached' })
    return (
      valid.every(Boolean) &&
      (await entry.isVisible()) &&
      !(await page.getByRole('region', { name: '批量操作结果' }).count())
    )
  }
  check(
    'W21-132',
    (await batch(saved, 'delete', '永久删除', 'offline')) &&
      (await saved.getAttribute('data-thread-id')) === id,
    '单成员批量永久删除的只读预检。H045 实读后受控离线不查索引，复选后真实 H045 在线，H070 实读后受控换代失败，未提交批次。未向服务发送删除',
  )
  check(
    'W21-135',
    (await batch(saved, 'archive', '归档', 'deny')) && (await saved.getAttribute('data-thread-id')) === id,
    '单成员批量归档。H045 实读后受控去除管理权不查索引，再选时在线管理条件下实读 H070，交付错代次后不归档',
  )
  const catalog = page.waitForResponse(
    (r) => r.url().startsWith(base + '/threads?') && new URL(r.url()).searchParams.get('archived') === 'true',
  )
  await filter.selectOption('archived')
  const response = await catalog
  const archived = row('alpha archived')
  if (mode === 'rust') {
    const failure = await response.json()
    await page.locator('.thread-list').getByText('alpha · 会话暂不可用', { exact: true }).waitFor()
    check(
      'FE4.Rust.unarchive.blocked',
      response.status() === 422 &&
        failure.code === 'NOT_IMPLEMENTED' &&
        failure.phase === 'before_dispatch' &&
        !(await archived.count()) &&
        writes.length === 1,
      'Rust H080 真实拒绝归档目录，无法选中归档行。未把普通行当成取消归档入口',
    )
    return
  }
  await archived.waitFor()
  check(
    'W21-136',
    response.ok() &&
      (await archived.getAttribute('data-thread-id')) !== id &&
      (await batch(archived, 'unarchive', '恢复归档', 'offline')) &&
      writes.length === 1,
    '选中真实归档目录的单成员批量恢复。H045 实读后交付离线时不读索引，复选后真实在线，H070 实读后交付旧代次，未提交恢复',
  )
}
await pair(() => fixture(narrow, run))
