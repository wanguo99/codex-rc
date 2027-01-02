import { test, assert, component, shell, button, field } from './harness.mjs'
import { workbench, gone, tick } from './workbench.mjs'

const state = (p) =>
  p.evaluate(() => [
    document.documentElement.dataset.theme,
    history.state?.codexRcThemePreference ?? null,
    document.querySelector('meta[name="color-scheme"]')?.content,
  ])
const dark = ['dark', null, 'dark']
const light = ['light', 'light', 'light']
const seed = (p) =>
  p.evaluate(() => {
    history.replaceState({ ...history.state, codexRcThemePreference: 'light' }, '')
    document.documentElement.dataset.theme = 'light'
    document.querySelector('meta[name="color-scheme"]').content = 'light'
  })

test('登录提交先还原公开色调，请求尚未返回和登录失败后均已清理', async (t) => {
  const { page: p, origin, login } = await shell(t)
  await p.goto(origin)
  await login.waitFor()
  await field(p, '用户名').fill('fixture')
  await field(p, '密码').fill('example only')
  await seed(p)
  assert.deepEqual(await state(p), light)
  const release = Promise.withResolvers()
  await p.route('**/api/v2/auth/login', async (route) => {
    await release.promise
    await route.fulfill({ status: 400, json: { detail: 'fixture rejected' } })
  })
  try {
    await Promise.all([p.waitForRequest('**/api/v2/auth/login'), button(p, '登录').click()])
    // CHECK auto-theme-login-before
    assert.deepEqual(await state(p), dark)
    assert.ok(await button(p, '登录').isDisabled())
  } finally {
    release.resolve()
  }
  await p.getByText('fixture rejected').waitFor()
  // CHECK auto-theme-login-refused
  assert.deepEqual(await state(p), dark)
})

test('已登录文档遇到替代设备后锁定并重置公开主题', async (t) => {
  const { page: p, origin, workspace, state: fixture } = await shell(t, { user: 'fixture' })
  await p.goto(origin)
  await workspace.waitFor()
  await seed(p)
  fixture.user = 'new-login'
  await p.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  await p.getByRole('heading', { name: '登录已变更' }).waitFor()
  // CHECK auto-theme-replaced
  assert.deepEqual(await state(p), dark)
  assert.equal(await workspace.count(), 0)
})

test('前台重验暂时失败会遮盖工作台，单纯 degraded 仍沿用上次主题', async (t) => {
  const { page: p, origin, workspace } = await shell(t, { user: 'fixture' })
  await p.goto(origin)
  await workspace.waitFor()
  await seed(p)
  await p.route(
    '**/api/v2/auth/session',
    (route) => route.fulfill({ status: 400, json: { detail: 'temporary' } }),
    { times: 1 },
  )
  await p.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  await button(p, '重新连接').waitFor()
  // CHECK auto-theme-degraded
  assert.deepEqual(await state(p), light)
  assert.ok(await p.locator('#app').evaluate((el) => el.inert))
})

for (const pending of [true, false]) {
  test(
    '初次读取身份时' + (pending ? '退出待核对立即清理主题' : '普通恢复保留首屏色调至确认匿名'),
    async (t) => {
      const { page: p, origin, login } = await shell(t)
      await p.addInitScript((pending) => {
        history.replaceState({ rcDevice: 'example', codexRcThemePreference: 'light' }, '')
        if (pending)
          sessionStorage.setItem(
            'codex-rc.logout.v1.central',
            JSON.stringify({ mode: 'central', device: 'example' }),
          )
      }, pending)
      const release = Promise.withResolvers()
      await p.route(
        '**/api/v2/auth/session',
        async (route) => {
          await release.promise
          await route.fulfill({ json: { authenticated: false, loginVersion: 'fixture' } })
        },
        { times: 1 },
      )
      try {
        await Promise.all([p.waitForRequest('**/api/v2/auth/session'), p.goto(origin)])
        if (pending) {
          await p.getByRole('heading', { name: '工作台已锁定' }).waitFor()
          // CHECK auto-theme-pending
          assert.deepEqual(await state(p), dark)
        } else {
          // CHECK auto-theme-restoring
          assert.deepEqual(await state(p), light)
        }
      } finally {
        release.resolve()
      }
      await login.waitFor()
      await field(p, '用户名').waitFor()
      // CHECK auto-theme-signed-out
      assert.deepEqual(await state(p), dark)
    },
  )
}

