// Real scoped GETs against a disposable synthetic SSH history. No terminal or command operation.
import {
  api,
  mode,
  narrow,
  password,
  origin,
  login,
  fixture,
  pair,
  check,
  button,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
const { select, permit } = readerAccess()
const query = (r) => new URL(r.url()).searchParams
const firstLabel = (turn, i) => turn + ' record ' + String(i).padStart(2, '0')
const labels = (turn, start, end) =>
  Array.from({ length: end - start }, (_, i) => firstLabel(turn, start + i))

async function run(page, writes, activate, requireHistory = false) {
  const legacy = mode === 'rust' && !requireHistory
  const directories = []
  page.on('response', (r) => {
    if (r.url().startsWith(api + 'targets/') && r.url().includes('/threads?') && r.ok()) directories.push(r)
  })
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await targets).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha history', { exact: true }) })
  await row.waitFor()
  const id = await row.getAttribute('data-thread-id')
  const snapshots = await Promise.all(
    directories.filter((r) => r.url().startsWith(base + '/threads?')).map((r) => r.json()),
  )
  const thread = snapshots.flatMap((p) => p.threads).find((t) => t.id === id)
  const path = select(base, id)
  const chat = page.locator('.chat .transcript')
  const older = button(chat, '加载更早消息')
  const history = path + '/transcript?'
  const pending = base + '/pending'
  const activity = (r) => r.url().startsWith(path + '/turns/') && r.url().includes('/activity?')
  const requests = [],
    responses = [],
    turns = []
  page.on('request', (r) => {
    if (r.url().startsWith(base)) requests.push(r)
  })
  page.on('response', (r) => {
    if (activity(r) || r.url() === pending) responses.push(r)
    if (r.url().startsWith(history)) turns.push(r)
  })
  const count = () => requests.filter(activity).length
  await activate(row.locator('.thread-row'))
  const current = chat.getByText('Message newest', { exact: true })
  await current.waitFor()
  const first = await turns[0].json()
  if (legacy) {
    for (const turn of ['middle', 'oldest']) {
      await activate(older)
      await chat.getByText('Message ' + turn, { exact: true }).waitFor()
    }
  }
  await chat.getByText('Message oldest', { exact: true }).waitFor()
  const panels = chat.locator('.turn-activity')
  const toggles = chat.getByRole('button', { name: '执行记录', exact: true })
  const middle = toggles.nth(1)
  const oldest = toggles.first()
  const all = (await Promise.all(turns.map((r) => r.json()))).reverse().flatMap((x) => x.turns)
  check(
    'FE5.activity.turns',
    first.targetId === target.id &&
      first.threadId === id &&
      first.epoch &&
      all.map((t) => t.id).join() === 'oldest,middle,newest' &&
      !count() &&
      !(await panels.count()) &&
      !(await older.count()),
    '仅按需读取同一未恢复会话的三个历史轮次，尚未加载活动页',
  )
  const fire = async (el, key) => (key ? el.press(key) : activate(el))
  const focus = (el) => el.evaluate((e) => document.activeElement === e)
  const top = (el) => el.evaluate((e) => e.getBoundingClientRect().top)
  async function position(el) {
    // Wait for the selected viewport to settle before measuring the click.
    // The first history prefetch may still be restoring the tail.
    await el.evaluate(async (e) => {
      e.scrollIntoView({ block: 'center' })
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
    })
    await el.scrollIntoViewIfNeeded()
    return top(el)
  }
  function valid(r, turn, cursor) {
    const req = r.request(),
      q = query(r)
    return (
      req.method() === 'GET' &&
      req.headers()['x-rc-device'] === deviceId &&
      r.url().startsWith(path + '/turns/' + turn + '/activity?') &&
      q.get('limit') === '30' &&
      q.get('archived') === 'false' &&
      q.get('cursor') === cursor
    )
  }
  async function get(act, turn, cursor = null) {
    const n = count()
    const response = page.waitForResponse(activity)
    response.catch(() => undefined)
    await act()
    const r = await response
    const data = await r.json()
    const ok = valid(r, turn, cursor) && count() === n + 1
    return { r, data, ok }
  }
  async function confirmed(r) {
    const response = responses.slice(responses.indexOf(r) + 1).find((s) => s.url() === pending)
    if (
      !response?.ok() ||
      response.request().headers()['x-rc-device'] !== deviceId ||
      requests.indexOf(response.request()) <= requests.indexOf(r.request())
    )
      return false
    const index = await response.json()
    return index.targetId === target.id && index.epoch === first.epoch
  }
  const indicator = (panel) => panel.getByRole('alert')
  const tools = (panel) => panel.locator('.tool-item')
  const text = async (panel) =>
    tools(panel).evaluateAll((nodes) =>
      nodes.map((n) => n.querySelector('.tool-preview,.tool-content pre')?.textContent),
    )
  async function pageData(panel, result, turn, start, end, last, suffix) {
    const { r, data, ok } = result
    const list = labels(turn, start, end)
    await tools(panel)
      .nth(last - start - 1)
      .waitFor({ state: 'attached' })
    const verified =
      ok &&
      r.ok() &&
      data.items.length === list.length &&
      data.items.every(
        (x, i) => x.type === 'commandExecution' && x.text === list[i] && x.id === turn + '-' + (start + i),
      ) &&
      (start === 0 ? data.nextCursor === null : !!data.nextCursor) &&
      (await confirmed(r))
    check(
      'W14-037.' + suffix,
      verified,
      'H109 ' +
        turn +
        ' 第 ' +
        start +
        ' 至 ' +
        (end - 1) +
        ' 项按原轮次、游标和请求上限核验，H070 连接代次一致',
    )
    return (
      (await text(panel)).join() === labels(turn, start, last).join() && !(await indicator(panel).count())
    )
  }
  const retry = (panel) => button(panel, '重试')
  const earlier = (panel) => button(panel, '加载更早执行记录')
  async function pagination(panel, head, turn) {
    const detail = turn === 'newest'
    await indicator(panel).waitFor()
    const failure = ({ ok, r, data }) =>
      ok && (legacy ? r.status() === 422 && data.code === 'NOT_IMPLEMENTED' : r.status() === 409)
    check(
      detail ? 'W14-036.failed' : legacy ? 'W14-035.blocked' : 'W14-035.failed',
      failure(head) &&
        !(await tools(panel).count()) &&
        (await retry(panel).isEnabled()) &&
        !(await earlier(panel).count()),
      legacy
        ? 'Rust 历史执行页拒绝，显示错误和重试入口，没有伪造记录'
        : (detail ? '详情摘要' : '历史面板') + '首读收到其他轮次的原生项，服务拒绝后显示错误，保留重试',
    )
    let current = await get(() => activate(retry(panel)), turn)
    if (legacy) {
      await indicator(panel).waitFor()
      check(
        'W14-043.blocked',
        failure(current) &&
          current.r.url() === head.r.url() &&
          (await retry(panel).isEnabled()) &&
          !(await tools(panel).count()),
        'Rust 重试同一无游标 H109 请求仍拒绝，保持手动入口和空列表',
      )
      return
    }
    check(
      detail ? 'W14-044' : 'W14-043',
      (await pageData(panel, current, turn, 31, 61, 61, turn + '.head')) &&
        current.r.url() === head.r.url() &&
        (await earlier(panel).isEnabled()),
      (detail ? '详情摘要' : '历史面板') + '重新读取同一轮次首页，清除错误并显示首批 30 项',
    )
    const firstCursor = current.data.nextCursor
    for (const start of [1, 0]) {
      const cursor = current.data.nextCursor
      const fail = await get(() => activate(earlier(panel)), turn, cursor)
      await expectCycle(requireHistory && !start, fail, firstCursor, indicator(panel))
      const before = start ? 31 : 1
      const held = start
        ? failure(fail)
        : fail.ok &&
          fail.r.ok() &&
          fail.data.nextCursor === firstCursor &&
          (await confirmed(fail.r)) &&
          (await indicator(panel).innerText()).includes('执行记录分页游标未推进')
      const saved =
        held &&
        (await earlier(panel).isEnabled()) &&
        (await retry(panel).isEnabled()) &&
        (await text(panel)).join() === labels(turn, before, 61).join()
      check(
        (start ? 'W14-048.server.' : 'W14-049.') + turn,
        saved && query(fail.r).get('cursor') === cursor,
        start
          ? '原生游标原地返回，服务拒绝续页，已有项目不变并保留两种恢复入口'
          : '服务返回前一已访问游标，浏览器拒绝循环页并保留当前列表和两种恢复入口',
      )
      current = await get(() => activate(start ? retry(panel) : earlier(panel)), turn, cursor)
      const success = await pageData(panel, current, turn, start, before, 61, turn + '.' + start)
      check(
        start ? (detail ? 'W14-052' : 'W14-051') : detail ? 'W14-162' : 'W14-161',
        saved && success && fail.r.url() === current.r.url() && !!(await earlier(panel).count()) === !!start,
        (detail ? '详情摘要' : '历史面板') +
          '续页失败后并列两入口，保留原列表，' +
          (start ? '重试' : '加载更早') +
          '按原游标恢复并前插',
      )
      check(
        (detail ? 'W14-047.' : 'W14-046.') + start,
        success &&
          !!cursor &&
          query(current.r).get('cursor') === cursor &&
          !!current.data.nextCursor === !!start,
        '已读记录按自然顺序无重叠地前插至第 ' + start + ' 项，轮次和游标一致',
      )
    }
  }
  if (!legacy)
    await page.waitForFunction(() => {
      const el = document.querySelector('.chat .transcript.follow-latest')
      return el && Math.abs(el.scrollHeight - el.scrollTop - el.clientHeight) <= 3
    })
  const at = await position(middle)
  const head = await get(() => activate(middle), 'middle')
  await indicator(panels).waitFor()
  check(
    narrow ? 'W14-022' : 'W14-021',
    head.ok &&
      (await middle.getAttribute('aria-expanded')) === 'true' &&
      (await panels.count()) === 1 &&
      Math.abs((await top(middle)) - at) <= 3 &&
      (await focus(middle)),
    '首次显式展开中间轮次后请求对应执行页，保留按钮锚点和焦点',
  )
  await pagination(panels, head, 'middle')
  async function collapse(el, key, ident) {
    const n = count()
    const at = await position(el)
    await fire(el, key)
    await panels.waitFor({ state: 'detached' })
    check(
      ident,
      (await el.getAttribute('aria-expanded')) === 'false' &&
        (await focus(el)) &&
        Math.abs((await top(el)) - at) <= 3 &&
        count() === n,
      (key || '点按') + '收起已加载的历史记录，卸载面板、保持位置并恢复焦点',
    )
  }
  await collapse(middle, null, narrow ? 'W14-026' : 'W14-025')
  async function open(el, key, turn, ident, serial) {
    const at = await position(el)
    const got = await get(() => fire(el, key), turn)
    if (legacy) await indicator(panels).waitFor()
    const result = legacy
      ? got.r.status() === 422 &&
        got.data.code === 'NOT_IMPLEMENTED' &&
        !(await tools(panels).count()) &&
        (await retry(panels).isEnabled())
      : await pageData(
          panels,
          got,
          turn,
          turn === 'oldest' ? 0 : 31,
          turn === 'oldest' ? 1 : 61,
          turn === 'oldest' ? 1 : 61,
          serial,
        )
    check(
      ident,
      got.ok &&
        result &&
        (await panels.count()) === 1 &&
        (await el.getAttribute('aria-expanded')) === 'true' &&
        (await focus(el)) &&
        Math.abs((await top(el)) - at) <= 3,
      (key || '点按') +
        '只展开所选轮次，保持开关纵坐标和焦点，' +
        (legacy ? 'H109 422 后可重试' : '核对首次执行页'),
    )
  }
  await open(oldest, 'Enter', 'oldest', 'W14-023', 'keyboard')
  if (!legacy) {
    check(
      'W14-035.loaded',
      (await tools(panels).count()) === 1 &&
        (await text(panels)).join() === firstLabel('oldest', 0) &&
        !(await earlier(panels).count()),
      '新挂载的更早轮次首次即返回一项，无后续游标或其他轮次项目',
    )
  }
  await collapse(oldest, 'Enter', 'W14-027')
  await open(oldest, 'Space', 'oldest', 'W14-024', 'space')
  await collapse(oldest, 'Space', 'W14-028')
  await open(middle, null, 'middle', 'W14-031', 'anchor')
  check(
    'W14-031.follow',
    (await focus(middle)) && (await chat.evaluate((e) => !e.classList.contains('follow-latest'))),
    '展开历史活动后停止跟随最新，焦点保留在本轮开关',
  )
  await open(oldest, null, 'oldest', 'W14-030', 'switch')
  check(
    'W14-030.exclusive',
    (await middle.getAttribute('aria-expanded')) === 'false' &&
      (await oldest.getAttribute('aria-expanded')) === 'true' &&
      (await panels.count()) === 1 &&
      !(await panels.getByText(/middle record/).count()),
    '切换到更早轮次时关闭先前面板，不显示先前项目',
  )
  await collapse(oldest, null, 'FE5.activity.closed')
  await activate(button(page, '当前会话更多操作'))
  const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
  const actions = menu.getByRole('region', { name: '全部操作', exact: true })
  await actions.locator('button.menu-action').first().waitFor()
  const expand = button(actions, '展开全部操作')
  if (await expand.isVisible()) await activate(expand)
  const details = page.getByRole('dialog', { name: '会话详情', exact: true })
  const before = count()
  await activate(button(actions, '会话详情'))
  await details.getByText('恢复会话后可读取实时任务与子会话信息。', { exact: true }).waitFor()
  await activate(button(details, '概览'))
  const date = await page.evaluate((ts) => new Date(ts * 1000).toLocaleString(), thread.updatedAt)
  const visible = async (s) => details.getByText(s, { exact: true }).isVisible()
  check(
    'W12-051',
    (await visible('会话：' + id)) &&
      (await visible('来源：' + thread.source + ' · ' + thread.status)) &&
      (await visible('最后活动：' + date)) &&
      (await visible('分叉功能：等待官方真实隔离验收，当前不可用。')) &&
      count() === before,
    '只读概览逐项核对目录原始会话号、来源、状态、本地时间与分叉不可用提示',
  )
  await activate(button(details, '模型/使用量'))
  check(
    'W12-052',
    (await visible('后续模型：' + (thread.model ?? '未知'))) &&
      (await visible('当前轮次重路由：' + (thread.actualModel ?? '未知'))) &&
      (await visible('上下文估计剩余：' + (thread.contextRemainingPercent ?? '未知') + '%')) &&
      (await visible('手动上下文压缩：等待官方真实隔离验收，当前不可用。')) &&
      count() === before,
    '只读用量保持目录中已知字段，未知的模型和上下文不推算，手动压缩明确不可用',
  )
  const tab = button(details, '执行摘要')
  const panel = details.locator('.turn-activity'),
    choice = details.locator('.thread-extra select')
  if (legacy) {
    await activate(tab)
    await details.getByText('当前加载范围没有执行记录。', { exact: true }).waitFor()
    check(
      'W12-053.blocked',
      all.every((t) => !t.hasActivity) &&
        (await tab.getAttribute('aria-pressed')) === 'true' &&
        !(await choice.count()) &&
        !(await panel.count()) &&
        count() === before,
      'Rust 轮次没有活动标记，摘要说明当前范围没有记录，没有凭空请求 H109',
    )
  } else {
    const first = await get(() => activate(tab), 'newest')
    check(
      'W12-053',
      first.ok &&
        (await tab.getAttribute('aria-pressed')) === 'true' &&
        (await choice.inputValue()) === 'newest' &&
        (await visible('仅已加载轮次，执行记录不代表当前宿主文件内容。')) &&
        all.every((t) => t.hasActivity),
      '只读详情优先选中最近可见活动轮次，摘要明确只代表已加载记录',
    )
    await pagination(panel, first, 'newest')
    const before = await chat.evaluate((e) => e.scrollTop)
    const options = choice.locator('option')
    check(
      'W12-054.order',
      (await options.allTextContents()).map((s) => s.trim()).join() === '最新一轮,向前第 1 轮,向前第 2 轮' &&
        (await options.evaluateAll((nodes) => nodes.map((n) => n.value))).join() === 'newest,middle,oldest',
      '可切换的三轮使用实际有记录的已加载编号，最近轮在前',
    )
    for (const turn of ['oldest', 'newest']) {
      const newest = turn === 'newest'
      const got = await get(() => choice.selectOption(turn), turn)
      const valid = await pageData(
        panel,
        got,
        turn,
        newest ? 31 : 0,
        newest ? 61 : 1,
        newest ? 61 : 1,
        turn + '.choice',
      )
      if (!newest) {
        check(
          'W12-054.changed',
          valid && (await choice.inputValue()) === turn && !(await panel.getByText(/newest record/).count()),
          '从最新轮摘要切到更早轮次后重新挂载，上一摘要内容撤下',
        )
        check(
          'W14-036.loaded',
          got.ok &&
            got.r.ok() &&
            query(got.r).get('cursor') === null &&
            (await tools(panel).count()) === 1 &&
            !(await earlier(panel).count()),
          '摘要新一轮挂载只取本轮无游标执行页，显示唯一一项',
        )
      }
      check(
        newest ? 'W12-055' : 'W12-056',
        valid &&
          (await choice.inputValue()) === turn &&
          Math.abs((await chat.evaluate((e) => e.scrollTop)) - before) <= 3,
        '切至' + (newest ? '最新' : '向前第 2') + '轮，仅从该轮首张执行页读取，保持原聊天滚动位置',
      )
    }
  }
  await activate(button(details, '关闭会话详情'))
  await details.waitFor({ state: 'detached' })
  check(
    'FE5.activity.scope',
    !requests.some((r) => r.url().startsWith(path + '/items/') || r.url().startsWith(path + '/details')) &&
      writes.every(
        (url) =>
          url === api + 'auth/login' || url === base + '/preferences' || url.startsWith(path + '/reading?'),
      ),
    '没有历史唤醒或命令写入，没有读取原文，未接入会话不读取实时目标和子会话详情',
  )
}
export function activity() {
  return pair(() => fixture(narrow, (page, writes, activate) => run(page, writes, activate, true), permit))
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))

async function expectCycle(required, response, first, error) {
  if (required) {
    check('FE11.history.page', response.r.status() === 200, '真实执行记录续页返回 200')
    check(
      'FE11.history.cycle',
      !!first && response.data.nextCursor === first,
      '合成原生 A → B → A 分页在浏览器收到的 200 结果中也应复现同一公开游标，随后单独断言界面拒绝',
    )
  }
  await error.waitFor()
}
