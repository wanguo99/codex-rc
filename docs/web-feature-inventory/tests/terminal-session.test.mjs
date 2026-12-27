import { assert, button, test } from './harness.mjs'
import { gone, workbench, tick } from './workbench.mjs'
import { terminal, ready, send, managed, slot, openReady, instance } from './terminal-fixture.mjs'

test('关闭终端能力时隐藏会话入口和菜单终端状态', () =>
  workbench(
    async ({ page: p, open }) => {
      await open()
      assert.equal(await button(p, 'SSH 终端').count(), 0)
      await button(p, '当前会话更多操作').click()
      await p.getByRole('region', { name: '常用操作' }).waitFor()
      // CHECK term-disabled
      assert.equal((await button(p, 'SSH 终端').count()) + (await p.locator('.terminal-summary').count()), 0)
    },
    {},
    (ctx) => {
      ctx.a.terminalSlots = [slot(1)]
    },
  ))

test('动态组件加载失败清空待连接，不发送 open', () =>
  terminal(async ({ p, header, messages }) => {
    await p.route('**/SshTerminal-*.js', (r) => r.abort())
    await header.click()
    await p.getByText('终端加载失败，请刷新页面后重试。', { exact: true }).waitFor()
    // CHECK term-import
    assert.deepEqual(messages, [])
  }))

test('服务端错误分类、非 JSON、未知类型和开窗时撤权', () => {
  const messages = {
    credentials: '没有可用的 SSH 登录凭据',
    capacity: '终端连接数或请求频率已达上限',
    host: 'SSH 主机公钥不匹配',
    platform: '此平台暂不支持终端',
    idle: '长时间无输入',
    connection: '无法建立 SSH 交互连接',
    frame: '终端数据格式不正确',
    probe: '无法核对已有终端',
    slot: '终端列表已变化',
    unknown: '终端结束结果待核对',
    other: '终端连接已结束',
    invalid: '终端数据格式不正确',
  }
  let code
  return terminal(
    async ({ p, panel, header, binary, openFrames }) => {
      for (const [name, detail] of Object.entries(messages)) {
        code = name
        await header.click()
        // CHECK term-errors
        await panel.locator('.notice').filter({ hasText: detail }).waitFor()
        assert.ok(await button(panel, '粘贴').isDisabled())
        await button(panel, '关闭').click()
        await gone(panel)
      }
      code = 'changed'
      await header.click()
      await p.waitForFunction(() => window.sawTerminalChange)
      await gone(panel)
      // CHECK term-changed
      assert.equal(openFrames().length, Object.keys(messages).length + 1)
      assert.deepEqual(binary, [])
    },
    {},
    (ws, frame) => {
      if (frame.type !== 'open') return
      if (code === 'invalid') ws.send('{')
      else send(ws, { type: 'error', code })
    },
    async ({ page }) => {
      await page.addInitScript(() => {
        const Native = window.WebSocket
        window.WebSocket = class extends Native {
          constructor(...args) {
            super(...args)
            if (this.url.endsWith('/terminal'))
              this.addEventListener('message', (event) => {
                if (typeof event.data === 'string' && event.data.includes('"changed"'))
                  window.sawTerminalChange = true
              })
          }
        }
      })
    },
  )
})

test('目录未确认时需显式改用默认目录，Windows 会话回显临时提示与编码状态', () =>
  terminal(
    async (ctx) => {
      const { header, panel, openFrames, last, p } = ctx
      await header.click()
      await panel.getByText(/未收到有效的终端起始目录确认/).waitFor()
      await button(panel, '使用账号默认目录').click()
      await panel.getByText('起始目录 账号默认目录').waitFor()
      await panel.getByText(/Windows 终端使用 UTF-8/).waitFor()
      // CHECK term-directory
      assert.deepEqual(
        openFrames().map((f) => f.defaultDirectory),
        [false, true],
      )
      // CHECK term-temporary
      await panel.locator('.xterm-rows').filter({ hasText: '不支持断线保持' }).waitFor()
      send(last(), { type: 'idle' })
      // CHECK term-idle
      await panel.getByText('一分钟后将因无输入断开').waitFor()
      p.once('dialog', (d) => d.dismiss())
      await button(panel, '断开终端').click()
      assert.ok(await panel.isVisible())
      p.once('dialog', (d) => d.accept())
      await button(panel, '断开终端').click()
      // CHECK term-temp-disconnect
      await gone(panel)
    },
    {},
    (ws, f) => {
      if (f.type !== 'open') return
      if (!f.defaultDirectory) send(ws, { type: 'error', code: 'directory' })
      else ready(ws, { windows: true, persistent: false, cwd: null })
    },
  ))

