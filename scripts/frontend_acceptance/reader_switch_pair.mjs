// Delay one genuine first page across selection and one older page across a jump.
// All failures originate at the synthetic SSH peer, never in a browser route handler.
import {
  api,
  mode,
  narrow,
  password,
  origin,
  button,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { sessionFilter } from '../../frontend/tests/session-filter.mjs'

const rust = mode === 'rust'
const query = (r) => new URL(r.url()).searchParams
const basePaths = new Set()
let preferences, device
function permit(req) {
  if (req.method() !== 'PATCH' || req.headers()['x-rc-device'] !== device) return false
  const url = req.url()
  if (url === preferences) {
    const { connectionEpoch, scope, data, revision } = req.postDataJSON()
    return (
      !!connectionEpoch &&
      !!scope &&
      Number.isSafeInteger(revision) &&
      !data.manualOrder.length &&
      !data.pins.length &&
      Object.keys(data.seen).every((id) =>
        basePaths.has(preferences.replace('/preferences', '/threads/' + encodeURIComponent(id))),
      )
    )
  }
  return (
    basePaths.has(url.split('/reading?')[0]) &&
    url.includes('/reading?') &&
    !!query(req).get('epoch') &&
    !!query(req).get('scope')
  )
}
const move = async (pane, y) =>
  pane.evaluate(
    (el, { y, touch }) => {
      el.dispatchEvent(touch ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: -600 }))
      el.scrollTop = y
      el.dispatchEvent(new Event('scroll'))
    },
    { y, touch: narrow },
  )

