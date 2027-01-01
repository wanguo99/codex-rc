import { requireRegistry } from './fe11_registry_contract.mjs'
// All requests go to the isolated service. Only response delivery and the
// browser's online event are controlled. No ticket is redeemable or submitted.
import assert from 'node:assert/strict'
import { auth, button, field, fixture, origin, pair, secret, check } from './registry_fixture.mjs'
const endpoint = auth + 'session'
const username = 'temporary-visitor'
const token = secret()
const hash = (value = token) => '#' + new URLSearchParams({ account: 'invite', username, code: value })
const login = (page) => button(page, '登录')
const create = (page) => button(page, '创建账号')
const link = (page) => page.getByRole('link', { name: '注册账号', exact: true })
const address = (page) => new URL(page.url())
const register = (page) => address(page).searchParams.get('register')
const retained = (page, key) => address(page).searchParams.get('source') === key && !address(page).hash
const empty = async (page) =>
  !(await field(page, '一次性凭据').count()) &&
  !(await create(page).count()) &&
  !(await button(page, '设置密码').count())
async function identity(page, go) {
  const [reply] = await Promise.all([page.waitForResponse(endpoint), go()])
  const session = await reply.json()
  assert.ok(reply.ok() && !session.authenticated)
  assert.equal(!!session.publicRegistration, requireRegistry)
  assert.equal(!!session.accountTickets, requireRegistry)
}
async function branches(page, writes) {
  await identity(page, () => page.goto(origin + '/?source=start'))
  await login(page).waitFor()
  if (requireRegistry) {
    const path = await link(page).getAttribute('href')
    assert.equal(path, '/?register=1')
    const other = await page.context().newPage()
    await identity(other, () => other.goto(origin + path))
    await create(other).waitFor()
    check(
      'W03-002',
      !address(other).search &&
        (await login(page).isVisible()) &&
        (await field(other, '用户名').inputValue()) === '',
      '新标签打开实际注册链接，独立核验匿名能力后进入空注册表单，原页仍在登录',
    )
    await other.close()
  }
  const addressWithInvite = origin + '/?source=from-link&register=1' + hash()
  await identity(page, () => page.goto(addressWithInvite))
  if (requireRegistry) {
    const code = field(page, '一次性凭据')
    const name = field(page, '用户名')
    await code.waitFor()
    check(
      'W03-159',
      retained(page, 'from-link') &&
        register(page) === '1' &&
        !(await name.isEditable()) &&
        (await name.inputValue()) === username &&
        (await code.inputValue()) === token,
      '合成邀请与注册参数同到，先清理片段，带入邀请并保留注册查询',
    )
    await button(page, '返回登录').click()
    await login(page).waitFor()
    await identity(page, () => page.reload())
    await create(page).waitFor()
    check(
      'W03-162',
      retained(page, 'from-link') &&
        register(page) === null &&
        (await name.inputValue()) === '' &&
        !(await code.count()),
      '返回后重载，H027 重核通过，消费注册参数，其他查询保留且不沿用邀请',
    )
  } else {
    await login(page).waitFor()
    check(
      'W03-159.blocked',
      retained(page, 'from-link') && register(page) === '1' && (await empty(page)),
      'Rust 无匿名票据与注册，清理合成邀请片段并保持登录界面',
    )
  }
  await identity(page, () => page.goto(origin + '/?source=invalid&register=1' + hash('invalid')))
  await login(page).waitFor()
  check(
    'W03-160',
    retained(page, 'invalid') &&
      register(page) === '1' &&
      (await empty(page)) &&
      !!(await link(page).count()) === requireRegistry,
    '非法片段阻止本次注册跳转，仍保留查询和按能力提供的登录入口',
  )
  if (requireRegistry) {
    await link(page).click()
    await create(page).waitFor()
    check(
      'W03-160.explicit',
      (await field(page, '用户名').inputValue()) === '' && register(page) === '1',
      '允许注册时仍能手动进入，不带入无效邀请',
    )
  }
  assert.equal(writes.length, 0)
}

