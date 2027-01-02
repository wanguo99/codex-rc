import { check } from './check.mjs'
const titles = (p) => p.locator('.thread-row .session-title-text').allTextContents()
const button = (p, name) => p.getByRole('button', { name, exact: true })

export async function typed(mobile, p, q, seen) {
  check(
    mobile ? 'W09-020' : 'W09-019',
    [await q.inputValue(), seen.filter(Boolean), await titles(p)],
    ['   辅助   ', ['辅助'], ['辅助项目']],
  )
}
export async function submitted(mobile, q, seen) {
  if (!mobile) return
  check('W09-022', [await q.inputValue(), seen.filter(Boolean)], ['   项目   ', ['辅助', '项目']])
}
export async function clear(mobile, p, q, mode) {
  if (!mobile) return
  check(
    'W09-024',
    [await q.inputValue(), await mode.inputValue(), await p.locator('.thread-row').count()],
    ['', 'status', 3],
  )
}
export async function closed(q, opener) {
  check('W09-025', [await q.count(), await opener.evaluate((el) => el === document.activeElement)], [0, true])
}
export async function filters(page, outcome) {
  check('W09-012', [outcome.cold, outcome.loaded], [['d'], ['b', 'c', 'a']])
  const visible = await page.evaluate(async () => {
    const { filterRows } = await import('/src/domain/catalog.ts')
    const row = (id, target, version, muted = false) => ({
      target,
      muted,
      thread: { id, lastAgentVersion: version },
    })
    const items = [
      row('shared', 'east', 'new'),
      row('shared', 'west', 'new'),
      row('quiet', 'east', 'new', true),
      row('none', 'east', null),
    ]
    const pref = (r) => ({ pins: [], manualOrder: [], seen: { shared: r.target === 'east' ? 'old' : 'new' } })
    return filterRows(items, 'unread', '', pref).map((r) => [r.target, r.thread.id])
  })
  check('W09-010', visible, [['east', 'shared']])
}
export async function match(p, term) {
  const cases = {
    'Ａ 项': ['W09-027', ['项目 A']],
    'ＦＩＸｔ Proj': ['W09-028', ['辅助项目', '项目 A', '项目 B']],
    ＥＡＳ: ['W09-029', ['辅助项目', '项目 A']],
    liary: ['W09-030', ['辅助项目']],
    bRIEF: ['W09-031', ['辅助项目']],
    '辅助 east': ['W09-027', []],
  }
  const [id, result] = cases[term]
  check(id, (await titles(p)).sort(), result)
}
export async function index(calls, q) {
  check(
    'W09-032',
    [await q.inputValue(), calls],
    [
      'x longerword',
      [
        ['', 'last'],
        ['', null],
        ['longerword', null],
      ].sort(),
    ],
  )
}
export async function sorted(value, order, rows) {
  const id = { oldest: 'W09-047', 'message-oldest': 'W09-049', 'title-asc': 'W09-050', manual: 'W09-053' }[
    value
  ]
  if (!id) return
  const expected = value === 'message-oldest' ? ['项目 A', '辅助项目'] : ['辅助项目', '项目 A']
  check(id, [await order.inputValue(), rows], [value, expected])
}
export function denied(result) {
  check(
    'W09-039',
    [result.calls, result.denied, result.expired, result.aborted],
    [[403, 404, 409, 200, 401], ['403', '404'], 1, true],
  )
  check(
    'W09-040',
    [result.message, result.flags, result.cleared],
    ['已查 4 个会话 · 部分内容未能检查', [true, true, true, true], 0],
  )
}

const archived = (cursor) => ({ query: '内容 词', archived: true, cursor, keywords: true })
export async function history(mobile, p, calls) {
  check(
    mobile ? 'W09-141' : 'W09-140',
    [calls, await button(p, '继续搜索').isEnabled()],
    [[archived(null)], true],
  )
}
export async function more(mobile, p, calls) {
  const hit = p.getByText('消息：片段示例', { exact: true })
  check(
    mobile ? 'W09-143' : 'W09-142',
    [calls, await hit.isVisible(), await button(p, '继续搜索').count()],
    [[archived(null), archived('older')], true, 0],
  )
}
export async function exit(mobile, p, status, q, calls) {
  const reset = mobile
    ? (await q.inputValue()) === ''
    : await button(p, '搜索会话').evaluate((el) => el === document.activeElement)
  check(
    mobile ? 'W09-145' : 'W09-144',
    [reset, await status.inputValue(), await p.getByText('消息：片段示例').count(), calls.length],
    [true, 'archived', 0, 2],
  )
}
