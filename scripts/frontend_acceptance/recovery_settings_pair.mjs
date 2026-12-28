// No mailbox, external codes or real identities. Every value is generated in
// this test process. A held response still comes from the paired HTTPS service.
import assert from 'node:assert/strict'
import {
  auth,
  mode,
  password,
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
const endpoint = auth + 'recovery-settings'
const name = 'recovery-subject'
const current = secret()
const choice = 'imaginary-place'
const attempts = (logs) => logs.filter((url) => url === endpoint).length
const get = (page) => page.waitForResponse((r) => r.url() === endpoint && r.request().method() === 'GET')
const open = async (page, activate) => {
  await activate(menu(page))
  await activate(page.getByRole('menuitem', { name: '用户资料', exact: true }))
  await profile(page).waitFor()
}

async function settings(page, writes, activate) {
  await page.goto(origin + '/?register=1')
  if (mode === 'rust') {
    const identity = await login(page, 'admin', password, activate)
    await open(page, activate)
    check(
      'W03-085.blocked',
      !identity.accountRecovery && !(await button(profile(page), '找回设置').count()) && !attempts(writes),
      'Rust 未声明自助恢复，个人资料无入口，未触发设置提交',
    )
    return
  }
  await field(page, '用户名').fill(name)
  await fillNew(page, current)
  const [created] = await Promise.all([
    page.waitForResponse(auth + 'register'),
    field(page, '确认新密码').press('Enter'),
  ])
  const oldCode = await field(page, '恢复码').inputValue()
  check(
    'W03-016',
    created.status() === 201 && !!oldCode && (await created.json()).code === oldCode && writes.length === 1,
    '注册表单回车仅提交一次，页面显示本次生成的单次恢复码',
  )
  await activate(button(page, '返回登录'))
  const identity = await login(page, name, current, activate)
  const form = page.locator('.recovery-form')
  const method = field(form, '找回方式')
  const question = field(form, '辅助问题')
  const answer = field(form, '找回答案')
  const code = field(form, '恢复码')
  const save = button(form, '保存找回设置')
  const alert = form.getByRole('alert')
  const launch = () => activate(button(profile(page), '找回设置'))
  const close = async () => {
    await activate(button(page, '关闭找回设置'))
    await form.waitFor({ state: 'detached' })
  }
  async function read(expected) {
    await open(page, activate)
    const [response] = await Promise.all([get(page), launch()])
    const body = await response.json()
    await form
      .getByText('当前方式 ' + (expected === 'code' ? '仅恢复码' : '恢复码和辅助问题'), { exact: true })
      .waitFor()
    assert.equal(await response.request().headerValue('x-rc-device'), identity.deviceId)
    assert.equal(body.method, expected)
    assert.ok(!body.code && !body.answer)
    assert.equal(await code.count(), 0)
    return body
  }
  await read('code')
  check(
    'W03-085',
    !(await profile(page).count()) && (await method.inputValue()) === 'code',
    '从本人资料进入，绑定当前设备读取刚注册成员的找回设置，不回显旧恢复码',
  )
  await close()
  await open(page, activate)
  const delayed = await holdAccount(page, endpoint, 'GET', 20000, launch, async () => {
    assert.ok((await save.isDisabled()) && (await method.isDisabled()))
  })
  await alert.waitFor()
  check(
    'W03-156',
    delayed === 200 &&
      (await save.isEnabled()) &&
      (await method.isEnabled()) &&
      !!(await alert.textContent()),
    '服务读回 200，浏览器在交付前触发 20 秒读取截止，表单解锁并显示错误',
  )
  check(
    'W03-143',
    (await method.inputValue()) === 'code' &&
      (await form.getByText('当前方式 未核验', { exact: true }).isVisible()),
    '未得到现有设置，仅以恢复码作为编辑默认值，状态仍为未核验',
  )
  async function configure(value, manner = 'both') {
    await method.selectOption(manner)
    await question.selectOption(choice)
    await answer.fill(value)
  }
  async function store(byKey) {
    const count = attempts(writes)
    const [reply] = await Promise.all([
      page.waitForResponse((r) => r.url() === endpoint && r.request().method() === 'POST'),
      byKey ? answer.press('Enter') : activate(save),
    ])
    assert.equal(await reply.request().headerValue('x-rc-device'), identity.deviceId)
    assert.equal(attempts(writes), count + 1)
    if (reply.ok()) await form.getByRole('status').filter({ hasText: '旧的自助找回凭据已失效' }).waitFor()
    else await alert.waitFor()
    assert.equal(await answer.inputValue(), '')
    return reply
  }
  await configure(secret())
  const afterError = await store(false)
  const newCode = await code.inputValue()
  check(
    'W03-144',
    afterError.ok() &&
      newCode !== oldCode &&
      !!newCode &&
      (await afterError.json()).code === newCode &&
      (await form.getByText('当前方式 恢复码和辅助问题', { exact: true }).isVisible()),
    '未核验后仍可明确选择双重方式并保存，显示新凭据和当前状态',
  )
  await configure(current)
  const invalid = await store(true)
  check(
    'W03-120.failure',
    invalid.status() === 422 && !!(await alert.textContent()) && !(await code.count()),
    '拒绝使用登录密码作为找回答案，清空答案及旧码并显示错误',
  )
  await configure(secret(), 'question')
  const questionOnly = await store(true)
  check(
    'W03-145',
    questionOnly.ok() &&
      !(await code.count()) &&
      (await form.getByText('当前方式 仅辅助问题', { exact: true }).isVisible()),
    '只选问题，从答案栏回车后保存且清空答案，不显示恢复码',
  )
  await configure(secret())
  const count = attempts(writes)
  const lost = await holdAccount(
    page,
    endpoint,
    'POST',
    20000,
    () => activate(save),
    async () => {
      assert.ok((await method.isDisabled()) && (await save.isDisabled()))
    },
  )
  await alert.filter({ hasText: '等待超时，请核对操作结果' }).waitFor()
  check(
    'W03-157',
    lost === 200 &&
      (await save.isEnabled()) &&
      (await method.inputValue()) === 'both' &&
      (await question.inputValue()) === choice &&
      (await answer.inputValue()) === '' &&
      !(await code.count()) &&
      attempts(writes) === count + 1,
    '真实设置提交成功，回包交付前触发 20 秒截止，保留选择并清空答案，不重放未确认写入',
  )
  await close()
  const persisted = await read('both')
  check(
    'W03-157.readback',
    persisted.question === choice && (await answer.inputValue()) === '' && attempts(writes) === count + 1,
    '关闭重开独立读回实际变更，未补发写入，也未显示遗失的恢复码',
  )
  const replacement = secret()
  await configure(replacement)
  const saved = await store(true)
  const lastCode = await code.inputValue()
  const body = await saved.json()
  check(
    'W03-119',
    body.method === 'both' &&
      body.question === choice &&
      body.code === lastCode &&
      !!lastCode &&
      newCode !== lastCode,
    '双重设置从答案字段回车提交，新方式与服务签发的凭据一致',
  )
  check(
    'W03-120',
    (await form.getByRole('status').isVisible()) && (await answer.inputValue()) === '',
    '保存结果公告旧凭据失效，答案已清空',
  )
  await close()
  await activate(menu(page))
  await activate(page.getByRole('menuitem', { name: '退出登录', exact: true }))
  await activate(button(page, '忘记密码'))
  await field(page, '用户名').fill(name)
  await field(page, '恢复方式').selectOption('both')
  await field(page, '恢复码').fill(oldCode)
  await field(page, '辅助问题').selectOption(choice)
  await field(page, '找回答案').fill(replacement)
  await fillNew(page, secret())
  const response = await holdAccount(
    page,
    auth + 'recover',
    'POST',
    0,
    () => field(page, '找回答案').press('Enter'),
    async () => {
      for (const label of ['设置密码', '使用管理员恢复码', '返回登录'])
        assert.ok(await button(page, label).isDisabled())
    },
  )
  await page.getByRole('alert').filter({ hasText: '找回凭据不正确' }).waitFor()
  check(
    'W03-139',
    response === 403 &&
      (await field(page, '恢复码').inputValue()) === oldCode &&
      (await field(page, '辅助问题').inputValue()) === choice &&
      (await field(page, '用户名').inputValue()) === name &&
      (
        await Promise.all(
          ['新密码', '确认新密码', '找回答案'].map((label) => field(page, label).inputValue()),
        )
      ).every((v) => !v),
    '旧恢复码与最新答案被拒，保留原用户名、问题与恢复码，清除两次密码与答案',
  )
  await field(page, '恢复码').fill(lastCode)
  await field(page, '找回答案').fill(replacement)
  const fresh = secret()
  await fillNew(page, fresh)
  const [accepted] = await Promise.all([
    page.waitForResponse(auth + 'recover'),
    field(page, '找回答案').press('Enter'),
  ])
  await page.locator('#login-name').waitFor()
  check(
    'W03-036',
    accepted.ok() &&
      !(await field(page, '恢复码').count()) &&
      !(await field(page, '找回答案').count()) &&
      !(await field(page, '新密码').count()) &&
      !(await field(page, '确认新密码').count()),
    '双重找回从答案字段回车提交，返回登录时旧凭据和两次新密码输入已卸载',
  )
  const verified = await login(page, name, fresh, activate)
  check(
    'W03-138',
    accepted.ok() &&
      (await accepted.json()).accepted &&
      verified.user.id === identity.user.id &&
      writes.filter((url) => url === auth + 'recover').length === 2,
    '分别在凭据失效、更新后回车，等待期间禁用设置密码和两个跳转按钮，最新凭据成功后能以新密码登录',
  )
}
await pair(() => fixture(false, settings))
