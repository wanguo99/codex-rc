import { check } from './check.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const recentPaths = (dialog) => dialog.locator('.workspace-choice small').allTextContents()
const current = (crumbs) => crumbs.locator('[aria-current="page"]').allTextContents()
const items = (dialog) => dialog.locator('.directory-entry bdi').allTextContents()

export async function recent(dialog, calls, writes) {
  const labels = await dialog.locator('.workspace-choice strong').allTextContents()
  const paths = await recentPaths(dialog)
  // Only the current, authorized target's HTTP projection is observable in this fixture.
  check('W11-024', [calls, paths.length, writes.length], [['GET'], 4, 0])
  check(
    'W11-027',
    [labels.slice(0, 2), paths.slice(0, 2)],
    [
      ['Alpha', 'B\\path'],
      ['/fixture/Alpha', '/fixture/B\\path'],
    ],
  )
  check(
    'W11-028',
    [labels.slice(2), paths.slice(2)],
    [
      ['Beta', 'D:\\'],
      ['D:\\目录\\Beta', 'D:\\'],
    ],
  )
}

export async function keyboard(alpha, selected, confirm, writes) {
  const path = await selected.innerText()
  check(
    'W11-034',
    [
      await alpha.isChecked(),
      await alpha.evaluate((el) => el === document.activeElement),
      path,
      writes.length,
    ],
    [true, true, '/fixture/Alpha', 0],
  )
  const wrap = await selected.evaluate((el) => {
    const style = getComputedStyle(el)
    return [style.overflowWrap, style.overflowY, style.maxHeight !== 'none', !!el.closest('.dialog-footer')]
  })
  check(
    'W11-048',
    [path, wrap, await confirm.isEnabled()],
    ['/fixture/Alpha', ['anywhere', 'auto', true, true], true],
  )
}

export async function filterName(dialog, search, calls) {
  check(
    'W11-029',
    [await search.inputValue(), await recentPaths(dialog), calls],
    ['   BEta ', ['D:\\目录\\Beta'], ['GET']],
  )
}
export async function hidden(dialog, selected, confirm, calls) {
  check(
    'W11-031',
    [
      await recentPaths(dialog),
      await dialog.getByText('无匹配项目。').isVisible(),
      await selected.count(),
      await confirm.isDisabled(),
      calls,
    ],
    [[], true, 0, true, ['GET']],
  )
}
export async function filterPath(dialog, search, selected, calls) {
  check(
    'W11-030',
    [await search.inputValue(), await recentPaths(dialog), await selected.innerText(), calls],
    [' FIXture/ ', ['/fixture/Alpha', '/fixture/B\\path'], '/fixture/Alpha', ['GET']],
  )
}

export async function label(way, dialog, selected, writes) {
  if (way !== 'close') return
  const active = dialog.locator('.workspace-choice:has(:checked)')
  const highlighted = await active.evaluate(
    (el) =>
      getComputedStyle(el).backgroundColor !==
      getComputedStyle(el.parentElement.querySelector('.workspace-choice:not(:has(:checked))'))
        .backgroundColor,
  )
  check(
    'W11-033',
    [await active.locator('small').innerText(), await selected.innerText(), highlighted, writes.length],
    ['D:\\目录\\Beta', 'D:\\目录\\Beta', true, 0],
  )
}
export async function cancel(way, dialog, dir, close, writes) {
  if (way !== 'close') return
  check(
    'W11-008',
    [
      await dir.innerText(),
      await dialog.getByLabel('会话名（可选）').inputValue(),
      await close.count(),
      await dir.evaluate((el) => el === document.activeElement),
      writes.length,
    ],
    ['/fixture/Alpha', '题目', 0, true, 0],
  )
}

