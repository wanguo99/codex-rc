// The two real submissions are released only once both devices finish preflight.
import { mode, narrow, button, fixture, pair, check } from './registry_fixture.mjs'
import {
  firstText,
  peerText,
  selected,
  permit,
  open,
  journal,
  matches,
  message,
} from './delivery_fixture.mjs'

const python = mode === 'python'
async function overlap(primary, peer) {
  const url = selected + '/messages'
  const gate = Promise.withResolvers()
  const devices = [primary, peer]
  const texts = [firstText, peerText]
  let ready = 0
  for (const [i, ctx] of devices.entries()) {
    await ctx.input.fill(texts[i])
    await ctx.page.route(
      url,
      async (route) => {
        const req = route.request()
        if (!permit(req)) return route.abort()
        ctx.recorded = await journal(ctx.page, req.postDataJSON().operationId)
        if (++ready === 2) gate.resolve()
        await gate.promise
        await route.continue()
      },
      { times: 1 },
    )
  }
  const answers = devices.map((ctx) => ctx.page.waitForResponse(url))
  try {
    const responses = await Promise.all([...answers, ...devices.map((ctx) => ctx.activate(ctx.send))])
    return responses.slice(0, devices.length)
  } finally {
    gate.resolve()
  }
}
async function run(page, _writes, activate) {
  const primary = await open(page, activate)
  await fixture(
    !narrow,
    async (other, _, click) => {
      const peer = await open(other, click)
      check(
        'FE6-peer-device',
        primary.session.user.id === peer.session.user.id &&
          !!primary.session.deviceId &&
          !!peer.session.deviceId &&
          primary.session.deviceId !== peer.session.deviceId &&
          [primary, peer].every(
            (ctx) => ctx.control.thread.activeTurnId === null && !!ctx.control.inputVersion,
          ),
        '两个独立浏览器设备以同一 Web 账号打开同一目标和空闲会话',
      )
      const results = await overlap(primary, peer)
      const devices = [primary, peer]
      const bodies = await Promise.all(results.map((r) => r.json()))
      const valid = await Promise.all(
        results.map(async (r, i) => {
          const ctx = devices[i]
          const data = ctx.writes[0]
          return (
            ctx.recorded &&
            ctx.writes.length === 1 &&
            (await r.request().headerValue('x-rc-device')) === ctx.session.deviceId &&
            ctx.control.serialMessages === python &&
            message(data, [firstText, peerText][i], null)
          )
        }),
      )
      check(
        'W17-055',
        valid.every(Boolean) &&
          primary.writes[0].operationId !== peer.writes[0].operationId &&
          primary.writes[0].inputVersion !== peer.writes[0].inputVersion,
        python
          ? '两个独立设备都按输入版本声明跟随，操作号和输入版本不同'
          : 'Rust 未声明串行能力，两个独立请求均省略 followCurrent',
      )
      const accepted = devices.filter(
        (ctx, i) => results[i].ok() && matches(bodies[i], ctx.writes[0].operationId),
      )
      const rejected = devices.findIndex((ctx) => !accepted.includes(ctx))
      if (python) {
        check(
          'W17-062',
          accepted.length === 2 && rejected < 0,
          '两个设备并发提交均获原编号确认，合成通道只允许一次新建和一次同轮追加',
        )
      } else {
        check(
          'FE6-peer-unsupported',
          accepted.length === 1 && rejected >= 0,
          '未提供并发串行支持，两条空闲请求只有一条进入确认态',
        )
        const failed = devices[rejected]
        const answer = results[rejected]
        const body = bodies[rejected]
        const refused =
          answer.status() === 409 && body.code === 'STALE_SCOPE' && body.phase === 'before_dispatch'
        await button(failed.page, '发送失败').waitFor()
        check(
          refused ? 'W17-076' : 'W17-075',
          (refused || (answer.ok() && matches(body, failed.writes[0].operationId, 'message', 'rejected'))) &&
            (await failed.page
              .locator('.message.user')
              .filter({ hasText: failed.writes[0].text })
              .count()) === 1,
          'Rust 只允许一条输入，另一设备保留原文失败气泡，不自动改投新轮次',
        )
      }
      for (const ctx of devices) {
        await ctx.stop.waitFor()
        for (const sender of accepted)
          await ctx.page
            .locator('.message.user[data-message-key]')
            .filter({ hasText: sender.writes[0].text })
            .waitFor()
      }
      check(
        'FE6-peer-readback',
        (await other.locator('.message.user[data-message-key]').count()) === accepted.length &&
          (await page.locator('.message.user[data-message-key]').count()) === accepted.length &&
          devices.every((ctx) => ctx.writes.length === 1 && !ctx.receipts.length),
        '两端均只读回已确认的原生消息，未重放，未发送额外操作',
      )
    },
    permit,
  )
  check(
    'FE6-peer-survivor',
    primary.writes.length === 1 && (await primary.stop.isVisible()),
    '关闭另一浏览器后仍可查看当前任务，没有再次写入',
  )
}
await pair(() => fixture(narrow, run, permit))
