import { check } from './check.mjs'

const timing = (page) => page.evaluate(() => JSON.parse(sessionStorage.getItem('fixtureRetryCount') || '[]'))
export async function timers(page) {
  await page.addInitScript(() => {
    const set = window.setTimeout
    window.setTimeout = (callback, ms, ...args) => {
      if (ms !== 1500) return set(callback, ms, ...args)
      return set(() => {
        const key = 'fixtureRetryCount'
        const times = JSON.parse(sessionStorage.getItem(key) || '[]')
        sessionStorage.setItem(key, JSON.stringify([...times, ms]))
        callback(...args)
      }, ms)
    }
  })
}
const navigations = new WeakMap()
export async function manual(page, label, count, retry, link) {
  const id = label === '入口' ? 'W01-007' : 'W01-010'
  check(id, [await timing(page), count, retry], [[1500], 2, '1'])
  const stop = 'W01-008'
  check(
    stop,
    [await page.getByRole('status').textContent(), await link.isVisible(), await link.getAttribute('href')],
    [label === '入口' ? '工作台入口加载失败，请重新加载。' : '工作台资源未加载。', true, ''],
  )
  const current = page.url(),
    requests = []
  page.on('request', (r) => {
    if (r.isNavigationRequest()) requests.push(r.url())
  })
  navigations.set(page, { current, requests })
}
export async function recovered(page, login, label, retry) {
  const { current, requests } = navigations.get(page)
  const id = 'W01-005'
  check(id, [requests, await login.isVisible()], [[current], true])
  const clear = 'W01-012'
  check(clear, [retry, await timing(page)], [null, [1500]])
}
export async function quota(page, pattern, login, hits) {
  const id = pattern.includes('index-') ? 'W01-028' : 'W01-029'
  check(id, [await timing(page), hits, await login.isVisible()], [[1500, 1500], 3, true])
}
export async function before(page, login, workspace) {
  const id = 'W01-016'
  check(
    id,
    [
      await page.locator('[data-codex-startup]').isVisible(),
      await login.count(),
      await workspace.count(),
      await page.evaluate(() => window.seen.map((x) => x.url)),
    ],
    [true, 0, 0, ['/api/v2/deployment', '/api/v2/auth/session?capabilities=browser-login']],
  )
  const capability = 'W01-018'
  check(capability, await page.evaluate(() => window.seen.find((x) => x.url.includes('capabilities'))), {
    url: '/api/v2/auth/session?capabilities=browser-login',
    credentials: 'omit',
    cache: 'no-store',
  })
}
export function matrix([deployment, login]) {
  const terminal = 'W01-017'
  check(terminal, deployment, [
    true,
    false,
    false,
    ...Array(10).fill('incompatible'),
    ...Array(3).fill('offline'),
  ])
  const shared = 'W01-018'
  check(shared, login, [true, false, false, ...Array(4).fill('incompatible')])
}
export async function incompatible(page, message, calls, login) {
  const id = 'W01-022'
  check(
    id,
    [
      await message.isVisible(),
      await login.count(),
      await page.locator('.workspace').count(),
      calls.filter((x) => x === 'GET auth/session').length,
    ],
    [true, 0, 0, 2],
  )
}
export async function recognized(login, calls) {
  const id = 'W01-022'
  check(
    id,
    [
      await login.isVisible(),
      calls.filter((x) => x === 'GET deployment').length >= 3,
      calls.filter((x) => x === 'GET auth/session').length >= 4,
    ],
    [true, true, true],
  )
}
function layout(page) {
  return page.locator('[data-codex-startup]').evaluate((el) => {
    const rects = ['strong', 'p', 'a'].map((tag) => el.querySelector(tag).getBoundingClientRect())
    return [
      rects.every((r) => r.width > 0 && r.height > 0 && Math.abs(r.x + r.width / 2 - innerWidth / 2) <= 2),
      Math.abs((rects[0].y + rects[2].bottom - innerHeight) / 2) <= 2,
      el.querySelector('strong').textContent,
    ]
  })
}
export async function pending(shell, t, publicPage) {
  const { page, origin, workspace } = await shell(
    t,
    { user: 'fixture-gate' },
    { viewport: { width: 390, height: 844 } },
  )
  // A preloaded shared dependency can be fetched again by WebKit. Block
  // precisely the lazy workspace entry, including any premature preload.
  const script = (url) => url.origin === origin && /^\/assets\/SessionWorkspace-[^/]+\.js$/.test(url.pathname)
  const anonymous = await publicPage.evaluate(() =>
    performance.getEntriesByType('resource').map((entry) => entry.name),
  )
  const identity = Promise.withResolvers(),
    module = Promise.withResolvers()
  const scripts = []
  await page.route(
    '**/api/v2/auth/session',
    async (route) => {
      await identity.promise
      await route.fallback()
    },
    { times: 1 },
  )
  const started = page.waitForRequest('**/api/v2/auth/session')
  await page.route(script, async (route) => {
    scripts.push(route.request().url())
    await module.promise
    await route.fallback()
  })
  try {
    await page.goto(origin)
    await started
    const id = 'W01-023'
    check(id, [await layout(page), await workspace.count()], [[true, true, 'Codex RC'], 0])
    check('W01-024', [anonymous.some((url) => script(new URL(url))), scripts.length], [false, 0])
    const fetched = page.waitForRequest((request) => script(new URL(request.url())))
    identity.resolve()
    await fetched
    await page.waitForFunction(() => document.title === 'fixture-gate · Codex RC')
    const deferred = 'W01-024'
    check(
      deferred,
      [
        await layout(page),
        await workspace.count(),
        scripts.length > 0,
        scripts.every((url) => script(new URL(url)) && !anonymous.includes(url)),
      ],
      [[true, true, 'Codex RC'], 0, true, true],
    )
  } finally {
    identity.resolve()
    module.resolve()
  }
  await workspace.waitFor()
  const shown = 'W01-024'
  check(shown, [await workspace.isVisible(), await page.locator('[data-codex-startup]').count()], [true, 0])
}

export async function focus(page, link) {
  const id = 'W01-030'
  check(
    id,
    [
      await link.evaluate((el) => el === document.activeElement),
      await link.getAttribute('href'),
      await page.getByText(/正在自动重连/).isVisible(),
    ],
    [true, '', true],
  )
}
