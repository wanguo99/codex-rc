import assert from 'node:assert/strict'
import { mode, narrow, button, fixture, pair, check } from './registry_fixture.mjs'
import { attach, permit } from './status_controls_pair.mjs'
const s = {}
const exact = (root, text) => root.getByText(text, { exact: true })
async function run(page, writes, activate) {
  const control = page.waitForResponse((r) => r.ok() && r.url().endsWith('/control'))
  await attach(s, page, writes, activate)
  const data = await (await control).json()
  assert.ok(data.thread.id === s.id && data.epoch === s.epoch)
  const { base, strip, fold } = s
  const open = async () => {
    if ((await fold.count()) && (await fold.getAttribute('aria-expanded')) === 'false') await activate(fold)
  }
  await open()
  await exact(strip, '已连接').waitFor()
  const old = await strip.elementHandle()
  const row = page.locator('.thread-entry').filter({ has: exact(page, 'alpha current') })
  if (narrow) await activate(button(page, '返回会话列表'))
  else await activate(button(page, '搜索会话'))
  const input = page.getByRole('textbox', { name: '搜索会话', exact: true })
  // Before the search debounce replaces the catalog, narrow layouts return
  // to the still selected row. Its status must remain visible in the chat.
  const failureRead = page.waitForResponse(
    (r) => r.url().startsWith(base + '/threads?') && new URL(r.url()).searchParams.get('search') === 'alpha',
  )
  await input.fill('alpha')
  if (narrow) await activate(row)
  const failure = await failureRead
  assert.ok(failure.status() === (mode === 'python' ? 503 : 502) && !failure.headers()['x-rc-stub'])
  await open()
  await exact(strip, '连接不可用').waitFor()
  assert.ok(
    (await old.evaluate((el) => el.isConnected)) &&
      !(await exact(strip, '已连接').count()) &&
      (await s.model.isVisible()) &&
      !(await row.count()),
  )
  if (narrow) await activate(button(page, '返回会话列表'))
  const [ready] = await Promise.all([
    page.waitForResponse(
      (r) =>
        r.url().startsWith(base + '/threads?') &&
        new URL(r.url()).searchParams.get('search') === '' &&
        r.ok(),
    ),
    input.fill(''),
  ])
  const catalog = await ready.json()
  await row.waitFor()
  if (narrow) await activate(row)
  await open()
  await exact(strip, '已连接').waitFor()
  check(
    'W20-010',
    catalog.epoch === s.epoch &&
      catalog.threads.some((t) => t.id === s.id) &&
      !(await exact(strip, '连接不可用').count()) &&
      !s.writesOnly().length,
    '合成目标仅返回一类无效搜索页，服务真实 ' +
      failure.status() +
      '，保留控制快照但状态显示连接不可用，清空搜索恢复同代次目录后再显示已连接',
  )
}
await pair(() => fixture(narrow, run, (req) => permit(s, req)))
