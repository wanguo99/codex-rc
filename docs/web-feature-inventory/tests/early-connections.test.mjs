import { test, assert, button, field, shell } from './harness.mjs'
import { connection, getTarget, binding } from './connection-fixture.mjs'

const saved = { revision: 'synthetic-revision' }
async function mobile(t) {
  const { page: p, origin } = await shell(
    t,
    { user: 'fixture' },
    { hasTouch: true, viewport: { width: 390, height: 844 } },
  )
  const items = [getTarget('lab', 'online'), getTarget('offline'), getTarget('error', 'failed')]
  const writes = []
  let reads = 0
  const state = {
    targetId: 'lab',
    binding,
    state: 'online',
    connectionEpoch: 'fixture-epoch',
    recoveryPolicy: 'disabled',
    recoveryRevision: 1,
  }
  await p.route('**/api/v2/{approved-bindings,environment-requests,enrollment-policy}', (r) =>
    r.fulfill({ json: { items: [], selfService: true } }),
  )
  await p.route('**/api/v2/targets', (r) => {
    reads++
    return r.fulfill({ json: { items } })
  })
  await p.route('**/api/v2/targets/lab/{disconnect,status,credentials,reconnect}', (r) => {
    const path = new URL(r.request().url()).pathname.split('/').at(-1)
    if (path === 'credentials')
      return r.fulfill({ json: { active: null, candidate: null, canRememberPassword: true } })
    if (r.request().method() === 'POST') {
      writes.push(path)
      items[0].connectionState = state.state = path === 'disconnect' ? 'offline' : 'online'
    }
    return r.fulfill({ json: state })
  })
  await p.goto(origin)
  const open = async () => {
    await button(p, '展开导航侧栏').tap()
    await button(p, '连接管理').tap()
    await p.locator('.environment-refresh:enabled').waitFor()
  }
  await open()
  const panel = p.getByRole('dialog', { name: '连接管理', exact: true })
  const row = panel.locator('[data-environment-id="lab"]')
  return { p, panel, row, writes, reads: () => reads, open }
}

test('touch status filters, refresh, mobile dialog layout and panel exits', async (t) => {
  const { p, panel, row, reads, open } = await mobile(t)
  const tile = (type) => panel.locator('.device-summary-tile[data-state="' + type + '"]')
  const before = reads()
  await button(panel, '刷新连接列表').tap()
  await p.locator('.environment-refresh:enabled').waitFor()
  // CHECK early-connect-refresh
  assert.ok(reads() > before)
  const bounds = await Promise.all(['all', 'online', 'pending'].map((k) => tile(k).boundingBox()))
  // CHECK early-connect-columns
  assert.equal(bounds[0].y, bounds[1].y)
  assert.ok(bounds[2].y > bounds[0].y && bounds[0].height >= 44)
  for (const [kind, key] of [
    ['online', 'lab'],
    ['pending', 'offline'],
    ['failed', 'error'],
    ['all', null],
  ]) {
    await tile(kind).tap()
    // CHECK early-connect-filter
    assert.equal(await tile(kind).getAttribute('aria-pressed'), 'true')
    assert.equal(await panel.locator('[data-environment-id]').count(), 3)
    const cards = panel.locator('[data-environment-id]:visible')
    assert.equal(await cards.count(), key ? 1 : 3)
    if (key) assert.equal(await cards.first().getAttribute('data-environment-id'), key)
  }
  await button(row, '详情').tap()
  const box = p.getByRole('dialog', { name: '连接详情', exact: true })
  const summary = box.locator('.connection-diagnostics>summary')
  await summary.tap()
  // CHECK early-connect-touch-detail
  await box.locator('.connection-diagnostics[open]').waitFor()
  const rows = box.locator('.connection-diagnostics dl>div')
  // CHECK early-connect-detail-column
  assert.equal((await rows.nth(0).boundingBox()).x, (await rows.nth(1).boundingBox()).x)
  await summary.tap()
  // CHECK early-connect-touch-diagnostics
  await box.locator('.connection-diagnostics:not([open])').waitFor()
  await button(box, '关闭连接详情').tap()
  // CHECK early-connect-touch-dismiss
  await box.waitFor({ state: 'detached' })
  await button(row, '详情').tap()
  await box.waitFor()
  await p.touchscreen.tap(3, 3)
  // CHECK early-connect-touch-bg
  await box.waitFor({ state: 'detached' })
  await button(panel, '关闭管理面板').tap()
  // CHECK early-connect-touch-close
  await panel.waitFor({ state: 'detached' })
  await open()
  await p.touchscreen.tap(4, 4)
  // CHECK early-connect-touch-scrim
  await panel.waitFor({ state: 'detached' })
})

