import { test, assert, field, button } from './harness.mjs'
import { binding, connection, getTarget } from './connection-fixture.mjs'
import { phone, workbench } from './workbench.mjs'

test('device search and connection state filters intersect and retain the original counts', async (t) => {
  const { page, panel, row } = await connection(t, {
    others: [
      { ...getTarget('frozen', 'online'), status: 'disabled' },
      { ...getTarget('other', 'failed'), label: 'Other', lastVerifiedAt: 1000 },
      { ...getTarget('green', 'online'), label: 'LAB branch' },
    ],
  })
  await row.waitFor()
  const tile = (kind) => panel.locator('.device-summary-tile[data-state=' + kind + ']')
  const visible = () =>
    panel
      .locator('article.environment-card:visible')
      .evaluateAll((nodes) => nodes.map((x) => x.dataset.environmentId))
  const query = field(panel, '搜索连接')
  // CHECK proof-early-connection-order
  assert.deepEqual(await visible(), ['green', 'lab', 'other', 'frozen'])
  assert.deepEqual(await panel.locator('.device-summary-count').allTextContents(), ['4', '1', '2', '1'])
  const stamp = await page.evaluate(() => new Date(1000000).toLocaleString())
  // CHECK proof-early-connection-date
  assert.ok((await panel.locator('[data-environment-id=other]').innerText()).includes('上次验证 ' + stamp))
  assert.match(await row.innerText(), /尚未验证/)
  await query.fill('  LaB  ')
  await tile('online').click()
  // CHECK proof-early-connection-search
  assert.deepEqual(await visible(), ['green'])
  assert.equal(await panel.locator('.environment-list-head small').innerText(), '1 / 4')
  await tile('all').click()
  // CHECK proof-early-connection-keep
  assert.deepEqual(await visible(), ['green', 'lab'])
  assert.equal(await query.inputValue(), '  LaB  ')
  await tile('failed').click()
  await panel.getByText('没有符合条件的连接。').waitFor()
  await query.fill('')
  // CHECK proof-early-connection-clear
  assert.deepEqual(await visible(), ['other'])
  assert.equal(await tile('failed').getAttribute('aria-pressed'), 'true')
})

test('empty connections hide the search box but keep the add action', async (t) => {
  const { panel } = await connection(t, { empty: true })
  await panel.getByText('还没有 SSH 连接').waitFor()
  // CHECK proof-early-connection-empty
  assert.equal(await field(panel, '搜索连接').count(), 0)
  assert.ok(await button(panel, '添加 Codex 设备').isEnabled())
})

test('mobile view sessions clears the current query and reloads only the chosen device', () =>
  workbench(async (ctx) => {
    const { page: p, sessionRow, lifecycleWrites, commandWrites } = ctx
    const search = p.locator('input[aria-label=搜索会话]')
    await search.fill('项目 B')
    await search.press('Enter')
    await sessionRow('项目 A').waitFor({ state: 'detached' })
    await sessionRow('项目 B').waitFor()
    await button(p, '展开导航侧栏').tap()
    await button(p, '连接管理').tap()
    await button(p.locator('[data-environment-id=east]'), '查看会话').tap()
    await sessionRow('项目 A').waitFor()
    // CHECK proof-early-connection-phone-view
    assert.equal(await search.inputValue(), '')
    assert.equal(await sessionRow('项目 B').count(), 0)
    assert.equal(lifecycleWrites.length + commandWrites.length, 0)
  }, phone))

test('a different connection generation has no live chat observations; closing diagnostics leaves status polling enabled', () =>
  workbench(async ({ page: p, open }) => {
    await open()
    await field(p, '会话消息输入').waitFor()
    await p.clock.install()
    let n = 0
    await p.route('**/targets/east/status', (r) => {
      n++
      return r.fulfill({
        json: { targetId: 'east', binding, state: 'online', connectionEpoch: 'not-current' },
      })
    })
    await button(p, '连接管理').click()
    await button(p.locator('[data-environment-id=east]'), '详情').click()
    const details = p.locator('.connection-diagnostics')
    await details.locator('summary').click()
    // CHECK proof-early-connection-epoch
    assert.deepEqual((await details.locator('dd').allTextContents()).slice(2), ['未监测', '未监测'])
    await details.locator('summary').click()
    // CHECK proof-early-connection-fold
    assert.equal(await details.evaluate((el) => el.open), false)
    assert.ok(await details.locator('dl').isHidden())
    const before = n
    await Promise.all([p.waitForResponse('**/targets/east/status'), p.clock.fastForward(10200)])
    assert.equal(n, before + 1)
  }))

test('offline recovery policy retains the previous value while waiting and after rejection', async (t) => {
  const { page, box, details, writes } = await connection(t)
  await details()
  const policy = box.locator('.recovery-policy')
  const seen = Promise.withResolvers(),
    release = Promise.withResolvers()
  await page.route('**/targets/lab/recovery', async (r) => {
    seen.resolve(r.request().postDataJSON())
    await release.promise
    await r.fulfill({ status: 409, json: { detail: 'fixture policy rejected' } })
  })
  try {
    await policy.selectOption('legacy')
    assert.deepEqual(await seen.promise, { policy: 'legacy', connectionEpoch: 'e1', expectedRevision: 7 })
    // CHECK proof-early-connection-policy-busy
    assert.equal(await policy.inputValue(), 'disabled')
    assert.ok(await policy.isDisabled())
  } finally {
    release.resolve()
  }
  await box.getByRole('alert').filter({ hasText: 'fixture policy rejected' }).waitFor()
  // CHECK proof-early-connection-policy-fail
  assert.equal(await policy.inputValue(), 'disabled')
  assert.equal(writes.length, 0)
})

