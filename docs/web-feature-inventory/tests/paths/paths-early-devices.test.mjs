import { assert, button, field, focused, shell, test } from '../harness.mjs'
import { gone, phone, tick } from '../workbench.mjs'
import { connection, binding, getTarget } from '../connection-fixture.mjs'

const dialog = (p, name) => p.getByRole('dialog', { name, exact: true })
const second = 1650000542
const policy = { selfService: true, firstUseAvailable: true, canRememberPassword: true }
const endpoint = { linuxUser: 'fixture', address: '192.0.2.17', port: 22 }
async function management(t, mobile) {
  const { page: p, origin } = await shell(t, { user: 'fixture' }, mobile ? phone : {})
  const posts = []
  const detected = ['linux', 'windows']
  const state = {
    targetId: 'lab',
    binding,
    state: 'offline',
    recoveryPolicy: 'disabled',
    recoveryRevision: 1,
    connectionEpoch: 'e1',
  }
  await p.route(
    '**/api/v2/{enrollment-policy,approved-bindings,environment-requests,targets,ssh-host-check,targets/lab/credentials,targets/lab/status}',
    (r) => {
      const req = r.request()
      const path = new URL(req.url()).pathname.split('/').at(-1)
      const json = (value) => r.fulfill({ json: value })
      if (req.method() !== 'GET') posts.push([path, req.postDataJSON()])
      if (path === 'targets') return json({ items: [getTarget('lab')] })
      if (path === 'ssh-host-check')
        return json({
          sshPlatform: detected.shift(),
          confirmationId: 'fixture',
          fingerprint: 'fixture-placeholder',
        })
      if (path === 'enrollment-policy') return json(policy)
      if (path === 'credentials') return json({ active: null, candidate: null, canRememberPassword: true })
      if (path === 'status') return json(state)
      return json({ items: [] })
    },
  )
  await p.goto(origin)
  if (mobile) {
    await button(p, '展开导航侧栏').tap()
    await button(p, '连接管理').tap()
  } else await button(p, '连接管理').click()
  const panel = dialog(p, '连接管理')
  await panel.locator('.enrollment-toggle:enabled').waitFor()
  const add = button(panel, '添加 Codex 设备')
  const form = dialog(p, '新增 SSH 连接')
  const enter = async () => {
    await field(form, '主机 IP').fill(endpoint.address)
    await field(form, 'SSH 用户名').fill(endpoint.linuxUser)
    await field(form, 'SSH 密码').fill('fixture-local-only')
  }
  return { p, panel, add, form, enter, posts }
}

for (const mobile of [false, true]) {
  test(
    'detected SSH platform offers no manual choice and sends no login fields to the host check ' + mobile,
    async (t) => {
      const { p, add, form, enter, posts } = await management(t, mobile)
      const activate = (control) => (mobile ? control.tap() : control.click())
      await activate(add)
      await enter()
      await field(form, /记住 SSH 密码/).check()
      const confirm = dialog(p, '确认 SSH 主机')
      for (const [i, name] of ['Linux', 'Windows 原生'].entries()) {
        await activate(button(form, '验证并连接'))
        await confirm.getByText('目标系统 · ' + name, { exact: true }).waitFor()
        // CHECK path-early-platform-auto
        assert.equal(await confirm.getByRole('combobox').count(), 0)
        assert.equal(await confirm.locator('.fingerprint').innerText(), 'fixture-placeholder')
        assert.ok((await confirm.innerText()).includes(endpoint.address + ':22'))
        assert.ok(await button(confirm, '信任并连接').isEnabled())
        // CHECK path-early-platform-data
        assert.deepEqual(posts[i], ['ssh-host-check', endpoint])
        await activate(button(confirm, '取消'))
        await gone(confirm)
        await form.locator('fieldset:enabled').waitFor()
      }
      assert.equal(posts.length, 2)
    },
  )
}

test('enrollment desktop backdrop needs the full gesture and reopening clears sensitive input', async (t) => {
  const { p, add, form, enter, posts } = await management(t, false)
  await add.click()
  await enter()
  const rect = await form.boundingBox()
  const inside = [rect.x + 22, rect.y + 18]
  for (const [from, to] of [
    [inside, [2, 2]],
    [[2, 2], inside],
  ]) {
    await p.mouse.move(...from)
    await p.mouse.down()
    await p.mouse.move(...to)
    await p.mouse.up()
    // CHECK path-early-enroll-drag
    assert.equal(await field(form, 'SSH 密码').inputValue(), 'fixture-local-only')
  }
  await p.mouse.click(2, 2)
  await gone(form)
  await add.click()
  // CHECK path-early-enroll-scrim
  assert.equal(await field(form, 'SSH 密码').inputValue(), '')
  assert.deepEqual(posts, [])
})

