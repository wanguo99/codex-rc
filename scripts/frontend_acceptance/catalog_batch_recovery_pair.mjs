// Lose delivery of the real write and first read. Pause automatic foreground reads
// so explicit checks after a reload can be identified without any timing assumptions.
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
const titles = ['alpha history', 'alpha reserve']
let device, epoch, base, ids
function permit(req) {
  if (
    !base ||
    req.method() !== 'POST' ||
    req.url() !== base + '/batch' ||
    req.headers()['x-rc-device'] !== device
  )
    return false
  const b = req.postDataJSON()
  return (
    b.confirmed === true &&
    b.connectionEpoch === epoch &&
    b.action === 'archive' &&
    b.items.length === 2 &&
    ids.every((id) => b.items.some((it) => it.threadId === id && it.archived === false))
  )
}
async function run(page, writes, activate, requireCurrent = false) {
  const rust = mode === 'rust' && !requireCurrent
  const row = (title) => page.locator('.thread-entry').filter({ has: page.getByText(title, { exact: true }) })
  const start = button(page, '批量管理'),
    combo = page.getByRole('combobox', { name: '批量操作', exact: true })
  const panel = page.getByRole('region', { name: '批量操作结果' })
  const recheck = button(panel, '核对批次'),
    pending = panel.getByRole('status').filter({ hasText: '待核对 2' })
  const alert = panel.getByRole('alert').filter({ hasText: '暂时无法核对原批次，请稍后再试。' })
  const current = row('alpha current')
  const saved = titles.map(row)
  const requestLog = []
  page.on('request', (q) => requestLog.push(q))
  let batch, endpoint
  const actual = []
  await page.route(/\/api\/v2\/targets\/[^/]+\/(batch|batches\/[^/]+)$/, async (route) => {
    const q = route.request()
    if (!base || rust) return route.fallback()
    if (!batch && permit(q)) {
      // Hide only after the foreground permission checks allow this exact POST.
      await page.evaluate(background)
      batch = q.postDataJSON()
      endpoint = base + '/batches/' + encodeURIComponent(batch.batchId)
    } else if (!(
      actual.length === 1 &&
      q.url() === endpoint &&
      q.method() === 'GET' &&
      q.headers()['x-rc-device'] === device
    ))
      return route.fallback()
    const r = await route.fetch({ maxRedirects: 0 })
    actual.push({ ok: r.ok(), data: await r.json() })
    await route.abort('failed')
  })
  const initial = page.waitForResponse(api + 'targets')
  const first = page.waitForResponse((r) => r.url().endsWith('/active-threads'))
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  const target = (await (await initial).json()).items[0]
  base = api + 'targets/' + encodeURIComponent(target.id)
  epoch = (await (await first).json()).epoch
  await current.waitFor()
  ids = await Promise.all(saved.map((el) => el.getAttribute('data-thread-id')))
  const sent = () => requestLog.filter((q) => q.url() === base + '/batch')
  const reads = () => requestLog.filter((q) => q.url().startsWith(base + '/batches/'))
  const show = async () => {
    await activate(start)
    await combo.selectOption('archive')
  }
  await show()
  for (const el of saved) await activate(el.locator('.thread-row'))
  const confirm = button(page, '确认归档 2 项')
  await confirm.waitFor()
  const background = () =>
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' })
  // The reload must stay hidden until both explicit receipt checks finish.
  if (!rust) await page.addInitScript(background)
  const result = rust
    ? page.waitForResponse(base + '/batch')
    : page.waitForEvent('requestfailed', (q) => q.url() === base + '/batch')
  result.catch(() => {})
  await activate(confirm)
  const trigger = await result
  if (rust) {
    const data = await trigger.json()
    await panel.getByRole('status').filter({ hasText: '已拒绝 2' }).waitFor()
    check(
      'W10-165.refused',
      trigger.status() === 422 &&
        trigger.headers()['x-rc-stub'] === 'true' &&
        data.code === 'NOT_IMPLEMENTED' &&
        data.phase === 'before_dispatch' &&
        sent().length === 1 &&
        permit(sent()[0]) &&
        !reads().length &&
        !(await recheck.count()) &&
        writes.length === 2 &&
        (await saved[0].isVisible()) &&
        (await saved[1].isVisible()),
      'Rust 的 H053 明确在派发前拒绝，保留两项，既不补写也不进入批次核对',
    )
    return
  }
  const matches = (data) =>
    data.targetId === target.id &&
    data.epoch === epoch &&
    data.batchId === batch.batchId &&
    data.action === 'archive' &&
    data.items.length === 2 &&
    data.items.every(
      (it, i) =>
        it.threadId === batch.items[i].threadId &&
        it.operationId === batch.items[i].operationId &&
        it.state === 'confirmed',
    )
  async function order() {
    const rows = await panel.getByRole('listitem').allTextContents()
    return (
      rows.length === 2 &&
      rows.every((text, i) => text.includes(batch.items[i].operationId) && text.includes('结果未知')) &&
      (await panel.innerText()).includes(batch.batchId)
    )
  }
  const stored = () =>
    page.evaluate(
      ({ target, epoch, batch }) => {
        const keys = Object.keys(sessionStorage).filter((k) => k.startsWith('codex-rc.lifecycle.'))
        if (keys.length !== 1) return -1
        const rows = JSON.parse(sessionStorage.getItem(keys[0]))
        if (!Array.isArray(rows) || !rows.length) return rows?.length === 0 ? 0 : -1
        return rows.length === 2 &&
          rows.every(
            (r, i) =>
              Object.keys(r).sort().join() === 'action,batchId,epoch,id,target,threadId' &&
              r.id === batch.items[i].operationId &&
              r.target === target &&
              r.threadId === batch.items[i].threadId &&
              r.action === 'archive' &&
              r.batchId === batch.batchId &&
              r.epoch === epoch,
          )
          ? 2
          : -1
      },
      { target: target.id, epoch, batch },
    )
  await pending.waitFor()
  check(
    'W10-165.lost',
    trigger === sent()[0] &&
      actual.length === 1 &&
      actual[0].ok &&
      matches(actual[0].data) &&
      sent().length === 1 &&
      permit(sent()[0]) &&
      !reads().length &&
      (await order()) &&
      (await stored()) === 2,
    'H053 的实际双项成功回执丢失后，两项均为未知，仅按原顺序保存作用域和操作定位，不重发',
  )
  check(
    'W10-157',
    (await order()) && (await recheck.isEnabled()) && !(await panel.getByText(/已确认 2/).count()),
    '两项按原编号显示未知和核对入口，未提前报告成功',
  )
  await page.reload()
  await current.waitFor()
  await show()
  await pending.waitFor()
  check(
    'W10-166',
    (await stored()) === 2 &&
      (await order()) &&
      !(await saved[0].count()) &&
      !(await saved[1].count()) &&
      sent().length === 1 &&
      !reads().length &&
      writes.length === 1,
    '刷新后在原设备重建同一批次和原序号，实际目录已更新，未重发操作。模拟后台暂停自动读以核对手动入口',
  )
  await activate(recheck)
  await alert.waitFor()
  check(
    'W10-164.failure',
    actual.length === 2 &&
      actual[1].ok &&
      matches(actual[1].data) &&
      reads().length === 1 &&
      (await order()) &&
      (await stored()) === 2 &&
      (await recheck.isEnabled()) &&
      sent().length === 1,
    'H054 的首个真实回执丢失，报稍后再试并保留原批次、未决操作号和查验入口',
  )
  const recovered = page.waitForResponse(endpoint)
  await activate(recheck)
  const reply = await recovered
  const final = await reply.json()
  await panel.getByRole('status').filter({ hasText: '已确认 2' }).waitFor()
  check(
    narrow ? 'W10-250' : 'W10-163',
    reply.ok() &&
      matches(final) &&
      reads().length === 2 &&
      reads().every(
        (q) => q.method() === 'GET' && q.url() === endpoint && q.headers()['x-rc-device'] === device,
      ) &&
      sent().length === 1 &&
      writes.length === 1,
    '按原批次号只读查验，两次 GET 同设备同目标，核对返回代次、两项状态及操作号，未重发写入',
  )
  check(
    'W10-164.recovered',
    !(await alert.count()) &&
      !(await recheck.count()) &&
      !(await pending.count()) &&
      (await stored()) === 0 &&
      (await panel.getByRole('listitem').allTextContents()).every((text) => text.includes('已确认')),
    '核对成功后清除临时错误、待核对标识和定位信息，两项均已确认',
  )
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
export { run, permit }