test('dedicated fallback, password limits, nonmatching temporary file and late read from the same picker', async (t) => {
  const active = { revision: 'dedicated-revision', publicKey: 'synthetic-public', hasPrivateKey: true }
  const { page, box, details, writes } = await connection(t, { keys: { active } })
  await details()
  const method = box.getByLabel('SSH 认证方式')
  await field(box, '在目标 Linux 用户中授权此公钥').waitFor()
  // CHECK proof-early-connection-dedicated
  assert.equal(await method.inputValue(), 'dedicated')
  assert.equal(await field(box, '在目标 Linux 用户中授权此公钥').evaluate((e) => e.readOnly), true)
  await method.selectOption('password')
  const pass = field(box, 'SSH 密码')
  // CHECK proof-early-connection-password
  assert.deepEqual(await pass.evaluate((e) => [e.maxLength, e.autocomplete, e.required]), [1024, 'off', true])
  await method.selectOption('private_key')
  const key = field(box, 'OpenSSH Ed25519 私钥')
  const phrase = field(box, '私钥解密口令（可选）')
  // CHECK proof-early-connection-key
  assert.deepEqual(await key.evaluate((e) => [e.maxLength, e.autocomplete, e.required, e.spellcheck]), [
    16384,
    'off',
    true,
    false,
  ])
  assert.deepEqual(await phrase.evaluate((e) => [e.maxLength, e.autocomplete, e.required]), [
    1024,
    'off',
    false,
  ])
  const upload = (value) =>
    field(box, '上传私钥文件').setInputFiles({
      name: 'fixture.txt',
      mimeType: 'text/plain',
      buffer: Buffer.from(value),
    })
  for (const switchAway of [true, false]) {
    await page.evaluate(() => {
      const read = File.prototype.text
      File.prototype.text = function () {
        File.prototype.text = read
        return new Promise((resolve) => {
          window.finishRead = () => resolve('synthetic-original')
        })
      }
    })
    await upload('synthetic-original')
    if (switchAway) {
      await method.selectOption('password')
      await method.selectOption('private_key')
    }
    await upload('synthetic-current')
    await page.waitForFunction(
      () => document.querySelector('.connection-auth-form textarea').value === 'synthetic-current',
    )
    await page.evaluate(() => window.finishRead())
    // CHECK proof-early-connection-picker
    assert.equal(await key.inputValue(), switchAway ? 'synthetic-current' : 'synthetic-original')
  }
  assert.deepEqual(writes, [])
})

test('public identification without a private key, explicit password removal and connection removal prompts', async (t) => {
  const { page, box, details, writes } = await connection(t, {
    keys: { savedPassword: { revision: 'fixture' } },
  })
  await details()
  const method = box.getByLabel('SSH 认证方式')
  await method.selectOption('dedicated')
  await button(box, '登记已有公钥').click()
  const value = field(box, 'Ed25519 公钥')
  // CHECK proof-early-connection-public
  assert.equal(await value.evaluate((e) => e.maxLength), 2048)
  await value.fill('synthetic-public')
  await button(box, '保存公钥信息').click()
  await box.getByText(/此公钥仅登记身份/).waitFor()
  // CHECK proof-early-connection-public-only
  assert.ok(await button(box, '验证并连接').isDisabled())
  assert.equal(await field(box, '已登记的公钥').evaluate((e) => e.readOnly), true)
  const messages = []
  page.on('dialog', (d) => {
    messages.push(d.message())
    return d.dismiss()
  })
  await button(box, '忘记密码').click()
  // CHECK proof-early-connection-forget
  assert.equal(messages.at(-1), '删除此连接保存的加密 SSH 密码？当前连接不受影响。')
  await method.selectOption('saved_password')
  await box.getByText(/无需重新输入/).waitFor()
  await button(box, '移除连接').click()
  // CHECK proof-early-connection-remove
  assert.equal(messages.at(-1), '从工作台移除“lab”并删除为它保存的 SSH 凭据？')
  assert.equal(writes.length, 1)
  await button(box, '改名').click()
  // CHECK proof-early-connection-label
  assert.equal(await field(box, '连接显示名').evaluate((e) => e.maxLength), 120)
})

test('native selection and copy of active, registered and candidate public text', async (t) => {
  const { page, box, details } = await connection(t)
  await details()
  await page.evaluate(() => {
    window.selected = []
    document.addEventListener('copy', (event) => {
      event.preventDefault()
      const n = event.target
      window.selected.push([n.readOnly, n.value.slice(n.selectionStart, n.selectionEnd)])
    })
  })
  const select = async (name, expected) => {
    const area = field(box, name)
    await area.click()
    await area.press('Control+a')
    await area.press('Control+c')
    // CHECK proof-early-connection-select-public
    assert.deepEqual(await page.evaluate(() => window.selected.at(-1)), [true, expected])
  }
  await box.getByLabel('SSH 认证方式').selectOption('dedicated')
  await button(box, '登记已有公钥').click()
  await field(box, 'Ed25519 公钥').fill('fixture-registered')
  await button(box, '保存公钥信息').click()
  await select('已登记的公钥', 'fixture-registered')
  await button(box, '更换专用密钥').click()
  await select('授权新公钥后验证并替换', 'example-candidate')
  await button(box, '验证新密钥').click()
  await select('在目标 Linux 用户中授权此公钥', 'example-candidate')
  assert.equal(await page.evaluate(() => window.selected.length), 3)
})
