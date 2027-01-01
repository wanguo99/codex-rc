import assert from 'node:assert/strict'
import { button, check, narrow } from './registry_fixture.mjs'
import { attach, confirmed, exact, input, manage, probe, signal, until } from './terminal_probe.mjs'

const faults = [
  [102, 'credentials', '没有可用的 SSH 登录凭据，请在连接管理中核对。'],
  [103, 'capacity', '终端连接数或请求频率已达上限。'],
  [105, 'host', 'SSH 主机公钥不匹配。'],
  [106, 'restricted', '此连接仅支持 Codex，无法打开 SSH 终端。'],
  [107, 'platform', '此平台暂不支持终端。'],
  [110, 'connection', '无法建立 SSH 交互连接，请核对网络和 Shell 权限。'],
  [111, 'frame', '终端数据格式不正确。'],
  [112, 'probe', '无法核对已有终端，请稍后重新打开。'],
  [113, 'slot', '终端列表已变化，请刷新状态后核对。'],
]
async function run(ctx) {
  if (!ctx.enabled) return
  const { page, panel, header, activate } = ctx
  await header.focus()
  const first = await attach(ctx)
  await until(() => first.status.length > 0)
  const reconnect = button(panel, '接回终端')
  const paste = button(panel, '粘贴')
  const notice = panel.locator('.notice')
  const disconnect = async () => {
    await page.evaluate(() => window.fixtureSocket.close())
    await reconnect.waitFor()
    await until(() => ctx.streams.at(-1).closed)
  }
  if (narrow) await activate(button(panel, '命令键盘'))
  assert.ok(
    await input(ctx, first, 'k', () => (narrow ? activate(button(panel, 'k')) : page.keyboard.press('k'))),
  )
  await until(() => confirmed(ctx))
  await manage(ctx, true)
  await disconnect()
  check(
    'W23-079',
    ctx.streams.length === 1 &&
      first.sent.join() === 'open' &&
      first.frames === 1 &&
      first.closed &&
      (await paste.isDisabled()) &&
      (await reconnect.isEnabled()) &&
      (await button(panel, '断开终端').isVisible()) &&
      (!narrow ||
        ((await panel.locator('.terminal-keyboard.read button:disabled').count()) === 7 &&
          !(await button(panel, '终端 1 管理').count()))),
    '中途关闭原连接后输入停用，出现手动接回选项，标题断开保留，窄屏撤销管理区与按键状态，未自动重放',
  )
  await activate(reconnect)
  await until(() => ctx.streams.length === 2 && ctx.streams[1].status.length > 0)
  const second = ctx.streams[1]
  assert.ok(
    second.scope &&
      second.instance === first.actual &&
      second.slot === 1 &&
      second.resumed &&
      second.actual === first.actual &&
      !second.frames &&
      (await paste.isEnabled()) &&
      (await confirmed(ctx)),
  )
  if (narrow) {
    const clean =
      (await button(panel, '终端 1 管理').getAttribute('aria-expanded')) === 'false' &&
      (await panel.evaluate((el) => el === document.activeElement)) &&
      (await panel.locator('.terminal-keyboard.read button:enabled').count()) === 7 &&
      !(await notice.count())
    await manage(ctx, true)
    check(
      'W23-396',
      clean &&
        (await exact(panel, '已接回持久终端').isVisible()) &&
        second.received.includes('ready') &&
        !second.frames,
      '明确接回原槽实例，确认后错误关闭、管理区收回、焦点回到面板、按键恢复，打开管理查看已接回',
    )
  }
  await disconnect()
  for (const [id, code, label] of faults) {
    const n = ctx.streams.length
    await signal(code)
    await activate(reconnect)
    await until(() => ctx.streams.length === n + 1 && ctx.streams[n].closed)
    const s = ctx.streams[n]
    await notice.filter({ hasText: label }).waitFor()
    const refused =
      s.scope &&
      s.slot === 1 &&
      s.instance === first.actual &&
      !s.frames &&
      s.error === code &&
      s.received.join() === 'error' &&
      ['open', 'open,close'].includes(s.sent.join()) &&
      (await paste.isDisabled()) &&
      (await exact(panel, '已断开').isVisible()) &&
      ctx.streams.length === n + 1 &&
      (await confirmed(ctx))
    check(
      'W23-' + id,
      refused && (await reconnect.count()) === (code === 'slot' ? 0 : 1),
      (code === 'slot'
        ? '模拟同槽实例变化，原实例被服务拒绝'
        : '模拟依赖返回 ' + code + ' 故障，Python 错误帧抵达原槽接回面板') +
        '，未创建输入通道。显示“' +
        label +
        '”',
    )
  }
  const last = ctx.streams.at(-1),
    sequence = last.sent.join(),
    n = ctx.streams.length
  await activate(button(notice, '关闭'))
  await panel.waitFor({ state: 'detached' })
  check(
    'W23-122',
    ctx.streams.length === n &&
      last.closed &&
      last.sent.join() === sequence &&
      (await header.evaluate((el) => el === document.activeElement)) &&
      (await confirmed(ctx)),
    '已断开且未重试，关闭错误面板后恢复先前入口焦点，不再发送关闭帧',
  )
}
await probe(run)
