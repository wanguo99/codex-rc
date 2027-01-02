import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const field = (page, name) => page.getByLabel(name, { exact: true })
const button = (page, name) => page.getByRole('button', { name, exact: true })
const answer = 'a synthetic private answer for this test'
async function fillNew(page) {
  for (const label of ['新密码', '确认新密码']) await field(page, label).fill('synthetic-replacement')
}

async function openProfile(page, action) {
  await page.getByRole('button', { name: /用户账户菜单$/ }).click()
  await page.getByRole('menuitem', { name: '用户资料', exact: true }).click()
  const profile = page.getByRole('dialog', { name: '用户资料', exact: true })
  await button(profile, action).click()
  await page.getByRole('dialog', { name: action, exact: true }).waitFor()
}

async function emptyFields(page, names) {
  for (const name of names) assert.ok(!(await field(page, name).inputValue()), name + ' should be empty')
}

test('W03-059/136/137/139: keep method-specific fields locally, clear secrets on refusal', () =>
  withWorkspaceFixture(async ({ page, origin, recoveryCode }) => {
    await page.goto(origin)
    await button(page, '忘记密码').click()
    await field(page, '用户名').fill('fixture-public')
    const method = field(page, '恢复方式')
    await method.selectOption('both')
    await field(page, '恢复码').fill(recoveryCode)
    await field(page, '辅助问题').selectOption('personal-phrase')
    await field(page, '找回答案').fill(answer)
    await method.selectOption('question')
    assert.equal(await field(page, '恢复码').count(), 0)
    await method.selectOption('code')
    assert.ok((await field(page, '恢复码').inputValue()) === recoveryCode)
    assert.equal(await field(page, '找回答案').count(), 0)
    await method.selectOption('both')
    assert.ok((await field(page, '找回答案').inputValue()) === answer)
    const bodies = []
    await page.route('**/api/v2/auth/recover', (route) => {
      const input = route.request().postDataJSON()
      bodies.push(Object.keys(input).sort())
      return route.fulfill({ status: 422, json: { detail: '凭据已失效' } })
    })
    await fillNew(page)
    await button(page, '设置密码').click()
    await page.getByRole('alert').filter({ hasText: '凭据已失效' }).waitFor()
    assert.deepEqual(bodies, [['answer', 'code', 'password', 'question', 'username']])
    await emptyFields(page, ['新密码', '确认新密码', '找回答案'])
    assert.equal(await field(page, '用户名').inputValue(), 'fixture-public')
    assert.ok((await field(page, '恢复码').inputValue()) === recoveryCode)
    assert.equal(await field(page, '辅助问题').inputValue(), 'personal-phrase')
    await field(page, '找回答案').fill(answer)
    await method.selectOption('code')
    await fillNew(page)
    await button(page, '设置密码').click()
    await page.getByRole('alert').waitFor()
    await method.selectOption('question')
    await field(page, '找回答案').fill(answer)
    await fillNew(page)
    await field(page, '确认新密码').press('Enter')
    await page.getByRole('alert').waitFor()
    assert.deepEqual(bodies.slice(1), [
      ['code', 'password', 'username'],
      ['answer', 'password', 'question', 'username'],
    ])
    assert.equal(await page.getByText('密码已设置，请登录。').count(), 0)
  }))

