// Gate delivery only. Keep the registry allowlist and the original service response.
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
import { sessionFilter } from '../../frontend/tests/session-filter.mjs'
const targets = api + 'targets'
const titles = ['alpha history', 'alpha reserve']
let base, device, epoch, ids, action
function permit(req) {
  if (!base || req.headers()['x-rc-device'] !== device) return false
  if (req.method() === 'PATCH' && req.url().startsWith(base + '/threads/' + ids[0] + '/reading?')) {
    const p = new URL(req.url()).searchParams
    return p.get('epoch') === epoch && !!p.get('scope') && ['true', 'false'].includes(p.get('archived'))
  }
  if (req.method() !== 'POST' || req.url() !== base + '/batch') return false
  const b = req.postDataJSON()
  return (
    b.confirmed === true &&
    b.connectionEpoch === epoch &&
    b.action === action &&
    ['archive', 'unarchive'].includes(action) &&
    b.items.length === 2 &&
    ids.every((id) => b.items.some((it) => it.threadId === id && it.archived === (action === 'unarchive')))
  )
}

async function run(page, writes, activate, requireCurrent = false) {
  const rust = mode === 'rust' && !requireCurrent
  const row = (title) => page.locator('.thread-entry').filter({ has: page.getByText(title, { exact: true }) })
  const saved = row(titles[0]),
    other = row(titles[1]),
    active = row('alpha current')
  const filter = sessionFilter(page, 'status')
  const close = button(page, '关闭批量管理')
  const combo = page.getByRole('combobox', { name: '批量操作', exact: true })
  const panel = page.getByRole('region', { name: '批量操作结果' })
  const pending = page.getByRole('status').filter({ hasText: '正在处理所选会话…' })
  const chat = page.locator('.chat')
  const snapshot = (v) => chat.getByText('history snapshot ' + v, { exact: true })
  const opened = chat.getByRole('heading', { name: titles[0], exact: true })
  let gate
  await page.route(/\/api\/v2\/targets\/[^/]+\/batch$/, async (route) => {
    if (gate && route.request().url() === base + '/batch') {
      const { ready, unlock } = gate
      gate = null
      ready.resolve(route.request())
      await unlock.promise
    }
    await route.fallback()
  })
  const initial = page.waitForResponse(targets)
  const first = page.waitForResponse((r) => r.url().endsWith('/active-threads'))
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  const target = (await (await initial).json()).items[0]
  base = targets + '/' + encodeURIComponent(target.id)
  const live = await (await first).json()
  epoch = live.epoch
  await saved.waitFor()
  await other.waitFor()
  ids = await Promise.all([saved, other].map((el) => el.getAttribute('data-thread-id')))
  const batch = base + '/batch'
  const batches = () => writes.filter((url) => url === batch).length
  check(
    'FE4.batch.cold',
    !!epoch &&
      !!device &&
      target.manageable &&
      new Set(ids).size === 2 &&
      ids.every((id) => id && !live.loadedIds.includes(id)) &&
      writes.length === 1,
    '同一已授权目标有两个不同的未加载会话，初始未写入',
  )
  async function read(version) {
    const result = page.waitForResponse((r) =>
      r.url().startsWith(base + '/threads/' + ids[0] + '/transcript?'),
    )
    result.catch(() => {})
    await activate(saved.locator('.thread-row'))
    const reply = await result,
      body = await reply.json()
    await snapshot(version).waitFor()
    check(
      'FE4.batch.read.' + version,
      reply.ok() &&
        body.threadId === ids[0] &&
        body.epoch === epoch &&
        new URL(reply.url()).searchParams.get('archived') === String(version === 1) &&
        (await opened.isVisible()) &&
        !(await snapshot((version + 2) % 3).count()),
      '按原始会话号和归档标志重读当前版本，阅读区不保留上一轮文本',
    )
  }
  const requests = []
  page.on('response', (r) => requests.push(r))
  const seen = new Set()
  async function submit(restore) {
    action = restore ? 'unarchive' : 'archive'
    if (!narrow) await read(Number(restore))
    await activate(button(page, '批量管理'))
    await combo.selectOption(action)
    for (const el of [saved, other]) await activate(el.locator('.thread-row'))
    const confirm = button(page, (restore ? '确认恢复归档' : '确认归档') + ' 2 项')
    await confirm.waitFor()
    const ready = Promise.withResolvers(),
      unlock = Promise.withResolvers()
    gate = { ready, unlock }
    const start = requests.length
    const response = page.waitForResponse(batch)
    response.catch(() => {})
    await activate(confirm)
    let request
    try {
      await pending.waitFor()
      const req = await Promise.race([
        ready.promise,
        response.then(() => {
          throw Error()
        }),
      ])
      request = req.postDataJSON()
      const updated = requests.slice(start).find((r) => r.url() === targets && r.ok())
      const q = requests.slice(start).find((r) => r.url() === base + '/pending' && r.ok())
      const rows = await updated.json(),
        binding = await q.json()
      check(
        'W10-153.' + action,
        rows.items.some((t) => t.id === target.id && t.manageable && t.connectionState === 'online') &&
          binding.epoch === epoch &&
          permit(req) &&
          batches() === Number(restore) &&
          (await close.isDisabled()) &&
          (await combo.isDisabled()) &&
          (await confirm.isDisabled()) &&
          (await button(page, '清空').isDisabled()),
        '提交前重新查当前设备权限和代次，处理时锁定批次、退出、清空和重复确认',
      )
      const individual = await panel.getByRole('listitem').allTextContents()
      check(
        'W10-160.' + action,
        individual.length === 2 &&
          request.items.every(
            (it, i) =>
              individual[i].includes(titles[ids.indexOf(it.threadId)]) &&
              individual[i].includes('提交中') &&
              individual[i].includes(it.operationId),
          ),
        '待服务回执时两项按原顺序显示标题、提交中和各自操作号',
      )
    } finally {
      unlock.resolve()
    }
    const reply = await response,
      body = await reply.json()
    const settlement = rust ? '已拒绝' : '已确认'
    await panel
      .getByRole('status')
      .filter({ hasText: settlement + ' 2' })
      .waitFor()
    await pending.waitFor({ state: 'detached' })
    const rows = await panel.getByRole('listitem').allTextContents()
    const keys = [request.batchId, ...request.items.map((it) => it.operationId)]
    const unique = keys.every((key) => !!key && !seen.has(key)) && new Set(keys).size === 3
    keys.forEach((key) => seen.add(key))
    const correlated = rust
      ? reply.status() === 422 &&
        reply.headers()['x-rc-stub'] === 'true' &&
        body.code === 'NOT_IMPLEMENTED' &&
        body.phase === 'before_dispatch'
      : reply.ok() &&
        body.batchId === request.batchId &&
        body.items.length === 2 &&
        body.items.every(
          (it, i) =>
            it.state === 'confirmed' &&
            it.threadId === request.items[i].threadId &&
            it.operationId === request.items[i].operationId,
        )
    const exact =
      rows.length === 2 &&
      request.items.every(
        (it, i) =>
          rows[i].includes(titles[ids.indexOf(it.threadId)]) &&
          rows[i].includes(settlement) &&
          !rows[i].includes(it.operationId),
      )
    const cleared = !(await saved.count()) && !(await other.count())
    const preserved = (await saved.isVisible()) && (await other.isVisible())
    check(
      (rust ? 'W10-156.' : 'W10-155.') + action,
      correlated &&
        exact &&
        (await panel.innerText()).includes(request.batchId) &&
        !(await button(panel, '核对批次').count()) &&
        batches() === 1 + Number(restore),
      rust
        ? 'H053 在派发前拒绝，两项各自标记已拒绝，无待核对项'
        : '两项逐项核对编号、顺序与确认结果，已确认项隐藏未决操作号',
    )
    check(
      restore ? (narrow ? 'W10-224' : 'W10-151') : narrow ? 'W10-223' : 'FE4.batch.archive',
      unique &&
        correlated &&
        (rust ? preserved : cleared) &&
        !(await confirm.count()) &&
        (await close.isEnabled()) &&
        batches() === 1 + Number(restore),
      rust
        ? '明确确认同一批次的数量与两行，Rust 派发前拒绝，原行保留'
        : '明确确认两项，批次号与各操作号独立，只移走已确认项',
    )
    if (!narrow && !rust)
      check(
        restore ? 'W10-168' : 'W10-167',
        cleared &&
          !(await opened.count()) &&
          !(await snapshot(Number(restore)).count()) &&
          (restore || (await active.isVisible())),
        '批次直接确认后移除当前作用域的目录行，清理阅读标题和正文，无关普通会话保留',
      )
    await activate(close)
    await combo.waitFor({ state: 'detached' })
  }
  await submit(false)
  if (rust) return
  await filter.selectOption('archived')
  await saved.waitFor()
  await other.waitFor()
  await submit(true)
  await filter.selectOption('all')
  await saved.waitFor()
  await other.waitFor()
  if (!narrow) await read(2)
  check(
    'FE4.batch.returned',
    batches() === 2 &&
      (await saved.getAttribute('data-thread-id')) === ids[0] &&
      (await other.getAttribute('data-thread-id')) === ids[1] &&
      (await active.isVisible()),
    '恢复归档后，普通目录中两行沿用原会话号，无创建、接入或重复写入',
  )
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
export { run, permit }
