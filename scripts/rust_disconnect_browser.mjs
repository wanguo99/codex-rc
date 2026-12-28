// Real browser confirmation with a second HTTPS client on the same device.
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'

export async function staleConfirmation({
  page, url, row, ssh, accepted, original, writes, button, dialog, replied, step,
}) {
  const base = '/targets/' + original.targetId
  const api = url + '/api/v2' + base
  const device = await accepted.request().headerValue('x-rc-device')
  assert.ok(device)
  const headers = { Origin: url, 'X-RC-Device': device }
  const modal = dialog('断开连接')
  const confirm = modal.getByRole('button', { name: '断开连接' })
  const open = async (expected) => {
    step('disconnect status and confirmation')
    const read = replied(base + '/status', 'GET')
    await button(row, '断开').click()
    const status = await (await read).json()
    assert.equal(status.connectionEpoch, expected)
    assert.equal(status.state, 'online')
    await modal.getByText(/所有页面/).waitFor()
  }
  const send = async (epoch, status) => {
    step('disconnect response ' + status)
    const pending = replied(base + '/disconnect', 'POST')
    await confirm.click()
    const result = await pending
    assert.deepEqual(result.request().postDataJSON(), { connectionEpoch: epoch })
    assert.equal(result.status(), status)
  }
  const read = async () => {
    const result = await page.request.get(api + '/status', { headers })
    assert.equal(result.status(), 200)
    return result.json()
  }
  await open(original.connectionEpoch)
  await button(modal, '取消').click()
  await modal.waitFor({ state: 'detached' })
  assert.deepEqual(writes, ['POST', 'POST'])
  await open(original.connectionEpoch)
  step('replacement session')
  const stop = await page.request.post(api + '/disconnect', {
    headers, data: { connectionEpoch: original.connectionEpoch },
  })
  assert.equal(stop.status(), 200)
  const start = await page.request.post(api + '/connect', {
    headers, data: { ...ssh.credential, operationId: randomUUID(), remember: false },
  })
  assert.equal(start.status(), 202)
  const next = await start.json()
  assert.ok(next.connectionEpoch && next.connectionEpoch !== original.connectionEpoch)
  const until = Date.now() + 6000
  while ((await read()).state === 'connecting') {
    assert.ok(Date.now() < until)
    await new Promise((resolve) => setTimeout(resolve, 50))
  }
  assert.equal((await read()).state, 'online')
  await send(original.connectionEpoch, 409)
  step('stale disconnect alert')
  await row.getByRole('alert').waitFor()
  const kept = await read()
  assert.equal(kept.connectionEpoch, next.connectionEpoch)
  assert.equal(kept.state, 'online')
  await open(next.connectionEpoch)
  await send(next.connectionEpoch, 200)
  step('confirmed offline')
  await row.locator('.device-state[data-state=offline]').waitFor()
  const final = await read()
  assert.equal(final.connectionEpoch, null)
  assert.equal(final.manuallyDisconnected, true)
  assert.equal(final.errorCode, null)
  assert.deepEqual(writes, ['POST', 'POST', 'POST', 'POST'])
}
