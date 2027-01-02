import assert from 'node:assert/strict'
import {
  api,
  origin,
  password,
  narrow,
  button,
  field,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { until } from './interaction_pair.mjs'

let device,
  tree,
  walk = 0,
  resume,
  create
function permit(req) {
  if (req.method() !== 'POST' || req.headers()['x-rc-device'] !== device) return false
  const body = req.postDataJSON()
  if (req.url() === tree && walk < 2 && body.connectionEpoch) {
    walk++
    return true
  }
  if (!body.operationId || !body.connectionEpoch) return false
  if (req.url() === resume && Object.keys(body).length === 2) {
    resume = null
    return true
  }
  if (
    req.url() === create &&
    body.directoryToken &&
    body.cwd === '/workspace' &&
    Object.keys(body).sort().join() === 'connectionEpoch,cwd,directoryToken,operationId'
  ) {
    create = null
    return true
  }
  return false
}

// Read every underlying reply. Only the missing-create-ID negative case and
// the delayed status of the same confirmed creation change response fields.
function intercept({ base, targets, target, epoch, older }) {
  const read = window.fetch
  const gate = Promise.withResolvers()
  const history = base + '/operation-history'
  const recent = base + '/operations'
  const r = (window.creationTrace = { pre: [], steps: [], phase: 'initial', release: gate.resolve })
  const isCreate = (d) =>
    d.operationId === r.id &&
    d.threadId === r.thread &&
    d.targetId === target &&
    d.action === 'create' &&
    d.state === 'confirmed' &&
    !d.reviewed
  const isOld = (d) =>
    d.operationId === older && d.action === 'resume' && d.state === 'confirmed' && d.targetId === target
  const reply = (d) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
  const waiting = () => ({ ...r.receipt, state: 'unknown', threadId: null })
  window.fetch = async function (input, opts) {
    const url = new URL(input, location.href)
    const original = url.href
    const listing = original.startsWith(history)
    const phase = r.phase
    if (listing && phase !== 'initial') url.searchParams.set('limit', '1')
    const res = await Reflect.apply(read, this, [url.href, opts])
    if (!res.ok || res.headers.get('x-rc-stub') === 'true') return res
    if (opts?.method === 'POST' && original === base + '/threads') {
      const data = await res.clone().json(),
        request = JSON.parse(opts.body)
      r.thread = data.threadId
      r.id = request.operationId
      r.ack = !!r.id && !!r.thread && isCreate(data) && request.connectionEpoch === epoch
      throw new TypeError('lost synthetic create reply')
    }
    if (opts?.method !== 'GET') return res
    if (!r.id && [targets, base + '/pending', recent].includes(original)) {
      const data = await res.clone().json()
      if (
        original === targets &&
        data.items.some((t) => t.id === target && t.manageable && t.connectionState === 'online')
      )
        r.pre.push('authorized')
      if (original === base + '/pending' && data.targetId === target && data.epoch === epoch && data.complete)
        r.pre.push('index')
      if (
        original === recent &&
        Array.isArray(data.items) &&
        !data.items.some((item) => item.action === 'create')
      )
        r.pre.push('recent')
    }
    if (r.id && original === recent + '/' + r.id) {
      const item = await res.clone().json()
      if (!isCreate(item)) return res
      if (!r.auto) {
        r.auto = opts.signal
        await gate.promise
        r.late = true
        return reply(item)
      }
      if (phase === 'missing') {
        r.steps.push('missing')
        return reply({ ...item, threadId: null })
      }
      if (phase === 'valid') r.steps.push('valid')
    }
    if (listing) {
      const data = await res.clone().json(),
        items = data.items
      const requested = new URL(original).searchParams
      if (
        phase === 'initial' &&
        !requested.size &&
        !data.nextCursor &&
        items.length === 2 &&
        items.some(isOld) &&
        items.some(isCreate)
      ) {
        r.receipt = items.find(isCreate)
        r.steps.push('global')
        return reply({ ...data, items: items.map((item) => (isCreate(item) ? waiting() : item)) })
      }
      if (
        phase === 'first' &&
        !requested.size &&
        data.nextCursor &&
        items.length === 1 &&
        isCreate(items[0])
      ) {
        r.cursor = data.nextCursor
        r.steps.push('first')
        return reply({ ...data, items: [waiting()] })
      }
      if (
        phase === 'next' &&
        r.cursor &&
        requested.size === 1 &&
        requested.get('cursor') === r.cursor &&
        !data.nextCursor &&
        items.length === 1 &&
        isOld(items[0])
      ) {
        r.steps.push('next')
        return reply({
          ...data,
          items: [...items, { ...waiting(), operationId: r.id.replaceAll('-', '').toUpperCase() }],
        })
      }
    }
    return res
  }
}

const phase = (page, value) => page.evaluate((v) => (window.creationTrace.phase = v), value)
const held = (page, expected) =>
  page.evaluate(({ target, epoch }) => {
    const r = window.creationTrace
    const items = Object.keys(sessionStorage)
      .filter((k) => k.startsWith('codex-rc.lifecycle.'))
      .flatMap((k) => JSON.parse(sessionStorage.getItem(k)))
    return (
      !r.auto.aborted &&
      items.length === 1 &&
      items.some(
        (item) =>
          item.target === target &&
          item.threadId === null &&
          item.epoch === epoch &&
          item.id === r.id &&
          item.action === 'create',
      )
    )
  }, expected)

async function run(page, writes, activate) {
  const first = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  const target = (await (await first).json()).items[0].id
  const base = api + 'targets/' + encodeURIComponent(target)
  const saved = page
    .locator('.thread-entry')
    .filter({ has: page.getByText('alpha history', { exact: true }) })
  const olderThread = await saved.getAttribute('data-thread-id')
  resume = base + '/threads/' + encodeURIComponent(olderThread) + '/resume'
  await activate(saved.locator('.thread-row'))
  const prior = page.waitForResponse(resume)
  await activate(button(page, '恢复会话'))
  const old = await (await prior).json()
  assert.ok(
    !resume &&
      old.targetId === target &&
      old.threadId === olderThread &&
      old.state === 'confirmed' &&
      old.action === 'resume',
  )
  await page.getByLabel('会话消息输入', { exact: true }).waitFor()
  if (narrow) await activate(button(page, '返回会话列表'))
  tree = base + '/directory-tree'
  const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  await activate(button(page, '新建会话'))
  await field(dialog, '新建会话连接').selectOption(target)
  const recent = page.waitForResponse(base + '/directories')
  await activate(button(dialog, '工作目录'))
  const { epoch } = await (await recent).json()
  await activate(button(dialog, '浏览目录'))
  await button(dialog, 'workspace').waitFor()
  const signed = page.waitForResponse(tree)
  await activate(button(dialog, 'workspace'))
  const selected = await (await signed).json()
  assert.ok(
    walk === 2 &&
      selected.targetId === target &&
      selected.epoch === epoch &&
      selected.cwd === '/workspace' &&
      selected.selectionToken,
  )
  await activate(button(dialog, '选择此目录'))
  const expected = { target, epoch }
  await page.evaluate(intercept, { base, targets: api + 'targets', target, epoch, older: old.operationId })
  create = base + '/threads'
  const created = page.waitForResponse(
    (r) => r.url() === base + '/threads' && r.request().method() === 'POST',
  )
  const send = button(dialog, '创建会话')
  await activate(send)
  const request = await created
  const body = request.request().postDataJSON(),
    record = await request.json()
  await button(dialog, '核对新建操作').waitFor()
  await page.waitForFunction(() => !!window.creationTrace.auto)
  const op = body.operationId
  check(
    'W21-131',
    !create &&
      request.ok() &&
      body.directoryToken === selected.selectionToken &&
      body.connectionEpoch === epoch &&
      (await send.isDisabled()) &&
      (await held(page, expected)) &&
      (await page.evaluate(() => {
        const r = window.creationTrace
        return (
          r.ack &&
          r.pre[0] === 'authorized' &&
          r.pre.indexOf('index') > 0 &&
          r.pre.indexOf('recent') > r.pre.indexOf('index')
        )
      })),
    '用户明确选中临时签名目录。真实创建前检查 H045 在线管理权、H070 目标与代次和 H067 近期记录，一次创建后丢失交付。仅核验授予路径',
  )
  await activate(button(dialog, '查看操作记录'))
  const panel = page.getByRole('dialog', { name: '操作记录', exact: true })
  const rows = panel.locator('.operation-history-item')
  const item = rows.filter({ hasText: op })
  const status = (text) => item.getByText(text, { exact: true })
  const refresh = button(panel, '刷新操作记录')
  const more = button(panel, '加载更多操作')
  const error = panel.getByRole('alert')
  await status('结果未知').waitFor()
  check(
    'W21-010',
    (await field(panel, '操作记录连接').inputValue()) === target &&
      !(await field(panel, '仅当前会话').count()) &&
      (await rows.count()) === 2 &&
      (await held(page, expected)) &&
      (await page.evaluate(() => window.creationTrace.steps.join() === 'global')),
    '由新建待核对进入指定设备首页，真实 H066 无会话、游标或状态筛选，原始包含已恢复及已新建两项。仅交付时将新建项置为未知，未测试无初选的多目标面板',
  )
  await phase(page, 'missing')
  await field(panel, '操作 ID').fill(op)
  await activate(button(panel, '按 ID 查询'))
  await error.waitFor()
  check(
    'W21-127',
    (await error.innerText()) === '操作记录范围不匹配。' &&
      !(await rows.count()) &&
      (await held(page, expected)) &&
      (await page.evaluate(() => window.creationTrace.steps.at(-1) === 'missing')),
    '真实 H068 已确认创建，交付时只移除新会话号。按号核对显示范围不匹配，未核销无会话主体',
  )
  await phase(page, 'valid')
  await activate(refresh)
  await status('已确认').waitFor()
  await page.waitForFunction(() => window.creationTrace.auto.aborted)
  const cleared = await page.evaluate(() => {
    const r = window.creationTrace
    r.release()
    return !Object.keys(sessionStorage)
      .filter((k) => k.startsWith('codex-rc.lifecycle.'))
      .some((k) => JSON.parse(sessionStorage.getItem(k)).length)
  })
  await page.waitForFunction(() => window.creationTrace.late)
  check(
    'W21-123',
    cleared &&
      (await status(record.threadId).isVisible()) &&
      !(await error.count()) &&
      (await page.evaluate(() => window.creationTrace.steps.at(-1) === 'valid')),
    '按原编号刷新，真实 H068 的新会话号核销了原目标无会话创建定位。尚待交付的同号轮询信号取消，迟交无重复写',
  )
  await phase(page, 'first')
  await activate(button(panel, '返回列表'))
  await more.waitFor()
  const preserved =
    (await status('已确认').isVisible()) &&
    (await status(record.threadId).isVisible()) &&
    (await rows.count()) === 1
  await phase(page, 'next')
  await activate(more)
  await until(async () => (await rows.count()) === 2)
  check(
    'W21-149',
    preserved &&
      (await item.count()) === 1 &&
      (await status('已确认').isVisible()) &&
      (await status(record.threadId).isVisible()) &&
      (await rows.filter({ hasText: old.operationId }).count()) === 1 &&
      !(await more.count()) &&
      (await page.evaluate(() => window.creationTrace.steps.join() === 'global,missing,valid,first,next')) &&
      writes.length === 5,
    '受控收紧 H066 到一条一页，原始签名游标。首页交付无会话的未知创建，第二页重复同号大写紧凑格式。两次均按本地确认补全实际会话号，只有一条该创建，未增加请求',
  )
}
await pair(() => fixture(narrow, run, permit))
