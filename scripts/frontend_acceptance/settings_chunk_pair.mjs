import assert from 'node:assert/strict'
import { api, origin, narrow, password, login, fixture, button, pair, check } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

const { select, permit } = readerAccess()
async function run(page, writes, activate) {
  const setting = api + 'appearance'
  const chunk = (url) => url.origin === origin && /^\/assets\/SettingsDialog-[^/]+\.js$/.test(url.pathname)
  // A module preload and the import can request the same file separately.
  const loads = new Set(),
    failed = new Set()
  page.on('request', (req) => {
    if (chunk(new URL(req.url()))) loads.add(req)
  })
  page.on('requestfailed', (req) => {
    if (chunk(new URL(req.url()))) failed.add(req)
  })
  await page.goto(origin)
  const first = page.waitForResponse(api + 'targets')
  const { deviceId } = await login(page, 'admin', password, activate)
  const [target] = (await (await first).json()).items
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  select(api + 'targets/' + encodeURIComponent(target.id), await row.getAttribute('data-thread-id'))
  await activate(row.locator('.thread-row'))
  const input = page.locator('.composer textarea')
  await input.fill('合成编辑')
  if (narrow) {
    await activate(button(page, '返回会话列表'))
    await activate(button(page, '展开导航侧栏'))
  }
  assert.equal(loads.size, 0)
  const current = await page.locator('.workspace').elementHandle()
  const fault = page.waitForEvent('requestfailed', (req) => chunk(new URL(req.url())))
  const read = page.waitForResponse((r) => r.url() === setting && r.request().method() === 'GET')
  await page.route(chunk, (route) => route.abort('failed'))
  await activate(button(page, '系统设置'))
  const [r, missing] = await Promise.all([read, fault])
  const view = await r.json()
  assert.ok(
    r.ok() &&
      (await r.request().headerValue('x-rc-device')) === deviceId &&
      view.revision === 0 &&
      missing.method() === 'GET',
  )
  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
  )
  check(
    'W24-736',
    failed.has(missing) &&
      loads.size === failed.size &&
      [...loads].every((req) => failed.has(req) && req.url() === missing.url()) &&
      !(await page.getByRole('dialog', { name: '系统设置', exact: true }).count()) &&
      (await input.inputValue()) === '合成编辑' &&
      (await current.evaluate((el) => el.isConnected && !sessionStorage.getItem('codex-rc.startup-retry'))) &&
      !writes.includes(setting),
    '仅在浏览器阻断同源 SettingsDialog 脚本。H015 本机设备真实读取成功，面板未挂载，工作台文档和草稿保留，未进入首屏重试，未写个人设置',
  )
}
await pair(() => fixture(narrow, run, permit))
