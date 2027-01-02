import { once } from 'node:events'
import { createConnection } from 'node:net'
import { setTimeout as wait } from 'node:timers/promises'
import { api, narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
const channel = process.env.RC_STAGE_FIXTURE_SOCKET
const { reader, exact, dialog, rust, selectActive } = await import('./plan_fixture.mjs')
const notices = api + 'notifications'
const other = readerAccess()
let armed = false
function permit(q) {
  if (reader.permit(q) || other.permit(q)) return true
  if (!armed || rust || q.url() !== notices || q.method() !== 'PUT') return false
  const data = q.postDataJSON()
  if (Object.keys(data).join() !== 'barkKey' || data.barkKey !== 'fixture-only') return false
  armed = false
  return true
}
async function ticket() {
  const stream = createConnection(channel)
  try {
    const result = once(stream, 'data', { signal: AbortSignal.timeout(12000) })
    stream.write('completion\n')
    return (await result)[0].toString()
  } finally {
    stream.destroy()
  }
}
async function visibility(page, visible) {
  await page.evaluate((visible) => {
    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      value: visible ? 'visible' : 'hidden',
    })
    Object.defineProperty(document, 'hidden', { configurable: true, value: !visible })
    document.dispatchEvent(new Event('visibilitychange'))
  }, visible)
}
async function run(page, writes, activate) {
  const reports = []
  page.on('websocket', (stream) =>
    stream.on('framesent', ({ payload }) => {
      const m = JSON.parse(payload)
      if (m.type === 'workbench.visibility') reports.push(m.visible)
    }),
  )
  const { goal, base, raw, read, requests, deviceId, target, h088 } = await selectActive(page, activate)
  const row = (title) => page.locator('.thread-entry').filter({ has: exact(page, title) })
  const peer = await row('alpha history').getAttribute('data-thread-id')
  const selected = other.select(base, peer)
  if (narrow) {
    await activate(button(page, '返回会话列表'))
    await activate(button(page, '展开导航侧栏'))
  }
  await activate(button(page, '系统设置'))
  const panel = dialog(page, '系统设置')
  const [readStatus] = await Promise.all([
    page.waitForResponse(notices),
    activate(panel.getByRole('tab', { name: '通知', exact: true })),
  ])
  const key = panel.getByLabel('Bark 设备密钥')
  if (rust) {
    await button(panel, '重新读取').waitFor()
    check(
      'W19-490.unavailable',
      readStatus.headers()['x-rc-stub'] === 'true' &&
        !(await key.count()) &&
        !(await button(panel, '发送测试通知').count()) &&
        !writes.includes(notices),
      'Rust 返回通知占位状态，不能提供通知票据，无通道注册或发送',
    )
    return
  }
  await key.fill('fixture-only')
  armed = true
  const [saved] = await Promise.all([page.waitForResponse(notices), activate(button(panel, '启用 Bark'))])
  await button(panel, '移除 Bark').waitFor()
  await activate(button(panel, '关闭设置'))
  if (narrow) await activate(row('alpha current').locator('.thread-row'))
  await button(page, '当前会话更多操作').waitFor()
  await visibility(page, false)
  await wait(240)
  check(
    'FE8.notice.hidden',
    readStatus.ok() &&
      saved.ok() &&
      !armed &&
      writes.filter((q) => q === notices).length === 1 &&
      reports.at(-1) === false &&
      peer !== raw,
    '一次登记合成通道，工作台已报告设备后台态。所有投递仅进入测试进程内收件箱',
  )
  const code = await ticket()
  await visibility(page, true)
  await wait(900)
  await activate(button(page, '当前会话更多操作'))
  const menu = dialog(page, '会话管理')
  const common = menu.getByRole('region', { name: '常用操作', exact: true })
  const old = await read('goal', () => activate(button(common, '任务目标')))
  await exact(goal, 'original goal').waitFor()
  const lookup = page.waitForResponse(notices + '/open/*')
  const latest = page.waitForResponse((r) => r.url().startsWith(selected + '/transcript?') && r.ok())
  latest.catch(() => undefined)
  await page.evaluate(
    (ticket) =>
      navigator.serviceWorker.dispatchEvent(
        new MessageEvent('message', { data: { type: 'rc-open-notice', ticket } }),
      ),
    code,
  )
  const resolved = await lookup
  const link = await resolved.json()
  check(
    'FE8.notice.resolved',
    resolved.ok() &&
      resolved.request().headers()['x-rc-device'] === deviceId &&
      link.target === target &&
      link.thread === peer &&
      old.threadId === raw &&
      reports.at(-1) === true,
    '浏览器向真实服务核对已签发票据，工作区内同一设备只定位到另一已授权会话',
  )
  await latest
  await exact(page.locator('.chat-heading'), 'alpha history').waitFor()
  const refreshed = await read('goal', () => activate(button(goal, '刷新')))
  await exact(goal, 'refreshed original goal').waitFor()
  const details = requests.filter((q) => q.url().includes('/details?section=goal'))
  check(
    'W19-490',
    details.length === 2 &&
      details.every((q) => q.url() === h088 + 'goal') &&
      refreshed.threadId === raw &&
      refreshed.goal.goal.objective === 'refreshed original goal' &&
      (await exact(goal, 'alpha current').isVisible()) &&
      (await exact(page.locator('.chat-heading'), 'alpha history').isVisible()) &&
      !writes.some((u) => u.endsWith('/goal') || u.endsWith('/settings') || u.endsWith('/messages')),
    '同设备核实真实通知后聊天已切到新会话。手动刷新保留的目标弹窗仅重读原会话 H088，显示新目标报告，没有写会话',
  )
}
await pair(() => fixture(narrow, run, permit))
