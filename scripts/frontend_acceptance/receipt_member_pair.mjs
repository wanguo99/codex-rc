// Only one archive batch on the same five isolated synthetic rows. All
// variants change receipt delivery only. No account, command or review POST.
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
import { sessionFilter } from '../../frontend/tests/session-filter.mjs'

let base, device, epoch, batch, ids
function allow(req) {
  if (!ids || req.headers()['x-rc-device'] !== device) return false
  if (req.method() === 'PATCH') {
    const path = new URL(req.url())
    return (
      ids.some((id) => req.url().startsWith(base + '/threads/' + encodeURIComponent(id) + '/reading?')) &&
      path.searchParams.get('archived') === 'true' &&
      path.searchParams.get('epoch') === epoch &&
      !!path.searchParams.get('scope')
    )
  }
  if (batch || req.url() !== base + '/batch' || req.method() !== 'POST') return false
  const b = req.postDataJSON()
  if (
    b.action !== 'archive' ||
    !b.confirmed ||
    b.connectionEpoch !== epoch ||
    !b.batchId ||
    b.items.length !== 5 ||
    !ids.every((id) => b.items.some((item) => item.threadId === id && !item.archived && item.operationId)) ||
    new Set(b.items.map((x) => x.operationId)).size !== 5
  )
    return false
  batch = b
  return true
}
function observe({ base, target, epoch }) {
  const s = (window.members = { traces: [] })
  let archive
  const listValid = (data) =>
    data.targetId === target &&
    data.epoch === epoch &&
    data.action === 'archive' &&
    data.batchId === archive.batchId &&
    data.items.length === 5 &&
    data.items.every(
      (item, i) =>
        item.threadId === archive.items[i].threadId &&
        item.operationId === archive.items[i].operationId &&
        item.state === 'confirmed' &&
        item.reviewed === false,
    )
  const read = window.fetch
  window.fetch = async function (input, options) {
    const url = new URL(input, location.href)
    const r = s.active
    const response = await Reflect.apply(read, this, arguments)
    if (url.href === base + '/batch' && options.method === 'POST') {
      archive = JSON.parse(options.body)
      s.lost = response.ok && listValid(await response.clone().json())
      if (s.lost) throw new TypeError('synthetic lost reply')
      return response
    }
    if (!r || options.method !== 'GET') return response
    const entry = archive.items[r.index]
    const exact = (value) =>
      value.targetId === target &&
      value.threadId === entry.threadId &&
      value.operationId === entry.operationId &&
      value.action === 'archive' &&
      value.state === 'confirmed' &&
      value.reviewed === false
    const delivered = (body) =>
      new Response(JSON.stringify(body), {
        status: response.status,
        headers: { 'Content-Type': 'application/json' },
      })
    if (url.href.startsWith(base + '/operations?') && url.searchParams.get('threadId') === entry.threadId) {
      const data = await response.clone().json()
      r.path.push('H067')
      r.summary = response.ok && data.items.some(exact)
    }
    if (url.href === base + '/batches/' + encodeURIComponent(archive.batchId)) {
      const data = await response.clone().json()
      r.path.push('H054')
      r.batch = response.ok && listValid(data)
      if (!r.batch) return response
      data.items = data.items.map((item, i) => ({
        ...item,
        state: i === r.index ? r.state : 'unknown',
        reviewed: i === r.index && r.reviewed,
      }))
      return delivered(data)
    }
    if (
      url.href.startsWith(base + '/operation-history?') &&
      url.searchParams.get('threadId') === entry.threadId
    ) {
      const data = await response.clone().json()
      r.path.push('H066')
      r.history = response.ok && data.items.length === 1 && exact(data.items[0])
      if (!r.history) return response
      if (r.variant === 'action') data.items[0].action = 'rename'
      else if (r.variant === 'id') data.items[0].operationId = archive.items[1].operationId
      else return response
      return delivered(data)
    }
    return response
  }
}

