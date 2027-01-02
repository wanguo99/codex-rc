import { getTarget } from './connection-fixture.mjs'
import { active, assert, button, field, shell, test } from './harness.mjs'
import { phone, tick } from './workbench.mjs'

const invite = '#account=invite&username=example&code=' + 'a'.repeat(36)
const ask = '/?view=source&register=1'
const registration = (p) => p.getByRole('heading', { name: '注册普通账号' })
const invitation = (p) => p.getByRole('heading', { name: '接受注册邀请' })
const link = (p) => p.getByRole('link', { name: '注册账号' })
const noTickets = (calls) => calls.every((key) => !key.startsWith('POST auth/'))

test('an invitation on a public registration URL wins once and leaves the query for the next mount', async (t) => {
  const { page: p, origin, calls, login } = await shell(t, {}, phone)
  await p.goto(origin + ask + invite)
  await invitation(p).waitFor()
  // CHECK probes-early-invitation-priority
  assert.equal(p.url(), origin + '/login' + ask.slice(1))
  assert.equal(await field(p, '用户名').inputValue(), 'example')
  assert.equal(await registration(p).count(), 0)
  assert.equal(await link(p).count(), 0)
  await button(p, '返回登录').tap()
  await login.waitFor()
  // CHECK probes-early-register-after-cancel
  assert.equal(p.url(), origin + '/login' + ask.slice(1))
  assert.ok(await link(p).isVisible())
  assert.equal(await registration(p).count(), 0)
  await p.reload()
  await registration(p).waitFor()
  assert.equal(await field(p, '用户名').inputValue(), '')
  assert.equal(p.url(), origin + '/login?view=source')
  assert.ok(noTickets(calls))
})

test('even an invalid invitation consumes only the fragment and blocks registration on that visit', async (t) => {
  const { page: p, origin, login, calls } = await shell(t)
  await p.goto(origin + ask + '#account=invite&username=example&code=short')
  await login.waitFor()
  await tick(p)
  // CHECK probes-early-invitation-invalid-priority
  assert.equal(p.url(), origin + '/login' + ask.slice(1))
  assert.ok(await link(p).isVisible())
  assert.equal(await invitation(p).count(), 0)
  assert.equal(await registration(p).count(), 0)
  await link(p).click()
  await registration(p).waitFor()
  assert.equal(p.url(), origin + '/login' + ask.slice(1))
  assert.ok(noTickets(calls))
})

test('with public registration disabled a guest still has recovery and can open invitations', async (t) => {
  const {
    page: p,
    origin,
    login,
    calls,
  } = await shell(t, { session: { publicRegistration: undefined } }, phone)
  await p.goto(origin + ask)
  await login.waitFor()
  await tick(p)
  // CHECK probes-early-register-unavailable
  assert.equal(p.url(), origin + '/login' + ask.slice(1))
  assert.equal(await registration(p).count(), 0)
  assert.equal(await link(p).count(), 0)
  assert.ok(await button(p, '忘记密码').isEnabled())
  await p.evaluate((fragment) => {
    location.hash = fragment
  }, invite)
  await invitation(p).waitFor()
  // CHECK probes-early-register-independent-invite
  assert.equal(p.url(), origin + '/login' + ask.slice(1))
  assert.equal(await field(p, '用户名').inputValue(), 'example')
  assert.ok(noTickets(calls))
})

