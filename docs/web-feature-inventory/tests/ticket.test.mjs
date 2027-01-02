import { test, assert, shell, button, field } from './harness.mjs'

const password = 'synthetic-new-entry'
const code = 'fixture-invitation-code-for-testing-00001'
async function fillPassword(page) {
  await field(page, '新密码').fill(password)
  await field(page, '确认新密码').fill(password)
}
const accepted = (page) => page.getByText('密码已设置，请登录。').waitFor()
const submitWithEnter = (page) => field(page, '确认新密码').press('Enter')

test('registration link parameter, form Enter, select and copy result', async (t) => {
  const { page, origin } = await shell(t)
  await page.goto(origin + '/?register=1')
  await page.getByRole('heading', { name: '注册普通账号' }).waitFor()
  assert.equal(new URL(page.url()).search, '')
  await field(page, '用户名').fill('fixture-open')
  await fillPassword(page)
  await submitWithEnter(page)
  const out = field(page, '恢复码')
  await out.focus()
  // CHECK registration
  assert.ok(
    await out.evaluate((el) => el.selectionStart === 0 && el.selectionEnd === el.value.length && el.readOnly),
  )
  await button(page, '复制恢复码').click()
  await button(page, '已复制').waitFor()
  assert.equal(await page.evaluate(() => navigator.clipboard.readText()), 'synthetic-register-code')
})

test('self-service chooses code or question, excludes inactive fields and supports Enter', async (t) => {
  const { page, origin } = await shell(t)
  await page.goto(origin)
  for (const method of ['question', 'code', 'both']) {
    await button(page, '忘记密码').click()
    await field(page, '用户名').fill('fixture-user')
    const options = field(page, '恢复方式')
    await options.selectOption('question')
    const question = field(page, '辅助问题')
    assert.ok(await question.locator('option').first().isDisabled())
    for (const value of ['imaginary-place', 'imaginary-character', 'personal-phrase']) {
      await question.selectOption(value)
      assert.equal(await question.inputValue(), value)
    }
    await field(page, '找回答案').fill('fixture long recovery phrase')
    await options.selectOption(method)
    if (method !== 'question') await field(page, '恢复码').fill('  synthetic-one  ')
    await fillPassword(page)
    const sent = page.waitForRequest('**/auth/recover')
    if (method === 'both') await submitWithEnter(page)
    else await button(page, '设置密码').click()
    // CHECK recover-options recover-enter
    assert.deepEqual((await sent).postDataJSON(), {
      username: 'fixture-user',
      password,
      ...(method !== 'question' ? { code: 'synthetic-one' } : {}),
      ...(method !== 'code' ? { question: 'personal-phrase', answer: 'fixture long recovery phrase' } : {}),
    })
    await accepted(page)
  }
})

test('cancel self-service and admin-only reset or consume admin ticket via Enter', async (t) => {
  const { page, origin, login, state, calls } = await shell(t)
  await page.goto(origin)
  for (const accountRecovery of [true, false]) {
    state.session = { accountRecovery }
    await page.reload()
    await button(page, '忘记密码').click()
    await page.getByRole('heading', { name: accountRecovery ? '找回密码' : '管理员恢复码' }).waitFor()
    await button(page, '返回登录').click()
    // CHECK recover-cancel
    await login.waitFor()
    assert.ok(!calls.some((c) => c.startsWith('POST')))
  }
  await button(page, '忘记密码').click()
  await field(page, '用户名').fill('fixture-user')
  await field(page, '管理员恢复码').fill('fixture-recovery')
  await fillPassword(page)
  const sent = page.waitForRequest('**/auth/account-tickets/consume')
  await submitWithEnter(page)
  // CHECK admin-recovery
  assert.equal((await sent).postDataJSON().purpose, 'recovery')
  await accepted(page)
})

test('hash-only navigation, turn down or accept directed and open invitations', async (t) => {
  const { page, origin, login, calls } = await shell(t)
  await page.goto(origin)
  await login.waitFor()
  const go = async (name, token = code) => {
    const value = new URLSearchParams({ account: 'invite', ...(name ? { username: name } : {}), code: token })
    await page.evaluate((v) => {
      location.hash = v
    }, value.toString())
    await page.waitForFunction(() => !location.hash)
  }
  await go('INVALID', 'short')
  // CHECK invite-invalid
  assert.ok(await login.isVisible())
  for (const directed of [true, false]) {
    const name = directed ? 'fixture-direction' : ''
    const before = calls.length
    await go(name)
    await button(page, '返回登录').click()
    await login.waitFor()
    // CHECK invite-cancel
    assert.ok(!calls.slice(before).some((k) => k.startsWith('POST')))
    await go(name)
    const user = field(page, '用户名')
    await page.getByRole('heading', { name: '接受注册邀请' }).waitFor()
    assert.equal(await user.inputValue(), name)
    assert.equal(await user.isEditable(), !directed)
    if (!directed) await user.fill('fixture-open')
    await field(page, '一次性凭据').fill(code + 'X')
    await fillPassword(page)
    const sent = page.waitForRequest('**/auth/account-tickets/consume')
    await submitWithEnter(page)
    // CHECK invite-hash
    assert.deepEqual((await sent).postDataJSON(), {
      username: name || 'fixture-open',
      password,
      purpose: 'invite',
      code: code + 'X',
    })
    await accepted(page)
  }
})

test('inconsistent confirmation and server rejection are distinct ticket failures', async (t) => {
  const { page, origin, calls } = await shell(t)
  await page.goto(origin)
  await button(page, '忘记密码').click()
  await field(page, '用户名').fill('fixture-user')
  await field(page, '恢复方式').selectOption('question')
  await field(page, '辅助问题').selectOption('imaginary-character')
  await field(page, '找回答案').fill('synthetic memorable answer')
  await fillPassword(page)
  await field(page, '确认新密码').fill(password + 'X')
  await submitWithEnter(page)
  await page.getByText(/两次新密码输入不一致/).waitFor()
  assert.ok(!calls.includes('POST auth/recover'))
  await page.route('**/auth/recover', (r) => r.fulfill({ status: 400, json: { detail: 'fixture rejected' } }))
  await fillPassword(page)
  await submitWithEnter(page)
  await page.getByRole('alert').filter({ hasText: 'fixture rejected' }).waitFor()
  // CHECK ticket-errors
  for (const label of ['新密码', '确认新密码', '找回答案'])
    assert.equal(await field(page, label).inputValue(), '')
})
