import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'
import {
  api,
  origin,
  mode,
  narrow,
  login,
  pair,
  password,
  fixture,
  button,
  check,
  secret,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
import { background, notice, worker, barkDevice, device } from './notice_mute_pair.mjs'

const lookup = api + 'notifications/open/'
async function until(test) {
  const end = performance.now() + 10000
  while (!test()) {
    assert.ok(performance.now() < end)
    await wait(30)
  }
}
function audit() {
  // Delay a completed response, without substituting its content. Preserve the
  // actual AbortSignal so a new notice can cancel the current lookup.
  const active = (window.links = { hold: location.search === '?dual', seen: [], identity: false })
  if (!navigator.serviceWorker)
    Object.defineProperty(navigator, 'serviceWorker', { value: new EventTarget() })
  const send = window.fetch
  window.fetch = async (input, init) => {
    const path = new URL(input, location.href).pathname
    if (path === '/api/v2/auth/session') {
      const answer = await send(input, init)
      active.identity = answer.ok
      active.hidden = !location.hash
      return answer
    }
    if (!path.startsWith('/api/v2/notifications/open/')) return send(input, init)
    const event = { identity: active.identity, clean: !location.hash }
    active.seen.push(event)
    const answer = await send(input, init)
    event.status = answer.status
    if (active.hold) {
      active.hold = false
      await answer.clone().arrayBuffer()
      await new Promise((resolve) => {
        window.releaseNotice = resolve
      })
      event.cancelled = init.signal.aborted
    }
    return answer
  }
}
const dispatch = (page, event) =>
  page.evaluate((data) => navigator.serviceWorker.dispatchEvent(new MessageEvent('message', { data })), event)
const fire = (page, ticket) => dispatch(page, { type: 'rc-open-notice', ticket })
async function click(ticket, clients) {
  let closed = 0
  const invoke = worker({ clients })
  await invoke('notificationclick', { notification: { close: () => closed++, data: { ticket } } })
  assert.equal(closed, 1)
}
async function main() {
  const readers = [readerAccess(), readerAccess()]
  const channel = barkDevice({ permit: (req) => readers.some((reader) => reader.permit(req)) })
  await fixture(
    narrow,
    async (page, writes, activate) => {
      await page.addInitScript(audit)
      const requests = [],
        scopes = []
      page.on('request', (req) => {
        const path = new URL(req.url()).pathname
        if (path.startsWith('/api/v2/targets/'))
          requests.push({
            path,
            method: req.method(),
            hasQuery: ['q', 'search'].some((k) => new URL(req.url()).searchParams.get(k)),
          })
      })
      page.on('websocket', (socket) =>
        socket.on('framesent', ({ payload }) => {
          const msg = JSON.parse(payload)
          if (msg.type === 'transcript.subscribe') scopes.push(msg.scope)
        }),
      )
      await page.goto(origin + '/?links')
      const targets = page.waitForResponse(api + 'targets')
      const { deviceId } = await login(page, 'admin', password, activate)
      const list = (await (await targets).json()).items
      const ids = ['alpha', 'beta'].map((label) => list.find((row) => row.label === label)?.id)
      const row = (label) =>
        page.locator('.thread-entry').filter({ has: page.getByText(label + ' current', { exact: true }) })
      const thread = await row('alpha').getAttribute('data-thread-id')
      assert.ok(
        ids[0] &&
          ids[1] &&
          ids[0] !== ids[1] &&
          thread &&
          thread === (await row('beta').getAttribute('data-thread-id')),
      )
      ids.forEach((id, i) => readers[i].select(api + 'targets/' + encodeURIComponent(id), thread))
      const selected = async (i) => {
        const state = await page.evaluate(() => history.state?.codexRcOpenSession)
        return state?.target === ids[i] && state.threadId === thread && !!state.epoch && !state.archived
      }
      const show = async (i) => {
        await page
          .locator('.chat .transcript')
          .getByText((i ? 'beta' : 'alpha') + ' paired message', { exact: true })
          .waitFor()
        assert.ok(await selected(i))
      }
      const received = async (ticket, status = 200, who = deviceId, on = page) => {
        const response = await on.waitForResponse((r) => r.url() === lookup + ticket)
        const req = response.request()
        assert.ok(
          response.status() === status &&
            req.method() === 'GET' &&
            (await req.headerValue('x-rc-device')) === who &&
            !(await req.headerValue('x-rc-notification-check')),
        )
        if (status === 200) return response.json()
      }
      const link = async (ticket, name = 'links') => {
        await page.evaluate(
          ({ ticket, name }) => {
            history.replaceState(history.state, '', '/?' + name)
            location.hash = 'notice=' + ticket
          },
          { ticket, name },
        )
      }
      const bounce = async (ticket, expected) => {
        const [dest] = await Promise.all([received(ticket), fire(page, ticket)])
        assert.ok(dest.target === ids[expected] && dest.thread === thread)
        await show(expected)
      }
      if (mode === 'python') await device(page, activate, channel.arm)
      await activate(row('alpha').locator('.thread-row'))
      await show(0)
      const draft = page.locator('.composer textarea')
      await draft.fill('合成暂存')
      const expired = secret()
      if (mode === 'rust') {
        await Promise.all([received(expired, 422), link(expired)])
        check(
          'W24-446.blocked',
          !new URL(page.url()).hash &&
            (await page
              .locator('.chat .transcript')
              .getByText('alpha paired message', { exact: true })
              .isVisible()) &&
            scopes.at(-1)?.target === ids[0] &&
            (await draft.inputValue()) === '合成暂存' &&
            !requests.some((r) => r.path.includes(ids[1]) && r.path.endsWith('/transcript')),
          'Rust H040 对格式正确的合成票据返回 422，设备标头正确且无 display，片段清除，原会话及草稿保留，不打开另一个同名会话',
        )
        return
      }
      await background(page, true)
      const first = await notice('issue'),
        second = await notice('issue')
      await background(page, false)
      assert.ok(first !== second)
      await until(() => scopes.at(-1)?.target === ids[0])
      if (narrow) {
        await activate(button(page, '返回会话列表'))
        await activate(button(page, '展开导航侧栏'))
        await page.locator('.rail-drawer').waitFor()
        await until(() => !scopes.at(-1))
        const before = requests.length
        await bounce(first, 0)
        await until(() => scopes.at(-1)?.target === ids[0])
        const shade = page.locator('.rail-scrim')
        check(
          'W24-763',
          (await shade.isVisible()) &&
            (await page.locator('.rail-drawer').count()) === 1 &&
            !(await page.locator('.rail-drawer').isVisible()) &&
            (await page.locator('.chat').evaluate((el) => el.inert)) &&
            scopes.at(-1)?.threadId === thread &&
            !requests.slice(before).some((r) => r.path.endsWith('/transcript')),
          '窄屏打开列表抽屉，点击票据返回同会话，恢复非空订阅，未重新读取历史。抽屉隐藏但遮罩可见，聊天继续 inert',
        )
        return
      }
      await page.evaluate(() => (window.links.hold = true))
      const prior = received(second)
      await fire(page, second)
      const dest = await prior
      await page.waitForFunction(() => !!window.releaseNotice)
      await Promise.all([received(expired, 404), fire(page, expired)])
      await page.evaluate(() => window.releaseNotice())
      await page.waitForFunction(() => window.links.seen[0].cancelled)
      check(
        'W24-447',
        dest.target === ids[1] &&
          dest.thread === thread &&
          (await selected(0)) &&
          (await draft.inputValue()) === '合成暂存' &&
          !requests.some((r) => r.path.includes(ids[1]) && r.path.endsWith('/transcript')),
        '暂缓真实 H040 成功回包，新票据真实返回 404。旧请求信号已取消，迟到结果不定位，不加载另一会话，原草稿保留',
      )
      const panel = page.getByRole('dialog', { name: '系统设置', exact: true })
      await activate(button(page, '系统设置'))
      const width = panel.getByLabel('正文宽度百分比')
      await width.fill('91')
      await width.blur()
      await bounce(second, 1)
      assert.ok(
        (await panel.isVisible()) &&
          (await width.inputValue()) === '91' &&
          (await page.locator('.chat').evaluate((el) => el.inert)),
      )
      await activate(button(panel, '关闭设置'))
      await panel.waitFor({ state: 'detached' })
      check(
        'W24-765',
        (await selected(1)) &&
          !(await page.locator('.chat').evaluate((el) => el.inert)) &&
          !writes.includes(api + 'appearance'),
        '设置下切换到另一目标同号会话，保留未提交正文宽度，聊天锁定，手动关闭后解除，未写设置',
      )
      const box = page.locator('input[aria-label="搜索会话"]')
      if (!(await box.isVisible())) await activate(button(page, '搜索会话'))
      await box.fill('beta')
      await page.waitForResponse(
        (r) =>
          r.url().startsWith(api + 'targets/') &&
          new URL(r.url()).pathname.endsWith('/threads') &&
          r.url().includes('beta'),
      )
      const previous = await page.locator('.workspace').elementHandle()
      const mark = requests.length
      const initial = await page.evaluate(() => window.links.seen.length)
      await dispatch(page, { type: 'open', ticket: first, target: ids[0], thread })
      let focus = 0,
        posted
      const reply = received(first)
      await click(first, {
        matchAll: async (opts) => {
          assert.ok(opts.type === 'window' && opts.includeUncontrolled)
          return [
            {
              url: page.url(),
              frameType: 'top-level',
              focus: async () => focus++,
              postMessage: (message) => (posted = dispatch(page, message)),
            },
          ]
        },
        openWindow: async () => assert.fail('existing page'),
      })
      await posted
      const resolved = await reply
      await show(0)
      await until(() => scopes.at(-1)?.target === ids[0])
      await until(() =>
        requests
          .slice(mark)
          .some((r) => r.path.includes(ids[0]) && r.path.endsWith('/threads') && !r.hasQuery),
      )
      const after = requests.slice(mark)
      const live = after.filter((r) => r.path.endsWith('/active-threads'))
      const seen = await page.evaluate(() => window.links.seen.length)
      check(
        'W24-437',
        focus === 1 &&
          seen === initial + 1 &&
          (await previous.evaluate((el) => el.isConnected)) &&
          page.context().pages().length === 1,
        '构建内 sw.js 收到模拟通知点击，复用当前文档，仅处理匹配的服务工作线程消息，忽略携带裸会话号的其他类型',
      )
      check(
        'W24-446',
        resolved.target === ids[0] && resolved.thread === thread,
        'H040 带本机设备身份，不带 display。服务返回未勿扰、已授权且已加载的目标和原始会话号，另核对 404 及不同设备',
      )
      check(
        'W24-458',
        (await box.inputValue()) === '' &&
          (await selected(0)) &&
          after.some((r) => r.path.includes(ids[0]) && r.path.endsWith('/threads') && !r.hasQuery),
        '同号跨目标跳转，清空目录检索，按新目标读取无检索目录，替换页面历史定位',
      )
      check(
        'W24-459',
        live[0]?.path.includes(ids[0]) && live.some((r) => r.path.includes(ids[1])),
        '原目标为 beta，优先请求通知 alpha 目标的 H052，随后核对另一台已授权设备',
      )
      const scope = scopes.at(-1)
      check(
        'W24-460',
        scope.target === ids[0] &&
          scope.threadId === thread &&
          (await page.evaluate((epoch) => history.state.codexRcOpenSession?.epoch === epoch, scope.epoch)) &&
          after.some((r) => r.path.includes(ids[0]) && r.path.endsWith('/transcript')),
        '已加载行按目标、代次及原始会话号选择。订阅和历史定位一致，读取目标正文',
      )
      await Promise.all([received(second), link(second, 'present')])
      await show(1)
      check(
        'W24-440',
        new URL(page.url()).search === '?present' &&
          !new URL(page.url()).hash &&
          (await page.evaluate(() => window.links.seen.at(-1).clean)),
        '当前文档片段变更后清票据保留查询串，以本机身份回读并定位',
      )
      // These branches start in new documents. Give every launch its own
      // WindowClient and keep previous documents alive for the whole test.
      const context = page.context()
      let pageErrors = 0
      const launch = async () => {
        page = await context.newPage()
        page.on('pageerror', () => pageErrors++)
        await page.addInitScript(audit)
      }
      let fresh
      await click(first, { matchAll: async () => [], openWindow: async (url) => (fresh = new URL(url)) })
      assert.ok(fresh.origin === origin && fresh.pathname === '/' && fresh.hash === '#notice=' + first)
      await launch()
      const issued = received(first)
      fresh.search = '?launch'
      await page.goto(fresh.href)
      await issued
      await show(0)
      check(
        'W24-438',
        await page.evaluate(
          () =>
            location.search === '?launch' &&
            !location.hash &&
            window.links.hidden &&
            window.links.seen[0].identity &&
            window.links.seen[0].clean,
        ),
        '构建内 sw.js 无可复用窗口时生成根链接，以附加查询串在同源新标签打开。身份就绪前移除票据，保留查询串，随后 H040 通过',
      )
      await launch()
      const queued = received(second)
      await page.goto(origin + '/?dual#' + new URLSearchParams({ target: ids[0], thread, notice: second }))
      await queued
      await page.waitForFunction(() => !!window.releaseNotice)
      await show(0)
      assert.ok(!new URL(page.url()).hash)
      await page.evaluate(() => window.releaseNotice())
      await show(1)
      check(
        'W24-766',
        new URL(page.url()).search === '?dual' &&
          (await page.evaluate(() => window.links.seen[0].clean && !window.links.seen[0].cancelled)),
        '首屏双定位，清片段保留查询。仅延迟 H040 成功回包，先显示旧目标正文，随后转至另一同号会话',
      )
      // End with the foreign device. Closing its last tab can wake the first
      // window and start a foreground refresh, independent of a launch URL.
      await fixture(false, async (other, _, activateOther) => {
        await other.goto(origin)
        const fresh = await login(other, 'admin', password, activateOther)
        const foreign = received(first, 404, fresh.deviceId, other)
        await other.goto(origin + '/#notice=' + first)
        await foreign
        await other.locator('.thread-entry').first().waitFor()
        check(
          'W24-439',
          fresh.deviceId !== deviceId &&
            !new URL(other.url()).hash &&
            !(await other.evaluate(() => history.state?.codexRcOpenSession)),
          '截获的合成 Bark 票据仅发往同源页面，同用户另一设备 H040 返回 404，片段清除，没有获得会话定位',
        )
      })
      assert.equal(pageErrors, 0)
    },
    channel.permit,
  )
}
await pair(main)
