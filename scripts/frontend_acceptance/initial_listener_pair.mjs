// The first H022 uses less-trusted ASGI listener metadata. No synthetic HTTP reply.
import {
  auth,
  narrow,
  origin,
  button,
  field,
  password,
  login,
  secret,
  fillNew,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
await pair(() =>
  fixture(narrow, async (page, writes, activate) => {
    await page.goto(origin)
    const initial = await login(page, 'admin', password, activate)
    const form = page.locator('.password-change-form')
    const submit = button(form, '修改密码')
    await field(form, '当前密码').fill(password)
    const next = secret()
    await fillNew(form, next)
    const post = async () => {
      const [result] = await Promise.all([
        page.waitForResponse((r) => r.url() === auth + 'password' && r.request().method() === 'POST'),
        activate(submit),
      ])
      return result
    }
    const response = await post()
    const { detail, requestId } = await response.json()
    const alert = form.getByRole('alert')
    await alert.waitFor()
    const message = '请在直连可信局域网完成初始密码设置。'
    check(
      'W03-174',
      initial.mustChangePassword &&
        initial.user.platformRole === 'admin' &&
        response.status() === 403 &&
        detail === message &&
        typeof requestId === 'string' &&
        (await alert.textContent()) === message + '（请求 ID：' + requestId + '）' &&
        !(await page.locator('.workspace').count()) &&
        (await submit.isEnabled()) &&
        (await field(form, '当前密码').inputValue()) === password &&
        (await field(form, '新密码').inputValue()) === next &&
        (await field(form, '确认新密码').inputValue()) === next &&
        writes.join() === [auth + 'login', auth + 'password'].join(),
      '受控降低首次提交的 ASGI 监听入口信任，Python 真实 403，显示直连可信局域网要求，保留表单，无自动重试或工作台',
    )
    const [session, changed] = await Promise.all([page.waitForResponse(auth + 'session'), post()])
    const fresh = await session.json()
    await page.locator('.workspace').waitFor()
    check(
      'W03-174.retry',
      changed.ok() &&
        session.ok() &&
        fresh.authenticated &&
        !fresh.mustChangePassword &&
        fresh.user.id === initial.user.id &&
        !(await form.count()) &&
        writes.join() === [auth + 'login', auth + 'password', auth + 'password'].join(),
      '恢复真实回环入口，明确再提交一次后重新核验相同账号，才进入工作台',
    )
  }),
)