async function run(page, writes, activate) {
  const list = api + 'targets'
  const ready = page.waitForResponse(list)
  const live = page.waitForResponse((r) => r.url().endsWith('/active-threads') && r.ok())
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  const target = (await (await ready).json()).items[0].id
  base = list + '/' + encodeURIComponent(target)
  epoch = (await (await live).json()).epoch
  const names = [1, 2, 3, 4, 5].map((n) => 'paired ' + n)
  const rows = names.map((title) =>
    page.locator('.thread-entry').filter({ has: page.getByText(title, { exact: true }) }),
  )
  ids = await Promise.all(rows.map((row) => row.getAttribute('data-thread-id')))
  assert.ok(ids.every(Boolean) && new Set(ids).size === 5)
  const reads = []
  page.on('request', (req) => {
    if (req.url().startsWith(base + '/batches/')) reads.push(req.url())
  })
  const show = async () => {
    await activate(button(page, '批量管理'))
    await page.getByRole('combobox', { name: '批量操作', exact: true }).selectOption('archive')
  }
  await show()
  for (const row of rows) await activate(row.locator('.thread-row'))
  if (mode === 'python') {
    await page.evaluate(observe, { base, target, epoch })
    // Pause the automatic foreground check once so H054 below can be
    // attributed to the user's explicit per-member action.
    await page.evaluate(() =>
      Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' }),
    )
  }
  const [ack] = await Promise.all([
    page.waitForResponse(base + '/batch'),
    activate(button(page, '确认归档 5 项')),
  ])
  const panel = page.getByRole('region', { name: '批量操作结果' })
  if (mode === 'rust') {
    const value = await ack.json()
    await panel.getByRole('status').filter({ hasText: '已拒绝 5' }).waitFor()
    check(
      'FE4.Rust.batch.member.blocked',
      ack.status() === 422 &&
        ack.headers()['x-rc-stub'] === 'true' &&
        value.code === 'NOT_IMPLEMENTED' &&
        value.phase === 'before_dispatch' &&
        writes.length === 2 &&
        !reads.length,
      'Rust H053 在派发前拒绝，没有可供成员核对的真实清单。未伪造归档目录或批次',
    )
    return
  }
  await panel.getByRole('status').filter({ hasText: '待核对 5' }).waitFor()
  await wait(1300)
  assert.ok(
    ack.ok() &&
      !reads.length &&
      (await page.evaluate(() => {
        delete document.visibilityState
        return window.members.lost && document.visibilityState === 'visible'
      })),
  )
  await activate(button(page, '关闭批量管理'))
  const filter = sessionFilter(page, 'status')
  await filter.selectOption('archived')
  const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
  const history = page.getByRole('dialog', { name: '会话操作记录', exact: true })
  const recheck = button(menu, '核对管理操作')
  const detail = button(page, '当前会话更多操作')
  async function select(index) {
    if (narrow && (await button(page, '返回会话列表').isVisible()))
      await activate(button(page, '返回会话列表'))
    const position = ids.indexOf(batch.items[index].threadId)
    await activate(rows[position].locator('.thread-row'))
    await page
      .locator('.chat')
      .getByText('entry ' + names[position], { exact: true })
      .waitFor()
  }
  async function inspect(index, state, variant = null, reviewed = false) {
    const existing = reads.length
    await activate(detail)
    const id = batch.items[index].operationId
    await menu.getByText(id, { exact: true }).waitFor()
    await page.evaluate(
      (inputs) => {
        const row = { ...inputs, path: [] }
        window.members.active = row
        window.members.traces.push(row)
      },
      { index, state, variant, reviewed },
    )
    await activate(recheck)
    if (variant) {
      const expected = variant === 'id' ? batch.items[1].operationId : id
      await history.getByText(expected, { exact: true }).first().waitFor()
      await activate(button(history, '关闭操作记录'))
      await history.waitFor({ state: 'detached' })
      await activate(detail)
      await menu.waitFor()
    } else {
      await recheck.waitFor({ state: 'detached' })
    }
    const trace = await page.evaluate(() => {
      const r = window.members.active
      window.members.active = null
      return [r.path.join(), r.summary, r.batch, r.history]
    })
    const pending = (await menu.getByText(id, { exact: true }).count()) === 1 && (await recheck.isVisible())
    const success = await menu.getByText('后台已确认操作。', { exact: true }).count()
    await activate(button(menu, '关闭会话管理'))
    await menu.waitFor({ state: 'detached' })
    return {
      valid:
        trace[0] === (variant ? 'H067,H054,H066' : 'H067,H054') &&
        trace[1] &&
        trace[2] &&
        (!variant || trace[3]) &&
        reads.length === existing + 1 &&
        reads.at(-1) === base + '/batches/' + encodeURIComponent(batch.batchId),
      pending,
      success,
    }
  }
  await select(0)
  const a = await inspect(0, 'submitting', 'action')
  check(
    'W21-150',
    a.valid && a.pending && !a.success,
    '已归档成员从会话菜单核对。H067 同号真实已确认，仍继续核对原 H054。H054 交付提交中，随后 H066 仅换动作，保留原管理操作',
  )
  const b = await inspect(0, 'awaiting_confirmation', 'id')
  check(
    'W21-151',
    b.valid && b.pending && !b.success && a.pending,
    '同一成员再核对，H054 交付等待确认，H066 换为同批另一号，原主体和编号仍待核对。未把提交中或等待确认算作终结',
  )
  const c = await inspect(0, 'pending', 'exact')
  check(
    'W21-124',
    c.valid && !c.pending && a.pending && b.pending,
    'H067 后仍按原批次查 H054，交付未开始，再由原样 H066 同主体、动作和编号的已确认登记该成员。前两次错动作或错号不登记。只验 H066/H067，不含 H068/H069',
  )
  await select(1)
  const d = await inspect(1, 'skipped')
  check(
    'W21-153',
    d.valid && !d.pending && !d.success && !(await history.count()),
    '第二成员 H054 受控交付已跳过，仅移除其待核对入口，不显示已确认且不打开操作记录',
  )
  await select(2)
  const e = await inspect(2, 'unknown', null, true)
  if (narrow) await activate(button(page, '返回会话列表'))
  await filter.selectOption('all')
  await page.getByText('alpha current', { exact: true }).first().waitFor()
  await show()
  await panel.getByRole('status').filter({ hasText: '待核对 2' }).waitFor()
  const items = await panel.getByRole('listitem').allTextContents()
  check(
    'W21-154',
    e.valid &&
      !e.pending &&
      !e.success &&
      items.length === 5 &&
      items[0].includes('已确认') &&
      items[1].includes('已跳过') &&
      items[2].includes('结果未知') &&
      items[2].includes('已人工核对') &&
      !items[2].includes('已确认') &&
      items.slice(3).every((s, i) => s.includes(batch.items[i + 3].operationId)) &&
      reads.length === 5 &&
      writes.filter((url) => url === base + '/batch').length === 1,
    '第三成员受控已核对的未知不当成功，按原顺序保留首项已确认、第二项跳过、第三项已人工核对及其余两项原号。共一次写批次和五次成员核对，未人工写回服务',
  )
}
await pair(() => fixture(narrow, run, allow))
