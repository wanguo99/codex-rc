// Delay only requests to the disposable registry. The service chooses every
// response, including the stale-member 404 and expired-session 401.
import assert from 'node:assert/strict'
import {
  api,
  auth,
  mode,
  origin,
  password,
  secret,
  login,
  fixture,
  pair,
  check,
  button,
  field,
} from './registry_fixture.mjs'
const python = mode === 'python'
const users = api + 'admin/users'
const tickets = api + 'admin/account-tickets'
const invitations = api + 'admin/open-invitations'
const H027 = auth + 'session'
const panel = (page) => page.getByRole('dialog', { name: '用户管理', exact: true })
const open = (page) => button(page, '用户管理').click()
const close = async (page) => {
  const dialog = panel(page)
  await button(dialog, '关闭管理面板').click()
  await dialog.waitFor({ state: 'detached' })
}
const read = (page, path, method = 'GET') =>
  page.waitForResponse((r) => r.url() === path && r.request().method() === method)

async function pause(page, path, reason, run) {
  await page.evaluate(
    ({ path, reason }) => {
      const fetch = window.fetch
      const timeout = AbortSignal.timeout
      const state = (window.directoryRead = {
        count: 0,
        timeouts: 0,
        waiting: false,
        finished: false,
        aborted: false,
      })
      const held = new Promise((done) => {
        state.release = done
      })
      let timer
      if (reason === 'deadline') {
        AbortSignal.timeout = (milliseconds) => {
          if (milliseconds !== 15000) return timeout.call(AbortSignal, milliseconds)
          state.timeouts++
          timer = new AbortController()
          return timer.signal
        }
      }
      state.deliver = () => {
        if (timer) timer.abort()
        state.release()
      }
      state.restore = () => {
        state.release()
        window.fetch = fetch
        if (timer) AbortSignal.timeout = timeout
        delete window.directoryRead
      }
      window.fetch = async function (input, options) {
        if (options?.method !== 'GET' || new URL(input, location.href).href !== path)
          return fetch.call(this, input, options)
        state.count++
        if (reason === 'expired') {
          state.waiting = true
          await held
        }
        const response = await fetch.call(this, input, options)
        state.status = response.status
        if (reason !== 'expired') {
          state.waiting = true
          await held
        }
        state.aborted = options.signal.aborted
        state.finished = true
        if (state.aborted) throw options.signal.reason
        return response
      }
    },
    { path, reason },
  )
  try {
    await open(page)
    await page.waitForFunction(() => window.directoryRead.waiting)
    await run()
    await page.evaluate(() => window.directoryRead.deliver())
    await page.waitForFunction(() => window.directoryRead.finished)
    const result = await page.evaluate(() => {
      const { count, timeouts, status, aborted } = window.directoryRead
      return { count, timeouts, status, aborted }
    })
    assert.equal(result.count, 1)
    assert.equal(result.timeouts, Number(reason === 'deadline'))
    assert.equal(result.aborted, reason !== 'expired')
    assert.equal(result.status, reason === 'expired' ? 401 : 200)
  } finally {
    await page.evaluate(() => window.directoryRead?.restore())
  }
}

