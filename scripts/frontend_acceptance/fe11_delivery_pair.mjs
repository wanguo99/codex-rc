// Require the serial delivery contract independently of the service implementation.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { writeFile } from 'node:fs/promises'
import { api, check, fixture, narrow, pair } from './registry_fixture.mjs'

const group = process.env.RC_FE11_DELIVERY
const evidence = process.env.RC_FE11_NATIVE
delete process.env.RC_FE11_DELIVERY
delete process.env.RC_FE11_NATIVE
const scenario = process.env.RC_TASK_SCENARIO
const load = {
  shortcuts: () => import('./delivery_shortcuts_pair.mjs'),
  echo: () => import('./delivery_echo_pair.mjs'),
  scope: () => import('./delivery_scope_pair.mjs'),
  retry: () => import('./delivery_retry_pair.mjs'),
}
const { run, authorize } = await load[group]()
const retried = group === 'retry' && ['pointer', 'enter'].includes(scenario)
const size = group === 'echo' || (group === 'retry' && !retried) ? 1 : 2

async function probe(page, writes, activate) {
  const controls = []
  const sent = []
  page.on('response', (response) => {
    const req = response.request()
    if (
      req.method() === 'GET' &&
      response.url().startsWith(api + 'targets/') &&
      response.url().endsWith('/control') &&
      response.status() === 200 &&
      response.headers()['x-rc-stub'] !== 'true'
    )
      controls.push({
        url: response.url(),
        device: req.headers()['x-rc-device'],
        body: response.json().catch(() => null),
      })
  })
  page.on('request', (req) => {
    if (req.method() === 'POST' && req.url().startsWith(api + 'targets/') && req.url().endsWith('/messages'))
      sent.push({
        url: req.url(),
        device: req.headers()['x-rc-device'],
        data: req.postDataJSON(),
        before: controls.length,
      })
  })
  await run(page, writes, activate, true)
  assert.equal(sent.length, size)
  const ids = []
  for (const [index, { url, device, data, before }] of sent.entries()) {
    const prior = controls.slice(0, before).findLast((row) => row.url === url.replace(/messages$/, 'control'))
    const control = await prior?.body
    assert.ok(
      device &&
        device === prior?.device &&
        control?.thread.attached &&
        control.serialMessages === true &&
        control.epoch === data.connectionEpoch &&
        data.inputVersion &&
        control.inputVersion === data.inputVersion &&
        (control.thread.activeTurnId ?? null) === data.expectedTurnId &&
        url ===
          api +
            'targets/' +
            encodeURIComponent(control.targetId) +
            '/threads/' +
            encodeURIComponent(control.thread.id) +
            '/messages',
    )
    assert.ok(data.operationId && !ids.includes(data.operationId))
    ids.push(data.operationId)
    if (retried && index === 1) assert.ok(!('followCurrent' in data))
    else assert.equal(data.followCurrent, true)
  }
  check(
    'FE11.delivery.serial',
    ids.length === size && controls.length >= size,
    '每条消息前的末次同会话 H086 允许串行输入，设备、目标、线程、代次、轮次及输入版本与 H096 一致。普通提交明确携带 followCurrent',
  )
  if (retried)
    check(
      'FE11.delivery.retry',
      ids.length === 2 && ids[0] !== ids[1] && !('followCurrent' in sent[1].data),
      '明确重试使用独立编号且不携带 followCurrent，先前拒绝的编号不得出现在原生投递中',
    )
  // Compare only the synthetic ID sequence in the parent's private directory.
  // An explicitly rejected first message must not reach the native fixture.
  const expected = group === 'retry' ? ids.slice(1) : ids
  const digest = createHash('sha256').update(expected.join('\n')).digest('hex')
  await writeFile(evidence, digest, { flag: 'wx', mode: 0o600 })
}

await pair(() => fixture(narrow, probe, authorize))
