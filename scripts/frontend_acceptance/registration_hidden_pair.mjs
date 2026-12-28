// Both services retain the registration query. Only advertised recovery forms may open.
import { auth, origin, button, field, fixture, pair, check, mode } from './registry_fixture.mjs'

async function run(page, writes, activate) {
  const query = '?register=1&source=fixture'
  for (const reload of [false, true]) {
    const [response, entry] = await Promise.all([
      page.waitForResponse(auth + 'session'),
      reload ? page.reload() : page.goto(origin + '/' + query + '#notice=unused'),
    ])
    const session = await response.json()
    await button(page, '登录').waitFor()
    const recovery = button(page, '忘记密码')
    const available = !!(session.accountRecovery || session.accountTickets)
    const retained = () => {
      const url = new URL(page.url())
      return url.origin === origin && url.pathname === '/login' && !url.hash && url.search === query
    }
    check(
      reload ? 'W03-163.reload' : 'W03-163',
      entry.ok() &&
        new URL(entry.url()).pathname === (reload ? '/login' : '/') &&
        entry.request().method() === 'GET' &&
        response.ok() &&
        response.request().method() === 'GET' &&
        session.authenticated === false &&
        !session.publicRegistration &&
        available === (mode === 'python') &&
        retained() &&
        !(await button(page, '创建账号').count()) &&
        !(await page.getByRole('link', { name: '注册账号' }).count()) &&
        (await recovery.isVisible()) === available &&
        writes.length === 0,
      (reload ? '重载' : '首屏') +
        '真实匿名会话未开放注册，移除片段并保留原查询，只按服务能力显示找回入口，未提交表单',
    )
    if (available) {
      await activate(recovery)
      await field(page, session.accountRecovery ? '恢复码' : '管理员恢复码').waitFor()
      check(
        reload ? 'W03-163.recovery-reload' : 'W03-163.recovery',
        retained() &&
          (await button(page, '设置密码').isVisible()) &&
          !(await button(page, '创建账号').count()) &&
          writes.length === 0,
        '实际打开找回表单仍保留关闭注册的查询，未设置任何凭据',
      )
    }
  }
}
await pair(async () => {
  for (const touch of [false, true]) await fixture(touch, run)
})
