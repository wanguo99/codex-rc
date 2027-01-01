// Request-only deployments use the private Python registry. The Rust profile
// only exposes direct connections, so verify the unavailable branch there.
import assert from 'node:assert/strict'
import {
  api,
  button,
  field,
  fixture,
  pair,
  mode,
  login,
  origin,
  password,
  check,
} from './registry_fixture.mjs'
import { dialog, hidden, list, once } from './ssh_detail.mjs'
const queue = api + 'environment-requests'
const approvals = api + 'approved-bindings'
const policy = api + 'enrollment-policy'
const authorized = new Set()
const rows = new Map()
const ids = new Set()
const permit = (r) => {
  if (r.method() === 'DELETE') return ids.has(r.url())
  if (r.method() !== 'POST' || ![queue, list].includes(r.url())) return false
  const body = r.postDataJSON()
  if (r.url() === list) return authorized.has(body.approvalId) && Object.keys(body).length === 1
  const expected = rows.get(body.label)
  return (
    expected && Object.keys(body).length === 5 && Object.entries(expected).every(([k, v]) => v === body[k])
  )
}
async function start(page, activate, touch) {
  await page.goto(origin)
  const initial = once(page, list)
  await login(page, 'admin', password, activate)
  assert.equal((await (await initial).json()).items.length, 0)
  const setup = button(page, '添加 Codex 设备')
  const panel = dialog(page, '连接管理')
  const form = dialog(page, '新增 SSH 连接')
  const [pol, bound, pending] = await Promise.all([
    once(page, policy),
    once(page, approvals),
    once(page, queue),
    activate(touch ? setup : button(page, '连接管理')),
  ])
  await panel.waitFor()
  const settings = await pol.json()
  const approved = (await bound.json()).items
  if (touch) {
    await form.waitFor()
    assert.ok(!(await field(form, '主机 IP').inputValue()) && !(await field(form, 'SSH 用户名').inputValue()))
    await activate(button(form, '取消'))
    await hidden(form)
    await activate(button(panel, '关闭管理面板'))
    await hidden(panel)
    check(
      'W05-102',
      (await setup.evaluate((el) => el === document.activeElement)) && pol.ok() && bound.ok() && pending.ok(),
      '手机空态读取策略、核准与本人登记后打开空白表单，取消并退出回到原入口',
    )
    await activate(button(page, '展开导航侧栏'))
    await activate(button(page, '连接管理'))
    await panel.waitFor()
  }
  const entry = (label) => panel.locator('.enrollment-row').filter({ hasText: label })
  return { settings, approved, form, panel, entry }
}

async function cancel(page, activate, row, id, stale) {
  const url = queue + '/' + encodeURIComponent(id)
  ids.add(url)
  const [res, read] = await Promise.all([
    once(page, url, 'DELETE'),
    stale ? null : once(page, queue),
    activate(button(row, '取消登记')),
  ])
  if (stale) {
    const error = page.locator('.enrollment-error[role=alert]')
    await error.waitFor()
    const failure = await res.json()
    const visible = await error.innerText()
    check(
      'W05-010',
      res.status() === 404 &&
        failure.detail === '运行环境或登记记录不可用。' &&
        visible.includes('连接或登记记录不可用。') &&
        visible.includes(failure.requestId) &&
        !(await dialog(page, '新增 SSH 连接').count()),
      '同一账号另一设备已撤销此请求，旧设备再撤销获 404，错误显示在管理面板',
    )
  } else {
    await hidden(row)
    check(
      'W05-008',
      res.ok() && (await res.json()).accepted && !(await read.json()).items.some((r) => r.id === id),
      '只按当前申请编号取消并复读，未完成列表不再包含该申请',
    )
  }
}

