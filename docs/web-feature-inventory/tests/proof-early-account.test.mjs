import { test, assert, active, shell, field, button } from './harness.mjs'
import { workbench } from './workbench.mjs'

const attrs = (el) => el.evaluate((e) => [e.type, e.required, e.minLength, e.maxLength, e.autocomplete])
const account = (p) => button(p, /用户账户菜单$/)
const showProfile = async (p) => {
  await account(p).click()
  await p.getByRole('menuitem', { name: '用户资料' }).click()
  const box = p.getByRole('dialog', { name: '用户资料' })
  await box.waitFor()
  return box
}
const show = async (p, name) => {
  await button(await showProfile(p), name).click()
  const dialog = p.getByRole('dialog', { name, exact: true })
  await dialog.waitFor()
  return dialog
}
const value = 'fixture-password-value'
const code = 'synthetic-ticket-for-acceptance-000001'
const checkPair = async (p) => {
  const a = field(p, '新密码'),
    b = field(p, '确认新密码')
  // CHECK proof-early-account-new-input
  assert.deepEqual(await attrs(a), ['password', true, 12, 256, 'new-password'])
  // CHECK proof-early-account-confirm-input
  assert.deepEqual(await attrs(b), ['password', true, 12, 256, 'new-password'])
  await a.fill(value)
  await b.fill(value + '-other')
  await b.press('Enter')
  // CHECK proof-early-account-mismatch
  await p
    .getByRole('alert')
    .filter({ hasText: /两次新密码输入不一致/ })
    .waitFor()
  await b.fill(value)
}

test('registration seeds the form, validates, serializes Enter and explicitly returns with the submitted name', async (t) => {
  const { page: p, origin, login, calls } = await shell(t)
  await p.goto(origin)
  const user = field(p, '用户名')
  await user.fill('  fixture-login  ')
  await p.getByRole('link', { name: '注册账号' }).click()
  await button(p, '创建账号').waitFor()
  // CHECK proof-early-account-register-seed
  assert.equal(await user.inputValue(), 'fixture-login')
  assert.deepEqual(await attrs(user), ['text', true, 3, 40, 'username'])
  await user.fill('  fixture-new  ')
  await checkPair(p)
  const entered = Promise.withResolvers(),
    release = Promise.withResolvers()
  let writes = 0
  await p.route('**/auth/register', async (route) => {
    writes++
    entered.resolve(route.request().postDataJSON())
    await release.promise
    return route.fulfill({ json: { code: 'synthetic-register-code' } })
  })
  try {
    await field(p, '确认新密码').press('Enter')
    // CHECK proof-early-account-register-trim
    assert.deepEqual(await entered.promise, { username: 'fixture-new', password: value })
    // CHECK proof-early-account-register-busy
    assert.ok(await button(p, '创建账号').isDisabled())
    assert.ok(await button(p, '返回登录').isDisabled())
    await user.evaluate((e) => e.form.requestSubmit())
  } finally {
    release.resolve()
  }
  await field(p, '恢复码').waitFor()
  assert.equal(writes, 1)
  await button(p, '返回登录').click()
  await login.waitFor()
  // CHECK proof-early-account-register-done
  assert.equal(await user.inputValue(), 'fixture-new')
  assert.equal(await p.getByRole('status').innerText(), '密码已设置，请登录。')
  assert.ok(!calls.includes('POST auth/login'))
})

test('recover then switch to administrator reset, clear the previous fields and check credentials', async (t) => {
  const { page: p, origin, calls } = await shell(t)
  await p.goto(origin)
  const user = field(p, '用户名')
  await user.fill('  fixture-login  ')
  await button(p, '忘记密码').click()
  // CHECK proof-early-account-recover-seed
  assert.deepEqual(
    [await user.inputValue(), await field(p, '恢复方式').inputValue()],
    ['fixture-login', 'code'],
  )
  const token = field(p, '恢复码')
  // CHECK proof-early-account-recover-token
  assert.deepEqual(await attrs(token), ['password', true, -1, 128, 'one-time-code'])
  await token.fill('fixture-unsubmitted')
  await user.fill('  fixture-edited  ')
  await field(p, '恢复方式').selectOption('both')
  await field(p, '辅助问题').selectOption('imaginary-place')
  await field(p, '找回答案').fill('fixture answer'.repeat(2))
  await checkPair(p)
  await button(p, '使用管理员恢复码').click()
  // CHECK proof-early-account-admin-seed
  assert.deepEqual(
    await Promise.all(
      ['用户名', '管理员恢复码', '新密码', '确认新密码'].map((v) => field(p, v).inputValue()),
    ),
    ['fixture-edited', '', '', ''],
  )
  assert.equal(await field(p, '找回答案').count(), 0)
  // CHECK proof-early-account-admin-token
  assert.deepEqual(await attrs(field(p, '管理员恢复码')), ['password', true, -1, 128, 'one-time-code'])
  await field(p, '管理员恢复码').fill('  fixture-override  ')
  await checkPair(p)
  const [request] = await Promise.all([
    p.waitForRequest('**/auth/account-tickets/consume'),
    button(p, '设置密码').click(),
  ])
  // CHECK proof-early-account-admin-credentials
  assert.deepEqual(request.postDataJSON(), {
    username: 'fixture-edited',
    password: value,
    purpose: 'recovery',
    code: 'fixture-override',
  })
  assert.ok(!calls.includes('POST auth/recover'))
})