export async function merged(dialog, calls, more, selected) {
  check(
    'W11-042',
    [calls, await recentPaths(dialog), await selected.innerText()],
    [[null, 'first', 'first', 'second'], ['/a', '/b', '/c'], '/a'],
  )
  check(
    'W11-044',
    [
      await dialog.getByText(/超过读取预算/).isVisible(),
      await more.count(),
      calls.filter((cursor) => cursor === 'second').length,
    ],
    [true, 0, 1],
  )
}
export async function refresh(dialog, calls, a, selected, confirm) {
  check(
    'W11-035',
    [calls.slice(3), await recentPaths(dialog), await dialog.getByText(/超过读取预算/).count()],
    [['second', null], ['/a'], 0],
  )
  check(
    'W11-037',
    [await a.isChecked(), await selected.innerText(), await confirm.isEnabled()],
    [true, '/a', true],
  )
}
export async function stale(i, dialog, alert, selected, confirm, c, calls) {
  const id = ['W11-045', 'W11-046'][i]
  check(
    id,
    [
      calls.length,
      calls.at(-1),
      await alert.filter({ hasText: '连接已变化' }).isVisible(),
      await recentPaths(dialog),
      await c.isDisabled(),
      await confirm.isDisabled(),
      await selected.count(),
    ],
    [7 + i, null, true, ['/c'], true, true, 0],
  )
}

export async function drives(dialog, entries, selected, confirm, calls) {
  check(
    'W11-056',
    [
      calls.at(-1),
      await items(entries),
      await selected.count(),
      await confirm.isDisabled(),
      await button(dialog, '返回上级目录').isDisabled(),
    ],
    [['pc', null], ['D:\\'], 0, true, true],
  )
}
export async function root(dialog, crumbs, entries, selected, confirm, calls) {
  check(
    'W11-057',
    [
      calls.at(-1),
      await current(crumbs),
      await items(entries),
      await dialog.getByText('请选择下一级目录。').isVisible(),
    ],
    [['drive', null], ['D:\\'], ['项目'], true],
  )
  check(
    'W11-069',
    [await selected.count(), await confirm.isDisabled(), await button(dialog, '新建目录').isDisabled()],
    [0, true, true],
  )
}
export async function empty(dialog, selected, confirm, calls) {
  check(
    'W11-067',
    [
      calls.at(-1),
      await dialog.getByText('没有子目录。').isVisible(),
      await items(dialog),
      await selected.innerText(),
      await confirm.isEnabled(),
    ],
    [['work', null], true, [], 'D:\\项目', true],
  )
}
export async function reload(crumbs, selected, calls) {
  check(
    'W11-055',
    [calls.slice(3), await current(crumbs), await selected.innerText()],
    [
      [
        ['work', null],
        ['work', null],
      ],
      ['项目'],
      'D:\\项目',
    ],
  )
}
export async function ancestor(crumbs, selected, calls) {
  check(
    'W11-054',
    [
      calls.at(-1),
      await crumbs.locator('button').allTextContents(),
      await current(crumbs),
      await selected.count(),
    ],
    [['drive', null], ['此电脑', 'D:\\'], ['D:\\'], 0],
  )
}
export async function home(crumbs, selected, calls) {
  check(
    'W11-052',
    [calls.slice(-2), await current(crumbs), await selected.innerText()],
    [
      [
        ['drive', null],
        [null, null],
      ],
      ['项目'],
      'D:\\项目',
    ],
  )
}