for (const initial of [false, true]) {
  test(
    'already authenticated phone user ignores both registration and valid invitation, password change=' +
      initial,
    async (t) => {
      const {
        page: p,
        origin,
        calls,
        workspace,
      } = await shell(t, { user: 'viewer', initial, session: { canOffboard: undefined } }, phone)
      await p.goto(origin + ask + invite)
      if (initial) await p.getByRole('heading', { name: '设置新密码' }).waitFor()
      else await workspace.waitFor()
      await p.evaluate((fragment) => {
        location.hash = fragment
      }, invite)
      await p.waitForFunction(() => !location.hash)
      // CHECK probes-early-invite-authenticated
      assert.equal(p.url(), origin + ask)
      assert.equal(await invitation(p).count(), 0)
      assert.equal(await registration(p).count(), 0)
      assert.equal(await link(p).count(), 0)
      assert.equal(await button(p, '忘记密码').count(), 0)
      assert.ok(noTickets(calls))
      if (initial) {
        // CHECK probes-early-invite-restricted
        assert.ok(await button(p, '退出登录').isVisible())
        assert.equal(await workspace.count(), 0)
        assert.equal(await button(p, '展开导航侧栏').count(), 0)
        assert.ok(!calls.includes('GET targets'))
      } else {
        await button(p, '展开导航侧栏').tap()
        const drawer = p.getByRole('dialog', { name: '导航侧栏' })
        await drawer.waitFor()
        // CHECK probes-early-ordinary-sidebar
        assert.deepEqual(
          await drawer
            .locator('nav.rail-primary button')
            .evaluateAll((nodes) => nodes.map((node) => node.getAttribute('aria-label'))),
          ['会话列表', '连接管理', '使用教程', '系统设置'],
        )
        assert.equal(await button(drawer, '用户管理').count(), 0)
        assert.ok(!calls.some((key) => key.includes('admin/')))
      }
    },
  )
}

for (const registered of [false, true]) {
  test(
    'phone empty-list shortcut distinguishes no device from only offline devices, registered=' + registered,
    async (t) => {
      const {
        page: p,
        origin,
        calls,
      } = await shell(t, { user: 'viewer', session: { canOffboard: undefined } }, phone)
      const read = []
      await p.route('**/api/v2/targets', (r) =>
        r.fulfill({ json: { items: registered ? [getTarget('lab')] : [] } }),
      )
      await p.route('**/api/v2/{enrollment-policy,approved-bindings,environment-requests}', (r) => {
        const endpoint = new URL(r.request().url()).pathname.split('/').at(-1)
        read.push([r.request().method(), endpoint])
        return r.fulfill({
          json:
            endpoint === 'enrollment-policy' ? { selfService: true, firstUseAvailable: true } : { items: [] },
        })
      })
      await p.goto(origin)
      const shortcut = button(
        p.locator('.connections-empty'),
        registered ? '前往连接管理' : '添加 Codex 设备',
      )
      await shortcut.waitFor()
      assert.equal(read.length, 0)
      await shortcut.tap()
      const panel = p.getByRole('dialog', { name: '连接管理', exact: true })
      const creation = p.getByRole('dialog', { name: '新增 SSH 连接', exact: true })
      if (registered) {
        await panel.locator('.environment-card[data-environment-id="lab"]').waitFor()
        await panel.locator('.enrollment-toggle:enabled').waitFor()
        // CHECK probes-early-offline-only-phone
        assert.equal(await creation.count(), 0)
        assert.ok(await button(panel, '添加 Codex 设备').isEnabled())
      } else {
        await creation.waitFor()
        // CHECK probes-early-first-add-phone
        assert.equal(await field(creation, '主机 IP').inputValue(), '')
        assert.equal(await field(creation, 'SSH 用户名').inputValue(), '')
        await button(creation, '取消').tap()
        await creation.waitFor({ state: 'detached' })
      }
      assert.deepEqual(read.sort(), [
        ['GET', 'approved-bindings'],
        ['GET', 'enrollment-policy'],
        ['GET', 'environment-requests'],
      ])
      await button(panel, '关闭管理面板').tap()
      await panel.waitFor({ state: 'detached' })
      // CHECK probes-early-empty-mobile-focus
      await active(shortcut)
      assert.ok(calls.every((key) => !key.startsWith('POST ')))
      assert.equal(await p.getByRole('dialog', { name: '导航侧栏' }).count(), 0)
    },
  )
}
