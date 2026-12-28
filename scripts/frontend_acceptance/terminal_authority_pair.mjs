import assert from 'node:assert/strict'
import { button, check } from './registry_fixture.mjs'
import { attach, confirmed, manage, probe, signal, until } from './terminal_probe.mjs'

async function run(ctx) {
  if (!ctx.enabled) return
  const { page, panel, activate } = ctx
  const click = (k) => activate(button(panel, k))
  const drop = () => page.evaluate(() => window.fixtureSocket.close())
  const open = async () => {
    const s = await attach(ctx)
    await until(() => s.status.length > 0)
    await manage(ctx, true)
    return s
  }
  const live = await open()
  await signal('online')
  await click('刷新终端状态')
  await panel.waitFor({ state: 'detached' })
  await until(() => live.closed)
  check(
    'W23-115',
    live.error === 'changed' &&
      ['open,inspect', 'open,inspect,close'].includes(live.sent.join()) &&
      !live.frames &&
      !(await page.locator('.ssh-terminal').count()) &&
      ctx.streams.length === 1,
    '原通道核对时模拟依赖报告授权变化。服务发送 changed 错误，旧面板及输入通道移除，没有自动接回',
  )
  const next = await open()
  assert.ok(next.actual === live.actual && next.resumed)
  await drop()
  await button(panel, '接回终端').waitFor()
  await until(() => next.closed)
  await signal('detached')
  await click('刷新终端状态')
  await panel.waitFor({ state: 'detached' })
  await until(() => ctx.streams[2]?.closed)
  const read = ctx.streams[2]
  check(
    'W23-116',
    read.scope &&
      read.sent.join() === 'inspect' &&
      read.error === 'changed' &&
      !read.frames &&
      next.sent.join() === 'open' &&
      !(await page.locator('.ssh-terminal').count()) &&
      ctx.streams.length === 3,
    '手动重开后断线。独立检查收到模拟授权变化的服务帧，仅原生关闭只读连接并撤销旧面板，未发交互 close',
  )
  const last = await open()
  assert.ok(last.actual === live.actual && last.resumed)
  let accepted = false
  page.once('dialog', async (d) => {
    accepted = d.type() === 'confirm' && d.message().includes('结束终端 1 及其窗格内任务')
    if (accepted) await d.accept()
    else await d.dismiss()
  })
  await click('断开终端')
  await signal('ending')
  assert.ok(accepted && last.sent.join() === 'open,end' && !last.closed && !last.error)
  await drop()
  await until(() => last.closed, 6000)
  await signal('release')
  await panel.locator('.notice').filter({ hasText: '终端结束结果待核对，请重新打开查看。' }).waitFor()
  check(
    'W23-130',
    last.sent.join() === 'open,end' &&
      !last.received.includes('ended') &&
      !last.error &&
      !last.frames &&
      (await button(panel, '刷新终端状态').isEnabled()) &&
      (await button(panel, '粘贴').isDisabled()) &&
      (await confirmed(ctx)) &&
      ctx.streams.length === 4,
    '人工确认的结束请求已抵达模拟依赖，尚未确认先断开，未收到成功或错误帧。面板提示结果待核对，输入停止且未自动再次请求结束',
  )
}
await probe(run)
