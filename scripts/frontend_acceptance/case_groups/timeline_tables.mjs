import { check } from './check.mjs'

const focus = (loc) => loc.evaluate((el) => el === document.activeElement)
export async function inline(scroll) {
  const id = 'W13-103'
  const state = await scroll.evaluate((el) => {
    const style = getComputedStyle(el)
    el.scrollLeft = 63
    return [
      el.getAttribute('aria-label'),
      el.tabIndex,
      el === document.activeElement,
      style.outlineWidth === '2px',
      style.overflowX,
    ]
  })
  check(id, state, ['消息表格', 0, true, true, 'auto'])
}
export async function opened(dialog, close) {
  const id = 'W13-114'
  check(
    id,
    [
      await focus(close),
      await dialog.locator('header p').innerText(),
      await dialog.evaluate((el) => el.parentElement.parentElement === document.body),
    ],
    [true, '已加载表格快照 · 46 行', true],
  )
}
export async function scrolling(region) {
  const id = 'W13-117'
  check(
    id,
    await region.evaluate((el) => [
      el === document.activeElement,
      el.scrollTop > 0,
      getComputedStyle(el.querySelector('th')).position,
      el.clientHeight <= innerHeight * 0.58 + 1,
    ]),
    [true, true, 'sticky', true],
  )
}
export async function copied(p, dialog) {
  const id = 'W13-118'
  const text = await p.evaluate(() => window.copies[0])
  check(
    id,
    [
      text.split('\n').map((r) => r.split('\t')),
      await dialog.getByRole('button', { name: '已复制 TSV' }).isVisible(),
    ],
    [Array.from({ length: 46 }, (_, i) => Array(8).fill(i ? '格' + (i - 1) : '列')), true],
  )
}
export async function closed(dialog, open, clicked) {
  const close = 'W13-119',
    restore = 'W13-122'
  check(restore, [await focus(open), await open.isVisible(), await dialog.count()], [true, true, 0])
  if (clicked) {
    check(close, [await dialog.count(), await open.isEnabled()], [0, true])
  }
}
export async function snapshot(dialog, scroll) {
  const id = 'W13-107'
  check(
    id,
    [
      await dialog.getByRole('columnheader').count(),
      await dialog.locator('tr').count(),
      await dialog.locator('tr').last().locator('td').allTextContents(),
      await scroll.locator('tr').count(),
    ],
    [8, 46, Array(8).fill('格44'), 3],
  )
}
export async function large(p) {
  const all = 'W13-108',
    warning = 'W13-115',
    tsv = 'W13-118'
  const [whole, excerpt] = await p.evaluate(() => window.copies.map((text) => text.split('\n')))
  const row = (value) => Array(6).fill(value).join('\t')
  check(all, [whole.length, whole[0], whole.at(-1)], [1002, row('列'), row('格1000')])
  check(
    warning,
    [
      await p.locator('dialog tr,.table-reader tr').count(),
      await p.getByText('表格过长，此处仅展示前 1000 行。', { exact: true }).isVisible(),
    ],
    [1000, true],
  )
  check(tsv, [excerpt.length, excerpt[0], excerpt.at(-1)], [1000, row('列'), row('格998')])
}
export function cells(value) {
  const join = 'W13-109',
    equal = 'W13-110',
    plus = 'W13-111',
    minus = 'W13-112',
    at = 'W13-113'
  const [line, plain] = value.split('\n'),
    cells = line.split('\t')
  check(join, [cells.length, cells[4], plain], [5, 'x y z a', '普通文本'])
  check(equal, cells[0], "'=1")
  check(plus, cells[1], "'  +2")
  check(minus, cells[2], "'-3")
  check(at, cells[3], "'@4")
}
export async function draft(input) {
  await input.fill('保留代码阅读草稿')
  await input.blur()
}
export async function entered(p, input) {
  const id = 'W13-193'
  check(id, [await input.isVisible(), await p.locator('.workspace.chat-reading').isVisible()], [false, true])
}
export async function left(p, input, writes) {
  const id = 'W13-193'
  check(
    id,
    [
      await input.isVisible(),
      await input.inputValue(),
      await p.locator('.chat-header').isVisible(),
      await p.locator('.workspace.chat-reading').count(),
      writes.length,
    ],
    [true, '保留代码阅读草稿', true, 0, 0],
  )
}
export async function overflow(p, scroll, patch, table) {
  const id = 'W13-103'
  await patch(p, { text: table(3, 36) })
  await scroll.focus()
  check(
    id,
    await scroll.evaluate((el) => {
      el.scrollLeft = 70
      return [el.scrollWidth > el.clientWidth, el.scrollLeft > 0, el === document.activeElement]
    }),
    [true, true, true],
  )
}
