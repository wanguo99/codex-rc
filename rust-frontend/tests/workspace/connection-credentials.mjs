import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import test from 'node:test'
import { button, connectionPanel, field, key, saved, stub } from './connection-panel.mjs'

test('W06-089/094/096/099/100/103/104/151/152 use independent short-lived SSH input on each explicit attempt', () =>
  connectionPanel(async ({ page, open, details, method, verify, close, hooks, writes, status }) => {
    const marker = randomUUID()
    const password = field(details, 'SSH 密码')
    const privateKey = field(details, 'OpenSSH Ed25519 私钥')
    const passphrase = field(details, '私钥解密口令（可选）')
    const file = field(details, '上传私钥文件')
    const remember = field(details, '记住 SSH 密码（加密保存）')
    const observed = []
    let printed = false
    page.on('console', (message) => {
      if (message.text().includes(marker)) printed = true
    })
    hooks.write = (event, body) => {
      observed.push([
        body.method,
        body.password === marker,
        body.remember,
        body.privateKey === marker + '\nsecond',
        body.passphrase === marker,
      ])
      if (observed.length === 1) return { status: 422, json: { detail: '夹具拒绝密码' } }
      if (observed.length === 2)
        return { ...stub, status: 202, json: { ...status, state: 'online', operationId: event.operationId } }
      return { status: 202, json: { ...status, state: 'online', operationId: randomUUID() } }
    }
    await open()
    assert.ok(await verify.isDisabled())
    await remember.check()
    await password.fill(marker)
    await method.selectOption('private_key')
    await privateKey.fill(marker)
    await passphrase.fill(marker)
    await method.selectOption('password')
    assert.ok(await remember.isChecked())
    assert.equal(await password.inputValue(), '')
    await password.fill(marker)
    await password.press('Enter')
    await details.getByText('夹具拒绝密码', { exact: true }).waitFor()
    assert.equal(await password.inputValue(), '')
    assert.ok(await verify.isDisabled())
    await method.selectOption('private_key')
    assert.equal(await privateKey.inputValue(), '')
    assert.equal(await passphrase.inputValue(), '')
    await file.setInputFiles({ name: 'key', mimeType: 'text/plain', buffer: Buffer.from(marker) })
    await page.waitForFunction(() => !!document.querySelector('.connection-auth-form textarea')?.value)
    assert.ok((await privateKey.inputValue()) === marker)
    assert.equal(await file.inputValue(), '')
    await privateKey.press('End')
    await privateKey.press('Enter')
    await privateKey.pressSequentially('second')
    assert.ok((await privateKey.inputValue()) === marker + '\nsecond')
    assert.equal(writes.length, 1)
    await passphrase.fill(marker)
    await passphrase.press('Enter')
    await details.getByText('当前服务暂不支持此操作。').waitFor()
    assert.equal(await privateKey.inputValue(), '')
    assert.equal(await passphrase.inputValue(), '')
    assert.ok(await verify.isDisabled())
    await method.selectOption('password')
    await remember.uncheck()
    await password.fill(marker)
    await verify.click()
    await details.getByText('响应无效，请刷新核对。').waitFor()
    assert.equal(await password.inputValue(), '')
    assert.deepEqual(observed, [
      ['password', true, true, false, false],
      ['private_key', false, undefined, true, true],
      ['password', true, false, false, false],
    ])
    assert.deepEqual(
      writes.map(({ keys }) => keys),
      [
        ['method', 'operationId', 'password', 'remember'],
        ['method', 'operationId', 'passphrase', 'privateKey'],
        ['method', 'operationId', 'password', 'remember'],
      ],
    )
    assert.ok(
      writes.every(
        ({ path, method, operationId }) => path === '/connect' && method === 'POST' && operationId,
      ),
    )
    assert.equal(new Set(writes.map((item) => item.operationId)).size, 3)
    assert.equal(await details.locator('.connection-detail-state').getAttribute('data-state'), 'offline')
    await remember.check()
    await password.fill(marker)
    await close.click()
    await open()
    assert.equal(await password.inputValue(), '')
    assert.equal(await remember.isChecked(), false)
    assert.equal(printed, false)
    assert.equal(
      await page.evaluate((value) => JSON.stringify([localStorage, sessionStorage]).includes(value), marker),
      false,
    )
  }))

