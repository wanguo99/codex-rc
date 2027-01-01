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
import { until } from './interaction_pair.mjs'
let epoch, base, device, original, current, bound, id
function allow(req) {
  if (!base || req.headers()['x-rc-device'] !== device) return false
  if (req.method() === 'PATCH') {
    if (req.url() === base + '/preferences') {
      const b = req.postDataJSON()
      return (
        b.connectionEpoch === epoch &&
        !!b.scope &&
        Number.isSafeInteger(b.revision) &&
        !b.data.pins.length &&
        !b.data.manualOrder.length &&
        Object.keys(b.data.seen).length > 0 &&
        Object.keys(b.data.seen).every((k) => k === original || k === current)
      )
    }
    const q = new URL(req.url())
    return (
      [original, current].some((key) =>
        req.url().startsWith(base + '/threads/' + encodeURIComponent(key) + '/reading?'),
      ) &&
      q.searchParams.get('epoch') === epoch &&
      !!q.searchParams.get('scope') &&
      q.searchParams.get('archived') === 'false'
    )
  }
  if (id || req.method() !== 'POST' || req.url() !== bound) return false
  const b = req.postDataJSON()
  if (!b.operationId || b.connectionEpoch !== epoch || b.archived !== false || b.name !== 'renamed sample')
    return false
  id = b.operationId
  return true
}
function observe({ endpoint }) {
  const read = window.fetch
  const gate = Promise.withResolvers()
  const hold = (window.heldName = { release: gate.resolve })
  window.fetch = async function (input, opts) {
    const response = await Reflect.apply(read, this, arguments)
    if (opts?.method === 'POST' && new URL(input, location.href).href === endpoint) {
      hold.result = await response.clone().json()
      hold.observed = true
      await gate.promise
      hold.delivered = true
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
  epoch = (await (await live).json()).epoch
  const row = (name) => page.locator('.thread-entry').filter({ has: page.getByText(name, { exact: true }) })
  const prior = row('alpha history'),
    next = row('alpha current')
  original = await prior.getAttribute('data-thread-id')
  current = await next.getAttribute('data-thread-id')
  assert.ok(original && current && original !== current && epoch)
  base = list + '/' + encodeURIComponent(target)
  const path = (key) => base + '/threads/' + encodeURIComponent(key)
  bound = path(original) + '/rename'
  const requests = []
  page.on('request', (q) => requests.push(q))
  await activate(prior.locator('.thread-row'))
  await page.locator('.chat').getByText('rename snapshot', { exact: true }).waitFor()
  await activate(button(page, '当前会话更多操作'))
  const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
  const actions = menu.getByRole('region', { name: '全部操作', exact: true })
  await button(actions, '置顶会话').waitFor()
  const more = button(actions, '展开全部操作')
  if (await more.isVisible()) await activate(more)
  await activate(button(actions, '重命名'))
  const form = page.getByRole('dialog', { name: '重命名会话', exact: true })
  const field = form.getByLabel('新名称')
  await field.fill('renamed sample')
  await page.evaluate(observe, { endpoint: bound })
  const from = requests.length
  const [response] = await Promise.all([page.waitForResponse(bound), activate(button(form, '重命名会话'))])
  await page.waitForFunction(() => window.heldName?.observed)
  const data = await page.evaluate(() => window.heldName.result)
  const pending = () =>
    page.evaluate(
      ({ id, original, target, epoch }) => {
        const keys = Object.keys(sessionStorage).filter((k) => k.startsWith('codex-rc.lifecycle.'))
        if (keys.length !== 1) return -1
        const rows = JSON.parse(sessionStorage.getItem(keys[0]))
        if (Array.isArray(rows) && !rows.length) return 0
        const p = rows?.[0]
        return rows?.length === 1 &&
          p.id === id &&
          p.target === target &&
          p.epoch === epoch &&
          p.action === 'rename' &&
          p.threadId === original &&
          Object.keys(p).sort().join() === 'action,epoch,id,target,threadId'
          ? 1
          : -1
      },
      { id, original, target, epoch },
    )
  const pre = requests.slice(from)
  const once = () =>
    writes.filter((url) => url === bound).length === 1 &&
    !requests.some(
      (req) =>
        req.url().startsWith(base + '/operations/') || (req.method() === 'POST' && req.url() !== bound),
    )
  assert.ok(
    once() &&
      (await pending()) === 1 &&
      [list, base + '/pending', base + '/operations?threadId=' + encodeURIComponent(original)].every((u) =>
        pre.some((q) => q.method() === 'GET' && q.url() === u),
      ),
  )
  const release = () => page.evaluate(() => window.heldName.release())
  if (mode === 'rust') {
    await release()
    await form.getByRole('alert').waitFor()
    check(
      'FE4.Rust.late.rename.blocked',
      response.status() === 422 &&
        response.headers()['x-rc-stub'] === 'true' &&
        data.code === 'NOT_IMPLEMENTED' &&
        data.phase === 'before_dispatch' &&
        (await field.inputValue()) === 'renamed sample' &&
        (await pending()) === 0 &&
        once(),
      'Rust 原 H104 拒绝，旧窗口保留输入并解除原号等待。没有真实成功结果，不模拟另一会话的成功回填',
    )
    return
  }
  assert.ok(
    response.ok() &&
      data.targetId === target &&
      data.threadId === original &&
      data.operationId === id &&
      data.action === 'rename' &&
      data.state === 'confirmed',
  )
  const editor = page.getByLabel('会话消息输入', { exact: true })
  let changed
  try {
    await form.waitFor({ state: 'detached' })
    await menu.waitFor({ state: 'detached' })
    if (narrow && (await button(page, '返回会话列表').isVisible()))
      await activate(button(page, '返回会话列表'))
    await prior.waitFor({ state: 'detached' })
    const [verified] = await Promise.all([
      page.waitForResponse(path(current) + '/control'),
      activate(next.locator('.thread-row')),
    ])
    const control = await verified.json()
    await editor.fill('separate current draft')
    changed =
      verified.ok() &&
      control.thread.id === current &&
      control.epoch === epoch &&
      control.targetId === target &&
      (await pending()) === 1 &&
      (await page.evaluate(() => !window.heldName.delivered))
  } finally {
    await release()
  }
  await until(async () => (await pending()) === 0)
  const heading = page.locator('.chat').getByRole('heading', { name: 'alpha current', exact: true })
  check(
    'W21-157',
    changed &&
      once() &&
      (await heading.isVisible()) &&
      (await editor.inputValue()) === 'separate current draft' &&
      !(await form.count()) &&
      !(await menu.count()) &&
      !(await page.getByText('renamed sample', { exact: true }).count()),
    'H104 实际确认后仅延迟浏览器交付，合成目录不再列原会话，管理窗口退场，用户选择另一会话并编辑。迟交仅清除原作用域操作号，当前标题和草稿不变，不恢复旧窗，不读回或重发。未删除原会话',
  )
}
await pair(() => fixture(narrow, run, allow))
