// No human review is asserted. One synthetic native error, with the mobile HTTP reply lost in transit.
import {
  api,
  button,
  check,
  fixture,
  login,
  mode,
  narrow,
  origin,
  pair,
  password,
} from './registry_fixture.mjs'
const title = 'alpha history',
  next = 'declined sample'
let selected, device, epoch
function permit(q) {
  if (!selected || q.headers()['x-rc-device'] !== device) return false
  if (q.method() === 'PATCH' && q.url().startsWith(selected + '/reading?')) {
    const p = new URL(q.url()).searchParams
    return p.get('archived') === 'false' && p.get('epoch') === epoch && !!p.get('scope')
  }
  if (q.method() !== 'POST' || q.url() !== selected + '/rename') return false
  const b = q.postDataJSON()
  return b.name === next && !b.archived && b.connectionEpoch === epoch && !!b.operationId
}
async function run(page, _writes, activate, requireCurrent = false) {
  const rust = mode === 'rust' && !requireCurrent
  const dialog = (name) => page.getByRole('dialog', { name, exact: true })
  const old = page.locator('.thread-entry').filter({ has: page.getByText(title, { exact: true }) })
  const menu = dialog('会话管理'),
    actions = menu.getByRole('region', { name: '全部操作', exact: true })
  const form = dialog('重命名会话')
  const read = page.locator('.chat').getByText('rename snapshot', { exact: true })
  const name = form.getByLabel('新名称')
  const confirm = button(form, '重命名会话'),
    review = button(form, '核对上次操作')
  const records = dialog('会话操作记录')
  const requests = []
  page.on('request', (q) => requests.push(q))
  let lost
  if (narrow && !rust)
    await page.route(/\/threads\/[^/]+\/rename$/, async (route) => {
      if (!permit(route.request()) || lost) return route.fallback()
      const response = await route.fetch({ maxRedirects: 0 })
      lost = { ok: response.ok(), body: await response.json() }
      await route.abort('failed')
    })
  const start = page.waitForResponse(api + 'targets'),
    live = page.waitForResponse((r) => r.url().endsWith('/active-threads'))
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  const target = (await (await start).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  epoch = (await (await live).json()).epoch
  const id = await old.getAttribute('data-thread-id')
  selected = base + '/threads/' + encodeURIComponent(id)
  const rename = selected + '/rename'
  const sent = () => requests.filter((q) => q.url() === rename)
  await activate(old.locator('.thread-row'))
  await read.waitFor()
  await activate(button(page, '当前会话更多操作'))
  await button(actions, '置顶会话').waitFor()
  const more = button(actions, '展开全部操作')
  if (await more.isVisible()) await activate(more)
  await activate(button(actions, '重命名'))
  await name.fill(next)
  const dropped = narrow && !rust
  const result = dropped
    ? page.waitForEvent('requestfailed', (q) => q.url() === rename)
    : page.waitForResponse(rename)
  result.catch(() => {})
  await activate(confirm)
  const triggered = await result
  const error = form.getByRole('alert')
  await error.waitFor()
  const q = sent()[0],
    op = q.postDataJSON().operationId
  const original = dropped ? lost.body : await triggered.json()
  const preserved =
    sent().length === 1 && permit(q) && (await name.inputValue()) === next && (await read.isVisible())
  if (rust) {
    check(
      'W10-102.refused',
      preserved &&
        triggered.status() === 422 &&
        original.code === 'NOT_IMPLEMENTED' &&
        original.phase === 'before_dispatch' &&
        (await error.innerText()).includes('未执行') &&
        !(await review.count()) &&
        (await confirm.isEnabled()),
      'Rust H104 明确未派发，显示拒绝，保留输入和原阅读，不进入未知操作核对',
    )
    return
  }
  const matches = (r) =>
    r.action === 'rename' &&
    r.state === 'unknown' &&
    !r.reviewed &&
    r.operationId === op &&
    r.threadId === id &&
    r.targetId === target.id
  await review.waitFor()
  check(
    'W10-102.unknown',
    preserved &&
      matches(original) &&
      (dropped ? lost.ok && triggered === q : triggered.ok()) &&
      (await confirm.isDisabled()) &&
      (await error.innerText()).includes('核对') &&
      (await review.isEnabled()),
    narrow
      ? '改名原生回执未知且 H104 交付丢失，显示核对提示并阻止重复提交'
      : 'H104 返回原生改名结果未知，显示核对提示，禁用确认且保留正文和编辑',
  )
  const query = '?' + new URLSearchParams({ threadId: id })
  const history = base + '/operation-history' + query
  async function inspect(trigger) {
    const reply = page.waitForResponse(history)
    reply.catch(() => {})
    await activate(trigger)
    const res = await reply
    const data = await res.json()
    const row = records.locator('.operation-history-item')
    await row.getByText(op, { exact: true }).waitFor()
    return (
      res.ok() &&
      res.request().method() === 'GET' &&
      res.request().headers()['x-rc-device'] === device &&
      data.items.length === 1 &&
      matches(data.items[0]) &&
      (await row.count()) === 1 &&
      (await row.getByText('结果未知', { exact: true }).isVisible()) &&
      (await records.getByLabel('仅当前会话', { exact: true }).isChecked()) &&
      !(await form.count()) &&
      !(await menu.count()) &&
      sent().length === 1
    )
  }
  check(
    narrow ? 'W10-253' : 'W10-103',
    await inspect(review),
    '确认框按原设备和会话打开仅本会话的操作记录，核对原号和未知状态，关闭管理窗口，不重发命名',
  )
  await activate(button(records, '关闭操作记录'))
  await activate(button(page, '当前会话更多操作'))
  const summary = page.waitForResponse(base + '/operations' + query)
  summary.catch(() => {})
  const visible = await inspect(button(menu, '核对管理操作'))
  const list = await summary
  const data = await list.json()
  check(
    'W10-077',
    visible &&
      list.ok() &&
      list.request().method() === 'GET' &&
      data.items.length === 1 &&
      matches(data.items[0]) &&
      sent().length === 1,
    '从原会话菜单复查，H067 仍未知，继续以 H066 读取本会话记录，没有重发或代为核对',
  )
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
export { run, permit }
