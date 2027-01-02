// Delay two fulfilled preview GETs to prove cancellation on switching and closing.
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
import { readerAccess } from './reader_fixture.mjs'
const { select, permit } = readerAccess({ search: true })
const rust = mode === 'rust'
const parameters = (r) => new URL(r.url()).searchParams
async function run(page, writes, activate) {
  const init = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await init).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  await row.waitFor()
  const id = await row.getAttribute('data-thread-id')
  const path = select(base, id),
    history = path + '/history-search',
    item = path + '/items/'
  const requests = [],
    responses = []
  page.on('request', (req) => {
    if (req.url().startsWith(base)) requests.push(req)
  })
  page.on('response', (r) => {
    if (r.url().startsWith(base)) responses.push(r)
  })
  const count = () => requests.filter((r) => r.url() === history).length
  const original = () => requests.filter((r) => r.url().startsWith(item))
  async function receive(el, match) {
    const result = page.waitForResponse(match)
    result.catch(() => undefined)
    await activate(el)
    return result
  }
  const transcript = path + '/transcript?'
  const opening = await receive(row.locator('.thread-row'), (r) => r.url().startsWith(transcript))
  const first = await opening.json()
  const sameScope = async (r) => {
    const response = responses.slice(responses.indexOf(r) + 1).find((v) => v.url() === base + '/pending')
    if (
      !response?.ok() ||
      response.request().headers()['x-rc-device'] !== deviceId ||
      requests.indexOf(response.request()) <= requests.indexOf(r.request())
    )
      return false
    const pending = await response.json()
    return pending.targetId === target.id && pending.epoch === first.epoch
  }
  const validSearch = (r, q, cursor) => {
    const req = r.request(),
      body = req.postDataJSON()
    return (
      req.method() === 'POST' &&
      r.url() === history &&
      req.headers()['x-rc-device'] === deviceId &&
      body.archived === false &&
      body.query === q &&
      body.cursor === cursor
    )
  }
  const validItem = (r, key, offset = 0) => {
    const req = r.request(),
      q = parameters(r)
    return (
      req.method() === 'GET' &&
      r.url().startsWith(item + key + '?') &&
      req.headers()['x-rc-device'] === deviceId &&
      q.get('turnId') === 'synthetic-turn' &&
      q.get('offset') === String(offset) &&
      q.get('archived') === 'false' &&
      q.get('field') === 'text'
    )
  }
  const chat = page.locator('.chat .transcript')
  const marker = chat.getByText('alpha paired message', { exact: true })
  await marker.waitFor()
  await activate(button(page, '当前会话更多操作'))
  const actions = page.getByRole('region', { name: '全部操作', exact: true })
  await actions.locator('button.menu-action').first().waitFor()
  const expand = button(actions, '展开全部操作')
  if (await expand.isVisible()) await activate(expand)
  await activate(button(actions, '查找消息'))
  const field = page.getByLabel('查找已加载消息', { exact: true })
  await field.fill('paired')
  await page
    .getByRole('region', { name: '会话内查找', exact: true })
    .getByText('1 / 1', { exact: true })
    .waitFor()
  await activate(button(page, '搜索更早历史'))
  const dialog = page.getByRole('dialog', { name: '搜索会话历史', exact: true })
  const query = dialog.getByLabel('历史搜索词')
  const start = button(dialog, '开始搜索')
  const next = button(dialog, '继续搜索更早历史')
  const error = dialog.locator('.error')
  const title = dialog.getByRole('status')
  const cards = dialog.locator('.history-search-results article')
  const open = (i) => button(cards.nth(i), '查看原消息')
  const preview = dialog.locator('.history-search-preview')
  const text = preview.locator('pre')
  const more = button(preview, '加载更多原文')
  await query.fill(' paired ')
  const initial = await receive(start, history)
  if (rust) {
    await error.waitFor()
    check(
      'W12-028.blocked',
      initial.ok() &&
        initial.headers()['x-rc-stub'] === 'true' &&
        validSearch(initial, 'paired', null) &&
        (await error.innerText()) === '当前服务暂不支持此操作。' &&
        (await start.isEnabled()) &&
        !(await cards.count()) &&
        !(await next.count()) &&
        count() === 1 &&
        !original().length &&
        (await query.inputValue()) === ' paired ',
      'Rust H090 返回占位标志，保留搜索词和手动入口，未构造结果、续页或原文请求',
    )
    return
  }
  await cards.nth(2).waitFor()
  const page1 = await initial.json()
  const cursor = page1.nextCursor
  const coverage = async () => (await title.innerText()).replace(/\s+/g, ' ')
  check(
    'W12-024.first',
    initial.ok() &&
      validSearch(initial, 'paired', null) &&
      (await sameScope(initial)) &&
      cursor &&
      page1.scanned === 3 &&
      page1.partialCount === 1 &&
      page1.matches.length === 3 &&
      (await next.isEnabled()) &&
      (await coverage()).includes('已扫描 3 项，匹配 3 条') &&
      !(await coverage()).includes('已结束') &&
      (await coverage()).includes('1 项过长，仅匹配前 100000 字'),
    '首轮扫描数量、命中和超长项告知准确，有下一页时不显示已结束',
  )
  const failed = await receive(next, history)
  await error.waitFor()
  check(
    'W12-028',
    validSearch(failed, 'paired', cursor) &&
      failed.status() === 409 &&
      !!(await error.innerText()).trim() &&
      (await start.isEnabled()) &&
      (await next.isEnabled()) &&
      (await cards.count()) === 3 &&
      count() === 2,
    '服务拒绝原地停滞的原生搜索游标，保留旧卡片，两个搜索入口恢复，没有自动重发',
  )
  const joined = await receive(next, history)
  const page2 = await joined.json()
  await cards.nth(3).waitFor()
  check(
    'W12-023',
    joined.ok() &&
      validSearch(joined, 'paired', cursor) &&
      (await sameScope(joined)) &&
      page2.scanned === 2 &&
      page2.matches.map((v) => v.itemId).join() === 'related,older' &&
      page1.matches[1].itemId === 'related' &&
      (await cards.count()) === 4 &&
      (await cards.filter({ hasText: 'only tagged' }).count()) === 1 &&
      !(await next.count()) &&
      !(await error.count()),
    '手动按原游标续读，跨页重叠命中仅显示一次，保留首轮结果',
  )
  check(
    'W12-024.total',
    (await coverage()).includes('已扫描 5 项，匹配 4 条 · 已结束') &&
      (await coverage()).includes('1 项过长，仅匹配前 100000 字') &&
      page2.nextCursor === null,
    '终页显示累计扫描、唯一命中、超长项数量和结束状态',
  )
  const read = async (i, key) => receive(open(i), (r) => r.url().startsWith(item + key + '?'))
  const full = 'paired long ' + 'part '.repeat(6200) + 'end'
  const source = await read(0, 'passage')
  await more.waitFor()
  check(
    'W12-029',
    validItem(source, 'passage') &&
      source.ok() &&
      (await sameScope(source)) &&
      (await source.json()).nextOffset === 30000 &&
      (await text.textContent()) === full.slice(0, 30000) &&
      (await marker.count()) === 1 &&
      (await field.inputValue()) === 'paired',
    '按命中的原轮次和项目从偏移零读取独立预览，不改已有聊天和搜索词',
  )
  const tail = await receive(more, (r) => r.url().startsWith(item + 'passage?'))
  await more.waitFor({ state: 'detached' })
  check(
    'W12-030',
    validItem(tail, 'passage', 30000) &&
      tail.ok() &&
      (await sameScope(tail)) &&
      (await tail.json()).nextOffset === null &&
      (await text.textContent()) === full &&
      (await cards.count()) === 4,
    '以 30000 偏移追加第二段，原文完整且末页撤下续读入口',
  )
  const denied = await read(1, 'related')
  await error.waitFor()
  const message = await error.innerText()
  check(
    'W12-272',
    validItem(denied, 'related') &&
      denied.status() === 404 &&
      !!message.trim() &&
      (await text.textContent()) === full &&
      (await open(1).isEnabled()),
    '第二条原文 404，独立预览仍是第一条，单独显示新错误',
  )
  const success = await read(1, 'related')
  await text.filter({ hasText: 'only tagged' }).waitFor()
  check(
    'W12-273',
    success.ok() &&
      (await sameScope(success)) &&
      success.url() === denied.url() &&
      (await text.textContent()) === 'paired second, only tagged' &&
      (await error.innerText()) === message,
    '原项目重试成功，预览已更新为第二条，之前的提示仍保留',
  )
  const late = item + 'longest?'
  await page.evaluate((prefix) => {
    const original = window.fetch
    window.abortedPreviews = 0
    window.fetch = function (input, init) {
      if (new URL(input instanceof Request ? input.url : input, location.href).href.startsWith(prefix)) {
        init.signal?.addEventListener('abort', () => window.abortedPreviews++, { once: true })
      }
      return original.apply(this, arguments)
    }
  }, late)
  const gates = [0, 1].map(() => ({
    ready: Promise.withResolvers(),
    release: Promise.withResolvers(),
    done: Promise.withResolvers(),
  }))
  let issued = 0
  await page.route('**/api/v2/targets/**', async (route) => {
    const req = route.request()
    if (req.method() !== 'GET' || !req.url().startsWith(late) || issued >= gates.length)
      return route.fallback()
    const gate = gates[issued++]
    const response = await route.fetch({ maxRedirects: 0 })
    gate.ready.resolve(response)
    await gate.release.promise
    await route.fulfill({ response })
    gate.done.resolve()
  })
  for (const [i, gate] of gates.entries()) {
    await activate(open(2))
    const held = await gate.ready.promise
    if (i === 0) {
      const other = await read(3, 'older')
      await text.filter({ hasText: 'paired earlier' }).waitFor()
      check(
        'W12-031.replacement',
        validItem(other, 'older') && other.ok() && (await sameScope(other)) && original().length === 6,
        '旧原文仍在途时显式切换命中，新项从偏移零重新读取',
      )
    } else {
      await activate(button(preview, '关闭'))
      await preview.waitFor({ state: 'detached' })
    }
    await page.waitForFunction((n) => window.abortedPreviews === n, i + 1)
    gate.release.resolve()
    await gate.done.promise
    check(
      i ? 'W12-032' : 'W12-031.cancel',
      held.ok() &&
        parameters(held).get('offset') === '0' &&
        (await cards.count()) === 4 &&
        issued === i + 1 &&
        (i ? !(await preview.count()) : (await text.textContent()) === 'paired earlier'),
      i
        ? '关闭独立预览会中止在途读取，迟到成功不重开，四条匹配保留'
        : '旧请求收到中止信号，释放真实成功响应后无法覆盖新的预览',
    )
  }
  await read(0, 'passage')
  await more.waitFor()
  const unchanged = (await error.innerText()) === message
  await query.fill('only tagged')
  const fresh = await receive(start, history)
  await cards.filter({ hasText: 'only tagged' }).first().waitFor()
  check(
    'W12-275',
    unchanged &&
      fresh.ok() &&
      validSearch(fresh, 'only tagged', null) &&
      (await sameScope(fresh)) &&
      count() === 4 &&
      !(await preview.count()) &&
      !(await error.count()) &&
      (await cards.count()) === 1 &&
      (await coverage()).includes('已扫描 3 项，匹配 1 条'),
    '重新按新词从首页开始，清空旧预览、错误和累计计数，结果只含当前查询',
  )
  check(
    'FE5.search.scope',
    writes.filter((x) => x === history).length === 4 &&
      original().length === 8 &&
      (await marker.count()) === 1 &&
      (await field.inputValue()) === 'paired',
    '只发出四次本站历史查询和八次原文读取，未改动当页查找',
  )
}
await pair(() => fixture(narrow, run, permit))
