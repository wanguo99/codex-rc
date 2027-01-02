import { api, narrow, password, origin, login, fixture, pair, check } from './registry_fixture.mjs'

async function run(page, writes, activate) {
  await page.goto(origin)
  const url = api + 'targets'
  const list = page.waitForResponse(url)
  await login(page, 'admin', password, activate)
  const initial = await list
  const { items } = await initial.json()
  const device = initial.request().headers()['x-rc-device']
  if (items.length !== 1 || !device) throw new Error('scope')
  const row = (name) =>
    page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + name, { exact: true }) })
  const current = row('current'),
    history = row('history')
  await current.waitFor()
  await history.waitFor()
  const intact = async () => (await current.isVisible()) && (await history.isVisible())
  const message = '受控的设备目录刷新冲突'
  const error = page.getByRole('alert').filter({ hasText: message })
  const observed = []
  page.on('response', (r) => {
    if (r.url() === url) observed.push(r)
  })
  await page.evaluate(
    ({ url, message }) => {
      const fetch = window.fetch
      let once = true
      const gate = new Promise((resolve) => {
        window.allowCatalog = resolve
      })
      window.fetch = async (input, init) => {
        const answer = await fetch(input, init)
        if (new URL(input, location.href).href === url && init?.method === 'GET' && answer.ok) {
          if (!once) {
            await gate
            return answer
          }
          once = false
          await answer.json()
          return new Response(JSON.stringify({ detail: message, requestId: 'invalid-id' }), {
            status: 409,
            headers: { 'Content-Type': 'application/json' },
          })
        }
        return answer
      }
    },
    { url, message },
  )
  await error.waitFor({ timeout: 20000 })
  const matched = async (r) =>
    r.status() === 200 &&
    r.request().method() === 'GET' &&
    r.request().headers()['x-rc-device'] === device &&
    (await r.json()).items.some((x) => x.id === items[0].id && x.connectionState === 'online')
  const retained = await intact()
  const invalid = (await error.innerText()) === message
  await page.evaluate(() => window.allowCatalog())
  await error.waitFor({ state: 'hidden', timeout: 20000 })
  check(
    'W22-207',
    retained &&
      (await intact()) &&
      writes.length === 1 &&
      observed.length >= 2 &&
      (await matched(observed[0])) &&
      (await matched(observed[1])),
    '同一账号的真实 H045 定时刷新，第一次仅浏览器交付为普通 409。错误可见时活跃和历史两行均保留，下一次真实刷新清除错误，无登录外写请求',
  )
  check('W22-156.invalid', invalid, '受控无效请求号没有附加到设备清单读取错误')
}
await pair(() => fixture(narrow, run))