async function directory(page, writes, activate) {
  await page.goto(origin)
  const current = await login(page, 'admin', password, activate)
  const reads = []
  page.on('request', (r) => {
    if ([H027, users, tickets, invitations].includes(r.url())) reads.push(r.url())
  })
  const dialog = panel(page)
  const table = dialog.getByRole('table')
  const error = dialog.getByRole('alert')
  const loading = dialog.getByText('正在读取…', { exact: true })
  const path = python ? tickets : users
  await pause(page, path, 'deadline', async () => {
    await loading.waitFor()
    assert.equal(await table.count(), 0)
  })
  await dialog.getByText('暂无用户。', { exact: true }).waitFor()
  check(
    'W04-118',
    !(await table.count()) &&
      !(await error.count()) &&
      !(await loading.count()) &&
      reads.join() === (python ? [users, tickets] : [users]).join(),
    python
      ? '同一个 15 秒截止发生在真实第二个读取的应答交付前，名单与票据都未发布，未发开放邀请读取'
      : 'Rust 仅提供名单，真实名单应答交付前触发 15 秒截止，不发布或报单独超时',
  )
  await close(page)
  reads.length = 0
  await pause(page, python ? invitations : users, 'abandon', async () => {
    await loading.waitFor()
    await button(page, '连接管理').click()
    await page.getByRole('dialog', { name: '连接管理', exact: true }).waitFor()
    assert.equal(await dialog.count(), 0)
  })
  check(
    'W04-119',
    !(await dialog.count()) &&
      !(await page.locator('.user-table-wrap,.ticket-row').count()) &&
      reads.join() === (python ? [users, tickets, invitations] : [users]).join(),
    '切换到连接管理时旧请求信号中止，最后一份目录应答未发布或带回旧表格',
  )
  await open(page)
  await table.waitFor()
  assert.equal(await field(dialog, 'admin 的权限').inputValue(), 'admin')
  await close(page)
  reads.length = 0
  await page.evaluate(() => {
    window.expiryEvents = 0
    window.addEventListener('codex-rc:auth-expired', () => window.expiryEvents++)
  })
  const [refusal, renewed] = await Promise.all([
    read(page, users),
    read(page, H027),
    pause(page, users, 'expired', () => page.context().clearCookies()),
  ])
  await button(page, '登录').waitFor()
  check(
    'W04-116',
    refusal.status() === 401 &&
      (await refusal.request().headerValue('x-rc-device')) === current.deviceId &&
      (await page.evaluate(() => window.expiryEvents)) === 1 &&
      renewed.ok() &&
      !(await renewed.json()).authenticated &&
      reads.join() === [users, H027].join() &&
      !(await dialog.count()) &&
      writes.length === 1,
    '移除隔离设备 Cookie 后真实目录 401，请求层通知，协调器仅复核一次，旧管理面板清除并返回登录',
  )
}

async function inaccessible(page, writes, activate) {
  const name = 'temporary-disabling'
  await page.goto(origin)
  await login(page, 'admin', password, activate)
  await open(page)
  const dialog = panel(page)
  await dialog.getByRole('table').waitFor()
  await dialog.getByRole('tab', { name: '创建用户' }).click()
  await field(dialog, '用户名').fill(name)
  await field(dialog, '初始密码').fill(secret())
  const [created] = await Promise.all([read(page, users, 'POST'), button(dialog, '创建用户').click()])
  const member = await created.json()
  assert.ok(created.status() === 201 && member.username === name && member.platformRole === 'user')
  const subject = users + '/' + encodeURIComponent(member.id)
  reset = subject + '/temporary-password'
  await dialog.getByRole('tab', { name: '用户列表' }).click()
  await field(dialog, name + ' 的操作').selectOption('reset')
  const input = field(dialog, '新临时密码')
  await input.fill(secret())
  await fixture(
    false,
    async (peer, logs, click) => {
      await peer.goto(origin)
      await login(peer, 'admin', password, click)
      await open(peer)
      peer.once('dialog', (d) => d.accept())
      const [updated] = await Promise.all([
        read(peer, subject, 'PATCH'),
        field(panel(peer), name + ' 的操作').selectOption('toggle'),
      ])
      assert.ok(
        updated.ok() && !(await updated.json()).enabled && logs.filter((url) => url === subject).length === 1,
      )
    },
    (r) => r.url() === subject && r.method() === 'PATCH' && r.postDataJSON().enabled === false,
  )
  page.once('dialog', (d) => d.accept())
  const [refused] = await Promise.all([read(page, reset, 'POST'), button(dialog, '重设密码').click()])
  await dialog.getByRole('alert').waitFor()
  check(
    'W04-011',
    refused.status() === 404 &&
      !(await dialog.getByRole('table').count()) &&
      !(await input.count()) &&
      !(await dialog.locator('.ticket-row').count()) &&
      writes.filter((url) => url === reset).length === 1,
    '另一临时设备先禁用本次新成员，旧重设表单收到实际 404，撤下目录与临时输入',
  )
}
let reset
await pair(async () => {
  await fixture(false, directory)
  if (python)
    await fixture(
      false,
      inaccessible,
      (r) => r.method() === 'POST' && (r.url() === users || r.url() === reset),
    )
})
