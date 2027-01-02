// Python supplies real busy responses. Rust's successful reads are observed
// first, then only the delivered first three copies are replaced in this tab.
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
import { readerAccess } from './reader_fixture.mjs'

const access = readerAccess()
async function run(page, writes, activate) {
  const initial = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const t = (await (await initial).json()).items[0]
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const raw = await row.getAttribute('data-thread-id')
  const path = access.select(api + 'targets/' + encodeURIComponent(t.id), raw) + '/transcript?'
  const requests = []
  page.on('request', (q) => {
    if (q.url().startsWith(path)) requests.push(q)
  })
  await page.evaluate(
    ({ path, rust }) => {
      const transport = window.fetch.bind(window)
      const timeout = window.setTimeout.bind(window)
      const probe = (window.readSlots = { reads: [], delays: [] })
      window.setTimeout = function (fn, ms, ...args) {
        if (probe.reads.at(-1)?.busy && ms >= 1000 && ms < 1150) probe.delays.push(ms)
        return timeout(fn, ms, ...args)
      }
      window.fetch = async function (url, options) {
        if (!new URL(url, location.href).href.startsWith(path)) return transport(url, options)
        const row = { start: performance.now() }
        probe.reads.push(row)
        const response = await transport(url, options)
        const body = await response.clone().json()
        row.status = response.status
        row.slot =
          response.status === 429 &&
          response.headers.get('Retry-After') === '1' &&
          !!body.requestId &&
          !!body.detail
        row.page = response.ok && Array.isArray(body.turns)
        row.finish = performance.now()
        row.busy = probe.reads.length <= 3
        if (rust && row.busy)
          return new Response(JSON.stringify({ detail: '历史名额暂用' }), {
            status: 429,
            headers: { 'Retry-After': '1', 'Content-Type': 'application/json' },
          })
        return response
      }
    },
    { path, rust: mode === 'rust' },
  )
  await activate(row.locator('.thread-row'))
  const panel = page.locator('.chat .transcript')
  const retry = button(panel, '重试读取')
  const busy = panel.locator('.history-error').filter({ hasText: '历史读取繁忙，请稍后重试' })
  await retry.waitFor()
  // Both the 1.2 s automatic recovery and the maximum jitter have elapsed.
  await new Promise((resolve) => setTimeout(resolve, 1550))
  const { reads, delays } = await page.evaluate(() => window.readSlots)
  const device = (q) =>
    q.method() === 'GET' &&
    q.headers()['x-rc-device'] === deviceId &&
    q.url() === requests[0].url() &&
    new URL(q.url()).searchParams.get('archived') === 'false' &&
    !new URL(q.url()).searchParams.has('cursor')
  check(
    mode === 'python' ? 'FE5.slots.busy' : 'FE5.slots.wire',
    reads.length === 3 &&
      reads.every((r) => (mode === 'python' ? r.slot : r.page)) &&
      requests.length === 3 &&
      requests.every(device),
    mode === 'python'
      ? '仅临时内存槽位已占用，真实 H108 前三次均为 429，含请求号与一秒等待提示'
      : 'Rust 前三次同号 H108 真实成功，只向本页交付受控 429，不计作 Rust 服务限流',
  )
  check(
    mode === 'python' ? 'W12-097.native' : 'W12-097.controlled',
    delays.length === 2 &&
      delays.every(
        (ms, i) =>
          Number.isInteger(ms) && ms >= 1000 && ms < 1150 && reads[i + 1].start - reads[i].finish >= ms - 10,
      ) &&
      (await busy.isVisible()) &&
      (await retry.isEnabled()),
    '同设备无游标首屏等待一秒并各加 0 到 149 毫秒，两次后停止。等待超过恢复期仍为繁忙提示，只有手动重试可继续',
  )
  const [final] = await Promise.all([page.waitForResponse((r) => r.url().startsWith(path)), activate(retry)])
  const latest = await final.json()
  await retry.waitFor({ state: 'detached' })
  await panel.getByText('alpha paired message', { exact: true }).first().waitFor()
  check(
    'FE5.slots.retry',
    final.ok() &&
      latest.targetId === t.id &&
      latest.threadId === raw &&
      latest.turns.some((t) => t.items.some((i) => i.id === 'answer')) &&
      requests.length === 4 &&
      requests.every(device) &&
      !(await busy.count()) &&
      !writes.some((u) => u.endsWith('/messages')),
    '释放名额后手动重试恰有一次真实 H108，恢复原回复并清除繁忙提示，未提交消息',
  )
}

await pair(() => fixture(narrow, run, access.permit))
