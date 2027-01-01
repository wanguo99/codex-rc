import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })

// The normal TargetView includes unconfigured owners both with and without a binding.
// Only the server can establish the binding. Keep this fixture on the public response shape.
const offline = {
  kind: 'ssh',
  status: 'unconfigured',
  role: 'owner',
  manageable: false,
  configRevision: 1,
  connectionState: 'offline',
  lastVerifiedAt: null,
  terminalRestricted: false,
}
const summaries = [
  { ...offline, id: 'read', label: '只读连接', role: 'read' },
  { ...offline, id: 'placeholder', label: '待配置连接' },
  { ...offline, id: 'retired', label: '已停用连接', status: 'disabled' },
]
const control = { ...offline, id: 'bound', label: '可管理连接', manageable: true, lastVerifiedAt: 1765100000 }
// A previously verified offline card reads H079 on mount. The generic workspace
// fixture only supplies socket metadata, which would raise an unrelated alert.
const controlStatus = {
  targetId: control.id,
  state: control.connectionState,
  lastVerifiedAt: control.lastVerifiedAt,
  operationId: null,
  errorCode: null,
  binding: {
    id: 'test-binding',
    targetId: control.id,
    label: control.label,
    address: '192.0.2.42',
    port: 22,
    linuxUser: 'fixture-user',
    socketPath: '/synthetic/control.sock',
    hostFingerprint: 'synthetic-pin',
  },
}

async function verify(context, touch) {
  const { page, origin, api, targets } = context
  const activate = (item) => (touch ? item.tap() : item.click())
  const base = api + '/targets'
  const unexpected = []
  const writes = []
  const errors = []
  let owner = control
  page.setDefaultTimeout(9000)
  page.on('pageerror', (error) => errors.push(error.name))
  await page.route(
    (url) => url.origin === origin && (url.pathname === base || url.pathname.startsWith(base + '/')),
    (route) => {
      const req = route.request()
      const path = new URL(req.url()).pathname
      if (path === base && req.method() === 'GET') {
        context.reads.push(path)
        return route.fulfill({ json: { items: [...targets, ...summaries, owner] } })
      }
      const [, id, action] = path.slice(base.length).split('/')
      if (summaries.some((row) => row.id === id) || (id === owner.id && !owner.manageable)) {
        unexpected.push([req.method(), id, action])
        return route.fulfill({ status: 404, json: { detail: '仅提供摘要' } })
      }
      if (req.method() === 'GET' && path === base + '/bound/status') {
        return route.fulfill({ json: controlStatus })
      }
      if (req.method() !== 'GET') {
        const body = req.postDataJSON() ?? {}
        writes.push([req.method(), path, Object.keys(body)])
        return route.fulfill({ status: 409, json: { detail: '合成连接尚未就绪' } })
      }
      return route.fallback()
    },
  )
  await loginWorkspace(context)
  if (touch) await activate(button(page, '展开导航侧栏'))
  await activate(button(page, '连接管理'))
  const panel = page.getByRole('dialog', { name: '连接管理', exact: true })
  const card = (row) => panel.getByRole('article', { name: row.label, exact: true })
  const tile = (state) => panel.locator('.device-summary-tile[data-state="' + state + '"]')
  await card(control).waitFor()
  assert.equal(await panel.getByRole('article').count(), 6)
  assert.equal(await tile('pending').locator('strong').textContent(), '4')
  assert.equal(await tile('online').locator('strong').textContent(), '2')
  await activate(tile('online'))
  assert.equal(await panel.getByRole('article').count(), 2)
  assert.ok(await button(card(targets[0]), '查看会话').isEnabled())
  for (const row of summaries) assert.equal(await card(row).count(), 0)
  await activate(tile('pending'))
  assert.equal(await panel.getByRole('article').count(), 4)
  async function assertSummary(row) {
    const summary = card(row)
    await summary.waitFor()
    const state = summary.locator('.device-state')
    assert.equal(await state.innerText(), row.status === 'disabled' ? '已停用' : '未连接')
    assert.equal(await summary.locator('.device-meta').innerText(), 'SSH · 尚未验证')
    assert.equal(await summary.locator('button, a, input, [role="button"], [tabindex="0"]').count(), 0)
    await activate(summary.getByText(row.label, { exact: true }))
    assert.equal(await page.getByRole('dialog', { name: '连接详情' }).count(), 0)
  }
  for (const row of summaries) await assertSummary(row)
  const bound = card(control)
  assert.match(await bound.locator('.device-meta').innerText(), /^SSH · 上次验证 .+/)
  assert.ok(await button(bound, '详情').isEnabled())
  assert.ok(await button(bound, '断开').isDisabled())
  const connect = button(bound, '连接')
  assert.ok(await connect.isEnabled())
  assert.deepEqual(writes, [])
  assert.deepEqual(unexpected, [])
  const alert = bound.getByRole('alert')
  assert.equal(await alert.count(), 0)
  const reconnect = base + '/bound/reconnect'
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url() === origin + reconnect && r.request().method() === 'POST'),
    alert.waitFor(),
    activate(connect),
  ])
  assert.equal(response.status(), 409)
  const { operationId } = response.request().postDataJSON()
  assert.ok(typeof operationId === 'string' && operationId.length > 0)
  assert.equal(await alert.innerText(), '合成连接尚未就绪（操作 ID：' + operationId + '）')
  const expected = [['POST', reconnect, ['operationId']]]
  assert.deepEqual(writes, expected)
  assert.deepEqual(unexpected, [])

  // A new list response keeps the same ID but removes the binding, verified time and actions.
  owner = { ...offline, id: control.id, label: '转为只读', role: 'read' }
  await activate(button(panel, '刷新连接列表'))
  await assertSummary(owner)
  assert.equal(await card(owner).getByRole('alert').count(), 0)
  assert.equal(await tile('pending').locator('strong').textContent(), '4')
  assert.deepEqual(writes, expected)
  assert.deepEqual(unexpected, [])
  assert.deepEqual(errors, [])
}

for (const touch of [false, true]) {
  test(
    'F04-007 visible summaries and an explicitly reconnectable owner · ' + (touch ? 'touch' : 'desktop'),
    () =>
      withWorkspaceFixture((context) => verify(context, touch), {
        hasTouch: touch,
        viewport: touch ? { width: 390, height: 844 } : { width: 1360, height: 840 },
      }),
  )
}
