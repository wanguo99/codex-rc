// No invented service replies. Delay requests or remove connectivity only in
// this private browser, then let the running backend handle the next request.
import assert from 'node:assert/strict'
import { api, auth, origin, button, password, secret, fixture, pair, check } from './registry_fixture.mjs'

const session = auth + 'session'
const signIn = auth + 'login'
const marker = api + 'deployment'
const capability = session + '?capabilities=browser-login'
const retry = (page) => button(page, '重新读取登录状态')
const name = (page) => page.locator('#login-name')
const online = (page) => page.evaluate(() => window.dispatchEvent(new Event('online')))
const settled = (page) =>
  page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
  )
const outage = async (page, run) => {
  let blocked = 0
  const drop = (route) => {
    blocked++
    return route.abort()
  }
  await page.route(session, drop)
  try {
    await run()
    await retry(page).waitFor({ timeout: 20000 })
    await page.locator('.login-card').getByRole('alert').waitFor()
    assert.ok(blocked && !(await page.locator('.workspace').count()))
  } finally {
    await page.unroute(session, drop)
  }
}
async function hold(page, url) {
  const pause = Promise.withResolvers()
  await page.route(
    url,
    async (route) => {
      await pause.promise
      await route.fallback()
    },
    { times: 1 },
  )
  return pause.resolve
}
async function startup(page, writes) {
  const requests = []
  page.on('request', (r) => requests.push(r.url()))
  await page.addInitScript(() => {
    if (sessionStorage.getItem('codex-rc.logout.v1.central') === null)
      sessionStorage.setItem(
        'codex-rc.logout.v1.central',
        JSON.stringify({ mode: 'central', device: 'invalid device' }),
      )
    history.replaceState(
      {
        codexRcOpenSession: { thread: 'removed' },
        codexRcReadingPositions: [{ id: 'removed' }],
        keep: 'retained',
      },
      '',
    )
  })
  const release = await hold(page, marker)
  const received = page.waitForResponse(marker)
  await outage(page, async () => {
    const [shared, app] = await Promise.all([
      page.waitForResponse(capability),
      page.waitForResponse((r) => r.url().startsWith(origin + '/assets/RcApp-') && r.url().endsWith('.js')),
      page.waitForRequest(marker),
      page.goto(origin + '/login', { waitUntil: 'commit' }),
    ])
    try {
      const probe = await shared.json()
      check(
        'W01-016.prepare',
        app.ok() &&
          shared.ok() &&
          probe.sharedLogin &&
          !probe.authenticated &&
          !(await name(page).count()) &&
          !requests.includes(session) &&
          !requests.includes(api + 'targets') &&
          !writes.length,
        '浏览器暂缓部署探测，公共登录模块和匿名共享登录探测已返回，尚未挂载应用或读取身份',
      )
    } finally {
      release()
    }
  })
  const deployment = await received
  check(
    'W01-016',
    deployment.ok() &&
      (await deployment.json()).apiVersion === 2 &&
      requests.indexOf(marker) < requests.indexOf(session) &&
      requests.indexOf(capability) < requests.indexOf(session) &&
      !(await name(page).count()) &&
      !requests.includes(api + 'targets') &&
      !writes.length,
    '部署与匿名能力探测完成后才尝试读取真实身份，浏览器模拟身份读取断线时显示重新读取入口',
  )
  const recover = async (action) => {
    const count = requests.filter((u) => u === session).length
    const [read] = await Promise.all([page.waitForResponse(session), action()])
    await name(page).waitFor()
    return (
      read.ok() &&
      !(await read.json()).authenticated &&
      requests.filter((u) => u === session).length === count + 1 &&
      !(await retry(page).count()) &&
      !(await page.getByRole('alert').count()) &&
      !writes.length
    )
  }
  const recovered = await recover(() => online(page))
  const count = requests.filter((u) => u === session).length
  await online(page)
  await settled(page)
  check(
    'W02-006',
    recovered && count === requests.filter((u) => u === session).length,
    '受控 online 事件使身份读取失败的登录页补读一次，已有匿名能力后再次联网不重复读取',
  )
  check(
    'W02-004.anonymous',
    (await page.evaluate(() => {
      const state = history.state
      return (
        state.keep === 'retained' &&
        state.codexRcOpenSession === null &&
        state.codexRcReadingPositions?.length === 0
      )
    })) && !requests.includes(api + 'targets'),
    '未登录时仅清除聊天定位与阅读记录，不请求私有目录',
  )
  for (const record of [
    { mode: 'other', device: 'fixture' },
    { mode: 'central', device: 'x'.repeat(129) },
  ]) {
    await page.evaluate(
      (value) => sessionStorage.setItem('codex-rc.logout.v1.central', JSON.stringify(value)),
      record,
    )
    assert.ok(await recover(() => page.reload({ waitUntil: 'commit' })))
  }
  check(
    'W02-049',
    !writes.length &&
      !(await page.getByText('工作台已锁定').count()) &&
      (await name(page).isVisible()) &&
      !requests.includes(api + 'targets'),
    '设备名含空格、命名空间无效或超长时，重载均不触发退出核对，仍进入正常匿名登录页',
  )
}
async function signin(page, writes, activate) {
  await page.goto(origin)
  const username = name(page)
  const input = page.locator('#login-password')
  const submit = button(page, '登录')
  await username.fill('unused-login-fixture')
  await input.fill(secret())
  const [rejected] = await Promise.all([page.waitForResponse(signIn), activate(submit)])
  const alert = page.locator('.login-card').getByRole('alert')
  await alert.waitFor()
  const denial = await rejected.json()
  check(
    'W02-020.refused',
    rejected.status() === 401 &&
      (await alert.textContent()).includes(denial.detail) &&
      (await submit.isEnabled()) &&
      writes.join() === signIn &&
      !(await page.locator('.workspace').count()),
    '合成不存在的账号收到真实拒绝，匿名表单恢复且可修正，不自动重发',
  )
  await activate(button(page, '显示密码'))
  assert.equal(await input.getAttribute('type'), 'text')
  await page.evaluate((value) => {
    document.querySelector('#login-name').value = 'admin'
    document.querySelector('#login-password').value = value
  }, password)
  const release = await hold(page, signIn)
  await outage(page, async () => {
    const [attempt] = await Promise.all([page.waitForRequest(signIn), username.press('Enter')])
    const data = attempt.postDataJSON()
    const accepted = page.waitForResponse(signIn)
    try {
      check(
        'W02-009',
        data.username === 'admin' && data.password === password,
        '受控静默更新 DOM 后提交最新字段，未使用旧凭据。未调用系统密码管理器',
      )
      await username.press('Enter')
      check(
        'W02-047',
        (await username.inputValue()) === 'admin' &&
          (await input.inputValue()) === password &&
          (await input.getAttribute('type')) === 'password' &&
          (await submit.isDisabled()),
        '用户名框 Enter 触发真实登录，等待回包期间保留表单，恢复掩码并禁用提交按钮',
      )
    } finally {
      release()
    }
    const result = await accepted
    check(
      'W02-020',
      result.ok() && (await result.json()).authenticated && writes.join() === [signIn, signIn].join(),
      '修正后仅提交一次，重复 Enter 不重发，临时管理员登录获服务确认',
    )
  })
  const [response, targets] = await Promise.all([
    page.waitForResponse(session),
    page.waitForResponse(api + 'targets'),
    activate(retry(page)),
  ])
  const current = await response.json()
  await page.locator('.workspace').waitFor()
  check(
    'W02-048',
    response.ok() && current.authenticated && targets.ok() && writes.join() === [signIn, signIn].join(),
    '成功登录后受控丢失身份读取，明确补读即可进入工作台，没有重新发送登录',
  )
  check(
    'W02-021.bound',
    current.user?.id &&
      current.workspace?.id &&
      current.deviceId &&
      (await targets.request().headerValue('x-rc-device')) === current.deviceId,
    '仅核对完整身份分支，私有目标读取使用服务正式返回的设备',
  )
}
await pair(async () => {
  await fixture(false, startup)
  await fixture(false, signin)
})