async function run(page, writes, activate) {
  const row = (name) =>
    page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + name, { exact: true }) })
  const active = row('current'),
    saved = row('history')
  const back = button(page, '返回会话列表')
  const panel = page.locator('.chat .transcript')
  const selected = panel.getByText('Marker selected', { exact: true })
  const prior = panel.getByText('Marker prior', { exact: true })
  const old = panel.getByText('alpha paired message', { exact: true })
  const retry = button(panel, '重试读取')
  const error = panel.locator('.history-error')
  const jump = button(page, '跳到最新消息')
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  device = deviceId
  const target = (await (await targets).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  preferences = base + '/preferences'
  await saved.waitFor()
  const current = await active.getAttribute('data-thread-id')
  const history = await saved.getAttribute('data-thread-id')
  function path(id) {
    const thread = base + '/threads/' + encodeURIComponent(id)
    basePaths.add(thread)
    return thread + '/transcript?'
  }
  const a = path(current),
    b = path(history)
  const requests = [],
    replies = []
  page.on('request', (req) => {
    if (req.url().includes('/transcript?')) requests.push({ req, time: performance.now() })
  })
  page.on('response', (res) => {
    if (res.url().includes('/transcript?')) replies.push({ res, time: performance.now() })
  })
  const marker = () => ({
    hold: Promise.withResolvers(),
    release: Promise.withResolvers(),
    done: Promise.withResolvers(),
  })
  const stale = marker(),
    next = marker(),
    again = marker()
  let heads = 0,
    older = 0
  await page.route('**/api/v2/targets/**', async (route) => {
    const req = route.request()
    if (req.method() !== 'GET' || !req.url().startsWith(base)) return route.fallback()
    const gate = req.url().startsWith(a)
      ? stale
      : req.url().startsWith(b)
        ? query(req).has('cursor')
          ? ++older === 2
            ? next
            : null
          : ++heads === 3
            ? again
            : null
        : null
    if (!gate) return route.fallback()
    const reply = await route.fetch({ maxRedirects: 0 })
    gate.hold.resolve(reply)
    await gate.release.promise
    await route.fulfill({ response: reply })
    gate.done.resolve()
  })
  // Count only cancellations of the old screen's own GET, not the response's content.
  await page.evaluate((path) => {
    const fetch = window.fetch
    window.cancelledInitial = 0
    window.fetch = function (input, init) {
      if (
        new URL(input instanceof Request ? input.url : input, location.href).href.startsWith(path) &&
        init?.method === 'GET'
      ) {
        init.signal?.addEventListener('abort', () => window.cancelledInitial++, { once: true })
      }
      return fetch.apply(this, arguments)
    }
  }, a)
  await activate(active.locator('.thread-row'))
  const late = await stale.hold.promise
  const original = await late.json()
  if (narrow) await activate(back)
  const first = page.waitForResponse((r) => r.url().startsWith(b))
  await activate(saved.locator('.thread-row'))
  const failed = await first
  await page.waitForFunction(() => window.cancelledInitial === 1)
  stale.release.resolve()
  await stale.done.promise
  const failureStatus = rust ? 502 : 503
  check(
    'W12-065.cancel',
    late.ok() &&
      original.threadId === current &&
      original.targetId === target.id &&
      !!original.epoch &&
      failed.status() === failureStatus &&
      !query(failed).has('cursor') &&
      !(await old.count()) &&
      (await page.locator('.chat-header').getByText('alpha history', { exact: true }).isVisible()) &&
      requests.filter((r) => r.req.url().startsWith(a)).length === 1,
    '切换到历史行后旧首屏读取收到取消信号，迟到的真实成功响应没有改回选择或旧消息',
  )
  {
    await error.filter({ hasText: '正在恢复历史消息' }).waitFor()
    const repeat = await page.waitForResponse((r) => r.url().startsWith(b) && !query(r).has('cursor'))
    await error.filter({ hasText: '历史暂时无法读取' }).waitFor()
    const calls = requests.filter((x) => x.req.url().startsWith(b))
    check(
      'W12-098',
      repeat.status() === failureStatus &&
        calls.length === 2 &&
        calls[1].time - calls[0].time >= 1100 &&
        (await retry.isEnabled()) &&
        !(await selected.count()),
      '历史 H108 ' + failureStatus + ' 后提示恢复，约 1.2 秒自动重读一次，再次失败保留手动重试',
    )
    await activate(retry)
  }
  const loaded = await again.hold.promise
  const fresh = await loaded.json()
  const issued = replies.filter((x) => x.res.url().startsWith(b))
  check(
    'W12-106.pending',
    heads === 3 &&
      issued.length === 2 &&
      issued.every((x) => x.res.status() === failureStatus) &&
      loaded.ok() &&
      fresh.threadId === history &&
      fresh.targetId === target.id &&
      fresh.epoch === original.epoch &&
      !!fresh.nextCursor &&
      (await retry.isDisabled()),
    '手动首屏重试沿用所选会话，保持无游标，加载中禁用重复提交',
  )
  again.release.resolve()
  await again.done.promise
  await selected.waitFor()
  if (rust) {
    await panel.locator('.message').waitFor()
    await move(panel, 20)
  }
  {
    await error.filter({ hasText: '更早记录暂未加载' }).waitFor()
    check(
      'W12-106.recovered',
      (await selected.count()) === 1 &&
        !(await old.count()) &&
        !(await error.filter({ hasText: '历史暂时无法读取' }).count()) &&
        heads === 3,
      '手动首屏读取成功，首屏错误清除，更早页失败单独标记',
    )
    await error.locator('button:enabled').waitFor()
    await retry.scrollIntoViewIfNeeded()
    await selected.waitFor()
    check(
      'W12-107.failed',
      older === 1 && (await retry.isEnabled()) && (await selected.isVisible()),
      '更早记录读取失败，滚动至重试按钮未自动重复派发，保留已确认内容',
    )
    await activate(retry)
  }
  const priorResponse = await next.hold.promise
  const oldPage = await priorResponse.json()
  const previous = replies.find((x) => x.res.url().startsWith(b) && query(x.res).has('cursor'))
  check(
    'W12-107.pending',
    older === 2 &&
      previous.res.status() === failureStatus &&
      query(previous.res).get('cursor') === fresh.nextCursor &&
      query(priorResponse).get('cursor') === fresh.nextCursor &&
      priorResponse.ok() &&
      oldPage.threadId === history &&
      oldPage.epoch === original.epoch &&
      (await retry.isDisabled()),
    '重试使用发生失败的原游标及目标代次，忙时重复入口禁用',
  )
  await move(panel, 90)
  await jump.waitFor()
  const latest = page.waitForResponse((r) => r.url().startsWith(b) && !query(r).has('cursor'))
  latest.catch(() => undefined)
  await activate(jump)
  await jump.waitFor({ state: 'detached' })
  check(
    'W12-074.pending',
    heads === 3 && older === 2 && !(await jump.count()),
    '翻页时跳最新立即恢复跟随，旧响应未释放前没有并发无游标读取',
  )
  next.release.resolve()
  await next.done.promise
  const currentReply = await latest
  await prior.waitFor()
  await retry.waitFor({ state: 'detached' })
  check(
    'W12-074.result',
    currentReply.ok() &&
      heads === 4 &&
      older === 2 &&
      !query(currentReply).has('cursor') &&
      (await prior.count()) === 1 &&
      (await selected.count()) === 1 &&
      !(await old.count()),
    '翻页结束后仅执行一次排队的最新页读取，保留已合并历史',
  )
  check(
    'W12-107.recovered',
    !(await error.count()) && (await prior.count()) === 1 && older === 2,
    '按失败游标续读成功后清除更早记录提示，不重复拼接',
  )
  if (narrow) await activate(back)
  const archive = page.waitForResponse(
    (r) => r.url().startsWith(base + '/threads?') && query(r).get('archived') === 'true',
  )
  const before = requests.length
  archive.catch(() => undefined)
  await sessionFilter(page, 'status').selectOption('archived')
  const reply = await archive
  if (rust) {
    await page.getByText('alpha · 会话暂不可用', { exact: true }).waitFor()
    check(
      'W12-068.blocked',
      reply.status() === 422 &&
        (await reply.json()).code === 'NOT_IMPLEMENTED' &&
        !(await row('archived').count()) &&
        requests.length === before &&
        !(await selected.count()),
      'Rust 归档目录 422，原普通阅读区已退出，未伪造归档读取',
    )
  } else {
    const archived = row('archived')
    await archived.waitFor()
    const id = await archived.getAttribute('data-thread-id')
    const destination = path(id)
    const response = page.waitForResponse((r) => r.url().startsWith(destination))
    response.catch(() => undefined)
    await activate(archived.locator('.thread-row'))
    const flow = await response
    const data = await flow.json()
    await panel.getByText('Marker archived', { exact: true }).waitFor()
    check(
      'W12-068',
      flow.ok() &&
        query(flow).get('archived') === 'true' &&
        !query(flow).has('cursor') &&
        data.threadId === id &&
        data.epoch === original.epoch &&
        data.targetId === target.id &&
        !(await selected.count()) &&
        !(await page.getByLabel('会话消息输入', { exact: true }).count()),
      '归档行按原编号、归档标记和当前代次独立打开，未沿用普通缓存或提供消息输入',
    )
  }
  check(
    'FE5.switch.scope',
    requests.every(
      (x) =>
        x.req.method() === 'GET' &&
        x.req.headers()['x-rc-device'] === device &&
        basePaths.has(x.req.url().split('/transcript?')[0]),
    ) && writes.every((v) => v === api + 'auth/login' || v.includes('/reading?') || v === preferences),
    '单一设备只读取已出现的行，未请求恢复或消息操作',
  )
}
await pair(() => fixture(narrow, run, permit))