test('recovery requires question and private answer when both fields are selected', async (t) => {
  const { page: p, origin, calls } = await shell(t)
  await p.goto(origin)
  await button(p, '忘记密码').click()
  await field(p, '用户名').fill('  fixture  ')
  await field(p, '恢复方式').selectOption('both')
  await field(p, '恢复码').fill('  synthetic-one  ')
  const answer = field(p, '找回答案'),
    question = field(p, '辅助问题')
  // CHECK proof-early-account-answer-input
  assert.deepEqual(await attrs(answer), ['password', true, 20, 256, 'off'])
  await answer.fill('fixture answer'.repeat(2))
  for (const label of ['新密码', '确认新密码']) await field(p, label).fill(value)
  await button(p, '设置密码').click()
  // CHECK proof-early-account-question-required
  await active(question)
  assert.equal(calls.includes('POST auth/recover'), false)
  await question.selectOption('imaginary-character')
  await checkPair(p)
  const [request] = await Promise.all([p.waitForRequest('**/auth/recover'), button(p, '设置密码').click()])
  // CHECK proof-early-account-recover-credentials
  assert.deepEqual(request.postDataJSON(), {
    username: 'fixture',
    password: value,
    code: 'synthetic-one',
    question: 'imaginary-character',
    answer: 'fixture answer'.repeat(2),
  })
})

test('invitation gates by login, capability, account format and code length', async (t) => {
  const { page: p, origin, state, workspace, login, calls } = await shell(t)
  let view = 0
  for (const [user, allowed, name, token] of [
    [null, false, 'fixture', code],
    ['fixture', true, 'fixture', code],
    [null, true, 'UPPER', code],
    [null, true, 'fixture', 'x'.repeat(129)],
    [null, true, 'fixture', 'x'.repeat(31)],
  ]) {
    state.user = user
    state.session = { accountTickets: allowed }
    await p.goto(origin + '/?view=' + ++view + '#account=invite&username=' + name + '&code=' + token)
    await (user ? workspace : login).waitFor()
    // CHECK proof-early-account-invite-blocked
    assert.equal(new URL(p.url()).hash, '')
    assert.equal(await field(p, '一次性凭据').count(), 0)
  }
  assert.ok(!calls.includes('POST auth/account-tickets/consume'))
})

for (const targeted of [false, true]) {
  test('invitation password validation and server rejection ' + targeted, async (t) => {
    const { page: p, origin, calls } = await shell(t)
    await p.goto(origin + '/#account=invite&code=' + code + (targeted ? '&username=fixture' : ''))
    const username = field(p, '用户名')
    await field(p, '一次性凭据').waitFor()
    if (!targeted) {
      // CHECK proof-early-account-invite-placeholder
      assert.equal(await username.getAttribute('placeholder'), '请设置自己的用户名')
      await username.fill('fixture')
    }
    await checkPair(p)
    assert.ok(!calls.includes('POST auth/account-tickets/consume'))
    await p.route('**/auth/account-tickets/consume', (route) =>
      route.fulfill({ status: 400, json: { detail: 'fixture declined' } }),
    )
    await button(p, '设置密码').click()
    await p.getByRole('alert').filter({ hasText: 'fixture declined' }).waitFor()
    // CHECK proof-early-account-invite-refused
    assert.deepEqual(
      await Promise.all(['新密码', '确认新密码', '一次性凭据'].map((v) => field(p, v).inputValue())),
      ['', '', code],
    )
  })
}

