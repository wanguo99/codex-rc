// Check the unmodified connection details selector against the real service.
import assert from 'node:assert/strict'

export async function configureRecovery({
  recoveryHook,
  row,
  original,
  writes,
  button,
  dialog,
  replied,
  step,
}) {
  const base = '/targets/' + original.targetId
  const details = dialog('连接详情')
  const policy = details.locator('select.recovery-policy')
  const choose = async (current, value) => {
    step('submit ' + value)
    const response = replied(base + '/recovery', 'POST')
    await policy.selectOption(value)
    const reply = await response
    assert.deepEqual(reply.request().postDataJSON(), {
      policy: value,
      expectedRevision: current.recoveryRevision,
      connectionEpoch: current.connectionEpoch,
    })
    assert.equal(reply.status(), 200)
    const next = await reply.json()
    assert.equal(next.recoveryRevision, current.recoveryRevision + 1)
    assert.equal(next.recoveryPolicy, value)
    assert.equal(next.connectionEpoch, current.connectionEpoch)
    await details.locator('select.recovery-policy:enabled').waitFor()
    assert.equal(await policy.inputValue(), value)
    return next
  }
  step('initial recovery settings')
  assert.equal(original.recoveryRevision, 0)
  assert.equal(original.recoveryPolicy, 'legacy')
  await button(row, '详情').click()
  step('find live policy selector')
  await policy.waitFor()
  assert.equal(await policy.inputValue(), 'legacy')
  assert.deepEqual(await policy.locator('option').allTextContents(), ['默认短时恢复', '开启', '关闭'])
  const enabled = policy.locator('option[value=enabled]')
  assert.ok(await enabled.isEnabled())

  // Pause the original request, leave its body and response untouched.
  let observed
  recoveryHook.beforeWrite = async () => {
    await details.locator('select.recovery-policy:disabled').waitFor()
    observed = await policy.inputValue()
    delete recoveryHook.beforeWrite
  }
  const extended = await choose(original, 'enabled')
  assert.equal(observed, 'legacy')
  const legacy = await choose(extended, 'legacy')
  const disabled = await choose(legacy, 'disabled')
  await button(details, '关闭连接详情').click()
  step('inspect settings while offline')
  const stopped = replied(base + '/disconnect', 'POST')
  await button(row, '断开').click()
  await button(dialog('断开连接'), '断开连接').click()
  assert.equal((await stopped).status(), 200)
  await row.locator('.device-state[data-state=offline]').waitFor()
  const read = replied(base + '/status', 'GET')
  await button(row, '详情').click()
  const offline = await (await read).json()
  assert.equal(offline.recoveryRevision, disabled.recoveryRevision)
  assert.equal(offline.connectionEpoch, null)
  assert.equal(await policy.inputValue(), 'disabled')
  assert.ok(await enabled.isDisabled())
  await choose(offline, 'legacy')
  assert.equal(writes.length, 7)
}
