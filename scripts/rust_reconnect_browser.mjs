// Use the original device card and a real loopback service for both reconnects.
import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { setTimeout as pause } from 'node:timers/promises'

export async function reconnectCard({ page, row, target, writes, button, dialog, replied, step }) {
  const base = '/targets/' + target
  const card = button(row, '连接')
  const details = dialog('连接详情')
  const operations = new Set()
  const stop = async () => {
    await row.locator('.device-state[data-state=online]').waitFor()
    assert.equal(await card.isDisabled(), true)
    const response = replied(base + '/disconnect', 'POST')
    await button(row, '断开').click()
    await button(dialog('断开连接'), '断开连接').click()
    assert.equal((await response).status(), 200)
    await row.locator('.device-state[data-state=offline]').waitFor()
  }
  const reconnect = async (status) => {
    const pending = replied(base + '/reconnect', 'POST')
    await card.click()
    const response = await pending
    const sent = response.request().postDataJSON()
    assert.deepEqual(Object.keys(sent), ['operationId'])
    assert.match(sent.operationId, /^[0-9a-f-]{36}$/)
    assert.equal(operations.has(sent.operationId), false)
    operations.add(sent.operationId)
    assert.equal(response.status(), status)
    const body = await response.json()
    if (status === 202) {
      assert.equal(body.operationId, sent.operationId)
      assert.ok(body.connectionEpoch)
      assert.equal(body.state, 'connecting')
    }
    return body
  }

  // Synchronize a real transport loss and hold the next initialization.
  // These empty flags live inside the fixture's private TMPDIR.
  const signal = (name) => writeFile(join(tmpdir(), name), '', { flag: 'wx', mode: 0o600 })
  step('take over a queued recovery from the card')
  await signal('reconnect-ready')
  const deadline = Date.now() + 5000
  while (!existsSync(join(tmpdir(), 'reconnect-waiting'))) {
    assert.ok(Date.now() < deadline)
    await pause(10)
  }
  await button(row, '详情').click()
  await details.getByText('等待设备上线', { exact: true }).waitFor()
  await button(details, '关闭连接详情').click()
  await details.waitFor({ state: 'detached' })
  assert.equal(await card.isEnabled(), true)
  const takeover = await reconnect(202)
  const checking = await replied(base + '/status', 'GET')
  const current = await checking.json()
  assert.equal(current.connectionEpoch, takeover.connectionEpoch)
  assert.equal(current.progress, 'checking')
  assert.notEqual(takeover.progress, 'waiting')
  await row.locator('.device-state[data-state=connecting]').waitFor()
  assert.equal(await card.isDisabled(), true)
  await signal('reconnect-checking')
  step('card reconnect with saved password')
  await stop()
  assert.deepEqual(writes, ['POST', 'POST', 'POST', 'POST'])
  await reconnect(202)
  await row.locator('.device-state[data-state=online]').waitFor()
  assert.equal(await details.isVisible(), false)
  step('forget password on disconnected target')
  await stop()
  const read = replied(base + '/credentials', 'GET')
  await button(row, '详情').click()
  const saved = (await (await read).json()).savedPassword
  assert.ok(saved?.revision)
  const forgotten = replied(base + '/saved-password?revision=' + encodeURIComponent(saved.revision), 'DELETE')
  page.once('dialog', (box) => box.accept())
  await button(details, '忘记密码').click()
  assert.ok((await forgotten).ok())
  await button(details, '忘记密码').waitFor({ state: 'detached' })
  await button(details, '关闭连接详情').click()
  await details.waitFor({ state: 'detached' })

  step('ordinary conflict leaves the card visible')
  // Only this negative control is simulated. It must not open the credential form.
  await page.route(
    '**/api/v2' + base + '/reconnect',
    (route) =>
      route.fulfill({
        status: 409,
        json: { code: 'HTTP_409', detail: '连接状态已变化，请刷新。' },
      }),
    { times: 1 },
  )
  await reconnect(409)
  await row.getByRole('alert').filter({ hasText: '连接状态已变化，请刷新。' }).waitFor()
  assert.equal(await details.isVisible(), false)
  step('missing credentials open the same device details on mobile')
  await page.setViewportSize({ width: 390, height: 844 })
  const missing = await reconnect(409)
  assert.equal(missing.code, 'SAVED_SSH_CREDENTIALS_UNAVAILABLE')
  assert.equal(missing.detail, '请在详情中验证并保存此连接的 SSH 凭据。')
  await details.getByRole('alert').filter({ hasText: missing.detail }).waitFor()
  await details.getByText('Fixture first', { exact: true }).first().waitFor()
  await details.locator('.connection-detail-state[data-state=offline]').waitFor()
  assert.equal(await details.getByLabel('SSH 认证方式').inputValue(), 'password')
  assert.equal(await details.getByLabel('SSH 密码', { exact: true }).inputValue(), '')
  step('close details and return focus to connect')
  await button(details, '关闭连接详情').click()
  await details.waitFor({ state: 'detached' })
  await card.waitFor()
  assert.ok(await card.evaluate((el) => document.activeElement === el))
  assert.deepEqual(writes, ['POST', 'POST', 'POST', 'POST', 'POST', 'POST', 'DELETE', 'POST'])
}
