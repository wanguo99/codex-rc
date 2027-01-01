import { check } from './check.mjs'
const requests = new WeakMap()
export function record(page) {
  const calls = []
  requests.set(page, calls)
  page.on('request', (request) => {
    const url = new URL(request.url())
    const path = /\/targets\/(east|west)\/(scan|active-threads|threads)$/.exec(url.pathname)
    if (path)
      calls.push({
        target: path[1],
        kind: path[2],
        method: request.method(),
        params: Object.fromEntries(url.searchParams),
      })
  })
}
export function first(page) {
  const calls = requests.get(page).filter((r) => r.kind === 'threads')
  const params = { search: '', archived: 'false', limit: '30' }
  check(
    'W08-014',
    calls
      .slice(0, 2)
      .map((r) => [r.target, r.method, r.params])
      .sort(),
    [
      ['east', 'GET', params],
      ['west', 'GET', params],
    ],
  )
}

export async function scan(page, api, writes) {
  const calls = requests.get(page)
  // Scan completion publishes the active projection before the paged history request.
  await Promise.all(
    ['east', 'west'].map((target) => {
      if (calls.some((r) => r.target === target && r.kind === 'threads')) return
      return page.waitForRequest((r) => new URL(r.url()).pathname === api + '/targets/' + target + '/threads')
    }),
  )
  const order = (target) => calls.filter((r) => r.target === target).map((r) => r.method + ' ' + r.kind)
  const expected = ['POST scan', 'GET active-threads', 'GET threads']
  check(
    'W08-042',
    [await page.locator('.chat-empty').isVisible(), writes, order('east'), order('west')],
    [true, [api + '/targets/east/scan', api + '/targets/west/scan'], expected, expected],
  )
}
export async function limited(page, api, writes, filter) {
  check(
    'W08-043',
    [await filter.inputValue(), writes.slice(2), requests.get(page).filter((r) => r.kind === 'scan').length],
    ['east', [api + '/targets/east/scan'], 3],
  )
}

export async function archive(page, writes, empty) {
  const calls = requests.get(page).splice(0)
  const readonly = calls.every(
    (r) => r.kind === 'threads' && r.method === 'GET' && r.params.archived === 'true',
  )
  check(
    empty ? 'W08-046' : 'W08-044',
    [readonly, calls.length > 0, writes.length, await page.locator('.chat-empty').isVisible()],
    [true, true, 0, true],
  )
}
export async function pull(page, writes, way) {
  const id = { short: 'W08-051', cancel: 'W08-052', scrolled: 'W08-053' }[way]
  check(id, [await page.locator('.pull-refresh').count(), writes.length], [0, 0])
}
export async function pageEnd(options, reads, row) {
  check(options.hasTouch ? 'W08-061' : 'W08-060', [reads, await row.isVisible()], [1, true])
}
export async function empty(page, prompt, before, commands, life) {
  check(
    'W08-123',
    [
      await prompt.locator('h2').allTextContents(),
      await page.getByText('正在同步会话…', { exact: true }).count(),
      commands.length,
      life.length,
    ],
    [before ? ['你的远程工作台'] : [], 0, 0, 0],
  )
}

export async function recentEmpty(page, more, browse, confirm) {
  const hint = page.getByText('暂无常用目录，请使用「浏览目录」。', { exact: true })
  check(
    'W11-026',
    [
      await hint.isVisible(),
      await page.getByRole('radio').count(),
      await more.isEnabled(),
      await browse.isEnabled(),
      await confirm.isDisabled(),
    ],
    [true, 0, true, true, true],
  )
}
