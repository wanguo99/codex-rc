import assert from 'node:assert/strict'
import { button, check } from './registry_fixture.mjs'
import { attach, confirmed, manage, probe, signal, until } from './terminal_probe.mjs'

async function run(ctx) {
  if (!ctx.enabled) return
  const { panel, page, activate } = ctx
  const click = (k) => activate(button(panel, k))
  const paste = button(panel, '粘贴')
  let current = await attach(ctx)
  for (const [step, label] of [
    ['replace', '接入新实例 1'],
    ['ended', '新建终端 1'],
  ]) {
    const ended = step === 'ended'
    await until(() => current.status[0]?.rows?.length === 1)
    const initial = current.status[0].rows[0]
    assert.ok(initial.instance === current.actual && initial.state === 'idle')
    await manage(ctx, true)
    const n = ctx.streams.length
    await signal(step)
    await click('刷新终端状态')
    await button(panel, label).waitFor()
    await until(() => current.closed)
    const row = current.rows?.[0]
    const displaced =
      row &&
      row.slot === 1 &&
      row.confirmedAt > initial.confirmedAt &&
      (ended
        ? row.state === 'ended' && row.instance === initial.instance
        : row.state === 'idle' && row.instance !== initial.instance)
    check(
      ended ? 'W23-096' : 'W23-097',
      displaced &&
        current.sent.join() === 'open,inspect,close' &&
        !current.frames &&
        current.rows.length === 1 &&
        (await paste.isDisabled()) &&
        ctx.streams.length === n &&
        !(await button(panel, '接回终端').count()) &&
        (await confirmed(ctx)),
      '模拟外部' +
        (ended ? '结束原实例' : '同槽替换实例') +
        '。刷新收到服务的新确认，原通道关闭且停用输入，等待明确选择，没有自动接回',
    )
    await click(label)
    await until(() => ctx.streams.length === n + 1 && ctx.streams[n].status.length)
    current = ctx.streams[n]
    const valid =
      current.scope &&
      current.slot === 1 &&
      current.readySlot === 1 &&
      current.actual &&
      current.sent.join() === 'open' &&
      !current.frames &&
      (await paste.isEnabled()) &&
      (await confirmed(ctx))
    check(
      ended ? 'W23-118' : 'W23-119',
      valid &&
        (ended
          ? !current.instance && !current.resumed && current.actual !== row.instance
          : current.instance === row.instance && current.resumed && current.actual === row.instance),
      ended
        ? '明确新建后使用原槽号，省略已结束实例，服务分配新标识'
        : '明确接入后仅使用更新后的实例标识，服务按该实例确认接回',
    )
  }
  await page.evaluate(() => window.fixtureSocket.close())
  await button(panel, '接回终端').waitFor()
  await until(() => current.closed)
  await signal('unsupported')
  await click('接回终端')
  const temporary = button(panel, '新建临时终端')
  await temporary.waitFor()
  await until(() => ctx.streams[3]?.closed)
  const failed = ctx.streams[3]
  check(
    'W23-108',
    failed.scope &&
      failed.slot === 1 &&
      failed.instance === current.actual &&
      failed.error === 'unsupported' &&
      failed.received.join() === 'error' &&
      !failed.frames &&
      (await paste.isDisabled()) &&
      (await panel
        .locator('.notice')
        .filter({ hasText: '未找到 tmux，暂时无法接回。新建临时终端后，断网会断开连接。' })
        .isVisible()) &&
      ctx.streams.length === 4 &&
      (await confirmed(ctx)),
    '模拟发现 tmux 不再可用。携带原实例的请求被 Python 拒绝并提示临时选项，没有自动降级',
  )
  await activate(temporary)
  await until(() => ctx.streams.length === 5 && ctx.streams[4].received.includes('ready'))
  const next = ctx.streams[4]
  check(
    'W23-117',
    next.scope &&
      next.size &&
      next.slot === 1 &&
      !next.instance &&
      next.persistent === false &&
      !next.actual &&
      !next.frames &&
      next.sent.join() === 'open' &&
      (await paste.isEnabled()) &&
      !(await temporary.count()) &&
      (await confirmed(ctx)),
    '明确新建临时终端后才放弃旧实例标识，服务确认临时状态，没有结束旧实例或发送输入',
  )
}
await probe(run)
