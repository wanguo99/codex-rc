// Each server starts with a private, empty registry. Generate a member through
// the actual administration UI and exit before any password replacement.
import assert from 'node:assert/strict'
import {
  api,
  auth,
  origin,
  password,
  button,
  field,
  secret,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'

const users = api + 'admin/users'
const name = 'unconfigured-member'
const initial = secret()
let id
async function create(page, writes, activate) {
  await page.goto(origin)
  const admin = await login(page, 'admin', password, activate)
  await button(page, '用户管理').click()
  const panel = page.getByRole('dialog', { name: '用户管理' })
  await panel.getByRole('tab', { name: '创建用户' }).click()
  await field(panel, '用户名').fill(name)
  await field(panel, '初始密码').fill(initial)
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url() === users && r.request().method() === 'POST'),
    button(panel, '创建用户').click(),
  ])
  const user = await response.json()
  assert.ok(
    response.status() === 201 &&
      user.username === name &&
      user.id &&
      user.id !== admin.user.id &&
      user.platformRole === 'user' &&
      user.mustChangePassword &&
      writes.join() === [auth + 'login', users].join(),
  )
  id = user.id
}
async function restricted(page, writes, activate) {
  const privateRequests = []
  page.on('request', (r) => {
    if (r.url().startsWith(api) && !r.url().startsWith(auth) && r.url() !== api + 'deployment')
      privateRequests.push(r.method())
  })
  let streams = 0
  page.on('websocket', () => streams++)
  await page.goto(origin)
  const current = await login(page, name, initial, activate)
  assert.ok(current.mustChangePassword && current.user.id === id && current.deviceId)
  await page.evaluate(() =>
    history.replaceState(
      {
        ...history.state,
        keep: 'other',
        codexRcOpenSession: { thread: 'stale' },
        codexRcReadingPositions: [{ id: 'stale' }],
      },
      '',
    ),
  )
  const [read] = await Promise.all([page.waitForResponse(auth + 'session'), page.reload()])
  const session = await read.json()
  const form = page.locator('.password-change-form')
  await form.waitFor()
  check(
    'W02-004.restricted',
    read.ok() &&
      session.mustChangePassword &&
      session.user.id === id &&
      session.deviceId === current.deviceId &&
      (await page.evaluate(
        () =>
          history.state.keep === 'other' &&
          history.state.codexRcOpenSession === null &&
          history.state.codexRcReadingPositions?.length === 0,
      )) &&
      !(await page.locator('.workspace').count()) &&
      !streams &&
      !privateRequests.length &&
      writes.join() === auth + 'login',
    '须改密的同一设备重载，清空旧会话定位和阅读记录，保留无关历史状态，未请求私有目录或建立工作台流',
  )
  const [exit, checkSession] = await Promise.all([
    page.waitForResponse(auth + 'logout'),
    page.waitForResponse(auth + 'session'),
    activate(button(form, '退出登录')),
  ])
  await button(page, '登录').waitFor()
  check(
    'W02-038',
    exit.ok() &&
      exit.request().method() === 'POST' &&
      (await exit.request().headerValue('x-rc-device')) === current.deviceId &&
      !(await exit.json()).authenticated &&
      checkSession.ok() &&
      !(await checkSession.json()).authenticated &&
      !(await form.count()) &&
      !streams &&
      !privateRequests.length &&
      writes.join() === [auth + 'login', auth + 'logout'].join(),
    '首次改密页直接退出该设备，服务与复核均确认匿名，未提交改密或进入工作台',
  )
}
await pair(async () => {
  await fixture(
    false,
    create,
    (r) =>
      r.url() === users &&
      r.method() === 'POST' &&
      r.postDataJSON().username === name &&
      r.postDataJSON().platformRole === 'user',
  )
  for (const touch of [false, true]) await fixture(touch, restricted)
})