test('受限登录与历史写失败分别应用公开主题', async (t) => {
  const { page: p, origin } = await shell(t, { user: 'fixture', initial: true })
  await p.addInitScript(() =>
    history.replaceState({ rcDevice: 'device-fixture', codexRcThemePreference: 'light' }, ''),
  )
  await p.goto(origin)
  await button(p, '退出登录').waitFor()
  // CHECK auto-theme-restricted
  assert.deepEqual(await state(p), dark)
  const screen = await component(t)
  const result = await screen.evaluate(async () => {
    const { resetDocumentTheme, applyDocumentTheme, rememberDocumentTheme } =
      await import('/src/documentTheme.ts')
    rememberDocumentTheme('light')
    applyDocumentTheme('light')
    history.replaceState = () => {
      throw new Error('history is unavailable')
    }
    resetDocumentTheme()
    return [document.documentElement.dataset.theme, history.state.codexRcThemePreference]
  })
  // CHECK auto-theme-history-denied
  assert.deepEqual(result, ['dark', 'light'])
})

test('多来源短提示共用一个位置，取消前次时钟并优先于终端加载提示', () =>
  workbench(
    async ({ page: p, open, commandWrites }) => {
      await open()
      await p.evaluate(() => {
        const schedule = window.setTimeout
        const cancel = window.clearTimeout
        const callbacks = new Map()
        window.removed = []
        window.chosenDelays = []
        window.setTimeout = (fn, ms, ...args) => {
          if (ms !== 2400) return schedule(fn, ms, ...args)
          const id = -10000 - chosenDelays.length
          callbacks.set(id, fn)
          chosenDelays.push(ms)
          return id
        }
        window.clearTimeout = (id) => {
          if (callbacks.delete(id)) window.removed.push(id)
          else cancel(id)
        }
        window.advanceToast = () => {
          const active = [...callbacks.values()]
          callbacks.clear()
          active.forEach((fn) => fn())
          return active.length
        }
      })
      const toast = p.locator('.workspace > .toast')
      await button(p, '模型与权限：fixture-model').press('Enter')
      await toast.filter({ hasText: '模型与权限设置加载失败' }).waitFor()
      await button(p, /额度 75% · 60%/).press('Enter')
      await toast.filter({ hasText: '账户额度加载失败' }).waitFor()
      // CHECK auto-toast-replace
      assert.equal(await toast.count(), 1)
      assert.deepEqual(await p.evaluate(() => [chosenDelays, removed]), [[2400, 2400], [-10000]])
      const frames = []
      await p.routeWebSocket('**/api/v2/terminal', (ws) => ws.onMessage((frame) => frames.push(frame)))
      const release = Promise.withResolvers()
      await p.route('**/assets/SshTerminal-*.js', async (route) => {
        await release.promise
        await route.abort()
      })
      try {
        await Promise.all([p.waitForRequest('**/assets/SshTerminal-*.js'), button(p, 'SSH 终端').click()])
        await tick(p)
        // CHECK auto-toast-priority
        assert.equal(await toast.innerText(), '账户额度加载失败，请刷新页面后重试。')
        assert.equal(await p.evaluate(() => advanceToast()), 1)
        await toast.filter({ hasText: '正在打开 SSH 终端' }).waitFor()
      } finally {
        release.resolve()
      }
      await toast.filter({ hasText: '终端加载失败' }).waitFor()
      // CHECK auto-toast-expire
      assert.deepEqual(await p.evaluate(() => [chosenDelays, advanceToast()]), [[2400, 2400, 2400], 1])
      await gone(toast)
      assert.deepEqual([frames, commandWrites], [[], []])
    },
    { terminal: true },
    async ({ page: p }) => {
      await p.route('**/assets/ModelPermissionsDialog-*.js', (r) => r.abort())
      await p.route('**/assets/QuotaDetailsDialog-*.js', (r) => r.abort())
    },
  ))