async function run(page, writes, activate) {
  const { form, panel, entry, approved, settings } = await start(page, activate, true)
  if (mode === 'rust') {
    await panel.getByText('当前服务暂不支持读取登记申请。').waitFor()
    check(
      'W05-005',
      settings.directOnly &&
        settings.selfService &&
        !approved.length &&
        !(await button(panel, '添加已核准连接').count()) &&
        writes.length === 1,
      'Rust 仅开放直接连接，申请列表占位且无人工认领入口，未向主机发出请求',
    )
    return
  }
  assert.ok(!settings.directOnly && !settings.selfService && approved.length === 2)
  for (const item of approved) {
    assert.ok(!item.targetId)
    authorized.add(item.id)
    const row = entry(item.label)
    const text = await row.innerText()
    assert.ok(
      text.includes(item.linuxUser + '@' + item.address) &&
        text.includes(String(item.port)) &&
        text.includes(item.hostFingerprint),
    )
  }
  check(
    'W05-004',
    (await panel.locator('.enrollment-row').count()) === 2 &&
      (await button(panel, '添加已核准连接').count()) === 2,
    '两条私有预置记录均无关联目标，显示准确名称、端点及指纹',
  )
  const pending = 'queued'
  const waiting = entry(pending)
  const add = button(panel, '添加 Codex 设备')
  async function apply(label, suffix, enter) {
    const address = '192.0.2.' + suffix
    const body = { label, address, port: 22, linuxUser: 'fixture', socketPath: '/fixture/control.sock' }
    rows.set(label, body)
    await activate(add)
    await field(form, '主机 IP').fill(address)
    await field(form, 'SSH 用户名').fill(body.linuxUser)
    assert.ok(await form.locator('details').evaluate((el) => el.open))
    await field(form, '连接名称').fill(label)
    const socket = field(form, 'Codex Socket 绝对路径')
    await socket.fill(body.socketPath)
    const [res] = await Promise.all([
      once(page, queue, 'POST'),
      enter ? socket.press('Enter') : activate(button(form, '提交登记')),
    ])
    const result = await res.json()
    check(
      enter ? 'W05-039' : 'W05-038',
      res.ok() && !!result.requestId !== !!result.approvalId,
      (enter ? '回车' : '点击') + '仅提交标签、地址、端口、用户与指定 Socket 五个登记字段，无登录或 SSH 凭据',
    )
    await hidden(form)
    return result
  }
  const request = await apply(pending, 43, false)
  await panel.getByText('登记申请已提交，等待部署者核准。').waitFor()
  check(
    'W05-041',
    request.requestId && (await waiting.innerText()).includes('待核准') && writes.length === 2,
    '未预置端点保留本人申请并提示等待核准，未发出连接请求',
  )
  await fixture(
    false,
    async (peer, other, click) => {
      const menu = await start(peer, click, false)
      await cancel(peer, click, menu.entry(pending), request.requestId, false)
      assert.equal(other.length, 2)
    },
    permit,
  )
  await cancel(page, activate, waiting, request.requestId, true)
  const bound = approved.find((item) => item.label === 'seeded')
  const [claimed, fresh] = await Promise.all([
    once(page, list, 'POST'),
    once(page, approvals),
    activate(button(entry(bound.label), '添加已核准连接')),
  ])
  const target = await claimed.json()
  await panel.locator('.environment-card').filter({ hasText: bound.label }).waitFor()
  await hidden(entry(bound.label))
  check(
    'W05-009',
    claimed.ok() &&
      claimed.request().postDataJSON().approvalId === bound.id &&
      target.label === bound.label &&
      (await fresh.json()).items.some((b) => b.id === bound.id && b.targetId === target.id) &&
      (await panel.locator('.enrollment-row').count()) === 1,
    '仅提交已选核准编号，列表新增对应设备，已认领记录从未完成列表移除',
  )
  const [auto, result] = await Promise.all([once(page, list, 'POST'), apply('automatic', 42, true)])
  const joined = await auto.json()
  await panel.locator('.environment-card').filter({ hasText: 'automatic' }).waitFor()
  await hidden(entry('automatic'))
  check(
    'W05-040',
    result.approvalId &&
      !result.requestId &&
      auto.ok() &&
      auto.request().postDataJSON().approvalId === result.approvalId &&
      joined.id !== target.id &&
      joined.label === 'automatic' &&
      writes.length === 6,
    '已预置端点登记即返回核准编号，继续认领并生成另一张设备卡片，未自动连接',
  )
}
await pair(() => fixture(true, run, permit))
