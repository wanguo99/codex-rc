import { test, assert, button, field, active } from './harness.mjs'
import { connection } from './connection-fixture.mjs'

const saved = { revision: 'saved-revision', updatedAt: 1 }
const activeKey = { publicKey: 'example-public', revision: 'key-one', hasPrivateKey: true }
const picker = (box) => box.getByLabel('SSH 认证方式')
const submit = (box) => button(box, '验证并连接')
const finish = async (box, page, operation) => {
  const done = page.waitForResponse('**/targets/lab/credentials')
  await operation()
  await done
  assert.ok(await box.isVisible())
}

test('saved credentials, password, temporary key, keyboard submits and fresh operation IDs', async (t) => {
  const { page, box, details, writes } = await connection(t, {
    keys: { savedPassword: saved, active: activeKey },
  })
  await details()
  const method = picker(box)
  await box.getByText(/无需重新输入/).waitFor()
  assert.equal(await method.inputValue(), 'saved_password')
  const pass = field(box, 'SSH 密码')
  const key = field(box, 'OpenSSH Ed25519 私钥')
  const phrase = field(box, '私钥解密口令（可选）')
  for (const via of ['click', 'enter']) {
    await method.selectOption('password')
    assert.ok(await submit(box).isDisabled())
    await pass.fill('fixture-password')
    const keep = field(box, /记住 SSH 密码/)
    await keep.check()
    if (via === 'enter') await keep.uncheck()
    await finish(box, page, () => (via === 'click' ? submit(box).click() : pass.press('Enter')))
    assert.equal(await pass.inputValue(), '')
    assert.equal(writes.at(-1).body.remember, via === 'click')
    assert.equal(writes.at(-1).body.method, 'password')
    await method.selectOption('private_key')
    await key.fill('synthetic-initial')
    const upload = (buffer) =>
      field(box, '上传私钥文件').setInputFiles({ name: 'sample.txt', mimeType: 'text/plain', buffer })
    await upload(Buffer.alloc(16385))
    await box.getByText(/16 KB/).waitFor()
    await upload(Buffer.from('synthetic-file-text'))
    await page.waitForFunction(
      () => document.querySelector('.connection-auth-form textarea').value === 'synthetic-file-text',
    )
    if (via === 'enter') await phrase.fill('fixture-passphrase')
    await finish(box, page, () => (via === 'click' ? submit(box).click() : phrase.press('Enter')))
    assert.equal(writes.at(-1).body.method, 'private_key')
    assert.equal(writes.at(-1).body.privateKey, 'synthetic-file-text')
    assert.equal(writes.at(-1).body.passphrase, via === 'enter' ? 'fixture-passphrase' : null)
    assert.equal(await key.inputValue(), '')
    await method.selectOption('saved_password')
    await finish(box, page, () => (via === 'click' ? submit(box).click() : submit(box).press('Enter')))
    // CHECK connection-auth
    assert.equal(writes.at(-1).body.revision, saved.revision)
    assert.equal(writes.at(-1).body.method, 'saved_password')
  }
  assert.equal(writes.length, 6)
  assert.ok(writes.every((w) => w.path === 'connect' && w.body.operationId))
  assert.equal(new Set(writes.map((w) => w.body.operationId)).size, 6)
})

for (const kind of ['registered', 'generated']) {
  test('dedicated SSH key ' + kind + ', rotate and replace after verification', async (t) => {
    const { page, box, details, writes } = await connection(t)
    await details()
    await picker(box).selectOption('dedicated')
    if (kind === 'registered') {
      await button(box, '登记已有公钥').click()
      const save = button(box, '保存公钥信息')
      assert.ok(await save.isDisabled())
      await field(box, 'Ed25519 公钥').fill('  example-public  ')
      await finish(box, page, () => save.click())
      assert.deepEqual(writes[0].body, { method: 'public_only', publicKey: 'example-public' })
      assert.ok(await submit(box).isDisabled())
      assert.equal(await field(box, '已登记的公钥').inputValue(), 'example-public')
    } else {
      await finish(box, page, () => button(box, '生成专用公钥').click())
      assert.deepEqual(writes[0].body, {})
      assert.equal(await box.locator('textarea[readonly]').inputValue(), 'example-generated')
      for (const via of ['click', 'enter']) {
        await finish(box, page, () => (via === 'click' ? submit(box).click() : submit(box).press('Enter')))
        assert.equal(writes.at(-1).body.method, 'dedicated')
        assert.equal(writes.at(-1).body.revision, 'key-revision')
      }
    }
    for (const choice of ['取消更换', '验证新密钥']) {
      await finish(box, page, () => button(box, '更换专用密钥').click())
      assert.deepEqual(writes.at(-1).body, { expectedRevision: 'key-revision' })
      assert.equal(await field(box, '授权新公钥后验证并替换').inputValue(), 'example-candidate')
      await finish(box, page, () => button(box, choice).click())
      await button(box, '更换专用密钥').waitFor()
      const op = writes.at(-1)
      // CHECK connection-keys
      if (choice === '取消更换') {
        assert.equal(op.path, 'credentials/candidates/candidate')
        assert.equal(op.method, 'DELETE')
      } else {
        assert.equal(op.path, 'connect')
        assert.equal(op.body.method, 'candidate')
        assert.equal(op.body.candidateId, 'candidate')
        assert.equal(op.body.revision, 'candidate-revision')
        assert.equal(await box.locator('textarea[readonly]').inputValue(), 'example-candidate')
      }
    }
  })
}

test('forget password, rename and remove with cancellations and explicit confirmation', async (t) => {
  const { page, panel, box, details, writes, row } = await connection(t, { keys: { savedPassword: saved } })
  await details()
  const confirm = async (name, yes) => {
    page.once('dialog', (d) => (yes ? d.accept() : d.dismiss()))
    await button(box, name).click()
  }
  await confirm('忘记密码', false)
  assert.equal(writes.length, 0)
  await finish(box, page, () => confirm('忘记密码', true))
  await button(box, '忘记密码').waitFor({ state: 'detached' })
  assert.equal(writes[0].search, '?revision=' + saved.revision)
  assert.equal(await picker(box).inputValue(), 'password')
  for (const how of ['click', 'enter']) {
    await button(box, '改名').click()
    const name = field(box, '连接显示名')
    await active(name)
    assert.ok(await name.evaluate((el) => el.selectionStart === 0 && el.selectionEnd === el.value.length))
    await name.fill('   ')
    assert.ok(await button(box, '保存名称').isDisabled())
    await name.fill('  label-' + how + ' ')
    if (how === 'click') await button(box, '保存名称').click()
    else await name.press('Enter')
    await row.getByText('label-' + how).waitFor()
    assert.deepEqual(writes.at(-1).body, { expectedRevision: 4, label: 'label-' + how })
  }
  await confirm('移除连接', false)
  assert.ok(await box.isVisible())
  assert.equal(writes.length, 3)
  await confirm('移除连接', true)
  await box.waitFor({ state: 'detached' })
  await panel.getByText('还没有 SSH 连接').waitFor()
  // CHECK connection-settings
  assert.deepEqual(
    writes.map((x) => x.method),
    ['DELETE', 'PATCH', 'PATCH', 'DELETE'],
  )
})
