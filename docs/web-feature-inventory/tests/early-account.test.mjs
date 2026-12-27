import { test, assert, button, field, shell, active } from './harness.mjs'

const avatar = (p) => button(p, /用户账户菜单$/)
const settings = async (p) => {
  await avatar(p).click()
  await p.getByRole('menuitem', { name: '用户资料' }).click()
  await button(p, '找回设置').click()
  return p.getByRole('dialog', { name: '找回设置' })
}

test('drawer avatar, repeated touch and backdrop taps on a small screen', async (t) => {
  const { page: p, origin } = await shell(
    t,
    { user: 'fixture' },
    { hasTouch: true, viewport: { width: 375, height: 740 } },
  )
  await p.goto(origin)
  await button(p, '展开导航侧栏').tap()
  const trigger = avatar(p)
  const menu = p.getByRole('menu', { name: '用户账户菜单' })
  await trigger.tap()
  await menu.waitFor()
  await trigger.tap()
  // CHECK early-avatar-retap
  await menu.waitFor({ state: 'detached' })
  await active(trigger)
  await trigger.tap()
  await menu.waitFor()
  await p.touchscreen.tap(370, 200)
  // CHECK early-avatar-outside
  await menu.waitFor({ state: 'detached' })
  await button(p, '展开导航侧栏').tap()
  await trigger.tap()
  await p.getByRole('menuitem', { name: '用户资料' }).tap()
  const dialog = p.getByRole('dialog', { name: '用户资料' })
  await dialog.waitFor()
  await p.touchscreen.tap(3, 3)
  // CHECK early-mobile-profile-close
  await dialog.waitFor({ state: 'detached' })
})

test('modified clicks retain native registration link and a fresh invitation replaces the form', async (t) => {
  const { page: p, origin, calls } = await shell(t)
  await p.goto(origin)
  await field(p, '用户名').fill('fixture-existing')
  const link = p.getByRole('link', { name: '注册账号' })
  for (const key of ['ctrlKey', 'metaKey', 'shiftKey', 'altKey']) {
    const native = await link.evaluate((a, key) => {
      let allowed
      document.addEventListener(
        'click',
        (e) => {
          allowed = !e.defaultPrevented
          e.preventDefault()
        },
        { once: true },
      )
      a.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, [key]: true }))
      return allowed && a.getAttribute('href')
    }, key)
    // CHECK early-register-modifier
    assert.equal(native, '/?register=1')
  }
  await link.click()
  await field(p, '新密码').fill('fixture-password')
  const invite = 'fixture-invitation-code-for-testing-00001'
  for (const name of ['fixture-first', 'fixture-second']) {
    await p.evaluate(
      ([name, code]) => {
        location.hash = new URLSearchParams({ account: 'invite', username: name, code }).toString()
      },
      [name, invite],
    )
    await p.waitForFunction(
      (name) => !location.hash && document.querySelector('input[readonly]')?.value === name,
      name,
    )
    // CHECK early-replace-invite
    assert.equal(await field(p, '新密码').inputValue(), '')
    await field(p, '新密码').fill('fixture-password')
  }
  assert.ok(!calls.some((c) => c.startsWith('POST')))
})

test('self recovery keeps the code across modes and clears only sensitive input after refusal', async (t) => {
  const { page: p, origin } = await shell(t)
  await p.goto(origin)
  await button(p, '忘记密码').click()
  await field(p, '用户名').fill('fixture')
  const method = field(p, '恢复方式')
  await method.selectOption('both')
  const code = field(p, '恢复码')
  const question = field(p, '辅助问题')
  const answer = field(p, '找回答案')
  await code.fill('fixture-code')
  await question.selectOption('personal-phrase')
  await answer.fill('fixture long recovery answer')
  await method.selectOption('question')
  assert.equal(await code.count(), 0)
  await method.selectOption('code')
  assert.equal(await answer.count(), 0)
  // CHECK early-recover-mode
  assert.equal(await code.inputValue(), 'fixture-code')
  await method.selectOption('both')
  assert.equal(await answer.inputValue(), 'fixture long recovery answer')
  const seen = Promise.withResolvers(),
    release = Promise.withResolvers()
  await p.route('**/api/v2/auth/recover', async (route) => {
    seen.resolve()
    await release.promise
    await route.fulfill({ status: 400, json: { detail: 'fixture refused' } })
  })
  for (const label of ['新密码', '确认新密码']) await field(p, label).fill('fixture-password')
  await answer.press('Enter')
  await seen.promise
  try {
    // CHECK early-recover-answer-enter
    for (const label of ['设置密码', '返回登录', '使用管理员恢复码'])
      assert.ok(await button(p, label).isDisabled())
  } finally {
    release.resolve()
  }
  await p.getByRole('alert').filter({ hasText: 'fixture refused' }).waitFor()
  // CHECK early-recover-refused
  assert.equal(await code.inputValue(), 'fixture-code')
  assert.equal(await answer.inputValue(), '')
  assert.equal(await question.inputValue(), 'personal-phrase')
})

test('failed preferences read unblocks recovery settings and allows saving', async (t) => {
  const { page: p, origin } = await shell(t, { user: 'fixture' })
  await p.route(
    '**/auth/recovery-settings',
    (r) => r.fulfill({ status: 400, json: { detail: 'fixture failed read' } }),
    { times: 1 },
  )
  await p.goto(origin)
  const box = await settings(p)
  await box.getByRole('alert').filter({ hasText: 'fixture failed read' }).waitFor()
  // CHECK early-recovery-default
  assert.equal(await field(box, '找回方式').inputValue(), 'code')
  await button(box, '保存找回设置').click()
  await field(box, '恢复码').waitFor()
  assert.equal(await box.getByRole('alert').count(), 0)
  await field(box, '找回方式').selectOption('question')
  await field(box, '辅助问题').selectOption('personal-phrase')
  await field(box, '找回答案').fill('fixture long recovery answer')
  const saved = p.waitForRequest((r) => r.method() === 'POST' && r.url().endsWith('/auth/recovery-settings'))
  await field(box, '找回答案').press('Enter')
  // CHECK early-recovery-enter
  assert.equal((await saved).postDataJSON().method, 'question')
  await field(box, '恢复码').waitFor({ state: 'detached' })
})

for (const personal of [false, true]) {
  test(
    'recovery code blocked clipboard fallback for ' + (personal ? 'personal settings' : 'registration'),
    async (t) => {
      const { page: p, origin } = await shell(t, personal ? { user: 'fixture' } : {})
      await p.addInitScript(() => {
        Object.defineProperty(navigator, 'clipboard', {
          value: { writeText: () => Promise.reject(Error('fixture')) },
        })
        document.execCommand = (command) => {
          window.attempt = command
          return window.success === true
        }
      })
      await p.goto(origin + (personal ? '' : '/?register=1'))
      if (personal) {
        const box = await settings(p)
        await button(box, '保存找回设置').click()
      } else {
        await field(p, '用户名').fill('fixture')
        for (const label of ['新密码', '确认新密码']) await field(p, label).fill('fixture-password')
        await button(p, '创建账号').click()
      }
      const copy = button(p, '复制恢复码')
      await copy.click()
      await p.waitForFunction(() => window.attempt === 'copy')
      // CHECK early-recovery-fallback
      assert.ok(await copy.isVisible())
      assert.ok(await field(p, '恢复码').isVisible())
      await p.evaluate(() => {
        window.success = true
      })
      await copy.click()
      await button(p, '已复制').waitFor()
    },
  )
}
