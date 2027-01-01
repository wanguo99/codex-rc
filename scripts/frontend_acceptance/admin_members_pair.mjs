import { requireRegistry } from './fe11_registry_contract.mjs'
// The bootstrap administrator is never changed. Each self-service action is
// performed by a distinct synthetic secondary administrator on their own ID.
import assert from 'node:assert/strict'
import {
  api,
  auth,
  origin,
  button,
  field,
  password,
  secret,
  fillNew,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
const users = api + 'admin/users'
const generated = users + '/generated'

const identity = auth + 'session'
const title = '用户管理'
const close = '关闭管理面板'
const create = '创建用户'
const by = (page, url, method = 'GET') =>
  page.waitForResponse((r) => r.url() === url && r.request().method() === method)
const dialog = (page) => page.getByRole('dialog', { name: title, exact: true })
const hidden = (el) => el.waitFor({ state: 'detached' })
const tab = (panel, name) => panel.getByRole('tab', { name, exact: true })
const ready = (panel) => panel.locator('.dialog-close:enabled').waitFor()
const accepted = (page) => page.once('dialog', (d) => d.accept())
const details = {
  role: ['W04-049', 'PATCH', '/role'],
  toggle: ['W04-050', 'PATCH', ''],
  delete: ['W04-051', 'POST', '/offboard'],
  reset: ['W04-052', 'POST', '/temporary-password'],
}

async function self(member, action) {
  const [id, method, suffix] = details[action]
  const subject = users + '/' + encodeURIComponent(member.id) + suffix
  await fixture(
    false,
    async (page, writes, activate) => {
      await page.goto(origin)
      const initial = await login(page, member.name, member.password, activate)
      assert.ok(
        initial.user.id === member.id && initial.user.platformRole === 'admin' && initial.mustChangePassword,
      )
      await field(page, '当前密码').fill(member.password)
      await fillNew(page, secret())
      const [confirmed] = await Promise.all([by(page, identity), button(page, '修改密码').click()])
      const current = await confirmed.json()
      assert.ok(current.authenticated && current.user.id === member.id && !current.mustChangePassword)
      const panel = dialog(page)
      await button(page, title).click()
      const option = field(panel, member.name + ' 的操作')
      const role = field(panel, member.name + ' 的权限')
      await option.waitFor()
      assert.ok((await role.isEnabled()) && (await role.inputValue()) === 'admin')
      if (!requireRegistry && action === 'toggle') {
        check(
          'W04-051.blocked',
          !(await option.locator('option[value="delete"]').count()),
          'Rust 未开放本人离场，操作列表无此项',
        )
        check(
          'W04-052.blocked',
          !(await option.locator('option[value="reset"]').count()),
          'Rust 未开放本人重设，操作列表无此项',
        )
      }
      async function select() {
        if (action === 'reset') {
          await option.selectOption(action)
          await field(panel, '新临时密码').fill(secret())
          accepted(page)
          return button(panel, '重设密码').click()
        }
        if (action === 'delete') page.once('dialog', (d) => d.accept(member.name))
        else accepted(page)
        if (action === 'role') return role.selectOption('user')
        return option.selectOption(action)
      }
      const [result, renewed] = await Promise.all([
        by(page, subject, method),
        requireRegistry ? by(page, identity) : null,
        select(),
      ])
      assert.equal(writes.filter((url) => url === subject).length, 1)
      assert.equal(await result.request().headerValue('x-rc-device'), current.deviceId)
      if (requireRegistry) {
        await button(page, '登录').waitFor()
        check(
          id,
          result.ok() &&
            renewed.ok() &&
            !(await renewed.json()).authenticated &&
            !(await panel.count()) &&
            !(await page.locator('.workspace').count()),
          '本次临时管理员对自己执行 ' + action + ' 一次，H027 重新核验已退出，旧管理面板与工作台均移除',
        )
      } else {
        await panel.getByRole('alert').waitFor()
        if (action === 'toggle') {
          check(
            'W04-011',
            result.status() === 403 && !(await panel.getByRole('table').count()),
            'Rust 本人禁用被 403 拒绝后清空原有目录',
          )
        } else assert.ok(result.status() === 422 && (await role.inputValue()) === 'admin')
        await button(panel, close).click()
        await hidden(panel)
        await button(page, title).click()
        await option.waitFor()
        check(
          id + '.blocked',
          (await role.inputValue()) === 'admin' &&
            (await option
              .locator('option[value="toggle"]')
              .innerText()
              .then((v) => v.trim() === '禁用')) &&
            writes.filter((url) => url === subject).length === 1,
          action === 'role'
            ? 'Rust 422 后重开目录，本人仍是启用的管理员'
            : 'Rust 403 后重开目录，本人仍是启用的管理员',
        )
      }
    },
    (req) => req.method() === method && req.url() === subject,
  )
}

// Delay this single real create response until the operator edits the next name.
async function inFlight(page, panel, submit, owner, name) {
  const response = Promise.withResolvers()
  const release = Promise.withResolvers()
  const delivered = Promise.withResolvers()
  let intercepted = false
  const hold = async (route) => {
    const request = route.request()
    if (request.method() !== 'POST') return route.fallback()
    const body = request.postDataJSON()
    if (
      body.username !== name ||
      body.platformRole !== 'admin' ||
      (await request.headerValue('x-rc-device')) !== owner.deviceId
    ) {
      response.reject(new Error('Unexpected temporary subject'))
      return route.abort()
    }
    const result = await route
      .fetch({ maxRedirects: 0, maxRetries: 0, timeout: 9000 })
      .catch((e) => response.reject(e))
    if (!result) return route.abort()
    intercepted = true
    response.resolve(result.status())
    await release.promise
    try {
      await route.fulfill({ response: result })
      delivered.resolve(true)
    } catch {
      delivered.resolve(false)
    }
  }
  await page.route(users, hold)
  const timeout = setTimeout(() => response.reject(new Error('No held create')), 9000)
  try {
    await submit()
    assert.equal(await response.promise, 201)
    const other = 'another-temporary-name'
    const input = field(panel, '用户名')
    await input.fill(other)
    await input.press('Enter')
    assert.ok((await input.inputValue()) === other)
    check(
      'W04-012.lock',
      (await button(panel, create).isDisabled()) &&
        (await button(panel, close).isDisabled()) &&
        (await tab(panel, '用户列表').isDisabled()),
      '指定密码开户回包交付前，创建、关闭和切页暂锁，第二次回车未追加提交',
    )
  } finally {
    clearTimeout(timeout)
    release.resolve()
    const complete = !intercepted || (await delivered.promise)
    await page.unroute(users, hold)
    assert.ok(complete)
  }
}

async function owner(page, writes, activate) {
  await page.goto(origin)
  const root = await login(page, 'admin', password, activate)
  const panel = dialog(page)
  const drawer = page.getByRole('dialog', { name: '导航侧栏', exact: true })
  async function open() {
    await activate(button(page, '展开导航侧栏'))
    await activate(button(drawer, title))
    await panel.getByRole('table').waitFor()
    await hidden(drawer)
  }
  await open()
  check(
    'W04-003',
    (await panel.getAttribute('aria-modal')) === 'true' && !(await drawer.count()),
    '触摸进入用户管理，导航抽屉收起，用户表在模态面板内可用',
  )
  await activate(tab(panel, create))
  const input = field(panel, '用户名')
  const role = panel.getByLabel('用户角色')
  const kind = panel.getByLabel('开户方式')
  const display = panel.getByLabel(/请私下交给该用户/)
  const requests = []
  page.on('request', (r) => {
    if ([users, generated].includes(r.url()) && r.method() === 'POST') requests.push(r.url())
  })
  async function createOne(label, random, administrator, hold = false) {
    const name = 'additional-' + label
    const endpoint = random ? generated : users
    if (requireRegistry) await kind.selectOption(random ? 'random' : 'manual')
    await role.selectOption(administrator ? 'admin' : 'user')
    await input.fill(name)
    const initial = secret()
    if (!random) await field(panel, '初始密码').fill(initial)
    if (administrator) accepted(page)
    const before = requests.length
    const submit = () => (random && !administrator ? activate(button(panel, create)) : input.press('Enter'))
    const [posted, listed, verified] = await Promise.all([
      by(page, endpoint, 'POST'),
      by(page, users),
      random ? by(page, identity) : null,
      hold ? inFlight(page, panel, submit, root, name) : submit(),
    ])
    const result = await posted.json()
    const subject = random ? result.user : result
    await ready(panel)
    assert.equal(posted.status(), 201)
    assert.ok(
      subject.username === name &&
        subject.mustChangePassword &&
        subject.id !== root.user.id &&
        subject.platformRole === (administrator ? 'admin' : 'user'),
    )
    const refreshed = (await listed.json()).items
    assert.ok(refreshed.some((row) => row.id === subject.id && row.username === name))
    assert.equal(requests.length, before + 1)
    if (hold) {
      check(
        'W04-115',
        (await input.inputValue()) === '' &&
          (await role.inputValue()) === 'user' &&
          !refreshed.some((row) => row.username === 'another-temporary-name'),
        '真实请求仍是原用户名，提交后编辑的下一用户名被成功回包清空，角色已恢复普通用户',
      )
    }
    if (random) {
      const who = await verified.json()
      assert.ok(who.authenticated && who.deviceId === root.deviceId && who.user.id === root.user.id)
      assert.ok(!!result.initialPassword && (await display.inputValue()) === result.initialPassword)
      assert.deepEqual(Object.keys(posted.request().postDataJSON()).sort(), ['platformRole', 'username'])
      check(
        administrator ? 'W04-076' : 'W04-072',
        (await role.inputValue()) === 'user' &&
          (await input.inputValue()) === '' &&
          (await display.isVisible()),
        administrator
          ? '随机管理员开户经确认回车提交，复核同一管理员后展示一次性初始密码'
          : '触摸提交随机普通成员，复核同一管理员后展示一次性初始密码',
      )
      check(
        'W04-012',
        requests.length === before + 1 && verified.ok() && listed.ok(),
        '随机开户一次，H027 复核本人并重新读取管理目录',
      )
    }
    if (administrator) {
      check(
        random ? 'W04-078' : 'W04-077',
        (await role.inputValue()) === 'user' && subject.mustChangePassword,
        (random ? '随机' : '指定') + '初始密码开户经确认创建临时管理员，列表标记首登改密，角色回到普通用户',
      )
    }
    return { name, id: subject.id, password: random ? result.initialPassword : initial }
  }
  const subjects = {
    role: await createOne('role', false, true, true),
    toggle: await createOne('toggle', false, true),
  }
  if (requireRegistry) {
    subjects.delete = await createOne('delete', true, true)
    subjects.reset = await createOne('reset', true, true)
    await createOne('member', true, false)
    assert.ok(await display.isVisible())
  } else assert.equal(await kind.count(), 0)
  await activate(button(panel, close))
  await hidden(panel)
  await open()
  const list = tab(panel, '用户列表')
  check(
    'W04-010',
    (await list.getAttribute('aria-selected')) === 'true' &&
      !(await display.count()) &&
      !(await field(panel, '新临时密码').count()),
    '重开时回到用户名单，不保留临时密码和前次单次凭据',
  )
  await activate(tab(panel, create))
  check(
    'W04-010.mode',
    (await input.inputValue()) === '' &&
      (await role.inputValue()) === 'user' &&
      (requireRegistry ? (await kind.inputValue()) === 'manual' : !(await kind.count())),
    '新开户表单清空，按当前服务策略使用指定密码',
  )
  for (const [key, subject] of Object.entries(subjects)) {
    await self(subject, key)
  }
  assert.ok(writes.every((url) => [auth + 'login', users, generated].includes(url)))
}
await pair(() =>
  fixture(
    true,
    owner,
    (req) => req.method() === 'POST' && (req.url() === users || (requireRegistry && req.url() === generated)),
  ),
)