test('W06-087/088/101/105/117–119 an existing password is versioned, cancellation and negative receipts preserve it', () =>
  connectionPanel(async ({ page, open, details, credentials, hooks, method, verify, writes }) => {
    credentials.savedPassword = saved
    credentials.active = key(3)
    const calls = []
    let removed = false
    hooks.write = (event, body, url) => {
      if (event.path === '/connect') {
        calls.push([body.method, body.revision])
        return { status: 409, json: { detail: '保存版本拒绝' } }
      }
      calls.push([event.path, url.searchParams.get('revision')])
      if (!removed) return { json: { accepted: false } }
      credentials.savedPassword = null
      return { json: { accepted: true } }
    }
    await open()
    const forget = button(details, '忘记密码')
    await forget.waitFor()
    assert.equal(await method.inputValue(), 'saved_password')
    assert.equal(await field(details, 'SSH 密码').count(), 0)
    await verify.press('Enter')
    await details.getByText('保存版本拒绝').waitFor()
    assert.deepEqual(writes[0].keys, ['method', 'operationId', 'revision'])
    assert.ok(writes[0].operationId)
    page.once('dialog', (event) => event.dismiss())
    await forget.click()
    assert.equal(writes.length, 1)
    page.once('dialog', (event) => event.accept())
    await forget.click()
    await details.getByText('响应无效，请刷新核对。').waitFor()
    assert.equal(await method.inputValue(), 'saved_password')
    removed = true
    page.once('dialog', (event) => event.accept())
    await forget.click()
    await forget.waitFor({ state: 'detached' })
    assert.equal(await method.inputValue(), 'password')
    assert.equal(await field(details, 'SSH 密码').inputValue(), '')
    assert.deepEqual(calls, [
      ['saved_password', saved.revision],
      ['/saved-password', saved.revision],
      ['/saved-password', saved.revision],
    ])
    assert.deepEqual(
      writes.map((request) => request.method),
      ['POST', 'DELETE', 'DELETE'],
    )
  }))

test('W06-098/102/106/107/112–116 generation and replacement use distinct active and candidate revisions', () =>
  connectionPanel(async ({ page, open, details, credentials, hooks, method, verify, status, writes }) => {
    const candidateId = randomUUID()
    const candidate = { ...key(4), id: candidateId }
    const attempts = []
    const rotations = []
    hooks.write = ({ path, operationId }, body) => {
      if (path === '/credentials') {
        credentials.active = key(3)
        return { status: 201, json: credentials.active }
      }
      if (path === '/credentials/rotate') {
        rotations.push(body.expectedRevision)
        credentials.candidate = candidate
        return { json: candidate }
      }
      if (path === '/credentials/candidates/' + candidateId) {
        credentials.candidate = null
        return { json: { accepted: true } }
      }
      if (path === '/connect') {
        attempts.push([body.method, body.revision, body.candidateId])
        if (body.method === 'dedicated') return { status: 409, json: { detail: '尚未授权当前专用公钥' } }
        credentials.active = key(4)
        credentials.candidate = null
        return {
          status: 202,
          json: {
            ...status,
            operationId: operationId.replaceAll('-', ''),
            state: 'online',
            connectionEpoch: 'replaced',
          },
        }
      }
    }
    await open()
    await method.selectOption('dedicated')
    const active = details.getByLabel('在目标 Linux 用户中授权此公钥')
    const proposed = details.getByLabel('授权新公钥后验证并替换')
    const rotate = button(details, '更换专用密钥')
    assert.ok(await verify.isDisabled())
    await button(details, '生成专用公钥').click()
    assert.equal(await active.inputValue(), key(3).publicKey)
    assert.equal(await active.isEditable(), false)
    assert.deepEqual(writes[0].keys, [])
    await verify.press('Space')
    await details.getByText('尚未授权当前专用公钥').waitFor()
    assert.deepEqual(attempts, [['dedicated', 3, undefined]])
    await rotate.click()
    assert.equal(await proposed.inputValue(), key(4).publicKey)
    assert.equal(await proposed.isEditable(), false)
    assert.equal(await active.inputValue(), key(3).publicKey)
    await button(details, '取消更换').click()
    await rotate.waitFor()
    assert.equal(await proposed.count(), 0)
    assert.equal(await active.inputValue(), key(3).publicKey)
    assert.deepEqual([writes[3].method, writes[3].path], ['DELETE', '/credentials/candidates/' + candidateId])
    await rotate.click()
    const fresh = page.waitForResponse('**/targets/east/credentials')
    await button(details, '验证新密钥').click()
    await details.locator('.connection-detail-state[data-state="online"]').waitFor()
    assert.equal((await fresh).request().method(), 'GET')
    assert.deepEqual(rotations, [3, 3])
    assert.deepEqual(attempts, [
      ['dedicated', 3, undefined],
      ['candidate', 4, candidateId],
    ])
    assert.deepEqual(writes[5].keys, ['candidateId', 'method', 'operationId', 'revision'])
    assert.ok(
      writes[1].operationId && writes[5].operationId && writes[1].operationId !== writes[5].operationId,
    )
    assert.equal(writes.length, 6)
  }))

test('W06-093/108–111/153 public-only input survives method switches and cannot authenticate', () =>
  connectionPanel(async ({ open, details, credentials, hooks, method, verify, writes }) => {
    credentials.canRememberPassword = false
    const draft = 'ssh-ed25519 fixture-public-1'
    let received
    hooks.write = (event, body) => {
      received = body
      credentials.active = key(1, false)
      return { status: 201, json: credentials.active }
    }
    await open()
    await details.getByText('服务未初始化加密凭据库，密码不会保存。').waitFor()
    assert.equal(await details.locator('.remember-ssh').count(), 0)
    await method.selectOption('dedicated')
    await button(details, '登记已有公钥').click()
    const input = field(details, 'Ed25519 公钥')
    const save = button(details, '保存公钥信息')
    assert.ok(await save.isDisabled())
    await input.fill(' ' + draft + ' ')
    await method.selectOption('password')
    await method.selectOption('dedicated')
    assert.equal(await input.inputValue(), draft)
    assert.equal(writes.length, 0)
    await save.click()
    const savedKey = details.getByLabel('已登记的公钥')
    assert.equal(await savedKey.inputValue(), draft)
    assert.deepEqual(received, { method: 'public_only', publicKey: draft })
    assert.equal(await savedKey.isEditable(), false)
    assert.ok(await verify.isDisabled())
    assert.equal(writes.length, 1)
  }))

