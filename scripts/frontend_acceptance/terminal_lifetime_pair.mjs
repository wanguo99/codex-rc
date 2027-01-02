import assert from 'node:assert/strict'
import { auth, button, check, login, menu, narrow, password } from './registry_fixture.mjs'
import { confirmed, exact, probe, signal, until } from './terminal_probe.mjs'
async function run(ctx) {
  if (!ctx.enabled) return
  const { page, panel, header, activate } = ctx
  const click = (k) => activate(button(panel, k))
  const show = async () => {
    await activate(header)
    await panel.waitFor()
  }
  const more = () => activate(button(page, '当前会话更多操作'))
  const dialog = page.getByRole('dialog', { name: '会话管理', exact: true })
  const report = dialog.locator('.terminal-summary')
  const back = async () => {
    await activate(button(dialog, '关闭会话管理'))
    await show()
  }
  const hide = async () => {
    await click('收起终端')
    await panel.waitFor({ state: 'hidden' })
    await more()
    await dialog.waitFor()
  }
  const selected = async (n) => {
    if (narrow) await click('终端 ' + n + ' 管理')
    return (await button(panel, '终端 ' + n).getAttribute('aria-pressed')) === 'true'
  }
  let ack
  page.on('websocket', (ws) => {
    if (ws.url().endsWith('/api/v2/terminal'))
      ws.on('framereceived', ({ payload }) => {
        if (typeof payload === 'string') {
          const f = JSON.parse(payload)
          if (f.type === 'ready')
            ack = { title: f.user + '@' + f.host + ':' + f.port, dir: f.cwd, linux: f.windows === false }
        }
      })
  })
  await header.focus()
  await show()
  await until(async () => (await signal()).length === 1)
  const title = panel.locator('header strong')
  if (!narrow) await title.hover()
  const initial = await title.getAttribute('title')
  await signal('ready')
  await until(() => ack && ctx.streams[0].actual)
  const s = ctx.streams[0]
  assert.ok(s.scope && s.readySlot === 2 && s.resumed && (await selected(2)))
  if (!narrow) {
    await title.hover()
    check(
      'W23-244',
      initial === 'alpha' && (await title.getAttribute('title')) === ack.title && !s.frames,
      '桌面悬停获取连接中的环境标签，就绪后标题改为原服务确认的完整用户、主机和端口',
    )
    for (const [id, el, text] of [
      [246, panel.locator('.tools span[title]'), '已接回持久终端'],
      [247, button(panel, '恢复会话'), '在空闲命令行直接执行当前会话的恢复命令'],
      [250, button(panel, '收起终端'), '收起终端，保持连接'],
    ]) {
      await el.hover()
      check(
        'W23-' + id,
        (await el.getAttribute('title')) === text && !s.frames,
        '桌面悬停仅显示“' + text + '”标题，不发送终端内容',
      )
    }
  }
  await hide()
  await report.waitFor()
  const unsettled =
    (await report.getAttribute('aria-label')) === '终端 · 状态未知' &&
    (await report.isDisabled()) &&
    !s.status.length
  await signal('idle')
  await report.filter({ hasText: '终端 ×1 · 前台空闲' }).waitFor()
  check(
    'W23-012',
    unsettled &&
      s.status[0].rows[0].instance === s.actual &&
      (await report.isEnabled()) &&
      ctx.streams.length === 1,
    '服务确认实例后前台状态尚未返回，本页显示不可刷新的未知标签。状态帧到达后原会话菜单显示相同槽位持久观测',
  )
  await back()
  check(
    'W23-006',
    (await selected(2)) && ctx.streams.length === 1 && !s.closed && s.sent.join() === 'open' && !s.frames,
    '从同一会话重新显示原面板，仍为服务确认的第 2 槽，未新建握手或 PTY',
  )
  await signal('ended')
  await click('刷新终端状态')
  await button(panel, '新建终端 2').waitFor()
  await until(() => s.closed)
  assert.ok(s.rows.length === 1 && s.rows[0].instance === s.actual && s.rows[0].state === 'ended')
  await signal('temporary')
  await click('新建终端 2')
  await until(() => ctx.streams[1]?.received.includes('ready'))
  const second = ctx.streams[1]
  const retained =
    second.scope && !second.persistent && !second.readySlot && second.slot === 2 && (await selected(2))
  if (!narrow) {
    const dir = panel.locator('.tools span[title]')
    await dir.hover()
    check(
      'W23-245',
      !!ack.dir && (await dir.getAttribute('title')) === ack.dir && !second.frames,
      '新建临时终端后悬停目录，标题与服务的起始路径一致，未记录路径',
    )
  }
  await hide()
  await report.waitFor()
  const connected =
    (await report.getAttribute('aria-label')) === '终端 · 已连接' && (await report.isDisabled())
  await report.evaluate((el) => el.click())
  check(
    'W23-367',
    connected &&
      !(await report.locator('svg').count()) &&
      ctx.streams.length === 2 &&
      !second.frames &&
      !second.closed,
    '只有已结束的持久记录和当前临时连接，标签只读，没有刷新图标、前缀或新检查',
  )
  check(
    'W23-026',
    unsettled && connected && retained,
    '无持久记录时可展示本页未知标签。全部持久记录已结束时仅显示临时终端已连接标签',
  )
  await back()
  await page.evaluate(() => window.fixtureSocket.close())
  await until(() => second.closed)
  await panel.locator('.notice').waitFor()
  await hide()
  check(
    'W23-377',
    !(await report.count()) && ctx.streams.length === 2 && !second.frames,
    '已知槽位全结束且临时终端断线，未知状态没有保留可见标签或检查按钮',
  )
  await back()
  await activate(button(panel.locator('.notice'), '关闭'))
  await panel.waitFor({ state: 'detached' })
  await more()
  await dialog.waitFor()
  check(
    'W23-024',
    !(await report.count()) && ctx.streams.length === 2,
    '临时终端移除后，仅剩已结束持久槽位的原菜单没有摘要或检查按钮，此处只检验可见结果',
  )
  await activate(button(dialog, '关闭会话管理'))
  // Project just the platform field at the final browser consumer. The wire
  // must still be Linux and no interactive program or Windows proxy runs.
  await page.evaluate(() => {
    window.WebSocket = new Proxy(window.WebSocket, {
      construct(Base, args) {
        const ws = Reflect.construct(Base, args)
        if (args[0] === 'wss://' + location.host + '/api/v2/terminal') {
          const project = (e) => {
            if (typeof e.data !== 'string') return
            const f = JSON.parse(e.data)
            if (f.type !== 'ready' || f.windows !== false) return
            ws.removeEventListener('message', project)
            e.stopImmediatePropagation()
            ws.dispatchEvent(new MessageEvent('message', { data: JSON.stringify({ ...f, windows: true }) }))
          }
          ws.addEventListener('message', project)
        }
        return ws
      },
    })
  })
  await show()
  const note = exact(panel, 'Windows 终端使用 UTF-8，请核对远端 Shell 编码。')
  await note.waitFor()
  const third = ctx.streams[2]
  check(
    'W23-068',
    third.scope && !third.frames && ack.linux && third.persistent === false && ctx.streams.length === 3,
    '仅在浏览器消费时将最后一次模拟 Linux 就绪的 windows 字段投影为真，出现 UTF-8 提示。没有验证实际 Windows 终端',
  )
  check(
    'W23-055',
    unsettled &&
      connected &&
      retained &&
      !third.slot &&
      !third.readySlot &&
      (await selected(1)) &&
      (await confirmed(ctx)),
    '三次实际 ready 分别采用服务给出的 2、无返回槽号时原请求的 2、均未给出时默认 1。实例表先报未知，无表临时连接显示已连接',
  )
  await click('收起终端')
  await panel.waitFor({ state: 'hidden' })
  if (narrow) await page.setViewportSize({ width: 1250, height: 800 })
  const old = await page.evaluate(() => window.fixtureDevice)
  await activate(menu(page))
  const [posted] = await Promise.all([
    page.waitForResponse(auth + 'logout'),
    activate(page.getByRole('menuitem', { name: '退出登录', exact: true })),
  ])
  await button(page, '登录').waitFor()
  await until(() => ctx.events === 0 && third.closed)
  const cleared =
    !(await page.locator('.ssh-terminal').count()) && !(await page.locator('.workspace').count())
  const next = await login(page, 'admin', password, activate)
  const changedDevice = await page.evaluate((v) => {
    const changed = window.fixtureDevice !== v
    window.fixtureDevice = v
    return changed
  }, next.deviceId)
  await until(() => ctx.events === 1)
  const row = page.locator('.thread-entry').filter({ has: exact(page, 'alpha current') })
  await activate(row.locator('.thread-row'))
  await header.waitFor()
  await more()
  await dialog.waitFor()
  check(
    'W23-060',
    posted.ok() &&
      old !== next.deviceId &&
      changedDevice &&
      cleared &&
      !(await report.count()) &&
      ctx.streams.length === 3 &&
      third.closed &&
      !third.sent.includes('end') &&
      !third.frames,
    '临时设备实际退出，原工作台与收起的临时终端移除，原生通道关闭；重新登录后旧终端未恢复，本页标签清空。窄屏在退出前切换宽屏',
  )
}
await probe(run)
