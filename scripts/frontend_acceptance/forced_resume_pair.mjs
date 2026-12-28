// Only fixture SSH doubles and synthetic native replies. The target identities are
// ephemeral fixtures. Observe authorized reads before the app opens WSS.
import {
  auth,
  mode,
  origin,
  login,
  password,
  secret,
  field,
  fillNew,
  syntheticSSH,
  pair,
  fixture,
  check,
} from './registry_fixture.mjs'
const identity = auth + 'session'
const update = auth + 'password'
function observe(known) {
  const state = (window.resumeFixture = { targets: 0, streams: 0, rows: false })
  const send = window.fetch
  window.fetch = async function (path, options) {
    if (path === '/api/v2/targets') state.targets++
    const reply = await send.call(window, path, options)
    if (path !== '/api/v2/auth/session' || !reply.ok || state.tried) return reply
    const user = await reply.clone().json()
    if (!user.authenticated || user.mustChangePassword || !user.deviceId) return reply
    state.tried = true
    const until = performance.now() + 7000
    do {
      const res = await send.call(window, '/api/v2/targets', {
        credentials: 'same-origin',
        headers: { 'X-RC-Device': user.deviceId },
      })
      if (!res.ok) break
      const { items } = await res.json()
      const matches = (name, expected) =>
        items.some((t) => t.id === known[name].id && t.label === name && t.connectionState === expected)
      if (
        items.length === 3 &&
        matches('available', 'online') &&
        matches('unavailable', 'failed') &&
        matches('manual', 'offline')
      ) {
        const status = async (name) => {
          const response = await send.call(
            window,
            '/api/v2/targets/' + encodeURIComponent(known[name].id) + '/status',
            {
              credentials: 'same-origin',
              headers: { 'X-RC-Device': user.deviceId },
            },
          )
          return response.ok ? response.json() : {}
        }
        const ok = await status('available')
        const manual = await status('manual')
        state.rows =
          ok.state === 'online' &&
          !!ok.connectionEpoch &&
          ok.connectionEpoch !== known.available.generation &&
          manual.state === 'offline' &&
          manual.manuallyDisconnected === true
        break
      }
      await new Promise((resolve) => setTimeout(resolve, 200))
    } while (performance.now() < until)
    state.beforeStream = !state.streams
    return reply
  }
  window.WebSocket = new Proxy(window.WebSocket, {
    construct(WS, args) {
      if (args[0] !== 'wss://' + location.host + '/api/v2/events') throw new Error('Unexpected WebSocket')
      state.streams++
      const socket = new WS(...args)
      state.bound =
        !!history.state?.rcDevice &&
        args[1]?.[0] === 'codex-rc-v2' &&
        args[1]?.[1] === 'device.' + history.state.rcDevice
      socket.addEventListener('message', (e) => {
        const msg = JSON.parse(e.data)
        if (msg.type === 'targets.changed' && msg.schemaVersion === 2) state.snapshot = true
      })
      return socket
    },
  })
}
await pair(() =>
  fixture(false, async (page, writes, activate) => {
    await page.addInitScript(observe, syntheticSSH)
    await page.goto(origin)
    const before = await login(page, 'resume-fixture', password, activate)
    const form = page.locator('.password-change-form')
    check(
      'W06-175.restricted',
      before.mustChangePassword &&
        (await form.isVisible()) &&
        !(await page.locator('.workspace').count()) &&
        (await page.evaluate(() => !window.resumeFixture.streams && !window.resumeFixture.targets)) &&
        writes.join() === auth + 'login',
      (mode === 'rust'
        ? '仅在专测临时实例已停止时收紧该普通测试账号的强制改密标记，无 H014 实现'
        : '在临时服务由管理员使用 H014 签发临时密码') +
        '，此前已核验三个合成目标，强制改密前没有工作台目录或事件流',
    )
    await field(form, '当前密码').fill(password)
    await fillNew(form, secret())
    const [changed, verified] = await Promise.all([
      page.waitForResponse(update),
      page.waitForResponse(identity),
      field(form, '确认新密码').press('Enter'),
    ])
    const user = await verified.json()
    await page.locator('.workspace').waitFor({ timeout: 15000 })
    await page.waitForFunction(() => window.resumeFixture.snapshot)
    const state = await page.evaluate(() => window.resumeFixture)
    check(
      'W06-175',
      changed.ok() &&
        verified.ok() &&
        user.authenticated &&
        !user.mustChangePassword &&
        before.user.id === user.user.id &&
        before.deviceId !== user.deviceId &&
        state.rows &&
        state.beforeStream &&
        state.bound &&
        state.snapshot &&
        writes.join() === [auth + 'login', update].join(),
      '真实 H022、H027 重建本次成员登录，事件握手前的授权目录和状态可见原目标按新代次在线、一个合成原生握手失败、一个手动断开保持离线，新设备收到真实快照，无浏览器连接写入',
    )
  }),
)
