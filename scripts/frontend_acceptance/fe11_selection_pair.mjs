// Both clients see the same two native IDs. The current selection belongs to each browser.
import assert from 'node:assert/strict'
import { api, button, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'
import { until } from './interaction_pair.mjs'
import { readerAccess } from './reader_fixture.mjs'
import { heldResponse } from './held_response.mjs'
const labels = ['alpha', 'beta']
const exact = (root, text) => root.getByText(text, { exact: true })
const paint = (entry) =>
  entry.evaluate((el) => {
    const { backgroundColor, boxShadow } = getComputedStyle(el)
    return { backgroundColor, boxShadow, pinned: el.classList.contains('pinned') }
  })
async function device(mobile, visit) {
  const readers = [readerAccess(), readerAccess()]
  const sessions = []
  function permit(req) {
    if (readers.some((r) => r.permit(req))) return true
    const pinned = sessions[0]
    if (!pinned || req.method() !== 'PATCH' || req.url() !== pinned.base + '/preferences') return false
    const { data, revision, scope, connectionEpoch } = req.postDataJSON()
    return (
      !!scope &&
      !!connectionEpoch &&
      Number.isSafeInteger(revision) &&
      Object.keys(data).sort().join() === 'manualOrder,pins,seen' &&
      !data.manualOrder.length &&
      data.pins.length === 1 &&
      data.pins[0] === pinned.threadId &&
      Object.keys(data.seen).length === 1 &&
      !!data.seen[pinned.threadId]
    )
  }
  await fixture(
    mobile,
    async (page, writes, activate) => {
      const subscriptions = []
      const frames = []
      page.on('websocket', (socket) =>
        socket.on('framesent', ({ payload }) => {
          const body = JSON.parse(payload)
          if (body.type === 'transcript.subscribe') {
            frames.push(body)
            if (body.scope !== null) subscriptions.push(body)
          }
        }),
      )
      const first = heldResponse(page.waitForResponse(api + 'targets'))
      await page.goto(origin)
      const { user, deviceId } = await login(page, 'admin', password, activate)
      const targets = (await (await first()).json()).items
      assert.equal(targets.length, 2)
      for (const [i, label] of labels.entries()) {
        const target = targets.find((t) => t.label === label).id
        const title = label + ' current'
        const entry = page.locator('.thread-entry').filter({ has: exact(page, title) })
        const threadId = await entry.getAttribute('data-thread-id')
        const base = api + 'targets/' + encodeURIComponent(target)
        const path = readers[i].select(base, threadId)
        sessions.push({
          entry,
          title,
          target,
          threadId,
          base,
          path,
          control: entry.locator('.thread-row'),
          answer: label + ' paired message',
        })
      }
      assert.ok(sessions[0].threadId && sessions[0].threadId === sessions[1].threadId)
      assert.notEqual(sessions[0].target, sessions[1].target)
      await sessions[0].entry.getByTitle('已置顶').waitFor()
      if (!mobile) await page.mouse.move(0, 0)
      const baseline = await Promise.all(sessions.map((s) => paint(s.entry)))
      assert.deepEqual(
        baseline.map((v) => v.pinned),
        [true, false],
      )
      assert.notEqual(baseline[0].backgroundColor, baseline[1].backgroundColor)
      const selected = page.locator('.thread-row[aria-current=true]')
      assert.equal(await selected.count(), 0)
      const events = (s) => subscriptions.filter((f) => f.scope.target === s.target)
      async function only(i) {
        const current = sessions[i],
          peer = sessions[1 - i]
        await current.entry.waitFor()
        const style = await paint(current.entry)
        assert.equal(style.pinned, baseline[i].pinned)
        assert.match(style.boxShadow, /inset/)
        assert.notEqual(style.backgroundColor, baseline[i].backgroundColor)
        assert.deepEqual(await paint(peer.entry), baseline[1 - i])
        assert.equal(await selected.count(), 1)
        assert.equal(await peer.control.getAttribute('aria-current'), null)
        assert.equal(await current.control.getAttribute('aria-current'), 'true')
        assert.equal(await page.locator('.thread-entry.selected').count(), 1)
        assert.ok(await current.entry.evaluate((el) => el.classList.contains('selected')))
        if (!mobile) {
          const chat = page.locator('.chat')
          assert.ok(await chat.getByRole('heading', { name: current.title, exact: true }).isVisible())
          assert.ok(await exact(chat, current.answer).isVisible())
          assert.equal(await exact(chat, peer.answer).count(), 0)
        } else assert.equal(await page.locator('.workspace.mobile-chat').count(), 0)
        return style
      }
      async function open(i, reload = false) {
        const current = sessions[i]
        const seen = events(current).length
        const before = subscriptions.length
        const frameBefore = frames.length
        const [reply] = await Promise.all([
          page.waitForResponse((r) => r.url().startsWith(current.path + '/transcript?') && r.ok()),
          reload ? page.reload() : activate(current.control),
        ])
        const data = await reply.json()
        assert.ok(!reply.headers()['x-rc-stub'] && reply.request().method() === 'GET')
        assert.equal(reply.request().headers()['x-rc-device'], deviceId)
        assert.equal(data.targetId, current.target)
        assert.equal(data.threadId, current.threadId)
        assert.ok(data.epoch)
        if (current.epoch) assert.equal(data.epoch, current.epoch)
        else current.epoch = data.epoch
        const chat = page.locator('.chat')
        await chat.getByRole('heading', { name: current.title, exact: true }).waitFor()
        await exact(chat, current.answer).waitFor()
        assert.equal(await exact(chat, sessions[1 - i].answer).count(), 0)
        // A restored HTTP snapshot can arrive before the new WebSocket handshake.
        await until(() => events(current).length > seen)
        const latest = subscriptions.at(-1)
        assert.equal(events(current).length, seen + 1)
        assert.equal(subscriptions.length, before + 1)
        assert.equal(latest.scope.target, current.target)
        assert.equal(latest.scope.threadId, current.threadId)
        assert.equal(latest.scope.epoch, current.epoch)
        if (mobile) {
          await activate(button(page, '返回会话列表'))
          await until(() => frames.at(-1)?.scope === null)
          assert.equal(frames.at(-1).subscription, latest.subscription + 1)
          assert.equal(!!frames.at(-1).activity, false)
        } else await page.mouse.move(0, 0)
        assert.deepEqual(
          frames.slice(frameBefore).map((f) => (f.scope === null ? 'leave' : 'join')),
          mobile ? ['join', 'leave'] : ['join'],
        )
        return only(i)
      }
      await visit({ deviceId, username: user.username, only, open, sessions, subscriptions })
      assert.ok(
        writes.every(
          (u) =>
            u === api + 'auth/login' ||
            sessions.some((s) => u === s.base + '/preferences' || u.startsWith(s.path + '/reading?')),
        ),
      )
    },
    permit,
  )
}

await pair(() =>
  device(false, async (a) => {
    const pin = await a.open(0)
    check(
      'W08-131.desktop',
      pin.pinned && a.subscriptions.length === 1,
      '设备一打开置顶行，真实消息、订阅、唯一当前高亮和原生作用域一致。',
    )
    await device(narrow, async (b) => {
      assert.equal(a.username, b.username)
      assert.ok(a.deviceId && b.deviceId && a.deviceId !== b.deviceId)
      assert.deepEqual(
        a.sessions.map((s) => [s.target, s.threadId]),
        b.sessions.map((s) => [s.target, s.threadId]),
      )
      const plain = await b.open(1)
      assert.deepEqual(await a.only(0), pin)
      check(
        narrow ? 'W08-132.dual' : 'W08-130.dual',
        !plain.pinned && a.subscriptions.length === 1,
        '同账号另一设备打开同号普通会话，原设备保持置顶会话、消息和唯一订阅。',
      )
      const aPlain = await a.open(1)
      assert.deepEqual(await b.only(1), plain)
      const bPin = await b.open(0)
      assert.deepEqual(await a.only(1), aPlain)
      check(
        narrow ? 'W08-133.dual' : 'W08-131.dual',
        bPin.pinned &&
          a.sessions.every((s, i) => s.epoch === b.sessions[i].epoch) &&
          a.subscriptions.length === 2 &&
          b.subscriptions.length === 2,
        '两端分别切换后保持不同选择，两个目标的原生编号相同，代次、主题底色与当前标记分别核验。',
      )
      assert.deepEqual(await a.open(1, true), aPlain)
      assert.deepEqual(await b.only(0), bPin)
    })
    const restored = await a.only(1)
    check(
      'W08-130.reloaded',
      !restored.pinned && a.subscriptions.length === 3,
      '设备一刷新后恢复自己的普通会话与订阅，另一设备关闭后仍保持原选择。',
    )
  }),
)