test('W06-087/156/157/169 late credentials do not override a choice and a lost password version falls back', () =>
  connectionPanel(async ({ page, open, details, status, credentials, hooks, method, reads, writes }) => {
    const first = Promise.withResolvers()
    credentials.active = key(2)
    credentials.savedPassword = saved
    hooks.credentials = async (count) => {
      if (count === 1) await first.promise
    }
    await page.clock.install()
    try {
      await open()
      await method.selectOption('private_key')
    } finally {
      first.resolve()
    }
    await button(details, '忘记密码').waitFor()
    assert.equal(await method.inputValue(), 'private_key')
    await method.selectOption('saved_password')
    credentials.savedPassword = null
    status.operationId = randomUUID()
    await page.clock.fastForward(10050)
    await field(details, 'SSH 密码').waitFor()
    assert.equal(await method.inputValue(), 'password')
    assert.equal(await method.locator('option[value="saved_password"]').count(), 0)
    assert.equal(reads.credentials, 2)
    assert.equal(writes.length, 0)
  }))

test('W06-120–126 rejected rename keeps the draft, revisioned rename and confirmed removal require valid receipts', () =>
  connectionPanel(async ({ page, open, details, status, hooks, writes, targets, panel }) => {
    const row = targets.find(({ id }) => id === status.targetId)
    const names = []
    let accepts = false
    hooks.write = ({ method }, body) => {
      if (method === 'PATCH') {
        names.push([body.label, body.expectedRevision])
        if (names.length === 1) return { json: { ...row, id: 'west', configRevision: 2 } }
        row.configRevision++
        row.label = body.label
        return { json: row }
      }
      if (accepts) targets.splice(targets.indexOf(row), 1)
      return { json: { accepted: accepts } }
    }
    await open()
    await button(details, '改名').click()
    const input = field(details, '连接显示名')
    assert.equal(await input.inputValue(), 'east')
    assert.ok(
      await input.evaluate((el) => document.activeElement === el && el.selectionEnd === el.value.length),
    )
    await input.fill('  renamed  ')
    await input.press('Enter')
    await details.getByText('响应无效，请刷新核对。').waitFor()
    assert.equal((await input.inputValue()).trim(), 'renamed')
    await button(details, '保存名称').click()
    await details.getByText('renamed', { exact: true }).waitFor()
    assert.equal(await input.count(), 0)
    assert.deepEqual(names, [
      ['renamed', 1],
      ['renamed', 1],
    ])
    const remove = button(details, '移除连接')
    page.once('dialog', (event) => event.dismiss())
    await remove.click()
    assert.equal(writes.length, 2)
    page.once('dialog', (event) => event.accept())
    await remove.click()
    await details.getByText('响应无效，请刷新核对。').waitFor()
    assert.ok(await details.isVisible())
    accepts = true
    page.once('dialog', (event) => event.accept())
    await remove.click()
    await details.waitFor({ state: 'detached' })
    await panel.locator('[data-environment-id="east"]').waitFor({ state: 'detached' })
    assert.equal(await panel.locator('.environment-card').count(), 1)
    assert.deepEqual(
      writes.map(({ method, path }) => [method, path]),
      [
        ['PATCH', ''],
        ['PATCH', ''],
        ['DELETE', ''],
        ['DELETE', ''],
      ],
    )
  }))

test('W06-096 selecting a second file also invalidates the first read without switching methods', () =>
  connectionPanel(async ({ page, details, open, method, writes }) => {
    await open()
    await method.selectOption('private_key')
    const upload = field(details, '上传私钥文件')
    const input = field(details, 'OpenSSH Ed25519 私钥')
    await page.evaluate(() => {
      const text = File.prototype.text
      File.prototype.text = function () {
        if (this.name !== 'late') return text.call(this)
        return new Promise((resolve) => {
          window.finishRead = () => resolve('fixture-first')
        })
      }
    })
    const choose = (name, value) =>
      upload.setInputFiles({ name, mimeType: 'text/plain', buffer: Buffer.from(value) })
    for (const switchAway of [false, true]) {
      await input.fill('')
      await choose('late', 'fixture-first')
      if (switchAway) {
        await method.selectOption('password')
        await method.selectOption('private_key')
      }
      await choose('next', 'fixture-second')
      await page.waitForFunction(
        () => document.querySelector('.connection-auth-form textarea')?.value === 'fixture-second',
      )
      await page.evaluate(() => window.finishRead())
      assert.ok((await input.inputValue()) === 'fixture-second')
      assert.equal(await upload.inputValue(), '')
    }
    assert.equal(writes.length, 0)
  }))
