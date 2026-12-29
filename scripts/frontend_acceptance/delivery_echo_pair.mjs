// Observe the application's real H108 and E05, one H096 and (on lost
// responses) H068. No generic write route or fabricated receipt.
import assert from 'node:assert/strict'
import { button, narrow, fixture, pair, check } from './registry_fixture.mjs'
import {
  open,
  base,
  selected,
  epoch,
  turn,
  firstText,
  permit,
  message,
  matches,
  journal,
} from './delivery_fixture.mjs'
import { stage, until } from './interaction_pair.mjs'
const scenario = process.env.RC_TASK_SCENARIO
const lost = scenario === 'lost' || scenario === 'unknown'
const named = ['before', 'after', 'lost'].includes(scenario)
const other = '00000000-0000-4000-8000-000000000012'
const visibleText = 'Synthetic echo anchor.'
const allow = (req) => req.method() === 'PATCH' && permit(req)
async function run(page, _changes, activate, requireSerial = false) {
  const frames = []
  page.on('websocket', (ws) => {
    let subscription
    ws.on('framesent', ({ payload }) => {
      const packet = JSON.parse(payload)
      if (packet.type === 'transcript.subscribe') subscription = packet.subscription
    })
    ws.on('framereceived', ({ payload }) => {
      const packet = JSON.parse(payload)
      if (packet.type === 'transcript.live' && subscription && packet.subscription === subscription)
        frames.push(packet)
    })
  })
  const initial = page.waitForResponse((r) => r.ok() && r.url().endsWith('/transcript?archived=false'))
  const ctx = await open(page, activate, requireSerial)
  const { writes, input, control, send, session } = ctx
  const transcript = await initial
  const history = await transcript.json()
  await page.locator('.chat .transcript').getByText(visibleText, { exact: true }).waitFor()
  const scoped = (x) =>
    x.targetId === control.targetId && x.epoch === epoch && x.threadId === control.thread.id
  assert.ok(
    transcript.url() === selected + '/transcript?archived=false' &&
      transcript.request().headers()['x-rc-device'] === session.deviceId &&
      scoped(history) &&
      history.turns.some(
        (t) => t.id === turn && t.items.at(-1)?.id === 'anchor' && t.items.at(-1).text === visibleText,
      ),
  )
  await until(() => frames.some(scoped))
  const path = selected + '/messages'
  const dispatch = Promise.withResolvers(),
    start = Promise.withResolvers(),
    deliver = Promise.withResolvers(),
    list = Promise.withResolvers(),
    receipt = Promise.withResolvers()
  let sent = false
  await page.route(
    (u) => u.href.startsWith(base + '/operations?') || u.href.startsWith(base + '/operations/'),
    async (route) => {
      // Keep the independent list poll behind the exact operation query.
      // A fast H067 could otherwise legitimately settle this receipt first.
      if (sent && route.request().method() === 'GET')
        await (
          route
            .request()
            .url()
            .startsWith(base + '/operations?')
            ? list
            : receipt
        ).promise
      await route.fallback()
    },
  )
  await page.route(
    path,
    async (route) => {
      const req = route.request()
      if (sent || req.method() !== 'POST' || !permit(req) || !message(req.postDataJSON(), firstText, turn))
        return route.abort()
      sent = true
      await start.promise
      const response = await route.fetch({ maxRetries: 0, maxRedirects: 0 })
      dispatch.resolve(response.ok() && matches(await response.json(), req.postDataJSON().operationId))
      await deliver.promise
      if (lost) return route.abort('failed')
      await route.fulfill({ response })
    },
    { times: 1 },
  )
  const all = page.locator('.chat .message.user')
  const native = (id) => all.and(page.locator('[data-message-key*="' + id + '"]'))
  const first = native('synthetic-echo0')
  const correct = native('synthetic-correct0')
  const unknown = button(page, '发送结果待核对')
  const sending = all.locator('.message-delivery[data-state="submitting"]')
  const anchor = page.locator('.message.agent[data-message-key*="anchor"]')
  const echo = (key, id) =>
    frames.some(
      (f) =>
        scoped(f) &&
        f.turns.some(
          (t) =>
            t.id === turn &&
            t.items.some(
              (i) =>
                i.id === key &&
                i.type === 'userMessage' &&
                (i.text ?? i.delta) === firstText &&
                (i.clientId ?? null) === id,
            ),
        ),
    )
  const tick = () =>
    page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
  const outcome = lost
    ? page.waitForEvent('requestfailed', (r) => r.url() === path)
    : page.waitForResponse(path)
  try {
    await input.fill(firstText)
    await activate(send)
    await sending.waitFor()
    await until(() => sent && writes.length === 1)
    const id = writes[0].operationId
    const original = await all.elementHandle()
    const same = async (node) => node.evaluate((el, old) => el === old, original)
    const alone = async () =>
      (await all.count()) === 1 && (await all.locator('.bubble').innerText()) === firstText
    assert.ok(sent && (await alone()) && (await journal(page, id)))
    start.resolve()
    assert.ok(await dispatch.promise)
    const finish = async () => {
      deliver.resolve()
      const result = await outcome
      if (lost) {
        await unknown.waitFor()
        assert.ok(result.failure() && (await journal(page, id)))
      } else {
        assert.ok(result.ok() && matches(await result.json(), id))
        await until(async () => !(await journal(page, id)))
        await sending.waitFor({ state: 'detached' })
      }
    }
    if (lost || scenario === 'after') await finish()
    await stage('echo')
    await first.waitFor()
    await until(() => echo('synthetic-echo0', named ? id : scenario === 'other' ? other : null))
    if (scenario === 'many') {
      await native('synthetic-echo1').waitFor()
      await until(() => echo('synthetic-echo1', null))
    }
    await tick()
    assert.ok((await anchor.isVisible()) && writes.length === 1)
    if (named) {
      const pending = scenario !== 'after'
      check(
        scenario === 'before' ? 'W17-102' : lost ? 'W17-104' : 'W17-103',
        (await same(first)) &&
          (await alone()) &&
          (await journal(page, id)) === pending &&
          !(await all.locator('.message-delivery').count()),
        (scenario === 'before'
          ? '浏览器收到发送回执前'
          : lost
            ? '仅丢失真实已确认回包后，后台核对仍在等待'
            : '浏览器先接收发送回执后') +
          '，WSS 原生用户消息按原操作号精确归并，沿用同一 DOM 节点，核对日志独立',
      )
    } else if (scenario === 'text') {
      check(
        'W17-090',
        (await same(first)) && (await alone()) && (await sending.isVisible()) && (await journal(page, id)),
        '同轮尾锚之后只有一条同文纯文字，原生无客户标识。暂时显示在预览位置且仍为发送中',
      )
    } else {
      const count = scenario === 'many' ? 3 : 2
      const preview = all.filter({ has: page.locator('.message-delivery') })
      check(
        scenario === 'many' ? 'W17-091' : scenario === 'other' ? 'W17-095' : 'W17-098',
        (await all.count()) === count &&
          (await same(preview)) &&
          !(await preview.getAttribute('data-message-key')) &&
          (await journal(page, id)) &&
          (lost ? await unknown.isVisible() : await sending.isVisible()),
        (scenario === 'many'
          ? '两条原生同文都无标识'
          : scenario === 'other'
            ? '原生同文带另一个客户端标识'
            : '已丢真实已确认回包，未决时收到无标识原生同文') + '，原预览仍独立且核对号存在',
      )
    }
    if (!lost && scenario !== 'after') await finish()
    if (scenario === 'text') {
      assert.ok((await same(first)) && (await alone()))
      await stage('correct')
      await correct.waitFor()
      await until(() => echo('synthetic-correct0', id))
      await tick()
      check(
        'W17-105',
        (await same(correct)) &&
          !(await same(first)) &&
          (await all.count()) === 2 &&
          (await first.locator('.bubble').innerText()) === firstText &&
          (await correct.locator('.bubble').innerText()) === firstText,
        '迟到原生精确标识取回同一预览节点，先前的同文消息独立保留',
      )
    }
    if (lost) {
      const query = page.waitForResponse(base + '/operations/' + id)
      receipt.resolve()
      const real = await query
      assert.ok(real.ok() && matches(await real.json(), id))
      await until(async () => !(await journal(page, id)))
    }
    assert.equal(writes.length, 1)
  } finally {
    list.resolve()
    start.resolve()
    deliver.resolve()
    receipt.resolve()
  }
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, allow))
export { run, allow as authorize }