async function interrupt(page, key, invited) {
  const route = async (route) => {
    const response = await route.fetch({ maxRetries: 0, maxRedirects: 0, timeout: 9000 })
    // A plain disconnect is retried by the HTTP client. Drop only the mandatory
    // field on the first real anonymous response to reach the manual recovery UI.
    const { authenticated, ...incomplete } = await response.json()
    await route.fulfill({ response, json: incomplete })
    return response.ok() && authenticated === false
  }
  let read
  await page.route(endpoint, (handler) => (read = route(handler)), { times: 1 })
  await page.goto(origin + '/?source=' + key + (invited ? hash() : '&register=1'))
  await button(page, '重新读取登录状态').waitFor()
  assert.ok(await read)
  assert.ok(retained(page, key))
}
async function restore(page, writes) {
  for (const invited of [true, false]) {
    for (const manual of [true, false]) {
      const key = (invited ? 'invite' : 'register') + (manual ? '-manual' : '-online')
      await interrupt(page, key, invited)
      await identity(page, () =>
        manual
          ? button(page, '重新读取登录状态').click()
          : page.evaluate(() => window.dispatchEvent(new Event('online'))),
      )
      await login(page).waitFor()
      const id = invited ? (manual ? 'W03-181' : 'W03-182') : manual ? 'W03-184' : 'W03-185'
      check(
        id,
        retained(page, key) &&
          register(page) === (invited ? null : '1') &&
          (await empty(page)) &&
          !writes.length,
        (manual ? '手动核验' : '模拟浏览器联网') +
          '后真实匿名响应恢复登录，' +
          (invited ? '不重放旧邀请' : '保留注册查询，不自动注册'),
      )
      if (manual) continue
      await identity(page, () => page.reload())
      if (!invited && requireRegistry) {
        await create(page).waitFor()
        check(
          'W03-186',
          retained(page, key) && register(page) === null && (await field(page, '用户名').inputValue()) === '',
          '重新加载后按匿名能力进入空注册表单，只移除注册参数',
        )
      } else {
        await login(page).waitFor()
        check(
          invited ? 'W03-183' : 'W03-186.blocked',
          retained(page, key) && (await empty(page)) && register(page) === (invited ? null : '1'),
          invited ? '重载后片段仍为空，未重新带入邀请' : 'Rust 无公开注册，重载后仍在登录，保留注册查询',
        )
      }
    }
  }
  assert.equal(writes.length, 0)
}
async function late(page, writes) {
  const held = Promise.withResolvers(),
    release = Promise.withResolvers()
  await page.route(
    endpoint,
    async (route) => {
      const response = await route
        .fetch({ maxRetries: 0, maxRedirects: 0, timeout: 9000 })
        .catch((e) => held.reject(e))
      if (!response) return route.abort()
      held.resolve(response.ok() && !(await response.json()).authenticated)
      await release.promise
      await route.fulfill({ response })
    },
    { times: 1 },
  )
  const timer = setTimeout(() => held.reject(new Error('No identity read')), 9000)
  try {
    await page.goto(origin + '/?source=before')
    assert.ok(await held.promise)
    await page.evaluate(
      (value) =>
        new Promise((resolve) => {
          window.addEventListener('hashchange', () => resolve(), { once: true })
          location.hash = value
        }),
      hash(),
    )
  } finally {
    clearTimeout(timer)
    release.resolve()
  }
  await login(page).waitFor()
  check(
    'W03-187',
    address(page).hash === hash() && (await empty(page)),
    '首次 H027 交付前发生片段变化，首次核验后停留登录，原片段尚未消费',
  )
  await identity(page, () => page.reload())
  if (requireRegistry) {
    await field(page, '一次性凭据').waitFor()
    check(
      'W03-188',
      retained(page, 'before') &&
        (await field(page, '用户名').inputValue()) === username &&
        (await field(page, '一次性凭据').inputValue()) === token,
      '重载后重新核验匿名能力，清除片段并打开对应邀请表单',
    )
  } else {
    await login(page).waitFor()
    check(
      'W03-188.blocked',
      retained(page, 'before') && (await empty(page)),
      'Rust 重载清除迟到邀请片段，未显示未开放的邀请表单',
    )
  }
  assert.equal(writes.length, 0)
}
export const linkEntry = () => pair(() => fixture(false, branches))
export const full = () =>
  pair(async () => {
    await fixture(false, branches)
    await fixture(true, restore)
    await fixture(false, late)
  })
if (process.argv[1] === import.meta.filename) await full()
