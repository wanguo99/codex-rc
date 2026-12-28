import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import {
  api,
  origin,
  password,
  mode,
  login,
  button,
  field,
  narrow,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { stage, until, one } from './interaction_pair.mjs'

const variant = process.env.RC_TASK_SCENARIO
const replay = variant === 'same'
const reviewing = variant === 'review' || replay
const peers = []
let owner, reviewingNow, device
const matches = (p, item, reviewed = false) =>
  item?.operationId === p.op &&
  item.targetId === p.target &&
  item.threadId === p.thread &&
  item.action === 'message' &&
  item.state === 'unknown' &&
  item.reviewed === reviewed

function permit(req) {
  const url = req.url()
  const p = peers.find((entry) => url.startsWith(entry.base + '/'))
  if (!p || req.headers()['x-rc-device'] !== device) return false
  const data = req.postDataJSON()
  if (req.method() === 'PATCH') {
    if (url === p.base + '/preferences')
      return (
        data.connectionEpoch === p.epoch &&
        !!data.scope &&
        Number.isSafeInteger(data.revision) &&
        Object.keys(data.data).sort().join() === 'manualOrder,pins,seen' &&
        !data.data.pins.length &&
        !data.data.manualOrder.length &&
        Object.keys(data.data.seen).length === 1 &&
        !!data.data.seen[p.thread]
      )
    if (!url.startsWith(p.path + '/reading?')) return false
    const params = new URL(url).searchParams
    return params.get('epoch') === p.epoch && !!params.get('scope') && params.get('archived') === 'false'
  }
  if (req.method() !== 'POST') return false
  if (reviewingNow === p && url === p.exact + '/review' && JSON.stringify(data) === '{}') {
    reviewingNow = null
    return true
  }
  if (
    owner !== p ||
    p.op ||
    url !== p.path + '/messages' ||
    data.connectionEpoch !== p.epoch ||
    !data.inputVersion ||
    data.text !== p.text ||
    data.expectedTurnId !== null ||
    data.files ||
    data.images ||
    data.followCurrent !== (p.serialVerified || mode === 'python' ? true : undefined)
  )
    return false
  if (p === peers[1] && (data.operationId === peers[0].op) !== replay) return false
  p.op = data.operationId
  p.exact = p.base + '/operations/' + p.op
  owner = null
  return true
}

async function pending(page, p) {
  return page.evaluate(
    ({ op, target, thread, epoch }) => {
      const keys = Object.keys(sessionStorage).filter((k) => k.startsWith('codex-rc.unified.operations.'))
      return (
        keys.length === 1 &&
        JSON.parse(sessionStorage.getItem(keys[0])).filter(
          (row) =>
            row.target === target &&
            row.threadId === thread &&
            row.epoch === epoch &&
            row.id === op &&
            row.action === 'message',
        ).length === 1
      )
    },
    { op: p.op, target: p.target, thread: p.thread, epoch: p.epoch },
  )
}
const current = (p, versions) => versions?.[p.target]?.epoch
async function init(page, activate) {
  let versions
  page.on('websocket', (ws) =>
    ws.on('framereceived', ({ payload }) => {
      const event = JSON.parse(payload)
      if (event.type === 'targets.changed' && event.schemaVersion === 2) versions = event.targets
    }),
  )
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const session = await login(page, 'admin', password, activate)
  device = session.deviceId
  const available = (await (await targets).json()).items
  assert.equal(available.length, 2)
  for (const label of ['alpha', 'beta']) {
    const ref = available.find((t) => t.label === label)
    assert.ok(ref.manageable && ref.connectionState === 'online')
    const target = ref.id
    const row = page
      .locator('.thread-entry')
      .filter({ has: page.getByText(label + ' current', { exact: true }) })
    await row.waitFor()
    const thread = await row.getAttribute('data-thread-id')
    const base = api + 'targets/' + encodeURIComponent(target)
    const path = base + '/threads/' + encodeURIComponent(thread)
    const epoch = await until(() => current({ target }, versions))
    peers.push({
      target,
      thread,
      base,
      epoch,
      path,
      row,
      text: label + ' unanswered',
      history: base + '/operation-history',
    })
  }
  assert.ok(peers[0].target !== peers[1].target && peers[0].thread === peers[1].thread)
  return () => versions
}
async function send(page, activate, p, requireSerial = false) {
  const response = page.waitForResponse(p.path + '/control')
  await activate(p.row.locator('.thread-row'))
  const data = await controlReply(await response, p, requireSerial)
  assert.ok(
    data.epoch === p.epoch &&
      data.targetId === p.target &&
      data.thread.id === p.thread &&
      data.thread.canSend,
  )
  const input = field(page, '会话消息输入')
  assert.equal(await input.inputValue(), '')
  const menu = button(page, '核对上次操作')
  assert.ok(!(await menu.count()))
  await input.fill(p.text)
  if (replay && p === peers[1]) {
    // Only the explicit second synthetic turn uses an already observed UUID,
    // once, on a different authorized target. No global generator is changed.
    await page.evaluate((id) => {
      const original = crypto.randomUUID
      crypto.randomUUID = function () {
        crypto.randomUUID = original
        return id
      }
    }, peers[0].op)
  }
  owner = p
  const accepted = page.waitForResponse(p.path + '/messages')
  await activate(page.locator('button.send:enabled'))
  const reply = await accepted
  assert.ok(reply.ok() && !owner && !!p.op && matches(p, await reply.json()))
  await menu.waitFor()
  await page.locator('.message.user').filter({ hasText: p.text }).waitFor()
  assert.ok(await pending(page, p))
  await input.fill(p.text + ' draft')
}
async function list(page, p, settings, trigger) {
  const query = new URLSearchParams(settings).toString()
  const waiting = page.waitForResponse((r) => r.url().split('?')[0] === p.history)
  await trigger()
  const reply = await waiting
  assert.ok(reply.ok() && new URL(reply.url()).searchParams.toString() === query)
  return matches(p, one((await reply.json()).items))
}
async function open(page, activate, a, b) {
  const dialog = page.getByRole('dialog', { name: '会话操作记录', exact: true })
  const target = field(dialog, '操作记录连接'),
    state = field(dialog, '操作状态'),
    input = field(dialog, '操作 ID')
  const row = dialog.locator('.operation-history-item')
  const on = (p) => row.getByText(p.op, { exact: true }).waitFor()
  const exact = async (p) => {
    const compact = p.op.replaceAll('-', '').toUpperCase()
    const response = page.waitForResponse(p.base + '/operations/' + compact)
    await input.fill(compact)
    await activate(button(dialog, '按 ID 查询'))
    const reply = await response
    assert.ok(reply.ok() && matches(p, await reply.json()))
    await on(p)
    await button(dialog, '返回列表').waitFor()
  }
  assert.ok(await list(page, b, { threadId: b.thread }, () => activate(button(page, '核对上次操作'))))
  await on(b)
  assert.equal(await target.inputValue(), b.target)
  assert.ok(
    await list(page, b, { threadId: b.thread, state: 'unknown' }, () => state.selectOption('unknown')),
  )
  await on(b)
  await exact(b)
  const switched = await list(page, a, { state: 'unknown' }, () => target.selectOption(a.target))
  await on(a)
  const cleared = async () =>
    !(await button(dialog, '返回列表').count()) &&
    (await input.inputValue()) === '' &&
    (await state.inputValue()) === 'unknown'
  const ready =
    switched &&
    (await cleared()) &&
    (await target.inputValue()) === a.target &&
    (await target.locator('option').allTextContents()).slice(1).sort().join() === 'alpha,beta'
  if (variant === 'switch')
    check(
      'W21-012',
      ready,
      '两个有同号会话的独立授权目标。按精确编号查询 beta 后切换 alpha，清空输入和精确查询，保留未知状态，仅用目标和状态读取 H066 首页',
    )
  else assert.ok(ready)
  if (variant === 'switch' || reviewing) await exact(a)
  return { dialog, target, state, input, on, row, cleared }
}
async function gate(page, a) {
  const lookup = variant === 'exact'
  const path = reviewing
    ? a.exact + '/review'
    : lookup
      ? a.base + '/operations/' + a.op.replaceAll('-', '').toUpperCase()
      : a.history + '?state=unknown'
  await page.evaluate(
    ({ path, reviewing, exact, lookup }) => {
      const native = window.fetch
      const latch = Promise.withResolvers()
      const info = (window.lateRecord = { release: latch.resolve })
      window.fetch = async function (input, options) {
        const url = new URL(input, location.href).href,
          verb = options?.method
        const response = await Reflect.apply(native, this, arguments)
        if (!response.ok) return response
        if (url === path && verb === (reviewing ? 'POST' : 'GET') && !info.started) {
          info.started = true
          const body = await response.clone().json()
          info.item = reviewing || lookup ? body : body.items?.[0]
          info.signal = options.signal
          await latch.promise
          info.released = true
          return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } })
        }
        if (reviewing && !info.started && verb === 'GET' && url === exact)
          info.before = await response.clone().json()
        if (
          (!reviewing || info.started) &&
          verb === 'GET' &&
          (url === exact || url.split('?')[0] === exact.split('/operations/')[0] + '/operations')
        )
          await latch.promise
        return response
      }
    },
    { path, reviewing, exact: a.exact, lookup },
  )
}
async function hold(page, activate, d, a) {
  await gate(page, a)
  if (reviewing) {
    reviewingNow = a
    page.once('dialog', async (dialog) => {
      if (dialog.type() === 'confirm' && dialog.message().includes('确认已在原终端核对'))
        await dialog.accept()
      else await dialog.dismiss()
    })
    await activate(button(d.row, '已在原终端核对'))
  } else {
    await stage('peer')
    if (variant === 'exact') {
      await d.input.fill(a.op.replaceAll('-', '').toUpperCase())
      await activate(button(d.dialog, '按 ID 查询'))
    } else await activate(button(d.dialog, '刷新操作记录'))
  }
  await page.waitForFunction(() => window.lateRecord.item)
  assert.ok(matches(a, await page.evaluate(() => window.lateRecord.item), true) && !reviewingNow)
  if (reviewing) assert.ok(matches(a, await page.evaluate(() => window.lateRecord.before)))
}
async function run(page, writes, activate) {
  const versions = await init(page, activate)
  const [a, b] = peers
  await send(page, activate, a)
  if (narrow) await activate(button(page, '返回会话列表'))
  await send(page, activate, b)
  const d = await open(page, activate, a, b)
  if (variant !== 'switch') await hold(page, activate, d, a)
  assert.ok((await pending(page, a)) && (await pending(page, b)))
  const survivor = await list(page, b, { threadId: b.thread, state: 'unknown' }, () => stage('revoke'))
  await a.row.waitFor({ state: 'detached' })
  await d.on(b)
  await until(() => !current(a, versions()) && current(b, versions()) === b.epoch)
  const clean = async () =>
    survivor &&
    (await d.cleared()) &&
    (await d.target.inputValue()) === b.target &&
    (await d.row.count()) === 1 &&
    (await d.row.innerText()).includes('结果未知') &&
    !(await d.row.innerText()).includes('已人工核对') &&
    (await pending(page, b))
  if (variant === 'switch') {
    check(
      'W21-014',
      (await clean()) && !(await d.target.locator('option[value="' + a.target + '"]').count()),
      '按已撤销临时目标精确查询时，只余 beta，自动改选并清空精确输入，原状态筛选和会话范围保留',
    )
  } else {
    const retained = await pending(page, a)
    await page.evaluate(() => window.lateRecord.release())
    await page.waitForFunction(() => window.lateRecord.released)
    await until(() => d.target.isEnabled())
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
    const ok = retained === (await pending(page, a)) && (await clean())
    if (variant === 'page' || variant === 'exact')
      check(
        'W21-074',
        ok && retained && (await page.evaluate(() => window.lateRecord.signal.aborted)),
        '另一设备核对临时 alpha 后，真实 ' +
          (variant === 'page' ? 'H066 首页' : 'H068 按号查询') +
          '已读带人工核对标记的行。撤去目标前暂缓交付，随后信号已中止、原设备日志未因晚到记录改变，beta 仍未知。未测登录切换',
      )
    else
      check(
        'W21-075',
        ok && retained,
        replay
          ? '受控使不同目标的两次独立消息使用相同操作号和会话号。真实 alpha H069 核对成功后延迟响应并撤权，不能吞掉 beta 同号未决项或清除旧日志'
          : '真实 H068 精确结果只读，人工确认临时 alpha 的 H069 已成功。回包被暂缓至撤权后，原日志与 beta 未决项仍在，未重发原动作',
      )
  }
  await activate(button(d.dialog, '关闭操作记录'))
  await button(page, '核对上次操作').waitFor()
  assert.ok(await pending(page, b))
  assert.equal(await field(page, '会话消息输入').inputValue(), b.text + ' draft')
  assert.ok(!(await page.locator('.message.user').filter({ hasText: a.text }).count()))
  assert.equal(writes.filter((url) => url.endsWith('/messages')).length, 2)
  assert.equal(writes.filter((url) => url.endsWith('/review')).length, Number(reviewing))
}
async function controlReply(response, p, requireSerial) {
  const data = await response.json()
  if (requireSerial) {
    assert.ok(
      response.status() === 200 &&
        response.headers()['x-rc-stub'] !== 'true' &&
        data.serialMessages === true &&
        data.thread.attached &&
        !data.thread.activeTurnId &&
        data.thread.id === p.thread &&
        data.targetId === p.target &&
        data.epoch === p.epoch &&
        data.inputVersion,
    )
    p.serialVerified = true
  }
  return data
}
export { init, send, pending, permit, peers }
if (fileURLToPath(import.meta.url) === process.argv[1]) await pair(() => fixture(narrow, run, permit))
