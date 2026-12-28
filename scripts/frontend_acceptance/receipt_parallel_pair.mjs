import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'
import { button, field, narrow, check, fixture, pair } from './registry_fixture.mjs'
import { init, send, peers, permit, pending } from './receipt_targets_pair.mjs'
import { stage, until } from './interaction_pair.mjs'

let device, review
function allow(req) {
  if (
    review &&
    req.method() === 'POST' &&
    req.url() === peers[1].exact + '/review' &&
    device &&
    req.headers()['x-rc-device'] === device &&
    JSON.stringify(req.postDataJSON()) === '{}'
  ) {
    review = false
    return true
  }
  return permit(req)
}

function matches(p, record, reviewed = false) {
  return (
    record?.targetId === p.target &&
    record.threadId === p.thread &&
    record.operationId === p.op &&
    record.state === 'unknown' &&
    record.action === 'message' &&
    record.reviewed === reviewed
  )
}

// Do not add requests or alter responses. Hold only the first automatic
// alpha read after a genuine response, so it is still active at beta review.
async function observe(page) {
  await page.evaluate(
    (prefixes) => {
      const fetch = window.fetch,
        latch = Promise.withResolvers()
      const state = (window.independentChecks = { release: latch.resolve, calls: [[], []], manual: false })
      window.fetch = async function (input, options) {
        const url = new URL(input, location.href).href
        const index = prefixes.findIndex((prefix) => url.startsWith(prefix))
        if (index === -1 || options?.method !== 'GET' || state.manual)
          return Reflect.apply(fetch, this, arguments)
        const read = { url }
        state.calls[index].push(read)
        const response = await Reflect.apply(fetch, this, arguments)
        if (response.ok) read.data = await response.clone().json()
        if (index === 0 && !state.signal) {
          state.held = performance.now()
          state.signal = options.signal
          await latch.promise
        }
        return response
      }
    },
    peers.map((p) => p.base + '/operations/'),
  )
}

async function run(page, writes, activate, requireSerial = false) {
  await init(page, activate)
  const [a, b] = peers
  await observe(page)
  page.on('request', (req) => {
    if (req.method() === 'POST' && req.url() === b.path + '/messages') device = req.headers()['x-rc-device']
  })
  await send(page, activate, a, requireSerial)
  await page.waitForFunction(() => window.independentChecks.signal)
  if (narrow) await activate(button(page, '返回会话列表'))
  await send(page, activate, b, requireSerial)
  assert.equal(a.op === b.op, process.env.RC_TASK_SCENARIO === 'same')
  // The first automatic read is due after 1 s. The held request has a
  // separate 12 s deadline. Enter no dialog until after the observation.
  await wait(2500)
  const [alpha, beta] = await page.evaluate(() => {
    const s = window.independentChecks
    if (s.signal.aborted || document.visibilityState !== 'visible') return []
    s.manual = true
    return s.calls
  })
  assert.ok(alpha?.length === 1 && alpha[0].url === a.exact && matches(a, alpha[0].data))
  assert.ok(beta.every((r) => r.url === b.exact && matches(b, r.data)))
  assert.ok((await pending(page, a)) && (await pending(page, b)))
  await stage('verify')
  await activate(button(page, '核对上次操作'))
  const dialog = page.getByRole('dialog', { name: '会话操作记录', exact: true })
  const item = dialog.locator('.operation-history-item')
  await item.getByText(b.op, { exact: true }).waitFor()
  assert.equal(await field(dialog, '操作记录连接').inputValue(), b.target)
  assert.equal(await page.evaluate(() => window.independentChecks.signal.aborted), false)
  page.once('dialog', async (d) => {
    if (d.type() === 'confirm' && d.message().includes('确认已在原终端核对')) await d.accept()
    else await d.dismiss()
  })
  review = true
  const reviewed = page.waitForResponse(b.exact + '/review')
  await activate(button(item, '已在原终端核对'))
  const reply = await reviewed
  assert.ok(reply.ok() && !review && matches(b, await reply.json(), true))
  await until(async () => !(await pending(page, b)))
  const status = await page.evaluate(() => {
    const s = window.independentChecks
    const result = {
      aborted: s.signal.aborted,
      reason: s.signal.reason?.name,
      elapsed: performance.now() - s.held,
    }
    s.release()
    return result
  })
  await activate(button(dialog, '关闭操作记录'))
  assert.equal(await field(page, '会话消息输入').inputValue(), b.text + ' draft')
  assert.ok((await pending(page, a)) && !(await pending(page, b)))
  assert.equal(writes.filter((url) => url.endsWith('/messages')).length, 2)
  assert.equal(writes.filter((url) => url.endsWith('/review')).length, 1)
  check(
    'FE6.parallel.probe',
    status.elapsed < 10000 && (!status.aborted || status.reason === 'AbortError'),
    'beta 自动 H068 次数 ' +
      beta.length +
      '，H069 后 alpha 取消 ' +
      String(status.aborted) +
      '，保留 alpha 未决与 beta 新草稿，两端各发一条合成消息',
  )
  check(
    'FE6.parallel.auto',
    beta.length >= 1,
    'alpha H068 未结束时，beta 自动读取自己的 H068，手工打开记录产生的读取不计入',
  )
  check(
    'FE6.parallel.cancel',
    !status.aborted,
    '仅人工核对 beta 的 H069 成功，alpha 正在执行的自动 H068 保持有效',
  )
  if (requireSerial)
    check(
      'FE11.H086.serial',
      a.serialVerified && b.serialVerified && a.thread === b.thread && a.target !== b.target,
      '两个目标都明确声明串行消息，且两次 H096 均携带 followCurrent，操作号隔离符合原用例',
    )
}
export function parallel() {
  return pair(() => fixture(narrow, (page, writes, activate) => run(page, writes, activate, true), allow))
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, allow))
