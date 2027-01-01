import { check } from './check.mjs'

const btn = (root, name) => root.getByRole('button', { name, exact: true })
const focused = (locator) => locator.evaluate((el) => el === document.activeElement)
const selected = async (p) => {
  const hit = p.locator('.message-match')
  await hit.waitFor()
  return JSON.parse(await hit.getAttribute('data-message-key'))
}
const statusOf = (dialog) => dialog.getByRole('status').innerText()
export async function opened(p, q, chat) {
  const id = 'W12-001'
  check(
    id,
    [
      await focused(q),
      await chat.getByText('other', { exact: true }).isVisible(),
      await p.getByRole('dialog', { name: '会话管理' }).count(),
    ],
    [true, true, 0],
  )
}
export async function match(p, q, status) {
  const id = 'W12-002'
  check(
    id,
    [await q.getAttribute('maxlength'), await q.inputValue(), await status.innerText(), await selected(p)],
    ['300', '  CaFé  ', '2 / 2', ['turn', 'two']],
  )
  const anchor = 'W12-004'
  check(
    anchor,
    await p.locator('.message-match').evaluate((el) => {
      const box = el.getBoundingClientRect(),
        parent = el.closest('.transcript').getBoundingClientRect()
      return [el.textContent.includes('Alpha'), box.bottom > parent.top && box.top < parent.bottom]
    }),
    [true, true],
  )
  await btn(p, '下一个匹配').click()
  const next = 'W12-010'
  check(next, [await status.innerText(), await selected(p)], ['1 / 2', ['turn', 'one']])
  await btn(p, '下一个匹配').click()
  check(next, [await status.innerText(), await selected(p)], ['2 / 2', ['turn', 'two']])
}
export async function stepped(p, status, reverse) {
  const id = reverse ? 'W12-011' : 'W12-012'
  check(
    id,
    [await status.innerText(), await selected(p)],
    reverse ? ['2 / 2', ['turn', 'two']] : ['1 / 2', ['turn', 'one']],
  )
}
export async function literal(p, status) {
  const id = 'W12-002'
  check(id, [await status.innerText(), await selected(p)], ['1 / 1', ['turn', 'one']])
}
export async function cleared(p, q) {
  const id = 'W12-015'
  check(
    id,
    [
      await q.count(),
      await p.locator('.message-match').count(),
      await p.getByRole('dialog', { name: '搜索会话历史' }).count(),
    ],
    [0, 0, 0],
  )
}
export async function expanded(p, status) {
  const id = 'W12-003'
  check(
    id,
    [
      await status.innerText(),
      await selected(p),
      await p.locator('.message-match').getByText('短预览完整内容', { exact: true }).isVisible(),
    ],
    ['1 / 1', ['turn', 'long'], true],
  )
}
export async function untouched(dialog, q, scans) {
  const id = 'W12-020'
  check(
    id,
    [
      await q.getAttribute('maxlength'),
      await q.inputValue().then((x) => x.trim()),
      scans.length,
      await dialog.locator('article').count(),
    ],
    ['300', '历史摘要', 0, 0],
  )
}
export async function started(dialog, scans) {
  const id = 'W12-021'
  check(
    id,
    [
      scans.map(({ query, cursor, archived }) => [query, cursor, archived]),
      await dialog.locator('article').count(),
      await dialog.locator('.history-search-preview').count(),
    ],
    [[['历史摘要', null, false]], 2, 0],
  )
}
export async function revised(dialog, q, more, scans) {
  const id = 'W12-020'
  check(
    id,
    [await q.inputValue(), await more.isDisabled(), await dialog.locator('article').count(), scans.length],
    ['另一个词', true, 2, 1],
  )
}
export async function paged(dialog, scans) {
  const id = 'W12-023'
  check(
    id,
    [scans.map(({ query, cursor }) => [query, cursor]), await dialog.locator('article p').allTextContents()],
    [
      [
        ['历史摘要', null],
        ['历史摘要', 'older'],
      ],
      ['历史摘要 1', '历史摘要 2', '历史摘要 3'],
    ],
  )
  const summary = 'W12-024'
  check(
    summary,
    (await statusOf(dialog)).replaceAll(/\s/g, ''),
    '已扫描12项，匹配3条。2项过长，仅匹配前100000字。',
  )
}
export async function preview(dialog, offsets) {
  const id = 'W12-029'
  check(id, offsets[0], ['turn', 'text', 0])
  const next = 'W12-030'
  check(
    next,
    [
      offsets,
      await dialog.locator('.history-search-preview pre').innerText(),
      await btn(dialog, '加载更多原文').count(),
    ],
    [
      [
        ['turn', 'text', 0],
        ['turn', 'text', 3],
      ],
      '前半段后半段',
      0,
    ],
  )
  const locate = 'W12-034'
  check(
    locate,
    [
      await btn(dialog, '当前聊天页无此匹配').count(),
      await btn(dialog, '当前聊天页无此匹配').first().isDisabled(),
      await btn(dialog, '定位已加载消息').count(),
    ],
    [3, true, 0],
  )
}
export async function dismissed(dialog, offsets) {
  const id = 'W12-032'
  check(
    id,
    [
      await dialog.locator('.history-search-preview').count(),
      await dialog.locator('article').count(),
      offsets.length,
    ],
    [0, 3, 2],
  )
}
export async function keyboardHistory(p, history) {
  const trigger = btn(p, '搜索更早历史')
  await btn(history, '关闭历史搜索').click()
  await history.waitFor({ state: 'detached' })
  const posts = []
  p.on('request', (request) => {
    if (new URL(request.url()).pathname.endsWith('/history-search')) posts.push(request.method())
  })
  await trigger.press('Enter')
  await history.waitFor()
  const id = 'W12-018'
  check(
    id,
    [await history.getByLabel('历史搜索词').inputValue(), posts, await history.locator('article').count()],
    ['最近消息', [], 0],
  )
  const first = btn(history, '关闭历史搜索'),
    last = btn(history, '开始搜索')
  await first.press('Shift+Tab')
  const reverse = 'W12-036'
  check(reverse, await focused(last), true)
  await last.press('Tab')
  const forward = 'W12-035'
  check(forward, await focused(first), true)
}
export async function actions(p) {
  const more = btn(p, '当前会话更多操作')
  for (const [id, key, name] of [
    ['W12-256', 'Enter', '查找消息'],
    ['W12-257', 'Space', '查找消息'],
    ['W12-041', 'Enter', '会话详情'],
    ['W12-258', 'Space', '会话详情'],
  ]) {
    await more.click()
    const menu = p.getByRole('dialog', { name: '会话管理' })
    await menu.waitFor()
    const expand = btn(menu, '展开全部操作')
    if (await expand.isVisible()) await expand.click()
    await btn(menu, name).press(key)
    const destination =
      name === '查找消息' ? p.getByLabel('查找已加载消息', { exact: true }) : btn(p, '关闭会话详情')
    await destination.waitFor()
    await p.waitForFunction(
      (label) => document.activeElement?.getAttribute('aria-label') === label,
      name === '查找消息' ? '查找已加载消息' : '关闭会话详情',
    )
    check(id, [await menu.count(), await focused(destination)], [0, true])
    await destination.press('Escape')
    await destination.waitFor({ state: 'detached' })
    await p.waitForFunction(() => document.activeElement?.getAttribute('aria-label') === '当前会话更多操作')
    check(id, await focused(more), true)
  }
}
export async function limit(p, many) {
  const id = many ? 'W12-027' : 'W12-026'
  const warning = p.getByText(many ? /200 条上限/ : /100 页扫描上限/)
  check(id, [await warning.isVisible(), await btn(p, '继续搜索更早历史').count()], [true, 0])
  if (many) {
    check(id, await p.locator('article').count(), 200)
  }
}
export async function capture(q) {
  await q.evaluate((el) => {
    window.findEvents = []
    el.addEventListener('keydown', (e) => {
      if (e.key === 'Enter')
        window.findEvents.push([
          e.ctrlKey,
          e.metaKey,
          e.altKey,
          e.shiftKey,
          e.isComposing,
          e.defaultPrevented,
        ])
    })
  })
}
export async function moved(q, status, writes, i) {
  const [id, match, meta] = [
    ['W12-267', 1, [true, false, false, false, false]],
    ['W12-268', 2, [false, true, false, false, false]],
    ['W12-269', 3, [false, false, true, false, false]],
    ['W12-270', 2, [true, false, false, true, false]],
    ['W12-271', 3, [false, false, false, false, true]],
  ][i]
  check(
    id,
    [
      await q.evaluate(() => window.findEvents.at(-1)),
      await status.innerText(),
      await q.inputValue(),
      writes,
    ],
    [[...meta, true], match + ' / 3', '样例', []],
  )
}
export async function failed(dialog, preview, error, ids) {
  const id = 'W12-272'
  check(
    id,
    [await preview.innerText(), await error.isVisible(), ids, await dialog.locator('article').count()],
    ['正文 first', true, ['first', 'second'], 2],
  )
}
export async function retried(preview, error, ids, warning) {
  const id = 'W12-273'
  check(
    id,
    [await preview.innerText(), await error.innerText(), ids],
    ['正文 second', warning, ['first', 'second', 'second']],
  )
}
export async function closed(dialog, preview, error, warning) {
  const id = 'W12-274'
  check(
    id,
    [await preview.count(), await error.innerText(), await dialog.locator('article').count()],
    [0, warning, 2],
  )
}
export async function restarted(dialog, preview, error, scans, writes) {
  const id = 'W12-275'
  check(
    id,
    [await preview.count(), await error.count(), await dialog.locator('article').count(), scans, writes],
    [0, 0, 2, ['样例', '样例'], []],
  )
}
