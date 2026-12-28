import { requireRegistry } from './fe11_registry_contract.mjs'
import assert from 'node:assert/strict'
import {
  auth,
  origin,
  button,
  field,
  menu,
  profile,
  secret,
  login,
  fillNew,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { holdAccount } from './account_delay.mjs'
const register = auth + 'register'
const recover = auth + 'recover'
const settings = auth + 'recovery-settings'
const name = 'temporary-recovery'
const key = 'personal-phrase'
const errors = (page) => page.getByRole('alert').filter({ hasText: '等待超时，请核对操作结果' })
const names = ['新密码', '确认新密码']
const blank = async (page, labels) =>
  (await Promise.all(labels.map((label) => field(page, label).inputValue()))).every((v) => v === '')
const once = (page, url, method = 'POST') =>
  page.waitForResponse((r) => r.url() === url && r.request().method() === method)

async function enroll(page, writes, activate) {
  const initial = secret()
  await field(page, '用户名').fill(name)
  await fillNew(page, initial)
  const result = await holdAccount(page, register, 'POST', 15000, () => activate(button(page, '创建账号')))
  await errors(page).waitFor()
  check(
    'W03-148',
    result === 201 &&
      (await button(page, '创建账号').isEnabled()) &&
      (await button(page, '返回登录').isEnabled()) &&
      (await field(page, '用户名').inputValue()) === name &&
      (await blank(page, names)) &&
      writes.filter((url) => url === register).length === 1,
    '注册已在隔离服务生效，回包交付前触发表单 15 秒截止，只保留用户名和核对提示，不重发',
  )
  await activate(button(page, '返回登录'))
  return login(page, name, initial, activate)
}

async function configure(page, activate, method, answer) {
  const asks = method !== 'code'
  const shows = method !== 'question'
  await activate(menu(page))
  await activate(page.getByRole('menuitem', { name: '用户资料', exact: true }))
  const [prior] = await Promise.all([
    once(page, settings, 'GET'),
    activate(button(profile(page), '找回设置')),
  ])
  assert.ok(prior.ok())
  const form = page.locator('.recovery-form')
  await field(form, '找回方式').selectOption(method)
  if (asks) {
    await field(form, '辅助问题').selectOption(key)
    await field(form, '找回答案').fill(answer)
  }
  const [reply] = await Promise.all([once(page, settings), activate(button(form, '保存找回设置'))])
  await form.getByRole('status').filter({ hasText: '旧的自助找回凭据已失效' }).waitFor()
  const body = await reply.json()
  assert.ok(reply.ok() && body.method === method)
  const code = field(form, '恢复码')
  if (shows) assert.ok(!!body.code && (await code.inputValue()) === body.code)
  else assert.ok(!body.code && !(await code.count()))
  if (asks) {
    const value = shows ? '恢复码和辅助问题' : '仅辅助问题'
    check(
      shows ? 'W03-118' : 'W03-117',
      (await form.getByText('当前方式 ' + value, { exact: true }).isVisible()) &&
        body.question === key &&
        (await field(form, '找回答案').inputValue()) === '',
      '点击保存' + value + '，当前方式已更新，清空答案，' + (shows ? '只展示本次恢复码' : '没有恢复码'),
    )
  }
  await activate(button(page, '关闭找回设置'))
  await activate(menu(page))
  await activate(page.getByRole('menuitem', { name: '退出登录', exact: true }))
  await activate(button(page, '忘记密码'))
  return body.code
}

async function exercise(page, writes, activate) {
  await page.goto(origin + '/?register=1')
  if (!requireRegistry) {
    await button(page, '登录').waitFor()
    check(
      'W03-163',
      new URL(page.url()).searchParams.get('register') === '1' &&
        !(await button(page, '创建账号').count()) &&
        !(await button(page, '忘记密码').count()) &&
        !writes.length,
      'Rust 自助注册与找回未开放，保留注册查询，未尝试提交',
    )
    return
  }
  const actor = await enroll(page, writes, activate)
  // Stay within the real recovery limit. Only the current settings are used.
  for (const [id, method, timeout] of [
    ['W03-149', 'code', true],
    ['W03-150', 'question', true],
    ['W03-151', 'both', true],
    ['W03-034', 'question', false],
    ['W03-035', 'both', false],
  ]) {
    const asks = method !== 'code',
      shows = method !== 'question'
    const answer = secret()
    const code = await configure(page, activate, method, answer)
    await field(page, '用户名').fill(name)
    await field(page, '恢复方式').selectOption(method)
    if (shows) await field(page, '恢复码').fill(code)
    if (asks) {
      await field(page, '辅助问题').selectOption(key)
      await field(page, '找回答案').fill(answer)
    }
    const next = secret()
    await fillNew(page, next)
    const submit = button(page, '设置密码')
    const start = writes.length
    const [status, reply] = await Promise.all([
      holdAccount(page, recover, 'POST', timeout ? 15000 : 0, () => activate(submit)),
      once(page, recover),
    ])
    assert.equal(status, 200)
    assert.deepEqual(writes.slice(start), [recover])
    const keys = ['username', 'password', ...(shows ? ['code'] : []), ...(asks ? ['answer', 'question'] : [])]
    assert.deepEqual(Object.keys(reply.request().postDataJSON()).sort(), keys.sort())
    if (timeout) {
      await errors(page).waitFor()
      assert.ok(
        (await submit.isEnabled()) &&
          (await button(page, '返回登录').isEnabled()) &&
          (await button(page, '使用管理员恢复码').isEnabled()),
      )
      if (shows) assert.ok((await field(page, '恢复码').inputValue()) === code)
      if (asks) assert.ok((await field(page, '辅助问题').inputValue()) === key)
      check(
        id,
        (await field(page, '用户名').inputValue()) === name &&
          (await field(page, '恢复方式').inputValue()) === method &&
          (await blank(page, asks ? [...names, '找回答案'] : names)),
        '真实 ' +
          method +
          ' 恢复已生效，交付前触发 15 秒截止，保留对应身份、方式、问题或恢复码，清空两次密码和答案',
      )
      await activate(button(page, '返回登录'))
    } else {
      await page.locator('#login-name').waitFor()
      check(
        id,
        (await reply.json()).accepted &&
          !(await field(page, '恢复码').count()) &&
          !(await field(page, '找回答案').count()),
        '点击提交 ' + method + '，只发送对应字段，成功后转回登录',
      )
    }
    const renewed = await login(page, name, next, activate)
    check(
      id + '.verified',
      renewed.user.id === actor.user.id && writes.slice(start).filter((url) => url === recover).length === 1,
      '新密码登入同一隔离账号，先前恢复仅发送一次',
    )
  }
}
await pair(() => fixture(false, exercise))
