// Each page (including the cycle) comes from the tested service, using its real signed cursor.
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
import { readerAccess } from './reader_fixture.mjs'
const { select, permit } = readerAccess()
const query = (r) => new URL(r.url()).searchParams
const turn = 'synthetic-turn'
async function run(page, writes, activate, requireHistory = false) {
  const legacy = mode === 'rust' && !requireHistory
  const subscriptions = []
  page.on('websocket', (s) =>
    s.on('framesent', ({ payload }) => {
      const f = JSON.parse(payload)
      if (f.type === 'transcript.subscribe' && f.scope) subscriptions.push(f)
    }),
  )
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await targets).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = (name) =>
    page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + name, { exact: true }) })
  const active = row('current')
  await active.waitFor()
  const id = await active.getAttribute('data-thread-id'),
    path = select(base, id)
  const chat = page.locator('.chat .transcript'),
    live = chat.locator('.turn-activity.activity-body-inline')
  const toggle = chat.getByRole('switch', { name: '实时执行记录' })
  const error = live.getByRole('alert'),
    earlier = button(live, '加载更早执行记录'),
    retry = button(live, '重试')
  const requests = [],
    responses = []
  page.on('request', (r) => {
    if (r.url().startsWith(base)) requests.push(r)
  })
  page.on('response', (r) => {
    if (r.url().startsWith(base)) responses.push(r)
  })
  const head = page.waitForResponse((r) => r.url().startsWith(path + '/transcript?'))
  await activate(active.locator('.thread-row'))
  const pageData = await (await head).json()
  await toggle.waitFor()
  const calls = () => requests.filter((q) => q.url().includes('/activity?'))
  async function read(control, cursor = null, destination = path) {
    const archived = destination !== path
    const prefix = destination + '/turns/' + (archived ? 'archived' : turn) + '/activity?'
    const response = page.waitForResponse((r) => r.url().startsWith(prefix))
    response.catch(() => undefined)
    const before = calls().length
    await activate(control)
    const r = await response,
      q = query(r),
      req = r.request()
    const valid =
      calls().length === before + 1 &&
      req.method() === 'GET' &&
      req.headers()['x-rc-device'] === deviceId &&
      q.get('cursor') === cursor &&
      q.get('limit') === '30' &&
      q.get('archived') === String(archived)
    return { r, valid, data: await r.json() }
  }
  async function confirmed({ r, valid }) {
    const pending = responses.slice(responses.indexOf(r) + 1).find((q) => q.url() === base + '/pending')
    if (
      !valid ||
      !r.ok() ||
      !pending?.ok() ||
      pending.request().headers()['x-rc-device'] !== deviceId ||
      requests.indexOf(pending.request()) <= requests.indexOf(r.request())
    )
      return false
    const index = await pending.json()
    return index.targetId === target.id && index.epoch === pageData.epoch
  }
  const rows = live.locator('.tool-item')
  const records = async (start) => {
    const ids = Array.from({ length: 61 - start }, (_, i) => start + i).filter((n) => n !== 30)
    await rows.nth(ids.length - 1).waitFor({ state: 'attached' })
    const names = await rows.evaluateAll((list) =>
      list.map((r) => Array.from(r.querySelectorAll('.tool-content > pre'), (p) => p.textContent)),
    )
    return (
      names.length === ids.length &&
      names.every(
        ([a, b], i) =>
          a === turn + ' record ' + String(ids[i]).padStart(2, '0') &&
          b === 'Result ' + String(ids[i]).padStart(2, '0'),
      )
    )
  }
  const failed = await read(toggle)
  await error.waitFor()
  const rejected = ({ r, valid, data }) =>
    valid &&
    (legacy
      ? r.status() === 422 && data.code === 'NOT_IMPLEMENTED'
      : r.status() === 409 && data.code === 'HTTP_409')
  check(
    'FE5.live.pagination.failure',
    rejected(failed) && (await retry.isEnabled()) && !(await earlier.count()) && !(await rows.count()),
    '首轮执行读取明确失败，只有重试入口，无更早页或虚构记录',
  )
  const first = await read(retry)
  if (legacy) {
    await error.waitFor()
    check(
      'W14-045.blocked',
      rejected(first) &&
        first.r.url() === failed.r.url() &&
        !!(await error.innerText()).trim() &&
        !(await rows.count()) &&
        !(await earlier.count()),
      'Rust 连续两次 H109 返回 422，保留错误，不进入续页',
    )
  } else {
    const a = first.data.nextCursor
    check(
      'FE5.live.pagination.head',
      (await records(31)) &&
        (await confirmed(first)) &&
        !!a &&
        first.data.items.length === 30 &&
        !(await error.count()),
      '重试成功取回当前轮首页 30 项和对应执行游标',
    )
    const stationary = await read(earlier, a)
    await error.waitFor()
    const intact =
      rejected(stationary) && (await records(31)) && (await earlier.isEnabled()) && (await retry.isEnabled())
    const next = await read(retry, a)
    const b = next.data.nextCursor
    const recovered =
      (await records(1)) && (await confirmed(next)) && !(await error.count()) && (await earlier.isEnabled())
    check(
      'W14-050',
      intact && recovered && stationary.r.url() === next.r.url() && b && a !== b,
      '原生游标原地返回导致 409，两入口保留，重试同一页成功后前插且移除错误',
    )
    const overlap = next.data.items.at(-1)
    check(
      'W14-045',
      recovered &&
        overlap.id === first.data.items[0].id &&
        overlap.text === 'Superseded note' &&
        overlap.output === 'Previous result' &&
        (await rows.count()) === 59 &&
        !(await live.getByText('Superseded note').count()),
      '前页最后一项和当前页首项同 ID 内容不同，前插旧页时保留现在的值，60 项合为 59 项',
    )
    const cycle = await read(earlier, b)
    await expectCycle(requireHistory, cycle, a, error)
    const held =
      (await confirmed(cycle)) &&
      cycle.data.nextCursor === a &&
      (await error.innerText()).includes('执行记录分页游标未推进') &&
      (await records(1)) &&
      (await earlier.isEnabled()) &&
      (await retry.isEnabled())
    const last = await read(earlier, b)
    check(
      'W14-160',
      held &&
        last.r.url() === cycle.r.url() &&
        (await records(0)) &&
        (await confirmed(last)) &&
        last.data.nextCursor === null &&
        !(await earlier.count()) &&
        !(await error.count()) &&
        !(await retry.count()),
      '游标循环后保留旧列表和两个入口，通过加载更早重读同一页，合入第 0 项，页尾移除续读与重试入口',
    )
  }
  await activate(toggle)
  await live.waitFor({ state: 'detached' })
  if (narrow) await activate(button(page, '返回会话列表'))
  const archiveCount = calls().length
  const directory = page.waitForResponse(
    (r) => r.url().startsWith(base + '/threads?') && query(r).get('archived') === 'true',
  )
  directory.catch(() => undefined)
  await sessionFilter(page, 'status').selectOption('archived')
  const archived = await directory
  if (legacy) {
    await page.getByText('alpha · 会话暂不可用', { exact: true }).waitFor()
    check(
      'W14-029.blocked',
      archived.status() === 422 &&
        (await archived.json()).code === 'NOT_IMPLEMENTED' &&
        !(await row('archived').count()) &&
        calls().length === archiveCount &&
        !(await toggle.count()),
      'Rust H080 归档目录拒绝，未生成归档行和执行页请求',
    )
  } else {
    const saved = row('archived')
    await saved.waitFor()
    const archivedId = await saved.getAttribute('data-thread-id')
    const destination = base + '/threads/' + encodeURIComponent(archivedId)
    const readPage = page.waitForResponse((r) => r.url().startsWith(destination + '/transcript?'))
    await activate(saved.locator('.thread-row'))
    const transcript = await readPage,
      data = await transcript.json()
    await chat.getByText('Archived note', { exact: true }).waitFor()
    const history = button(chat, '执行记录')
    const event = await read(history, null, destination)
    const panel = chat.locator('.turn-activity:not(.activity-body-inline)')
    await panel.getByText('Result 00', { exact: true }).waitFor()
    check(
      'W14-029',
      transcript.ok() &&
        query(transcript).get('archived') === 'true' &&
        data.threadId === archivedId &&
        data.epoch === pageData.epoch &&
        data.turns.length === 1 &&
        data.turns[0].id === 'archived' &&
        (await confirmed(event)) &&
        event.data.items[0].id === 'archived-0' &&
        (await history.getAttribute('aria-expanded')) === 'true' &&
        !(await toggle.count()) &&
        !(await live.count()) &&
        subscriptions.every((f) => f.scope.threadId === id) &&
        calls().length === archiveCount + 1,
      '归档唯一轮使用历史展开，H108 和 H109 均携归档标记，显示原记录，无实时开关、归档订阅或恢复',
    )
  }
}
export function activity() {
  return pair(() => fixture(narrow, (page, writes, activate) => run(page, writes, activate, true), permit))
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))

async function expectCycle(required, response, first, error) {
  if (required) {
    check('FE11.earlier.page', response.r.status() === 200, '真实执行记录续页返回 200')
    check(
      'FE11.earlier.cycle',
      !!first && response.data.nextCursor === first,
      '合成原生 A → B → A 分页在浏览器收到的 200 结果中也应复现同一公开游标，随后单独断言界面拒绝',
    )
  }
  await error.waitFor()
}