export async function late(p, old, aborted, reads) {
  check(
    'W11-047',
    [
      aborted,
      await reads(),
      await old.isChecked(),
      await recentPaths(p),
      await p.getByLabel('已选工作目录').innerText(),
    ],
    [true, 2, true, ['/d2'], '/d2'],
  )
}
export async function back(p, dir, dialog) {
  check(
    'W11-013',
    [
      await p.evaluate(() => history.state),
      await dir.evaluate((el) => el === document.activeElement),
      await dir.innerText(),
      await dialog.count(),
      await p.getByRole('radio').count(),
    ],
    [{ source: 'directory-fixture' }, true, '请选择目录', 0, 0],
  )
}
export async function held(p, close, confirm, input, create) {
  check(
    'W11-012',
    [
      await p.evaluate(() => [history.state?.directoryPicker, window.counters.writes]),
      await close.isVisible(),
      await close.isDisabled(),
      await input.inputValue(),
    ],
    [[true, 1], true, true, 'child'],
  )
  check(
    'W11-091',
    [
      await p.getByText('正在创建目录…').isVisible(),
      await create.isDisabled(),
      await input.isDisabled(),
      await confirm.isDisabled(),
      await button(p, '主目录').isDisabled(),
      await p.evaluate(() => window.counters.writes),
    ],
    [true, true, true, true, true, 1],
  )
}
export async function released(p, close, confirm, input, selected) {
  check(
    'W11-091',
    [
      await p.getByText('正在创建目录…').count(),
      await close.isEnabled(),
      await confirm.isEnabled(),
      await input.count(),
      await selected.innerText(),
      await p.evaluate(() => window.counters.writes),
    ],
    [0, true, true, 0, '/fixture/child', 1],
  )
}
export async function changed(dialog, selected, confirm, retry, calls) {
  check(
    'W11-072',
    [
      calls.at(-1),
      await dialog.getByLabel('当前目录').innerText(),
      await items(dialog),
      await selected.count(),
      await confirm.isDisabled(),
    ],
    [[null, 'page-a'], '/fixture', ['child'], 0, true],
  )
  check(
    'W11-075',
    [
      await dialog.getByText('目录已变化，请重新浏览。').isVisible(),
      await retry.isEnabled(),
      await button(dialog, '新建目录').isDisabled(),
      await confirm.isDisabled(),
    ],
    [true, true, true, true],
  )
}
export async function stalled(dialog, more, confirm, calls) {
  check(
    'W11-073',
    [
      calls.slice(1),
      await dialog.getByText('目录分页未推进。').isVisible(),
      await items(dialog),
      await more.count(),
      await confirm.isDisabled(),
    ],
    [
      [
        [null, 'page-a'],
        [null, 'page-a'],
      ],
      true,
      ['child'],
      0,
      true,
    ],
  )
}
export async function retried(selected, calls, writes) {
  check(
    'W11-077',
    [calls.slice(4), await selected.innerText(), writes.length],
    [
      [
        [null, 'page-b'],
        [null, 'page-b'],
        ['updated', null],
      ],
      '/fixture/child',
      0,
    ],
  )
}
export async function draft(input, create, requests) {
  check(
    'W11-084',
    [
      await input.inputValue(),
      await input.getAttribute('maxlength'),
      await input.getAttribute('autocomplete'),
      await create.isEnabled(),
      requests.length,
    ],
    ['  child  ', '255', 'off', true, 4],
  )
}
export async function created(dialog, input, selected, confirm, requests, connectionEpoch, writes) {
  check(
    'W11-089',
    [requests.filter((r) => r.name === 'child'), writes.length],
    [[{ connectionEpoch, parent: 'home', name: 'child' }], 0],
  )
  check(
    'W11-092',
    [
      await input.count(),
      await selected.innerText(),
      await current(dialog.locator('.breadcrumbs')),
      await button(dialog, '加载更多目录').count(),
      await confirm.isEnabled(),
      requests.length,
      writes.length,
    ],
    [0, '/fixture/child', ['child'], 0, true, 5, 0],
  )
}
export async function scroll(entries, crumbs, input, selected) {
  check(
    'W11-061',
    [
      await entries.evaluate((el) => el.scrollTop),
      await crumbs.evaluate(
        (el) => el.scrollLeft > 0 && Math.abs(el.scrollWidth - el.clientWidth - el.scrollLeft) < 1,
      ),
      await input.count(),
      await selected.innerText(),
    ],
    [0, true, 0, '/fixture/child'],
  )
}

export function scope(results) {
  // For each method in read, browse and mkdir order, identity, scope and abort
  // are invalidated before dispatch and after the server response.
  const deny = [0, 0, 0, 1, 1, 1].map((count) => [count, '连接或登录身份已变化。'])
  check('W11-021', results.slice(0, 6), deny)
  check('W11-022', results.slice(6, 12), deny)
  check('W11-023', results.slice(12), deny)
}
export function retries(calls, result) {
  check('W11-078', [calls.filter((name) => name === 'recent').length, result[0]], [2, '/recent'])
  check(
    'W11-079',
    [
      calls.filter((name) => name === 'tree').length,
      result[1],
      calls.filter((name) => name === 'mkdir').length,
      result[2],
    ],
    [2, '/fixture', 1, 0],
  )
}
