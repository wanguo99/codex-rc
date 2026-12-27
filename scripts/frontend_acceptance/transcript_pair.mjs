// Only one disposable SSH target. The POST below is the read-only history query.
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

const reply = 'alpha paired message'
const word = 'paired'
let selected, preference, thread
async function run(page, writes, activate) {
  const initial = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  await login(page, 'admin', password, activate)
  const target = (await (await initial).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  await row.waitFor()
  const id = await row.getAttribute('data-thread-id')
  const path = base + '/threads/' + encodeURIComponent(id)
  selected = path
  thread = id
  preference = base + '/preferences'
  const history = path + '/history-search'
  const requests = []
  page.on('request', (req) => {
    if (req.url().startsWith(base + '/')) requests.push(req.url().split('?')[0])
  })
  const first = page.waitForResponse((r) => r.url().startsWith(path + '/transcript?'))
  await activate(row)
  const resp = await first,
    data = await resp.json()
  const transcript = page.locator('.chat .transcript')
  const message = transcript.getByText(reply, { exact: true })
  await message.waitFor()
  check(
    'W12-067',
    resp.ok() &&
      resp.request().method() === 'GET' &&
      new URL(resp.url()).search === '?archived=false' &&
      data.threadId === id &&
      data.targetId === target.id &&
      !!data.epoch &&
      data.turns.length === 1 &&
      data.turns[0].id === 'synthetic-turn' &&
      data.turns[0].items.filter((item) => item.id === 'answer' && item.text === reply).length === 1 &&
      (await message.count()) === 1,
    '按目标和原会话号取未归档首屏，不带游标，核对代次、轮次与唯一助手正文',
  )
  await activate(button(page, '当前会话更多操作'))
  const actions = page.getByRole('region', { name: '全部操作', exact: true })
  await actions.locator('button.menu-action').first().waitFor()
  const expand = button(actions, '展开全部操作')
  if (await expand.isVisible()) await activate(expand)
  await activate(button(actions, '查找消息'))
  const input = page.getByLabel('查找已加载消息', { exact: true })
  await input.fill('  PAIRED  ')
  const loaded = page.getByRole('region', { name: '会话内查找', exact: true })
  await loaded.getByText('1 / 1', { exact: true }).waitFor()
  const match = transcript.locator('.message-match .bubble')
  check(
    'W12-002',
    (await match.count()) === 1 && (await match.innerText()) === reply && !writes.includes(history),
    '对合成回复执行去空白与大小写折叠，单处高亮且未发历史搜索',
  )
  await activate(button(page, '搜索更早历史'))
  const dialog = page.getByRole('dialog', {
    name: '搜索会话历史',
    exact: true,
  })
  const query = dialog.getByLabel('历史搜索词')
  await query.fill('  ' + word + '  ')
  const search = page.waitForResponse(history)
  await activate(button(dialog, '开始搜索'))
  const result = await search,
    body = result.request().postDataJSON()
  const correct =
    result.request().method() === 'POST' &&
    body.query === word &&
    body.archived === false &&
    body.cursor === null
  const cards = dialog.locator('.history-search-results article')
  const title = dialog.getByRole('status')
  const item = path + '/items/answer'
  if (mode === 'rust') {
    await dialog.getByText('当前服务暂不支持此操作。', { exact: true }).waitFor()
    check(
      'W12-021',
      correct && result.ok() && result.headers()['x-rc-stub'] === 'true',
      '同样的 H090 查询收到明确占位响应，不计成功',
    )
    check(
      'W12-028',
      (await query.inputValue()).trim() === word &&
        !(await cards.count()) &&
        !requests.includes(item) &&
        !(await title.innerText()).includes('已结束') &&
        (await button(dialog, '开始搜索').isEnabled()),
      'H090 标记占位，提示不支持，保留查询词，未标记完成或读取原文',
    )
  } else {
    await cards.first().waitFor()
    const found = await result.json()
    check(
      'W12-021',
      correct &&
        result.ok() &&
        !result.headers()['x-rc-stub'] &&
        requests.slice(requests.indexOf(history) + 1).includes(base + '/pending') &&
        found.matches.length === 1 &&
        found.matches[0].itemId === 'answer' &&
        found.matches[0].turnId === 'synthetic-turn',
      '提交一次剪裁空白的未归档首轮查询，返回正确轮次与项目后重新核对目标待办',
    )
    check(
      'W12-024',
      found.scanned === 1 &&
        (await title.innerText()).includes('已扫描 1 项，匹配 1 条 · 已结束') &&
        (await cards.count()) === 1 &&
        (await cards.innerText()).includes(reply),
      '按合成数据核对扫描、命中、截止和摘要',
    )
    const original = page.waitForResponse((r) => r.url().startsWith(item + '?'))
    await activate(button(cards, '查看原消息'))
    const raw = await original,
      params = new URL(raw.url()).searchParams
    const preview = dialog.locator('.history-search-preview pre')
    await preview.waitFor()
    check(
      'W12-029',
      raw.ok() &&
        raw.request().method() === 'GET' &&
        params.get('offset') === '0' &&
        params.get('field') === 'text' &&
        params.get('turnId') === 'synthetic-turn' &&
        params.get('archived') === 'false' &&
        requests.slice(requests.indexOf(item) + 1).includes(base + '/pending') &&
        (await preview.innerText()) === reply &&
        (await match.count()) === 1,
      '在独立预览按轮次与项目从零读取原文，保留原命中，并复查待办',
    )
    await activate(button(dialog.locator('.history-search-preview'), '关闭'))
    await preview.waitFor({ state: 'detached' })
    check(
      'W12-032',
      (await cards.count()) === 1 && !(await preview.count()),
      '关闭独立原文后保留唯一历史摘要',
    )
  }
  check(
    'W12-038.focus',
    await dialog.evaluate((el) => el.contains(document.activeElement)),
    '搜索结束或关闭原文后焦点仍在弹窗内',
  )
  await page.keyboard.press('Escape')
  await dialog.waitFor({ state: 'detached' })
  check(
    'W12-038',
    (await input.inputValue()).trim() === 'PAIRED' &&
      (await match.innerText()) === reply &&
      writes.filter((u) => u === history).length === 1 &&
      requests.filter((u) => u === item).length === (mode === 'rust' ? 0 : 1),
    'Esc 关闭搜索后保留当前查找与高亮，成功和失败均无重复请求',
  )
}
function permit(req) {
  if (!selected) return false
  if (req.method() === 'POST') return req.url() === selected + '/history-search'
  if (req.method() !== 'PATCH') return false
  // A visible active reply can mark only this thread as seen. The fixture starts
  // with empty pins and order. Reject unrelated data and changes to other rows.
  if (req.url() === preference) {
    const { connectionEpoch, scope, revision, data } = req.postDataJSON()
    return (
      !!connectionEpoch &&
      !!scope &&
      Number.isSafeInteger(revision) &&
      Object.keys(data).sort().join() === 'manualOrder,pins,seen' &&
      !data.pins.length &&
      !data.manualOrder.length &&
      Object.keys(data.seen).length === 1 &&
      !!data.seen[thread]
    )
  }
  if (!req.url().startsWith(selected + '/reading?')) return false
  const params = new URL(req.url()).searchParams
  return !!params.get('epoch') && !!params.get('scope') && params.get('archived') === 'false'
}
await pair(() => fixture(narrow, run, permit))