test('W03-015/016/148: duplicate submit, unknown registration result and unavailable capability', () =>
  withWorkspaceFixture(async ({ page, origin }) => {
    await page.addInitScript(() => {
      const timeout = AbortSignal.timeout.bind(AbortSignal)
      AbortSignal.timeout = (ms) => {
        if (ms !== 15000) return timeout(ms)
        const wait = new AbortController()
        window.expireRegistration = () => wait.abort()
        return wait.signal
      }
    })
    await page.goto(origin + '/?register=1')
    await field(page, '用户名').fill('fixture-public')
    const release = Promise.withResolvers()
    let attempts = 0
    await page.route('**/api/v2/auth/register', async (route) => {
      attempts++
      if (attempts === 1) {
        await release.promise
        return route.fulfill({ json: { method: 'code', code: 'delayed-result' } })
      }
      if (attempts === 2)
        return route.fulfill({ headers: { 'X-RC-Stub': 'true' }, json: { method: 'code', code: 'stub' } })
      if (attempts === 3) return route.fulfill({ json: { method: 'code' } })
      return route.fulfill({ status: 405, json: { detail: 'rejected' } })
    })
    await fillNew(page)
    const submit = button(page, '创建账号')
    const sent = page.waitForRequest('**/api/v2/auth/register')
    await submit.click()
    await sent
    assert.equal(await submit.isDisabled(), true)
    await submit.evaluate((node) => node.form.requestSubmit())
    await page.evaluate(() => window.expireRegistration())
    await page.getByRole('alert').filter({ hasText: '核对' }).waitFor()
    await emptyFields(page, ['新密码', '确认新密码'])
    assert.equal(await field(page, '用户名').inputValue(), 'fixture-public')
    release.resolve()
    assert.equal(attempts, 1)
    for (const hint of ['暂不支持', '核对', '暂不支持']) {
      await fillNew(page)
      await submit.click()
      await page.getByRole('alert').filter({ hasText: hint }).waitFor()
      assert.equal(await page.locator('.login-recovery-result').count(), 0)
      assert.equal(await field(page, '用户名').inputValue(), 'fixture-public')
      await emptyFields(page, ['新密码', '确认新密码'])
    }
    assert.equal(attempts, 4)
  }))

test('W03-045/053/135/155: a new invitation supersedes a dispatched one', () =>
  withWorkspaceFixture(async ({ page, origin, ticketCode, openCode }) => {
    const release = Promise.withResolvers()
    const finished = Promise.withResolvers()
    let attempts = 0
    await page.route('**/api/v2/auth/account-tickets/consume', async (route) => {
      attempts++
      if (attempts === 1) {
        await release.promise
        await route.fulfill({ json: { accepted: true } })
        finished.resolve()
      } else await route.fulfill({ json: { accepted: false } })
    })
    await page.goto(
      origin +
        '/#' +
        new URLSearchParams({ account: 'invite', username: 'fixture-invited', code: ticketCode }),
    )
    const name = field(page, '用户名')
    assert.equal(await name.isEditable(), false)
    await fillNew(page)
    const sent = page.waitForRequest('**/api/v2/auth/account-tickets/consume')
    await button(page, '设置密码').click()
    await sent
    await page.evaluate((code) => {
      location.hash = new URLSearchParams({ account: 'invite', code }).toString()
    }, openCode)
    await page.locator('input[placeholder="请设置自己的用户名"]').waitFor()
    release.resolve()
    await finished.promise
    await name.fill('fixture-open-user')
    assert.ok((await field(page, '一次性凭据').inputValue()) === openCode)
    assert.equal(new URL(page.url()).hash, '')
    await fillNew(page)
    await button(page, '设置密码').click()
    await page.getByRole('alert').filter({ hasText: '核对' }).waitFor()
    await emptyFields(page, ['新密码', '确认新密码'])
    assert.equal(await name.inputValue(), 'fixture-open-user')
    assert.equal(await page.getByText('密码已设置，请登录。').count(), 0)
    assert.equal(attempts, 2)
  }))

async function readyToChange(ctx, initial) {
  if (!initial) {
    await loginWorkspace(ctx)
    return openProfile(ctx.page, '修改密码')
  }
  const { page, origin } = ctx
  await page.goto(origin)
  await field(page, '用户名').fill('fixture')
  await field(page, '密码').fill('synthetic-fixture')
  await button(page, '登录').click()
  await page.getByRole('heading', { name: '设置新密码', exact: true }).waitFor()
}

