import { button, check, narrow } from './registry_fixture.mjs'
import { exact, manage, probe, signal, until } from './terminal_probe.mjs'

async function delayed(ctx) {
  const { page, panel, header, activate } = ctx
  await activate(header)
  await exact(panel, '连接中').waitFor()
  const close = button(panel, '断开终端')
  await until(async () => (await signal()).length === 1)
  const first = ctx.streams[0]
  if (narrow)
    check(
      'W23-394',
      (await button(panel, '收起终端').isVisible()) &&
        (await close.isEnabled()) &&
        !(await button(panel, '终端 1 管理').count()) &&
        (await button(panel, '粘贴').isDisabled()) &&
        (await panel.locator('.native-input').isDisabled()) &&
        (await panel.locator('.terminal-keyboard.read button:disabled').count()) === 7 &&
        !first.received.length,
      '模拟 PTY 已收到请求但尚未确认，紧凑标题保留断开与收起，输入、粘贴和七个快捷键停用',
    )
  await activate(close)
  await panel.waitFor({ state: 'detached' })
  await until(() => first.closed)
  const disconnected =
    first.scope &&
    first.size &&
    first.sent.join() === 'open,close' &&
    !first.frames &&
    closedBeforeReady(first) &&
    ctx.streams.length === 1
  await signal('release')
  check(
    narrow ? 'W23-398' : 'W23-123',
    disconnected &&
      (await header.isVisible()) &&
      ctx.events === 1 &&
      !(await page.locator('.ssh-terminal').count()),
    '模拟 PTY 建立被挂起。就绪前主动断开，原连接只有 open 和 close，没有终止请求或迟到输入',
  )
}

async function legacy(ctx) {
  const { panel, page, activate, header } = ctx
  await page.evaluate(() => {
    // Older clients omit the optional slot. Keep the entire server response unchanged.
    const send = WebSocket.prototype.send
    WebSocket.prototype.send = function (data) {
      if (this === window.fixtureSocket && typeof data === 'string') {
        const value = JSON.parse(data)
        if (value.type === 'open' && value.slot === 0 && value.instance === undefined) {
          delete value.slot
          WebSocket.prototype.send = send
          window.fixtureState.legacy = true
          return send.call(this, JSON.stringify(value))
        }
      }
      return send.call(this, data)
    }
  })
  await activate(header)
  await panel.locator('header button:enabled').filter({ hasText: '粘贴' }).waitFor()
  const stream = ctx.streams.at(-1)
  await manage(ctx, true)
  let dialogs = 0
  const reject = async (d) => {
    dialogs++
    await d.dismiss()
  }
  page.on('dialog', reject)
  await activate(button(panel, '断开终端'))
  await panel.waitFor({ state: 'detached' })
  await until(() => stream.closed)
  page.off('dialog', reject)
  check(
    narrow ? 'W23-403' : 'W23-127',
    (await page.evaluate(() => window.fixtureState.legacy)) &&
      stream.scope &&
      stream.size &&
      stream.slot === undefined &&
      stream.persistent === undefined &&
      !stream.actual &&
      stream.received.includes('ready') &&
      stream.sent.join() === 'open,close' &&
      !dialogs &&
      !stream.frames &&
      ctx.streams.length === 2,
    '仅在浏览器发包时移除可选 slot 来模拟旧客户端。Python 原始 ready 无持久性和实例，直接关闭当前传输，没有询问或结束实例。常规新客户端不省略 slot',
  )
}

async function fallback(ctx) {
  const { panel, page, activate, header } = ctx
  await activate(header)
  const useDefault = button(panel, '使用账号默认目录')
  await useDefault.waitFor()
  const failed = ctx.streams.at(-1)
  await until(() => failed.closed)
  check(
    'W23-104',
    failed.scope &&
      failed.error === 'directory' &&
      failed.defaultDirectory === false &&
      !failed.received.includes('ready') &&
      !failed.frames &&
      (await button(panel, '粘贴').isDisabled()) &&
      (await panel.locator('.notice').filter({ hasText: '未收到有效的终端起始目录确认。' }).isVisible()) &&
      ctx.streams.length === 3,
    '模拟目录确认失败后服务拒绝，关闭原通道。保留明确使用默认目录的入口，未自动重试',
  )
  await activate(useDefault)
  await panel.locator('header button:enabled').filter({ hasText: '粘贴' }).waitFor()
  const next = ctx.streams.at(-1)
  await manage(ctx, true)
  check(
    'W23-121',
    next.scope &&
      next.size &&
      next.defaultDirectory === true &&
      !next.persistent &&
      next.sent.join() === 'open' &&
      next.received.includes('ready') &&
      (await exact(panel, '起始目录 ~').isVisible()) &&
      !(await useDefault.count()) &&
      !next.frames &&
      ctx.streams.length === 4,
    '主动选择账号默认目录才重新建立同范围传输，服务收到 defaultDirectory，模拟 PTY 反馈的实际目录显示在面板',
  )
  if (!narrow) return
  const close = button(panel, '断开终端')
  const prompt = async (accept) => {
    let requested = false
    page.once('dialog', async (d) => {
      requested = d.type() === 'confirm' && d.message().includes('结束终端 1 及其窗格内任务')
      if (requested && accept) await d.accept()
      else await d.dismiss()
    })
    await activate(close)
    return requested
  }
  check(
    'W23-400',
    (await prompt(false)) && next.persistent === false && !next.actual,
    '紧凑管理区断开临时终端，出现包含当前槽号的确认',
  )
  check(
    'W23-401',
    (await close.isVisible()) &&
      (await button(panel, '终端 1 管理').getAttribute('aria-expanded')) === 'true' &&
      !next.closed &&
      next.sent.join() === 'open',
    '取消确认后管理区仍展开，传输仍可用，没有 close 或 end',
  )
  const accepted = await prompt(true)
  await panel.waitFor({ state: 'detached' })
  await until(() => next.closed)
  check(
    'W23-402',
    accepted &&
      next.sent.join() === 'open,close' &&
      !next.frames &&
      ctx.events === 1 &&
      ctx.streams.length === 4,
    '第二次明确确认后只发送 close，不结束持久实例或工作台',
  )
}

function closedBeforeReady(stream) {
  // Gecko can report the pending fixture's timeout between our close frame
  // and the socket close event. Never accept a ready or pre-close response.
  return (
    stream.receivedBeforeClose === 0 &&
    (!stream.received.length || (stream.received.join() === 'error' && stream.error === 'connection'))
  )
}

await probe(async (ctx) => {
  if (!ctx.enabled) return
  await delayed(ctx)
  await legacy(ctx)
  await fallback(ctx)
})
