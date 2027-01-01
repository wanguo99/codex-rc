import { check } from './check.mjs'

const observed = new WeakMap()
const button = (page, name) => page.getByRole('button', { name, exact: true })
const focused = (locator) => locator.evaluate((el) => el === document.activeElement)
export function watch(page) {
  const calls = []
  observed.set(page, calls)
  page.on('request', (request) => {
    const { pathname, search } = new URL(request.url())
    if (search || !pathname.startsWith('/api/v2/auth/')) return
    calls.push([pathname.split('/').at(-1), request.method(), request.headers()['x-rc-device']])
  })
}
export async function again(method, page, login, retry) {
  const id = method === 'click' ? 'W02-005' : 'W02-006'
  check(
    id,
    [observed.get(page).map((call) => call.slice(0, 2)), await login.isVisible(), await retry.count()],
    [
      [
        ['session', 'GET'],
        ['session', 'GET'],
      ],
      true,
      0,
    ],
  )
}
export async function session(page, password) {
  const id = 'W02-015'
  check(
    id,
    [
      await page.getByLabel(/保持登录/).isChecked(),
      await page.getByLabel('用户名', { exact: true }).inputValue(),
      await password.inputValue(),
    ],
    [false, '  fixture-user ', 'fixture-next'],
  )
  watch(page)
}
export async function enter(state, page, workspace) {
  const id = 'W02-018'
  check(
    id,
    [
      state.user,
      state.remember,
      await workspace.isVisible(),
      observed
        .get(page)
        .filter(([, method]) => method !== 'GET')
        .map((call) => call.slice(0, 2)),
    ],
    ['fixture-user', false, true, [['login', 'POST']]],
  )
}
export async function hidden(page, cover) {
  const id = 'W02-029'
  check(id, [cover, await page.locator('.workspace').isVisible()], [[true, 'hidden'], false])
  await page.evaluate(() => {
    const fetch = window.fetch
    window.fixtureCoverage = []
    window.fetch = async (input, options) => {
      const response = await fetch(input, options)
      if (new URL(response.url).pathname === '/api/v2/auth/session') {
        const el = document.getElementById('app')
        window.fixtureCoverage.push([el.inert, el.style.visibility])
        window.fetch = fetch
      }
      return response
    }
  })
}
export async function visible(page, cover, response) {
  const id = 'W02-030'
  check(
    id,
    [
      await page.evaluate(() => window.fixtureCoverage),
      response.ok(),
      cover,
      await page.locator('.workspace').isVisible(),
    ],
    [[[true, 'hidden']], true, [false, ''], true],
  )
}
export async function blank(field, calls, username) {
  const id = username ? 'W02-045' : 'W02-046'
  check(
    id,
    [await focused(field), await field.inputValue(), calls.filter((x) => x.startsWith('POST '))],
    [true, '', []],
  )
}
export async function fields(name, password) {
  const user = 'W02-007'
  check(
    user,
    [
      await name.getAttribute('autocomplete'),
      await name.getAttribute('maxlength'),
      (await name.inputValue()).length,
    ],
    ['username', '40', 40],
  )
  const secret = 'W02-008'
  check(
    secret,
    [await password.getAttribute('autocomplete'), await password.getAttribute('type')],
    ['current-password', 'password'],
  )
}
export async function revealed(page, password) {
  const id = 'W02-012'
  check(
    id,
    [
      await password.getAttribute('type'),
      await password.inputValue(),
      await button(page, '隐藏密码').isVisible(),
    ],
    ['text', '  fixture-value  ', true],
  )
}
export function silent(request) {
  const id = 'W02-009'
  const form = request.postDataJSON()
  check(
    id,
    [request.method(), form.username === 'fixture', form.password === '  fixture-value  ', form.remember],
    ['POST', true, true, false],
  )
}
export async function title(page, active) {
  const id = 'W02-003'
  check(id, await page.title(), active ? 'fixture · Codex RC' : 'Codex RC')
}
export async function signedOut(page, login, workspace) {
  await title(page, false)
  const id = 'W02-055'
  check(
    id,
    [
      await login.isVisible(),
      await workspace.count(),
      await page.evaluate(() => [sessionStorage.getItem('codex-rc.logout.v1.central'), window.hints]),
    ],
    [true, 0, [null, ['check', 'check', 'check']]],
  )
}
export async function locked(page, stored, verify, retry) {
  const id = 'W02-050'
  check(
    id,
    [
      observed.get(page),
      JSON.parse(stored).device,
      await page.getByText('正在退出原设备。').isVisible(),
      await verify.isDisabled(),
      await retry.isDisabled(),
    ],
    [[['logout', 'POST', 'device-fixture']], ' ', true, true, true],
  )
}
export async function unknown(page, verify, retry, writes, reads) {
  const id = 'W02-052'
  check(
    id,
    [
      writes,
      reads,
      await page.getByText(/退出结果未确认/).isVisible(),
      await verify.isEnabled(),
      await retry.isEnabled(),
    ],
    [1, 1, true, true, true],
  )
}
export async function current(page, verify, retry, writes, reads) {
  const id = 'W02-053'
  check(
    id,
    [
      writes,
      reads,
      await page.getByText(/原设备仍已登录/).isVisible(),
      await verify.isEnabled(),
      await retry.isEnabled(),
    ],
    [1, 2, true, true, true],
  )
}
export async function logout(t, shell, lock) {
  for (const outcome of ['ended', 'original', 'changed']) {
    const { page, origin, state, login } = await shell(t, { user: 'initial', initial: true })
    await page.goto(origin)
    const leave = button(page, '退出登录')
    await leave.waitFor()
    const record = () => page.evaluate((key) => JSON.parse(sessionStorage.getItem(key)), lock)
    const writes = () => observed.get(page).filter(([key]) => key === 'logout')
    const reads = () => observed.get(page).filter(([key]) => key === 'session').length
    watch(page)
    await page.route(
      '**/api/v2/auth/logout',
      (route) => {
        state.offline = true
        return route.abort()
      },
      { times: 1 },
    )
    await leave.click()
    const unknown = page.getByText(/退出结果未确认/)
    await unknown.waitFor()
    const id = 'W02-040'
    const post = ['logout', 'POST', 'device-initial']
    check(id, [writes(), reads(), (await record())?.device], [[post], 1, 'device-initial'])
    await page.reload()
    await unknown.waitFor()
    await page.getByRole('button', { name: '重试退出', disabled: false }).waitFor()
    if (outcome === 'ended') state.user = null
    if (outcome === 'changed') state.user = 'different'
    state.offline = false
    await page.evaluate(() => window.dispatchEvent(new Event('online')))
    const prompt =
      outcome === 'ended'
        ? login
        : outcome === 'changed'
          ? button(page, '继续使用当前身份')
          : button(page, '重试退出')
    await prompt.waitFor()
    if (outcome === 'original') await page.getByText(/原设备仍已登录/).waitFor()
    const recover = 'W02-041'
    check(
      recover,
      [
        await prompt.isEnabled(),
        reads(),
        writes(),
        (await record())?.device,
        await button(page, '重试退出').count(),
      ],
      [
        true,
        outcome === 'ended' ? 4 : 3,
        [post],
        outcome === 'ended' ? undefined : 'device-initial',
        outcome === 'original' ? 1 : 0,
      ],
    )
    if (outcome === 'original') {
      await prompt.click()
      await login.waitFor()
      const retry = 'W02-043'
      check(retry, [writes(), await record(), await login.isVisible()], [[post, post], null, true])
    }
    await page.close()
  }
}