test('mobile disconnect requires its own confirmation, then reconnect and inspect sessions', async (t) => {
  const { p, panel, row, writes } = await mobile(t)
  const confirm = p.getByRole('dialog', { name: '断开连接' })
  for (const how of ['cancel', 'backdrop', 'accept']) {
    await button(row, '断开').tap()
    // CHECK early-connect-touch-ask
    await confirm.waitFor()
    if (how === 'cancel') await button(confirm, '取消').tap()
    else if (how === 'backdrop') await p.touchscreen.tap(3, 3)
    else await button(confirm, '断开连接').tap()
    await confirm.waitFor({ state: 'detached' })
    // CHECK early-connect-touch-cancel
    if (how !== 'accept') assert.deepEqual(writes, [])
  }
  await button(row, '连接').tap()
  await button(row, '查看会话').tap()
  // CHECK early-connect-touch-write
  assert.deepEqual(writes, ['disconnect', 'reconnect'])
  await panel.waitFor({ state: 'detached' })
})

test('keyboard diagnostics, search exit and temporary drafts across authentication modes', async (t) => {
  const { box, panel, details, writes } = await connection(t)
  await details()
  const summary = box.locator('.connection-diagnostics>summary')
  for (const key of ['Enter', 'Space']) {
    await summary.press(key)
    // CHECK early-connect-diagnostics
    await box.locator('.connection-diagnostics[open]').waitFor()
    await summary.press(key)
    await box.locator('.connection-diagnostics:not([open])').waitFor()
  }
  const method = box.getByLabel('SSH 认证方式')
  const keep = field(box, /记住 SSH 密码/)
  const pass = field(box, 'SSH 密码')
  await keep.check()
  await pass.fill('fixture-only')
  await method.selectOption('private_key')
  const key = field(box, 'OpenSSH Ed25519 私钥')
  await key.fill('fixture-only')
  await key.press('Enter')
  // CHECK early-connect-key-enter
  assert.ok((await key.inputValue()).includes('\n'))
  await method.selectOption('password')
  // CHECK early-connect-remember
  assert.ok(await keep.isChecked())
  assert.equal(await pass.inputValue(), '')
  await method.selectOption('dedicated')
  await button(box, '登记已有公钥').click()
  const pub = field(box, 'Ed25519 公钥')
  await pub.fill('fixture-only')
  await pub.press('Enter')
  await method.selectOption('password')
  await method.selectOption('dedicated')
  // CHECK early-connect-public-draft
  assert.equal(await pub.inputValue(), 'fixture-only')
  assert.deepEqual(writes, [])
  await button(box, '改名').click()
  const label = field(box, '连接显示名')
  await label.fill('   ')
  assert.ok(await button(box, '保存名称').isDisabled())
  await label.press('Escape')
  // CHECK early-connect-cancel-name
  await box.waitFor({ state: 'detached' })
  const search = field(panel, '搜索连接')
  await search.fill('lab')
  await search.press('Escape')
  // CHECK early-connect-search-escape
  await panel.waitFor({ state: 'detached' })
})

test('a late credentials read respects manual choice and credentials disappearing clears saved mode', async (t) => {
  const { page: p, box, details, keys } = await connection(t, { keys: { savedPassword: saved } })
  await p.clock.install()
  const seen = Promise.withResolvers(),
    release = Promise.withResolvers()
  const endpoint = '**/api/v2/targets/lab/credentials'
  await p.route(
    endpoint,
    async (r) => {
      seen.resolve()
      await release.promise
      await r.fallback()
    },
    { times: 1 },
  )
  await details()
  await seen.promise
  const method = box.getByLabel('SSH 认证方式')
  await method.selectOption('private_key')
  release.resolve()
  await button(box, '忘记密码').waitFor()
  // CHECK early-connect-chosen
  assert.equal(await method.inputValue(), 'private_key')
  await method.selectOption('saved_password')
  keys.savedPassword = null
  await Promise.all([p.waitForResponse(endpoint), p.clock.fastForward(31000)])
  await field(box, 'SSH 密码').waitFor()
  // CHECK early-connect-revert
  assert.equal(await method.inputValue(), 'password')
  assert.equal(await method.locator('[value=saved_password]').count(), 0)
})