for (const how of ['close', 'cancel', 'backdrop']) {
  test('phone ' + how + ' clears enrollment data before a fresh form', async (t) => {
    const { p, panel, add, form, enter, posts } = await management(t, true)
    await add.tap()
    await enter()
    await field(form, /记住 SSH 密码/).check()
    const method = form.getByLabel('SSH 认证方式')
    if (how === 'cancel') {
      await method.selectOption('private_key')
      await field(form, 'OpenSSH Ed25519 私钥').fill('synthetic-key-text')
      await field(form, /私钥解密口令/).fill('fixture-placeholder')
    }
    if (how === 'backdrop') await p.touchscreen.tap(3, 3)
    else await button(form, how === 'close' ? '关闭新增连接' : '取消').tap()
    await gone(form)
    assert.ok(await panel.isVisible())
    await add.tap()
    // CHECK path-early-enroll-reopen
    assert.equal(await method.inputValue(), 'password')
    assert.deepEqual(
      await Promise.all(
        ['主机 IP', 'SSH 用户名', 'SSH 密码'].map((label) => field(form, label).inputValue()),
      ),
      ['', '', ''],
    )
    assert.equal(await field(form, /记住 SSH 密码/).isChecked(), false)
    await method.selectOption('private_key')
    assert.equal(await field(form, 'OpenSSH Ed25519 私钥').inputValue(), '')
    assert.equal(await field(form, /私钥解密口令/).inputValue(), '')
    assert.deepEqual(posts, [])
  })
}

for (const platform of ['linux', 'windows']) {
  test(
    'connection details render the exact binding, host, port, public identifier and local verification time for ' +
      platform,
    async (t) => {
      const value = { ...binding, port: 2222, sshPlatform: platform }
      const {
        page: p,
        panel,
        box,
        details,
      } = await connection(t, {
        status: { binding: value, lastVerifiedAt: platform === 'windows' ? second : null },
      })
      await details()
      const cells = box.locator('.environment-controls > .connection-details')
      const timestamp =
        platform === 'windows'
          ? await p.evaluate((s) => new Date(s * 1000).toLocaleString(), second)
          : '尚未验证'
      // CHECK path-early-host-metadata
      assert.deepEqual(await cells.locator('dt').allInnerTexts(), ['SSH 地址', '上次验证', '主机指纹'])
      assert.deepEqual(await cells.locator('dd').allInnerTexts(), [
        value.linuxUser + '@' + value.address + ' · 2222' + (platform === 'windows' ? ' · Windows 原生' : ''),
        timestamp,
        value.hostFingerprint,
      ])
      await button(box, '关闭连接详情').click()
      await gone(box)
      await panel.locator('[data-state="pending"].device-summary-tile').click()
      const search = field(panel, '搜索连接')
      await search.fill('not-present')
      await panel.getByText('没有符合条件的连接。', { exact: true }).waitFor()
      // CHECK path-early-device-no-hit
      assert.equal(await search.inputValue(), 'not-present')
      assert.equal(
        await panel.locator('[data-state="pending"].device-summary-tile').getAttribute('aria-pressed'),
        'true',
      )
      assert.equal(await panel.getByText('还没有 SSH 连接', { exact: true }).count(), 0)
      assert.equal(await panel.locator('article.environment-card').count(), 1)
      await p.evaluate(() => {
        window.escapeCount = 0
        document.addEventListener('keydown', (e) => {
          if (e.key === 'Escape') window.escapeCount++
        })
      })
      await search.press('Escape')
      await gone(panel)
      // CHECK path-early-search-escape
      assert.equal(await p.evaluate(() => window.escapeCount), 0)
    },
  )
}

for (const mobile of [false, true]) {
  test(
    'closing details aborts both reads, restores the row control and clears the password before reopening ' +
      mobile,
    async (t) => {
      const { p, panel, posts } = await management(t, mobile)
      const activate = (c) => (mobile ? c.tap() : c.click())
      const open = button(panel.locator('[data-environment-id="lab"]'), '详情')
      const box = dialog(p, '连接详情')
      const close = button(box, '关闭连接详情')
      const password = field(box, 'SSH 密码')
      await activate(open)
      await password.fill('fixture-only')
      await activate(close)
      await gone(box)
      await tick(p)
      // CHECK path-early-device-return
      assert.ok(await focused(open))
      await p.evaluate(() => {
        const native = window.fetch.bind(window)
        window.holds = {}
        window.fetch = (path, init) => {
          if (!/\/targets\/lab\/(credentials|status)$/.test(String(path))) return native(path, init)
          window.holds[String(path).split('/').at(-1)] = init.signal
          return new Promise((resolve, reject) =>
            init.signal.addEventListener('abort', () => reject(init.signal.reason), { once: true }),
          )
        }
        window.restore = () => {
          window.fetch = native
        }
      })
      await activate(open)
      await p.waitForFunction(() => !!window.holds.credentials && !!window.holds.status)
      assert.equal(await p.evaluate(() => Object.values(window.holds).some((s) => s.aborted)), false)
      await activate(close)
      await gone(box)
      // CHECK path-early-device-abort
      assert.deepEqual(await p.evaluate(() => Object.values(window.holds).map((s) => s.aborted)), [
        true,
        true,
      ])
      await p.evaluate(() => window.restore())
      await activate(open)
      // CHECK path-early-device-reset
      assert.equal(await password.inputValue(), '')
      assert.deepEqual(posts, [])
    },
  )
}
