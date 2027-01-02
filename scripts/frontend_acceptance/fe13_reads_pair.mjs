import { isDeepStrictEqual as same } from 'node:util'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { sessionFilter } from '../../frontend/tests/session-filter.mjs'
import { stage, until } from './interaction_pair.mjs'
import { readerAccess } from './reader_fixture.mjs'
import {
  api,
  origin,
  password,
  mode,
  narrow,
  button,
  check,
  login,
  pair,
  fixture,
} from './registry_fixture.mjs'

const readers = []
const term = 'a.b.c.d café lunar'
const literal = 'cafe\u0301 a.b'
let archivedSearch, plainSearch, device
function permit(req) {
  if (req.method() === 'POST' && req.url() === plainSearch)
    return (
      req.headers()['x-rc-device'] === device &&
      same(req.postDataJSON(), { query: literal, archived: false, cursor: null })
    )
  if (req.method() === 'POST' && req.url() === archivedSearch)
    return (
      req.headers()['x-rc-device'] === device &&
      same(req.postDataJSON(), { query: term, keywords: true, archived: true, cursor: null })
    )
  return readers.some((reader) => reader.permit(req))
}

async function run(page, writes, activate) {
  const frames = [],
    requests = [],
    replies = []
  page.on('websocket', (ws) =>
    ws.on('framereceived', ({ payload }) => {
      const f = JSON.parse(payload)
      if (f.type === 'transcript.live') frames.push(f)
    }),
  )
  page.on('request', (r) => requests.push(r))
  page.on('response', (r) => replies.push(r))
  const target = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  const { id: targetId } = (await (await target).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(targetId)
  const row = (name) =>
    page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + name, { exact: true }) })
  const chat = page.locator('.chat .transcript')
  const seen = (text) => chat.getByText(text, { exact: true })
  const count = (path) => requests.filter((r) => r.url().startsWith(path)).length
  const read = async (r) => {
    if (!r.ok() || r.headers()['x-rc-stub'] || r.request().headers()['x-rc-device'] !== device) throw Error()
    return r.json()
  }
  const query = (r) => Object.fromEntries(new URL(r.url()).searchParams)
  const back = async () => {
    if (narrow) await activate(button(page, '返回会话列表'))
  }
  const all = []
  async function open(name, text) {
    const reader = readerAccess()
    readers.push(reader)
    const threadId = await row(name).getAttribute('data-thread-id')
    const path = reader.select(base, threadId)
    const route = path + '/transcript?'
    const first = page.waitForResponse((r) => r.url().startsWith(route))
    await activate(row(name).locator('.thread-row'))
    const r = await first
    const page1 = await read(r)
    if (
      !threadId ||
      page1.targetId !== targetId ||
      page1.threadId !== threadId ||
      !page1.epoch ||
      r.request().method() !== 'GET' ||
      !same(query(r), { archived: 'false' })
    )
      throw Error()
    await seen(text).waitFor()
    if (name !== 'current') all.push(route)
    return { path, route, page1, threadId }
  }
  const live = await open('current', 'alpha paired message')
  const selected = (f) =>
    f.targetId === targetId && f.epoch === live.page1.epoch && f.threadId === live.threadId
  const snapshot = await until(() =>
    frames.find(
      (f) =>
        selected(f) &&
        f.reset &&
        f.turns.some((t) => t.items.some((i) => i.id === 'answer' && i.text === 'alpha paired message')),
    ),
  )
  await page.waitForLoadState('networkidle')
  const before = requests.length
  await stage('stream')
  const delta = '逐字跟进'.repeat(128)
  const message = seen('alpha paired message' + delta)
  await message.waitFor()
  const appended = frames
    .filter((f) => selected(f) && f.subscription === snapshot.subscription && !f.reset)
    .flatMap((f) => f.turns)
    .filter((t) => t.id === 'synthetic-turn')
    .flatMap((t) => t.items)
    .filter((i) => i.id === 'answer')
    .map((i) => i.delta)
    .join('')
  // Playwright Firefox 159 exposes non-ASCII WS payloads as a byte string.
  // Compare all UTF-8 bytes and independently require the unchanged Unicode DOM text.
  const byteString = engine === 'firefox' && !/[^\x00-\xff]/.test(appended)
  const expected = byteString ? Buffer.from(delta, 'utf8').toString('latin1') : delta
  check(
    'F14-021.stream',
    appended === expected &&
      (await message.count()) === 1 &&
      !requests
        .slice(before)
        .some(
          (r) =>
            r.url() === base + '/active-threads' ||
            r.url().startsWith(base + '/threads?') ||
            r.url().startsWith(live.route),
        ),
    '512 字同订阅实时增量完整呈现在一个气泡，期间没有活跃目录、历史目录或正文重读。',
  )
  await back()

  const { path, route, page1 } = await open('full', 'Full reply')
  await seen('Prior reply').waitFor()
  const [first, next] = replies.filter((r) => r.url().startsWith(route))
  const page2 = await read(next)
  check(
    'F16-020.full',
    first &&
      next.request().method() === 'GET' &&
      page1.prefetchOlder === true &&
      !!page1.nextCursor &&
      count(route) === 2 &&
      same(query(next), { archived: 'false', cursor: page1.nextCursor }) &&
      page2.epoch === page1.epoch &&
      page2.targetId === targetId &&
      page2.threadId === page1.threadId &&
      page2.turns.length === 1 &&
      page2.nextCursor === null &&
      page2.prefetchOlder === false &&
      page2.turns[0].id === 'earlier',
    '首页完整且有更早轮，收到许可后按原游标补读一次，显示较早回复并到达末页。',
  )
  const [turn] = page1.turns
  const tool = path + '/turns/latest/activity?'
  const toggle = chat.getByRole('switch', { name: '实时执行记录', exact: true })
  await toggle.waitFor()
  check(
    'F16-015.main',
    page1.turns.length === 1 &&
      turn.id === 'latest' &&
      turn.hasActivity === true &&
      turn.cachedActivityCount === null &&
      turn.items.length === 1 &&
      turn.items[0].id === 'answer' &&
      turn.items[0].type === 'agentMessage' &&
      turn.items[0].text === 'Full reply' &&
      !/Example tool|Tool result/.test(JSON.stringify(page1)) &&
      !(await chat.locator('.tool-item').count()) &&
      (await toggle.getAttribute('aria-checked')) === 'false' &&
      !requests.some((r) => r.url().includes('/activity?') || r.url().includes('/items/')),
    '同一轮主响应仅含聊天，明确标记活动，无缓存。展开前无工具内容、活动页或输出请求。',
  )
  const result = page.waitForResponse((r) => r.url().startsWith(tool))
  await activate(toggle)
  const r = await result
  const activity = await read(r)
  await seen('Tool result').waitFor()
  check(
    'F16-015.expanded',
    count(tool) === 1 &&
      r.request().method() === 'GET' &&
      same(query(r), { archived: 'false', limit: '30' }) &&
      activity.nextCursor === null &&
      activity.items.length === 1 &&
      activity.items[0].id === 'run' &&
      activity.items[0].type === 'commandExecution' &&
      activity.items[0].text === 'Example tool' &&
      activity.items[0].output === 'Tool result' &&
      (await seen('Full reply').isVisible()) &&
      (await chat.locator('.tool-item').count()) === 1 &&
      (await toggle.getAttribute('aria-checked')) === 'true',
    '用户展开后只读同轮活动一次，执行输出与聊天正文同时可见。',
  )
  await activate(toggle)
  await seen('Tool result').waitFor({ state: 'detached' })
  await back()

  const partial = await open('partial', 'Partial reply 0')
  const older = button(chat, '加载更早消息')
  await older.and(page.locator(':enabled')).waitFor()
  check(
    'F16-020.partial',
    partial.page1.prefetchOlder === false &&
      !!partial.page1.nextCursor &&
      partial.page1.turns.length === 1 &&
      same(
        partial.page1.turns[0].items.map((i) => i.id),
        Array.from({ length: 30 }, (_, i) => 'p' + (29 - i)),
      ) &&
      count(partial.route) === 1 &&
      !(await seen('Partial reply 30').count()),
    '31 条正文分批读取，首轮仍有轮内游标且无许可，显示手动加载入口，未自动续读。',
  )
  await back()
  const end = await open('end', 'Only reply')
  check(
    'F16-020.end',
    end.page1.prefetchOlder === false &&
      end.page1.nextCursor === null &&
      end.page1.turns.length === 1 &&
      end.page1.turns[0].items.length === 4 &&
      count(end.route) === 1 &&
      !(await older.count()),
    '仅有一轮且无更早位置，既无许可也无续读入口，只读一次。',
  )
  plainSearch = end.path + '/history-search'
  await activate(button(page, '当前会话更多操作'))
  const actions = page.getByRole('region', { name: '全部操作', exact: true })
  await actions.locator('button.menu-action').first().waitFor()
  const expand = button(actions, '展开全部操作')
  if (await expand.isVisible()) await activate(expand)
  await activate(button(actions, '查找消息'))
  await page.getByLabel('查找已加载消息', { exact: true }).fill('reply')
  await activate(button(page, '搜索更早历史'))
  const dialog = page.getByRole('dialog', { name: '搜索会话历史', exact: true })
  await dialog.getByLabel('历史搜索词').fill('  ' + literal + '  ')
  if (count(plainSearch)) throw Error()
  const plain = page.waitForResponse(plainSearch)
  await activate(button(dialog, '开始搜索'))
  const output = await read(await plain)
  await dialog.getByText('CAFÉ A.B', { exact: true }).waitFor()
  check(
    'F16-029.literal',
    output.scanned === 4 &&
      output.partialCount === 0 &&
      output.nextCursor === null &&
      output.matches.length === 1 &&
      output.matches[0].itemId === 'exact' &&
      output.matches[0].excerpt === 'CAFÉ A.B' &&
      count(plainSearch) === 1 &&
      (await dialog.locator('.history-search-results article').count()) === 1,
    '普通历史按原始组合字符去边空白后发送，整串忽略大小写并按 NFC 匹配。点号不作通配符，换序不命中。',
  )
  await activate(button(dialog, '关闭历史搜索'))
  await dialog.waitFor({ state: 'detached' })
  await back()
  await sessionFilter(page, 'status').selectOption('archived')
  const archive = row('archive')
  const id = await archive.getAttribute('data-thread-id')
  archivedSearch = base + '/threads/' + encodeURIComponent(id) + '/history-search'
  const input = page.getByRole('textbox', { name: '搜索会话', exact: true })
  if (!(await input.isVisible())) await activate(button(page, '搜索会话'))
  await input.fill('  ' + term + '  ')
  await input.press('Enter')
  const find = button(page, '搜索历史消息')
  await find.waitFor()
  if (count(archivedSearch)) throw Error()
  const search = page.waitForResponse(archivedSearch)
  await activate(find)
  const data = await read(await search)
  await page.getByText('已查 1 个会话', { exact: true }).waitFor()
  const excerpt = 'CAFÉ LUNAR A.B.C.D'
  check(
    'F16-029.archive',
    data.scanned === 4 &&
      data.partialCount === 0 &&
      !data.nextCursor &&
      data.matches.length === 1 &&
      data.matches[0].itemId === 'hit' &&
      data.matches[0].excerpt === excerpt &&
      (await archive.locator('.thread-preview').innerText()) === '消息：' + excerpt &&
      same(
        writes.filter((url) => url.endsWith('/history-search')),
        [plainSearch, archivedSearch],
      ),
    '仅明确搜索归档会话一次。字面点号、NFC、忽略大小写、换序单词均匹配，排除通配、缺词和跨条目拼接。',
  )
  check(
    'F16-020.counts',
    same(all.map(count), [2, 1, 1]) && count(tool) === 1 && mode === 'python',
    '后续切换并完成归档搜索后重数三条历史记录的全部正文请求，仍为 2、1、1。',
  )
}

await pair(() => fixture(narrow, run, permit))
