import { assert, button, test } from './harness.mjs'
import { connection } from './connection-fixture.mjs'

test('连接详情内重试读取计划工具，保存被拒绝后复查原账号的待核对操作', async (t) => {
  const { page: p, box, details } = await connection(t, { state: 'online' })
  const reads = [],
    patches = [],
    lookups = []
  const snapshot = {
    targetId: 'lab',
    epoch: 'e1',
    enabled: false,
    effective: false,
    reason: null,
    writable: true,
    revision: 'c'.repeat(64),
  }
  const pending = 'c'.repeat(32)
  const receipt = (operationId, state) => ({
    targetId: 'lab',
    threadId: null,
    operationId,
    action: 'plan_tool',
    state,
    updatedAt: 2,
    reviewed: false,
  })
  await p.route('**/targets/lab/plan-tool*', (route) => {
    const req = route.request()
    if (req.method() === 'GET') {
      reads.push(new URL(req.url()).searchParams.get('epoch'))
      return reads.length === 1
        ? route.fulfill({ status: 503, json: { detail: '读取中断' } })
        : route.fulfill({ json: snapshot })
    }
    const body = req.postDataJSON()
    patches.push([req.method(), body])
    return route.fulfill({ json: receipt(body.operationId, 'rejected') })
  })
  await p.route('**/targets/lab/operations/*', (route) => {
    const req = route.request()
    lookups.push([req.method(), new URL(req.url()).pathname.split('/').at(-1)])
    return route.fulfill({ json: receipt(pending, 'unknown') })
  })
  await details()
  const panel = box.locator('.plan-tool')
  const summary = panel.locator('summary')
  await summary.click()
  await panel.getByText(/无法读取配置/).waitFor()
  await button(panel, '重试读取设置').click()
  await button(panel, '开启计划工具').click()
  // CHECK proof-late-plan-connect-retry
  assert.deepEqual(reads, ['e1', 'e1'])
  assert.deepEqual(patches, [])
  assert.match(await panel.innerText(), /config\.toml.*其他客户端/)
  await button(panel, '确认开启').click()
  await panel.getByText(/设置未保存/).waitFor()
  // CHECK proof-late-plan-connect-rejected
  assert.deepEqual(reads, ['e1', 'e1', 'e1'])
  assert.equal(patches.length, 1)
  assert.equal(patches[0][0], 'PATCH')
  const { operationId, ...payload } = patches[0][1]
  assert.ok(operationId)
  assert.deepEqual(payload, {
    confirmed: true,
    enabled: true,
    expectedRevision: snapshot.revision,
    connectionEpoch: 'e1',
  })
  assert.equal(await button(panel, '应用到原会话').count(), 0)
  await summary.click()
  Object.assign(snapshot, { enabled: true, effective: true, pendingOperationId: pending })
  await summary.click()
  await panel.getByText(pending, { exact: true }).waitFor()
  // CHECK proof-late-plan-connect-pending
  assert.equal(await button(panel, '关闭计划工具').count(), 0)
  await button(panel, '核对结果').click()
  await panel.getByText(/当前账号配置已开启/).waitFor()
  // CHECK proof-late-plan-connect-checked
  assert.deepEqual(lookups, [['GET', pending]])
  assert.deepEqual(reads, Array(5).fill('e1'))
  assert.ok(await button(panel, '已核对配置').isEnabled())
  assert.equal(patches.length, 1)
  snapshot.pendingOperationId = 'a'.repeat(32)
  await button(panel, '核对结果').click()
  await panel.getByText(snapshot.pendingOperationId, { exact: true }).waitFor()
  // CHECK proof-late-plan-connect-shift
  assert.equal(await button(panel, '已核对配置').count(), 0)
  assert.deepEqual(lookups, [
    ['GET', pending],
    ['GET', pending],
  ])
  assert.equal(patches.length, 1)
})
