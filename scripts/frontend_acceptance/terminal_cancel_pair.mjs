import assert from 'node:assert/strict'
import { button, check } from './registry_fixture.mjs'
import { attach, confirmed, probe, signal, until } from './terminal_probe.mjs'
async function run(ctx) {
  const { page, panel, activate, header } = ctx
  const address = page.locator('.ssh-terminal')
  const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
  const s = await attach(ctx)
  await until(() => s.status[0]?.state === 'idle')
  await page.evaluate(() => window.fixtureSocket.close())
  await button(panel, '接回终端').waitFor()
  await until(() => s.closed)
  const refresh = button(panel, '刷新终端状态')
  const current = async () =>
    (await refresh.isEnabled()) &&
    (await refresh.textContent()).trim() === '刷新' &&
    (await button(panel, '接回终端').isVisible())
  for (const [id, phase] of [
    [98, 'hide'],
    [100, 'blocked'],
    [99, 'close'],
  ]) {
    const n = ctx.streams.length
    assert.ok(await current())
    await signal(phase)
    await activate(refresh)
    await signal('started')
    await until(() => ctx.streams[n]?.sent.join() === 'inspect')
    const read = ctx.streams[n]
    assert.ok(
      read.scope &&
        !read.closed &&
        !read.frames &&
        (await refresh.isDisabled()) &&
        (await refresh.textContent()).trim() === '核对中',
    )
    if (phase === 'blocked') {
      await button(page, '当前会话更多操作').evaluate((el) => el.click())
      await menu.waitFor()
      await until(() => address.evaluate((el) => el.inert))
    } else await activate(button(panel, phase === 'close' ? '断开终端' : '收起终端'))
    await until(() => read.closed, 4300)
    await signal('done')
    if (phase === 'hide') {
      await address.waitFor({ state: 'hidden' })
      await activate(header)
      await panel.waitFor()
    } else if (phase === 'blocked') {
      await activate(button(menu, '关闭会话管理'))
      await until(() => address.evaluate((el) => !el.inert))
    } else await address.waitFor({ state: 'detached' })
    const latest = phase === 'close' ? !(await address.count()) : await current()
    check(
      'W23-' + String(id).padStart(3, '0'),
      latest &&
        ctx.streams.length === n + 1 &&
        read.sent.join() === 'inspect' &&
        !read.received.length &&
        !read.frames &&
        s.sent.join() === 'open' &&
        !s.frames &&
        (await confirmed(ctx)),
      '面板已断线，隔离 ASGI 暂缓独立只读结果。' +
        {
          hide: '收起再重显',
          blocked: '程序点击真实会话管理控件，确认终端 inert 后关闭管理',
          close: '从标题区断开并卸载',
        }[phase] +
        '，4.3 秒内取消只读通道，无检查残留或重放，未结束实例',
    )
  }
}
await probe(run)