for (const initial of [true, false]) {
  const scope = initial ? 'initial' : 'profile'
  test('W03-099/100/169/174–180: ' + scope + ' refusal and expiry', () =>
    withWorkspaceFixture(
      async (ctx) => {
        await readyToChange(ctx, initial)
        const { page } = ctx
        const refusals = [
          ...(initial ? [[403, '请在直连可信局域网完成初始密码设置。']] : []),
          [403, '当前密码不正确。'],
          [422, '新密码不能与当前密码相同。'],
          [429, '登录尝试过多，请稍候。'],
        ]
        let attempts = 0
        await page.route('**/api/v2/auth/password', (route) => {
          const [status, detail] = refusals[attempts++] ?? [401, '登录已失效。']
          return route.fulfill({ status, json: { detail } })
        })
        await field(page, '当前密码').fill('synthetic-current')
        await fillNew(page)
        await field(page, '确认新密码').fill('synthetic-mismatch')
        await button(page, '修改密码').click()
        await page.getByRole('alert').filter({ hasText: '两次新密码输入不一致' }).waitFor()
        assert.equal(attempts, 0)
        for (const [index, [, message]] of refusals.entries()) {
          await field(page, '当前密码').fill('synthetic-current')
          await fillNew(page)
          await button(page, '修改密码').click()
          await page.getByRole('alert').filter({ hasText: message }).waitFor()
          assert.ok(await button(page, '修改密码').isEnabled())
          assert.equal(attempts, index + 1)
        }
        await page.route('**/api/v2/auth/session', (route) =>
          route.fulfill({ json: { authenticated: false } }),
        )
        await field(page, '当前密码').fill('synthetic-current')
        await fillNew(page)
        await button(page, '修改密码').click()
        await button(page, '登录').waitFor()
        assert.equal(await page.locator('.password-change-form').count(), 0)
        assert.equal(attempts, refusals.length + 1)
      },
      { updates: initial },
    ),
  )

  test('W03-170–173: ' + scope + ' password changed but replacement session not issued', () =>
    withWorkspaceFixture(async (ctx) => {
      await readyToChange(ctx, initial)
      const { page } = ctx
      let attempts = 0
      let identities = 0
      await page.route('**/api/v2/auth/session', (route) => {
        identities++
        return route.fulfill({ json: { authenticated: false } })
      })
      await page.route('**/api/v2/auth/password', (route) => {
        attempts++
        return route.fulfill({ status: 409, json: { detail: '密码已更新，请使用新密码重新登录。' } })
      })
      await field(page, '当前密码').fill('synthetic-current')
      await fillNew(page)
      await button(page, '修改密码').click()
      await page.getByRole('alert').filter({ hasText: '使用新密码重新登录' }).waitFor()
      assert.equal(await page.locator('.password-change-form').count(), 1)
      assert.equal(identities, 0)
      await page.reload()
      await button(page, '登录').waitFor()
      assert.ok(identities > 0)
      assert.equal(attempts, 1)
    }),
  )
}

test('W03-107/118/120/143/144: reject mismatched receipts, allow a new save after read failure', () =>
  withWorkspaceFixture(async (ctx) => {
    await loginWorkspace(ctx)
    const { page, recoveryCode } = ctx
    let saves = 0
    await page.route('**/api/v2/auth/recovery-settings', (route) => {
      if (route.request().method() === 'GET')
        return route.fulfill({ status: 422, json: { detail: '读取失败' } })
      saves++
      const method = saves === 1 ? 'code' : 'both'
      return route.fulfill({
        json: { method, question: method === 'code' ? null : 'imaginary-place', code: recoveryCode },
      })
    })
    await openProfile(page, '找回设置')
    const form = page.locator('.recovery-form')
    await form.getByRole('alert').filter({ hasText: '读取失败' }).waitFor()
    assert.match(await form.innerText(), /未核验/)
    await field(page, '找回方式').selectOption('both')
    await field(page, '辅助问题').selectOption('imaginary-place')
    await field(page, '找回答案').fill(answer)
    await button(page, '保存找回设置').click()
    await form.getByRole('alert').filter({ hasText: '核对' }).waitFor()
    assert.equal(await form.getByRole('status').count(), 0)
    assert.equal(await field(form, '恢复码').count(), 0)
    await emptyFields(page, ['找回答案'])
    await field(page, '找回答案').fill(answer)
    await button(page, '保存找回设置').click()
    await form.getByRole('status').filter({ hasText: '旧的自助找回凭据已失效' }).waitFor()
    assert.ok((await field(form, '恢复码').inputValue()) === recoveryCode)
    assert.equal(saves, 2)
    await emptyFields(page, ['找回答案'])
    await button(page, '关闭找回设置').click()
    assert.equal(await form.count(), 0)
  }))