test('持久多窗数量上限、四个快捷切换与精确断开期间的未知结果', () =>
  terminal(
    async (ctx) => {
      const { panel, openFrames, p, header, open, messages } = ctx
      await openReady(ctx)
      for (const n of [2, 3, 4]) {
        await button(panel, '添加终端').click()
        await panel.getByRole('button', { name: '终端 ' + n, pressed: true }).waitFor()
      }
      // CHECK term-add
      assert.deepEqual(
        openFrames().map((f) => f.slot),
        [0, 2, 3, 4],
      )
      assert.equal(await button(panel, '添加终端').count(), 0)
      for (const n of [1, 2, 3, 4]) {
        await button(panel, '终端 ' + n).click()
        // CHECK term-switch
        assert.equal(await button(panel, '终端 ' + n).getAttribute('aria-pressed'), 'true')
      }
      assert.equal(openFrames().length, 4)
      await button(panel, '收起终端').click()
      await open('项目 B')
      let warning
      p.once('dialog', async (d) => {
        warning = d.message()
        await d.accept()
      })
      await header.click()
      // CHECK term-full
      assert.match(warning, /本页最多打开 4 个终端/)
      await open('项目 A')
      await header.click()
      p.once('dialog', (d) => d.accept())
      await button(panel, '断开终端').click()
      await panel.getByText(/终端结束结果待核对/).waitFor()
      // CHECK term-end
      assert.deepEqual(
        messages.filter((v) => v.type === 'end'),
        [{ type: 'end', instance: instance(4) }],
      )
      // CHECK term-end-lost
      assert.ok(await button(panel, '接回终端').isVisible())
    },
    {},
    (ws, f) => {
      if (f.type === 'end') return ws.close()
      if (f.type === 'open') {
        const n = f.slot || 1
        managed(
          ws,
          n,
          Array.from({ length: n }, (_, i) => slot(i + 1)),
        )
      }
    },
  ))

test('会话连接中关闭、已结束槽位显式新建、检查时发现实例不一致', () =>
  terminal(
    async (ctx) => {
      const { p, panel, openFrames, header, last } = ctx
      await header.click()
      await panel.getByText('连接中', { exact: true }).waitFor()
      await button(panel, '断开终端').click()
      // CHECK term-before-ready
      await gone(panel)
      await header.click()
      await panel
        .getByText(/终端 1 · 前台空闲/)
        .first()
        .waitFor()
      const summary = panel.locator('summary')
      await summary.focus()
      await p.keyboard.press('Enter')
      await panel.getByText('仅显示前台活动。空闲不表示后台任务已完成。').waitFor()
      await p.keyboard.press('Space')
      // CHECK term-summary
      assert.equal(await panel.locator('details').evaluate((el) => el.open), false)
      send(last(), { type: 'inventory', slots: [slot(1, 'ended', 1700000000010)] })
      await panel.getByText(/终端列表已变化/).waitFor()
      await button(panel, '新建终端 1').click()
      await panel.getByText('已接回持久终端').waitFor()
      // CHECK term-new
      assert.deepEqual(
        openFrames()
          .slice(-1)
          .map((f) => [f.slot, f.instance]),
        [[1, undefined]],
      )
    },
    {},
    (ws, f, r) => {
      if (f.type !== 'open') return
      const index = r.openFrames().length
      if (index === 2) managed(ws, 1)
      if (index === 3)
        managed(ws, 1, [{ ...slot(1, 'idle', 1700000000020), instance: instance(2) }], { resumed: true })
    },
  ))

test('状态通知和只读核对区分未确认、前台运行、空闲、已结束和跨代次清理', () =>
  terminal(
    async (ctx) => {
      const { last, p, panel, versions, publish } = ctx
      await openReady(ctx)
      await button(panel, '收起终端').click()
      await button(p, '当前会话更多操作').click()
      const summary = p.getByRole('region', { name: '常用操作' }).locator('.terminal-summary')
      for (const [i, state] of ['unknown', 'active', 'idle'].entries()) {
        send(last(), { type: 'status', state, confirmedAt: 1700000000020 + i })
        // CHECK term-status
        await summary.filter({ hasText: ['状态未知', '运行中', '前台空闲'][i] }).waitFor()
      }
      send(last(), { type: 'status', state: 'idle', slots: [slot(1, 'ended', 1700000000030)] })
      await summary.waitFor({ state: 'detached' })
      assert.equal(await summary.count(), 0)
      await button(p, '关闭会话管理').click()
      await ctx.header.click()
      await panel.waitFor()
      versions.east.epoch += '-next'
      publish()
      // CHECK term-prune
      await gone(panel)
      assert.equal(await p.locator('.ssh-terminal').count(), 0)
    },
    {},
    (ws, f) => {
      if (f.type === 'open') managed(ws, 1)
    },
  ))
