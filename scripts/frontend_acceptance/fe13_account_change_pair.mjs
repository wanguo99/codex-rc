import assert from 'node:assert/strict'
import {
  api,
  origin,
  narrow,
  password,
  login,
  field,
  button,
  fixture,
  check,
  pair,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
import { step, until } from './epoch_locator_pair.mjs'

const reader = readerAccess()
let allowReconnect
function permit(req) {
  if (reader.permit(req)) return true
  if (!allowReconnect || req.method() !== 'POST' || req.url() !== allowReconnect) return false
  const data = req.postDataJSON()
  if (Object.keys(data).join() !== 'operationId' || !data.operationId) return false
  allowReconnect = null
  return true
}
async function run(page, writes, activate) {
  const subscriptions = []
  page.on('websocket', (ws) =>
    ws.on('framesent', ({ payload }) => {
      const f = JSON.parse(payload)
      if (f.type === 'transcript.subscribe' && f.scope) subscriptions.push(f.scope)
    }),
  )
  await page.goto(origin)
  const initial = page.waitForResponse(api + 'targets')
  const { deviceId } = await login(page, 'admin', password, activate)
  const [{ id: target }] = (await (await initial).json()).items
  const base = api + 'targets/' + encodeURIComponent(target)
  const row = (label) => page.locator('.thread-entry').filter({ has: page.getByText(label, { exact: true }) })
  const old = row('alpha current')
  const thread = await old.getAttribute('data-thread-id')
  const path = reader.select(base, thread)
  const body = (text) => page.locator('.chat .transcript').getByText(text, { exact: true })
  const saved = () => page.evaluate(() => history.state?.codexRcOpenSession)
  const draft = field(page, '会话消息输入')
  await activate(old.locator('.thread-row'))
  await body('alpha paired message').waitFor()
  await page.waitForFunction(() => !!history.state?.codexRcOpenSession?.account)
  const first = await saved()
  await draft.fill('discard on account change')
  await until(() =>
    subscriptions.some((s) => s.target === target && s.threadId === thread && s.epoch === first.epoch),
  )
  check(
    'F08-035.initial',
    first.epoch &&
      first.threadId === thread &&
      first.target === target &&
      (await draft.inputValue()) === 'discard on account change',
    '旧账号已订阅并显示同号会话，保留未发草稿',
  )
  await step('retire')
  await old.waitFor({ state: 'detached' })
  await body('alpha paired message').waitFor({ state: 'detached' })
  await draft.waitFor({ state: 'detached' })
  if (narrow) await activate(button(page, '展开导航侧栏'))
  await activate(button(page, '连接管理'))
  const panel = page.getByRole('dialog', { name: '连接管理', exact: true })
  const card = panel.locator('[data-environment-id="' + target + '"]')
  await activate(button(card, '详情'))
  const detail = page.getByRole('dialog', { name: '连接详情', exact: true })
  await detail.getByText(/账号已变化.*核对账号后重新连接/).waitFor()
  await activate(button(detail, '关闭连接详情'))
  await detail.waitFor({ state: 'detached' })
  await step('offline')
  check(
    'F08-035.retired',
    !(await old.count()) &&
      !(await draft.count()) &&
      !writes.includes(base + '/reconnect') &&
      !writes.includes(base + '/connect'),
    '合成原生端通知账号变化后，旧行、正文和输入框卸载，提示用户核对账号，手动重连前旧正文读取被拒',
  )
  const reconnect = base + '/reconnect'
  const response = page.waitForResponse(reconnect)
  subscriptions.length = 0
  allowReconnect = reconnect
  await activate(button(card, '连接'))
  const reply = await response
  assert.ok(reply.ok() && (await reply.request().headerValue('x-rc-device')) === deviceId)
  await card.locator('.device-state[data-state=online]').waitFor()
  await activate(button(panel, '关闭管理面板'))
  await panel.waitFor({ state: 'detached' })
  const next = row('reopened current')
  await next.waitFor()
  check(
    'F08-035.manual',
    writes.filter((url) => url === reconnect).length === 1 &&
      (await next.getAttribute('data-thread-id')) === thread &&
      !(await saved()) &&
      !(await draft.count()) &&
      !subscriptions.length,
    '仅点击一次连接，重新核验后目录返回同号新行，未自动打开旧会话或订阅旧正文',
  )
  const content = page.waitForResponse(
    (r) => r.request().method() === 'GET' && r.url().split('?')[0] === path + '/transcript',
  )
  await activate(next.locator('.thread-row'))
  await body('new paired message').waitFor()
  await page.waitForFunction(() => !!history.state?.codexRcOpenSession?.account)
  const last = await saved()
  const transcript = await content
  assert.ok(transcript.ok() && (await transcript.request().headerValue('x-rc-device')) === deviceId)
  assert.equal(new URL(transcript.url()).searchParams.get('archived'), 'false')
  const actual = await transcript.json()
  await until(() => subscriptions.some((s) => s.threadId === thread && s.epoch === last.epoch))
  await step('restored')
  check(
    'F08-035.isolated',
    last.target === target &&
      last.threadId === thread &&
      last.account !== first.account &&
      last.epoch &&
      last.epoch !== first.epoch &&
      actual.epoch === last.epoch &&
      actual.targetId === target &&
      actual.threadId === thread &&
      subscriptions.every((s) => s.epoch === last.epoch && s.target === target && s.threadId === thread) &&
      !(await old.count()) &&
      !(await body('alpha paired message').count()) &&
      (await draft.inputValue()) === '' &&
      writes.filter((url) => url === reconnect).length === 1,
    '新账号作用域和代次均已替换，显示新正文且草稿为空。旧代次恢复请求 409，未触发原生恢复',
  )
}
await pair(() => fixture(narrow, run, permit))
