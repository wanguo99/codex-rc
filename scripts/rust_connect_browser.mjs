// Verify actual stock UI requests and the asynchronous terminal status.
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'

export async function detailConnection({ row, target, writes, button, dialog, replied, step }) {
  const path = '/targets/' + target
  const stop = replied(path + '/disconnect', 'POST')
  await button(row, '断开').click()
  await button(dialog('断开连接'), '断开连接').click()
  assert.equal((await stop).status(), 200)
  await row.locator('.device-state[data-state=offline]').waitFor()
  const credentials = replied(path + '/credentials', 'GET')
  await button(row, '详情').click()
  const details = dialog('连接详情')
  const saved = (await (await credentials).json()).savedPassword
  assert.ok(saved?.revision)
  const ids = new Set()
  for (const [method, state] of [['password', 'failed'], ['saved_password', 'online']]) {
    step('choose method ' + method)
    await details.getByLabel('SSH 认证方式').selectOption(method)
    if (method === 'password') {
      await details.getByLabel('SSH 密码', { exact: true }).fill(randomUUID())
    }
    step('accept ' + method)
    const accepted = replied(path + '/connect', 'POST')
    await button(details, '验证并连接').click()
    const response = await accepted
    assert.equal(response.status(), 202)
    const sent = response.request().postDataJSON()
    assert.ok(sent.operationId && !ids.has(sent.operationId))
    ids.add(sent.operationId)
    assert.equal(sent.method, method)
    if (method === 'saved_password') {
      assert.deepEqual(Object.keys(sent).sort(), ['method', 'operationId', 'revision'])
      assert.equal(sent.revision, saved.revision)
    }
    const result = await response.json()
    assert.equal(result.operationId, sent.operationId)
    assert.equal(result.state, 'connecting')
    assert.ok(result.connectionEpoch)
    step('settle ' + method)
    await details.locator('.connection-detail-state[data-state=' + state + ']').waitFor()
    if (state === 'failed') {
      await details.getByText(/SSH.*认证失败|SSH.*登录失败|SSH.*未通过/).first().waitFor()
    }
  }
  assert.equal(ids.size, 2)
  assert.deepEqual(writes, ['POST', 'POST', 'POST', 'POST', 'POST'])
}
