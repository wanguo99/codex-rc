// One index-only native title match, independent title and directory cursors and
// a real query against the synthetic account's saved and archived threads.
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
  recordFailureCounts,
} from './registry_fixture.mjs'
import { sessionFilter } from '../../frontend/tests/session-filter.mjs'
import { isDeepStrictEqual as same } from 'node:util'

const targets = api + 'targets'
const fields = (r) => new URL(r.url()).searchParams
const ids = new Set()
const term = 'quartz frost'
let base, device
function permit(req) {
  if (req.method() !== 'POST' || !base || req.headers()['x-rc-device'] !== device || !ids.has(req.url()))
    return false
  const body = req.postDataJSON()
  return (
    body.query === term &&
    body.keywords === true &&
    typeof body.archived === 'boolean' &&
    (body.cursor === null || typeof body.cursor === 'string')
  )
}
async function run(page, writes, activate, requireCurrent = false) {
  const rust = mode === 'rust' && !requireCurrent
  const row = (name) =>
    page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + name, { exact: true }) })
  const input = page.getByRole('textbox', { name: '搜索会话', exact: true })
  const toggle = button(page, '搜索会话')
  const clear = page.getByTitle('清空搜索', { exact: true })
  const more = page.getByRole('button', { name: /加载更多会话.*alpha/ })
  const filter = sessionFilter(page, 'status')
  const match = (text) => page.getByText(text, { exact: true })
  const history = page.locator('.thread-list .thread-entry')
  const displayed = () => history.locator('.session-title-text').allTextContents()
  const released = Promise.withResolvers()
  const readyToLoad = Promise.withResolvers()
  await page.route(/\/api\/v2\/targets\/[^/]+\/active-threads$/, async (route) => {
    readyToLoad.resolve()
    await released.promise
    await route.fallback()
  })
  const issuedPages = []
  page.on('response', (res) => {
    if (res.ok() && res.url().includes('/threads?')) issuedPages.push(res)
  })
  const init = page.waitForResponse(targets)
  const first = page.waitForResponse((r) => r.url().includes('/threads?'))
  const loaded = page.waitForResponse((r) => r.url().endsWith('/active-threads'))
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  device = deviceId
  const target = (await (await init).json()).items[0]
  base = targets + '/' + encodeURIComponent(target.id)
  const list = base + '/threads?'
  const active = base + '/active-threads',
    queue = base + '/pending'
  await readyToLoad.promise
  const loading = match('正在加载会话…')
  try {
    await loading.waitFor()
    check(
      'W08-002.wait',
      target.manageable &&
        target.connectionState === 'online' &&
        !(await history.count()) &&
        writes.length === 1,
      '真实目标列表已到、首个活跃目录仍在等待时显示全局加载提示，未提前展示旧目录',
    )
  } finally {
    released.resolve()
  }
  const snapshot = await (await first).json()
  const live = await (await loaded).json()
  const epoch = live.epoch
  await row('history').waitFor()
  const saved = await row('history').getAttribute('data-thread-id')
  const current = await row('current').getAttribute('data-thread-id')
  const endpoint = (id) => base + '/threads/' + encodeURIComponent(id) + '/history-search'
  ids.add(endpoint(saved))
  ids.add(endpoint(current))
  await more.waitFor()
  check(
    'FE4.search.initial',
    target.manageable &&
      target.connectionState === 'online' &&
      snapshot.targetId === target.id &&
      snapshot.epoch === epoch &&
      !!epoch &&
      live.loadedIds.includes(current) &&
      !live.loadedIds.includes(saved) &&
      !!snapshot.nextCursor &&
      writes.length === 1,
    '已授权目标的普通目录含一个已加载、一条历史及首个目录游标',
  )
  // Let the initial WSS snapshot and any coincident catalogue refresh settle before typing.
  await page.waitForLoadState('networkidle')
  await row('history').waitFor()
  check(
    'W08-002.ready',
    !(await loading.count()) && (await row('current').isVisible()) && (await row('history').isVisible()),
    '同一合成目标首屏读取完成后撤下全局等待，显示当前和历史会话',
  )
  const observations = []
  const outgoing = []
  page.on('request', (req) => outgoing.push(req))
  page.on('response', (res) => observations.push(res))
  const ready = () =>
    page.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
    )
  async function lookup(change, needle, archive = false) {
    const start = observations.length,
      dispatched = outgoing.length
    const firstPage = page.waitForResponse(
      (r) =>
        r.url().startsWith(list) &&
        !fields(r).has('cursor') &&
        fields(r).get('archived') === String(archive) &&
        fields(r).get('search') === '',
    )
    const details = page.waitForResponse(targets),
      pending = page.waitForResponse(queue)
    const index = needle
      ? page.waitForResponse((r) => r.url().startsWith(list) && fields(r).get('search') === needle)
      : null
    const projection = needle || archive ? null : page.waitForResponse(active)
    await change()
    const peers = await (await details).json()
    const waiting = await (await pending).json()
    const reply = await firstPage
    const title = index ? await index : null
    const work = projection ? await (await projection).json() : null
    const count = outgoing.slice(dispatched).filter((r) => r.url() === active).length
    const blocked = archive && rust
    if (blocked) await match('alpha · 会话暂不可用').waitFor()
    else if (!archive) await more.waitFor()
    else if (needle) await button(page, '搜索历史消息').waitFor()
    else await row('archived').waitFor()
    await ready()
    const pages = [reply, ...(title ? [title] : [])]
    for (const r of pages) {
      const q = fields(r)
      const data = await r.json()
      if (
        q.get('limit') !== '30' ||
        q.get('archived') !== String(archive) ||
        q.has('cursor') ||
        r.request().method() !== 'GET' ||
        (await r.request().headerValue('x-rc-device')) !== device
      )
        throw Error()
      if (blocked) {
        if (r.status() !== 422 || data.code !== 'NOT_IMPLEMENTED' || data.phase !== 'before_dispatch')
          throw Error()
      } else if (!r.ok() || data.targetId !== target.id || data.epoch !== epoch) throw Error()
    }
    return {
      index: title ? await title.json() : null,
      main: await reply.json(),
      ok:
        peers.items.some((t) => t.id === target.id && t.connectionState === 'online') &&
        waiting.epoch === epoch &&
        waiting.targetId === target.id &&
        waiting.complete &&
        (!projection ? !count : count >= 1 && work.epoch === epoch && work.loadedIds.includes(current)) &&
        !observations.slice(start).some((r) => r.url().startsWith(list) && fields(r).has('cursor')),
    }
  }
  async function open() {
    if (!narrow && !(await input.isVisible())) await activate(toggle)
    await input.waitFor()
  }
  async function search(text, enter = false, archive = false) {
    await open()
    const longest = text
      .trim()
      .split(/\s+/)
      .sort((a, b) => b.length - a.length)[0]
    return lookup(
      async () => {
        await input.fill(text)
        if (enter) await input.press('Enter')
      },
      longest,
      archive,
    )
  }
  async function next(indexed, main) {
    const start = outgoing.length
    const urls = [...(indexed ? [['indexed', indexed]] : []), ['', main]]
    // The initial WSS snapshot can include a newer opaque cursor for the same page.
    const issued = issuedPages.filter(
      (r) =>
        r.url().startsWith(list) && fields(r).get('archived') === 'false' && fields(r).get('limit') === '30',
    )
    const reads = urls.map(([query]) =>
      page.waitForResponse(
        (r) => r.url().startsWith(list) && !!fields(r).get('cursor') && fields(r).get('search') === query,
      ),
    )
    await activate(more)
    const replies = await Promise.all(reads)
    const data = await Promise.all(replies.map((r) => r.json()))
    for (const [i, r] of replies.entries()) {
      const [query, cursor] = urls[i]
      const sent = fields(r).get('cursor')
      if (cursor === sent) continue
      if (query || indexed || cursor !== snapshot.nextCursor) throw Error()
      const options = await Promise.all(
        issued.filter((p) => !fields(p).get('cursor') && !fields(p).get('search')).map((p) => p.json()),
      )
      if (!options.some((p) => p.epoch === epoch && p.targetId === target.id && p.nextCursor === sent))
        throw Error()
    }
    await page.locator('.reader-row[aria-busy="true"]').waitFor({ state: 'detached' })
    await ready()
    if (
      !replies.every(
        (r, i) =>
          r.ok() &&
          fields(r).get('archived') === 'false' &&
          fields(r).get('limit') === '30' &&
          data[i].targetId === target.id &&
          data[i].epoch === epoch,
      )
    )
      throw Error()
    const dispatched = outgoing.slice(start).filter((r) => r.url().startsWith(list))
    return {
      title: indexed ? data[0] : null,
      main: data.at(-1),
      count: dispatched.length,
      cursorReads: dispatched.filter((r) => fields(r).get('cursor')).length,
      initialCursorReads: dispatched.filter((r) => fields(r).get('cursor') === main).length,
    }
  }
  const raw = await next(null, snapshot.nextCursor)
  await row('later').waitFor()
  const repeatedBoundary = raw.main.threads.some((x) => x.id === saved)
  const historyRows = await row('history').count()
  const currentRows = await row('current').count()
  const laterRows = await row('later').count()
  const canContinue = await more.isVisible()
  const merged =
    raw.count === 1 &&
    repeatedBoundary &&
    !!raw.main.nextCursor &&
    historyRows === 1 &&
    currentRows === 1 &&
    laterRows === 1 &&
    canContinue
  if (!merged) {
    // Keep the one-request assertion even if a background refresh coincides
    // with the click. Store only counts, never opaque cursors or thread IDs.
    recordFailureCounts({
      firstPageReads: raw.count - raw.cursorReads,
      cursorReads: raw.cursorReads,
      initialCursorReads: raw.initialCursorReads,
      repeatedBoundary: Number(repeatedBoundary),
      nextCursorPresent: Number(!!raw.main.nextCursor),
      historyRows,
      currentRows,
      laterRows,
      canContinue: Number(canContinue),
    })
  }
  check('W08-063', merged, '普通目录新页重复历史边界，原行与活跃行维持唯一，增加后续行并推进游标')
  await open()
  await page.evaluate(() => {
    const search = document.querySelector('input[aria-label="搜索会话"]')
    window.times = { start: 0, empty: 0, enter: 0 }
    search.addEventListener('input', () => (window.times = { start: performance.now(), empty: 0, enter: 0 }))
    search.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') window.times.enter = performance.now()
    })
    new MutationObserver(() => {
      if (!times.empty && !document.querySelector('.thread-entry') && times.start)
        times.empty = performance.now()
    }).observe(document.querySelector('.thread-list'), { childList: true, subtree: true })
  })
  const firstHit = await search(' '.repeat(152) + 'indexed ')
  const timing = await page.evaluate(() => window.times)
  await row('alias').waitFor()
  const elapsed = timing.empty - timing.start
  check(
    narrow ? 'W09-020' : 'W09-019',
    firstHit.ok &&
      (await input.getAttribute('maxlength')) === '160' &&
      elapsed >= 240 &&
      elapsed < 1200 &&
      same(await displayed(), ['alpha alias']) &&
      !!firstHit.index.nextCursor &&
      !!firstHit.main.nextCursor,
    '输入含首尾空格的搜索词，约 300 毫秒后清除旧行，按当前代次核对目标及待办并并读标题索引和目录',
  )
  const issued = outgoing.filter((r) => r.url().startsWith(list)).length
  await input.fill('  indexed ')
  await input.press('Enter')
  // Cover the debounce window in which a duplicate request would have been scheduled.
  await page.waitForTimeout(700)
  check(
    (narrow ? 'W09-020' : 'W09-019') + '.unchanged',
    outgoing.filter((r) => r.url().startsWith(list)).length === issued && (await row('alias').count()) === 1,
    '仅更改首尾空白后回车，不再调度已经提交的索引及目录查询',
  )
  const alias = await row('alias').getAttribute('data-thread-id')
  check(
    'W08-012',
    firstHit.ok &&
      firstHit.index.threads.some((x) => x.id === alias) &&
      !firstHit.main.threads.some((x) => x.id === alias) &&
      !(await row('current').count()),
    '搜索时没有普通活跃投影，首屏仅含原生标题索引补充的单词命中',
  )
  const second = await next(firstHit.index.nextCursor, firstHit.main.nextCursor)
  await row('indexed').waitFor()
  check(
    'W09-033.both',
    second.count === 2 &&
      !second.title.nextCursor &&
      !!second.main.nextCursor &&
      (await row('alias').count()) === 1 &&
      (await row('indexed').count()) === 1,
    '两个独立游标分别续查，一条标题通道已到末页，保留已显示命中',
  )
  const third = await next(null, second.main.nextCursor)
  await more.waitFor({ state: 'detached' })
  check(
    'W09-033.remaining',
    third.count === 1 && !third.main.nextCursor && (await history.count()) === 2,
    '只有普通目录尚有下一页时不再请求标题索引，最后续页入口消失',
  )
  const combined = await search(' alpha history ', true)
  const keyboard = await page.evaluate(() => window.times)
  await row('history').waitFor()
  check(
    narrow ? 'W09-022' : 'W09-021',
    combined.ok &&
      keyboard.enter >= keyboard.start &&
      keyboard.empty >= keyboard.enter &&
      keyboard.empty - keyboard.enter < 220 &&
      same(await displayed(), ['alpha history']),
    '回车立即提交，未等待输入防抖，旧目录撤下，按当前范围重查',
  )
  check(
    'W09-032',
    combined.index.threads.some((r) => r.id === alias) &&
      combined.index.threads.some((r) => r.id === saved) &&
      !(await row('alias').count()) &&
      (await row('history').count()) === 1,
    '多词用最长词 history 查索引，两个命中仅保留字段满足全部词的一行',
  )
  check(
    'W08-036',
    combined.ok && !!combined.main.nextCursor && (await more.isVisible()) && !(await row('indexed').count()),
    '先前双流已达第三页，搜索变更后从两个首页重读，不恢复上次页深',
  )
  const cleared = await lookup(() => activate(clear), '')
  check(
    narrow ? 'W09-024' : 'W09-023',
    cleared.ok &&
      !(await input.inputValue()) &&
      (await input.isVisible()) &&
      (await filter.inputValue()) === 'all' &&
      (await row('history').isVisible()) &&
      (await row('current').isVisible()),
    '点击清空，恢复普通活跃页和历史页，不改变筛选类型',
  )
  const close = async (which) => {
    await search('history', true)
    const result = await lookup(
      () =>
        which === 'escape' ? input.press('Escape') : activate(narrow ? clear : button(page, '关闭会话搜索')),
      '',
    )
    const restored = narrow
      ? (await input.isVisible()) && !(await input.inputValue())
      : !(await input.count()) && (await toggle.evaluate((n) => n === document.activeElement))
    check(
      which === 'escape' ? (narrow ? 'W09-026' : 'W09-025') : narrow ? 'W09-148' : 'W09-018',
      result.ok && restored && (await row('history').isVisible()) && (await row('current').isVisible()),
      (which === 'escape' ? 'Escape' : narrow ? '触摸清空按钮' : '点击关闭搜索') +
        (narrow ? '清空并保留常驻栏' : '收起输入栏并恢复入口焦点') +
        '，按普通范围重读',
    )
  }
  await close('escape')
  await close('button')
  async function messages(archive, id) {
    const query = await search(term, true, archive)
    const start = observations.length
    const before = writes.length
    const find = button(page, '搜索历史消息')
    const next = button(page, '继续搜索')
    const count = archive ? 1 : 2
    const status = match('已查 ' + count + ' 个会话 · 部分内容未能检查')
    const initial = archive ? (narrow ? 'W09-141' : 'W09-140') : narrow ? 'W09-035' : 'W09-034'
    if (!query.ok || (await history.count())) throw Error()
    await activate(find)
    await status.waitFor()
    const responses = observations.slice(start)
    const scans = responses.filter((r) => ids.has(r.url()))
    const expected = [endpoint(id), ...(archive ? [] : [endpoint(current)])]
    const byId = scans.find((r) => r.url() === endpoint(id))
    const body = await byId.json()
    const requests = scans.every((r) => {
      const payload = r.request().postDataJSON()
      return (
        payload.archived === archive && payload.cursor === null && payload.query === term && payload.keywords
      )
    })
    if (
      !requests ||
      !same(scans.map((r) => r.url()).sort(), expected.sort()) ||
      writes.length !== before + count
    )
      throw Error()
    if (rust) {
      check(
        initial + '.blocked',
        scans.every((r) => r.ok() && r.headers()['x-rc-stub'] === 'true') &&
          body.limitReached &&
          !body.nextCursor &&
          !responses.some((r) => r.url() === queue) &&
          !(await history.count()) &&
          !(await next.count()),
        '普通目录手动查询两行，Rust H090 占位，两行均无虚假摘要或续查游标',
      )
      if (narrow)
        check(
          'W09-040',
          scans.length === 2 &&
            (await status.isVisible()) &&
            !(await history.count()) &&
            !(await next.count()),
          '第一条返回占位拒绝后继续第二条，显示部分未能检查，未把拒绝视为全文已查',
        )
      return
    }
    const indexes = responses.filter((r) => r.url() === queue)
    for (const r of scans) {
      const verified = responses
        .slice(responses.indexOf(r) + 1)
        .find((v) => v.url() === queue || ids.has(v.url()))
      if (!verified || verified.url() !== queue || !verified.ok()) throw Error()
      const pending = await verified.json()
      if (!pending.complete || pending.targetId !== target.id || pending.epoch !== epoch) throw Error()
    }
    check(
      initial,
      scans.every((r) => r.ok() && !r.headers()['x-rc-stub']) &&
        indexes.length >= count &&
        !!body.nextCursor &&
        !body.matches.length &&
        body.partialCount === 1 &&
        (await next.isVisible()) &&
        (archive
          ? !(await history.count())
          : (await row('current').locator('.thread-preview').innerText()) === '消息：quartz frost current'),
      (archive ? '归档' : '普通') +
        '手动检索只读当前目录候选，保留完整词组和原始编号，每次 H090 后复核 H070，再展示匹配摘要或续查入口',
    )
    if (!archive && narrow)
      check(
        'W09-041',
        body.partialCount === 1 &&
          (await status.isVisible()) &&
          !(await row('history').count()) &&
          (await row('current').isVisible()),
        '长条目截断后显示部分检查，保留另一行已核验的命中',
      )
    const offset = observations.length
    const follow = page.waitForResponse(endpoint(id))
    await activate(next)
    const response = await follow
    const result = await response.json()
    const payload = response.request().postDataJSON()
    await next.waitFor({ state: 'detached' })
    const found = row(archive ? 'archived' : 'history')
    await found.waitFor()
    const moreReplies = observations.slice(offset)
    const index = moreReplies.slice(moreReplies.indexOf(response) + 1).find((r) => r.url() === queue)
    const pending = await index.json()
    check(
      archive ? (narrow ? 'W09-143' : 'W09-142') : narrow ? 'W09-037' : 'W09-036',
      response.ok() &&
        payload.cursor === body.nextCursor &&
        payload.archived === archive &&
        payload.query === term &&
        payload.keywords &&
        result.matches[0].excerpt === 'quartz frost second' &&
        pending.targetId === target.id &&
        pending.epoch === epoch &&
        (await found.locator('.thread-preview').innerText()) === '消息：quartz frost second' &&
        writes.length === before + count + 1 &&
        (await status.isVisible()),
      '继续检索只读取缺摘要的原编号，沿用该行游标、完整词组及归档位，复核待办代次后展示首条摘要，保留早先截断提示',
    )
  }
  await messages(false, saved)
  await lookup(() => activate(clear), '')
  const plain = await lookup(() => filter.selectOption('archived'), '', true)
  const archiveId = rust ? null : await row('archived').getAttribute('data-thread-id')
  check(
    'W08-013' + (rust ? '.blocked' : ''),
    plain.ok &&
      !(await row('current').count()) &&
      !(await row('history').count()) &&
      (rust ? !(await history.count()) : !!archiveId && plain.main.threads[0].id === archiveId),
    rust ? '归档 H080 422 后未混入普通已加载行' : '独立归档请求仅返回归档编号，无普通活跃投影',
  )
  if (!rust) {
    ids.add(endpoint(archiveId))
    await messages(true, archiveId)
  } else await search(term, true, true)
  await clear.focus()
  const noQuery = await lookup(() => clear.press('Escape'), '', true)
  check(
    (narrow ? 'W09-145' : 'W09-144') + (rust ? '.blocked' : ''),
    noQuery.ok &&
      (await filter.inputValue()) === 'archived' &&
      (narrow
        ? (await input.isVisible()) && !(await input.inputValue())
        : !(await input.count()) && (await toggle.evaluate((n) => n === document.activeElement))) &&
      (rust ? !(await history.count()) : await row('archived').isVisible()),
    '聚焦清空按钮按 Escape，保留归档范围，' +
      (narrow ? '保留手机常驻空输入栏' : '关闭桌面搜索并恢复入口焦点') +
      (rust ? '，Rust 归档仍被拒绝' : '，查询归档首页'),
  )
  const returned = await lookup(() => filter.selectOption('all'), '')
  check(
    'W08-037.exit',
    returned.ok &&
      !!returned.main.nextCursor &&
      (await row('current').isVisible()) &&
      (await row('history').isVisible()) &&
      !(await row('archived').count()),
    '退出归档且查询为空时重读普通活跃与历史首页，不保留归档行',
  )
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
export { run, permit }