test('W03-107/123: a stale read cannot replace the next identity-bound form', () =>
  withWorkspaceFixture(async (ctx) => {
    await loginWorkspace(ctx)
    const { page } = ctx
    const release = Promise.withResolvers()
    const finished = Promise.withResolvers()
    let reads = 0
    await page.route('**/api/v2/auth/recovery-settings', async (route) => {
      if (++reads === 1) {
        await release.promise
        await route.fulfill({ json: { method: 'both', question: 'personal-phrase' } })
        finished.resolve()
      } else await route.fulfill({ json: { method: 'code' } })
    })
    const sent = page.waitForRequest('**/api/v2/auth/recovery-settings')
    await openProfile(page, '找回设置')
    await sent
    await button(page, '关闭找回设置').click()
    await openProfile(page, '找回设置')
    await page.getByText('当前方式 仅恢复码').waitFor()
    release.resolve()
    await finished.promise
    assert.equal(await field(page, '找回方式').inputValue(), 'code')
    assert.equal(await field(page, '辅助问题').count(), 0)
    assert.equal(reads, 2)
  }))

test('W03-102/171: ordinary rejection permits correction only in the original dialog', () =>
  withWorkspaceFixture(async (ctx) => {
    await readyToChange(ctx, false)
    const { page } = ctx
    let attempted = 0
    await page.route('**/api/v2/auth/password', (route) => {
      if (++attempted === 1) return route.fulfill({ status: 409, json: { detail: '合成冲突' } })
      return route.abort()
    })
    const fill = async () => {
      await field(page, '当前密码').fill('synthetic-current')
      await fillNew(page)
      await button(page, '修改密码').click()
    }
    await fill()
    await page.getByRole('alert').filter({ hasText: '合成冲突' }).waitFor()
    assert.ok((await field(page, '当前密码').inputValue()) === 'synthetic-current')
    await button(page, '关闭修改密码').click()
    await openProfile(page, '修改密码')
    await emptyFields(page, ['当前密码', '新密码', '确认新密码'])
    await fill()
    await page.getByRole('alert').filter({ hasText: '核对操作结果' }).waitFor()
    await emptyFields(page, ['当前密码', '新密码', '确认新密码'])
    assert.equal(attempted, 2)
  }))

for (const register of [true, false]) {
  test(
    (register ? 'W03-019/146' : 'W03-122/147') +
      ' closing a recovery code view prevents late fallback copying',
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { page, origin } = ctx
        page.setDefaultTimeout(6000)
        await page.addInitScript(() => {
          window.copies = { primary: 0, fallback: 0 }
          Object.defineProperty(navigator, 'clipboard', {
            configurable: true,
            value: {
              writeText() {
                window.copies.primary++
                return new Promise((_, reject) => {
                  window.denyCopy = () => reject(new Error('disabled'))
                })
              },
            },
          })
          document.execCommand = () => {
            window.copies.fallback++
            return true
          }
        })
        if (register) {
          await page.goto(origin + '/?register=1')
          await field(page, '用户名').fill('fixture-public')
          for (const name of ['新密码', '确认新密码'])
            await field(page, name).fill('synthetic-public-password')
          await button(page, '创建账号').click()
        } else {
          await loginWorkspace(ctx)
          await openProfile(page, '找回设置')
          await field(page, '找回方式').selectOption('both')
          await field(page, '辅助问题').selectOption('imaginary-place')
          await field(page, '找回答案').fill('synthetic memorable answer for testing')
          await button(page, '保存找回设置').click()
        }
        const copy = button(page, '复制恢复码')
        await copy.click()
        await page.waitForFunction(() => window.copies.primary === 1)
        await button(page, register ? '返回登录' : '关闭找回设置').click()
        await copy.waitFor({ state: 'detached' })
        await page.evaluate(async () => {
          window.denyCopy()
          await new Promise((resolve) => setTimeout(resolve, 0))
        })
        assert.deepEqual(await page.evaluate(() => window.copies), { primary: 1, fallback: 0 })
        assert.equal(await page.locator('textarea[readonly]').count(), 0)
      }),
  )
}