for (const initial of [true, false]) {
  test('password limits, short input rejection and explicit cancel ' + initial, async (t) => {
    const { page: p, origin, calls } = await shell(t, { user: 'fixture', initial })
    await p.goto(origin)
    const box = initial ? p : await show(p, '修改密码')
    const current = field(box, '当前密码'),
      next = field(box, '新密码'),
      confirm = field(box, '确认新密码')
    // CHECK proof-early-account-current-input
    assert.deepEqual(await attrs(current), ['password', true, -1, 512, 'current-password'])
    await current.fill('fixture-current')
    await checkPair(p)
    for (const control of [next, confirm]) await control.fill('short')
    await button(box, '修改密码').click()
    // CHECK proof-early-account-short
    assert.equal(await next.evaluate((el) => el.validity.tooShort), true)
    assert.equal(calls.includes('POST auth/password'), false)
    if (!initial) {
      await button(box, '取消').click()
      // CHECK proof-early-account-password-cancel
      await box.waitFor({ state: 'detached' })
      await show(p, '修改密码')
      assert.deepEqual(await Promise.all([current, next, confirm].map((v) => v.inputValue())), ['', '', ''])
    }
    await current.fill('fixture-current')
    await checkPair(p)
    const [request] = await Promise.all([
      p.waitForRequest('**/auth/password'),
      button(box, '修改密码').click(),
    ])
    // CHECK proof-early-account-password-payload
    assert.deepEqual(request.postDataJSON(), {
      currentPassword: 'fixture-current',
      newPassword: value,
      remember: false,
    })
    await p.locator('.workspace').waitFor()
  })
}

test('saved recovery question is preselected without the answer, replacement code vanishes on close', async (t) => {
  const { page: p, origin } = await shell(t, {
    user: 'fixture',
    method: 'both',
    question: 'imaginary-character',
  })
  await p.goto(origin)
  const box = await show(p, '找回设置')
  const answer = field(box, '找回答案'),
    selector = field(box, '找回方式')
  await answer.waitFor()
  // CHECK proof-early-account-question-current
  assert.deepEqual(
    [await selector.inputValue(), await field(box, '辅助问题').inputValue(), await answer.inputValue()],
    ['both', 'imaginary-character', ''],
  )
  // CHECK proof-early-account-both-help
  await box.getByText(/同时输入恢复码和辅助问题答案/).waitFor()
  // CHECK proof-early-account-answer-settings
  assert.deepEqual(await attrs(answer), ['password', true, 20, 256, 'off'])
  await answer.fill('fixture account answer')
  await button(box, '保存找回设置').click()
  // CHECK proof-early-account-settings-replace
  await box
    .getByRole('status')
    .filter({ hasText: /旧的自助找回凭据已失效/ })
    .waitFor()
  assert.equal(await answer.inputValue(), '')
  await field(box, '恢复码').waitFor()
  await button(box, '关闭找回设置').click()
  // CHECK proof-early-account-settings-close
  await box.waitFor({ state: 'detached' })
  await show(p, '找回设置')
  await answer.waitFor()
  assert.equal(await field(box, '恢复码').count(), 0)
})

test('profile identity and confirmation, retention and removal of a live draft', () =>
  workbench(async ({ page: p, open, input }) => {
    await open()
    await input.fill('fixture-local-draft')
    const before = await account(p).locator('.account-avatar').getAttribute('data-initial')
    const box = await showProfile(p)
    // CHECK proof-early-account-profile-avatar
    assert.equal(before, 'F')
    // CHECK proof-early-account-profile-content
    assert.deepEqual(await box.locator('dd').allTextContents(), [
      'fixture',
      '普通用户',
      '用户名 / 密码',
      'Fixture',
    ])
    assert.equal(await box.locator('input').count(), 0)
    for (const choice of ['dismiss', 'accept']) {
      let message
      p.once('dialog', (d) => {
        message = d.message()
        return d[choice]()
      })
      await button(box, '清除本设备界面数据').click()
      // CHECK proof-early-account-profile-confirm
      assert.match(message, /本浏览器保存的界面缓存和未发送草稿.*账号已同步的设置仍可重新读取/)
      if (choice === 'dismiss') {
        // CHECK proof-early-account-profile-dismiss
        assert.equal(await input.inputValue(), 'fixture-local-draft')
        assert.equal(await box.getByRole('status').count(), 0)
      } else {
        await box.getByRole('status').waitFor()
        // CHECK proof-early-account-profile-clear
        assert.equal(await input.inputValue(), '')
      }
    }
  }))
