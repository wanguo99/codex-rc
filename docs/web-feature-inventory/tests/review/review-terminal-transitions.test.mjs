import { assert, button, focused, test } from '../harness.mjs'
import { gone, phone, tick } from '../workbench.mjs'
import { managed, openReady, slot, terminal } from '../terminal-fixture.mjs'

const manage = (panel) => button(panel, '终端 1 管理')
const field = (panel) => panel.getByLabel('终端输入', { exact: true })
const tap = async (panel, ...labels) => {
  for (const label of labels) await button(panel, label).tap()
}
const frames = async ({ p, binary }, count) => {
  const timer = AbortSignal.timeout(3000)
  while (binary.length < count && !timer.aborted) await tick(p)
  await tick(p)
  return binary.map((part) => part.toString())
}

test('桌面终端清单用鼠标再次点击摘要即折叠，不刷新也不切换槽位', () =>
  terminal(
    async (ctx) => {
      const { p, panel, messages, binary } = ctx
      await openReady(ctx)
      const details = panel.locator('.inventory details')
      const summary = details.locator('summary')
      const second = details.getByText('终端 2 · 运行中', { exact: true })
      const state = async () => [await details.evaluate((el) => el.open), await second.isVisible()]
      await summary.filter({ hasText: '终端 1 · 前台空闲' }).waitFor()
      assert.deepEqual(await state(), [false, false])
      await summary.click()
      // CHECK transition-term-click-open
      assert.deepEqual(await state(), [true, true])
      await summary.click()
      await tick(p)
      // CHECK transition-term-click-close
      assert.deepEqual(await state(), [false, false])
      assert.equal(await second.count(), 1)
      assert.deepEqual(
        messages.filter((m) => m.type !== 'resize').map((m) => m.type),
        ['open'],
      )
      assert.deepEqual(binary, [])
    },
    {},
    (ws, frame) => {
      if (frame.type === 'open') managed(ws, 1, [slot(1), slot(2, 'active')])
    },
  ))

for (const via of ['管理按钮', '终端屏幕'])
  test('手机终端在恢复命令读取期间收起管理区 · ' + via, () =>
    terminal(async (ctx) => {
      const { p, panel, binary, openFrames } = ctx
      await openReady(ctx)
      const resume = button(panel, '恢复会话')
      const toggle = manage(panel)
      const options = panel.locator('.terminal-options')
      await toggle.tap()
      await options.waitFor()
      const gate = Promise.withResolvers()
      await p.route('**/targets/east/status', async (route) => {
        await gate.promise
        await route.fallback()
      })
      try {
        const request = p.waitForRequest('**/targets/east/status')
        await resume.tap()
        await request
        assert.ok(await resume.isDisabled())
        await (via === '管理按钮' ? toggle : panel.locator('.screen')).tap()
        await gone(options)
        // CHECK transition-term-resume-hidden
        assert.deepEqual(
          [await toggle.getAttribute('aria-expanded'), await resume.isDisabled(), binary.length],
          ['false', true, 0],
        )
      } finally {
        gate.resolve()
      }
      await panel.getByRole('button', { name: '恢复会话', disabled: false }).waitFor()
      if (via === '管理按钮') {
        // CHECK transition-term-resume-stop
        assert.deepEqual(await frames(ctx, 0), [])
      } else {
        // CHECK transition-term-resume-keep
        assert.deepEqual(await frames(ctx, 1), [
          "codex resume --remote 'unix:///fixture/runtime/remote socket.sock' shared\r",
        ])
      }
      assert.equal(await panel.getByText(/无法获取恢复命令/).count(), 0)
      assert.equal(openFrames().length, 1)
      assert.equal(await panel.locator('.terminal-keyboard.read').count(), 1)
    }, phone),
  )

test('只读快照跨到手机宽度，管理开关改变展开状态，返回终端才显示操作区', () =>
  terminal(
    async (ctx) => {
      const { p, panel, last, binary, openFrames } = ctx
      await openReady(ctx)
      last().send(Buffer.from('冻结行'))
      const screen = panel.locator('.xterm-rows')
      await screen.filter({ hasText: '冻结行' }).waitFor()
      await panel.locator('.xterm-helper-textarea').focus()
      await p.keyboard.press('Control+Shift+C')
      const output = panel.getByLabel('终端输出', { exact: true })
      const original = await output.inputValue()
      assert.match(original, /冻结行/)
      await p.setViewportSize(phone.viewport)
      const toggle = manage(panel)
      const options = panel.locator('.terminal-options')
      const state = async () => [
        await toggle.getAttribute('aria-expanded'),
        await options.count(),
        await output.isVisible(),
        await panel.locator('.terminal-keyboard').count(),
      ]
      await toggle.waitFor()
      // CHECK transition-term-freeze-compact
      assert.deepEqual(await state(), ['false', 0, true, 0])
      assert.equal(await output.inputValue(), original)
      assert.equal(await button(panel, '粘贴').count(), 0)
      assert.equal(await button(panel, '恢复会话').count(), 0)
      await toggle.tap()
      // CHECK transition-term-freeze-expand
      assert.deepEqual(await state(), ['true', 0, true, 0])
      await toggle.tap()
      // CHECK transition-term-freeze-collapse
      assert.deepEqual(await state(), ['false', 0, true, 0])
      await toggle.tap()
      last().send(Buffer.from('\r\n稍后行'))
      await tick(p)
      assert.equal(await output.inputValue(), original)
      await tap(panel, '返回终端')
      await options.waitFor()
      await screen.filter({ hasText: '稍后行' }).waitFor()
      // CHECK transition-term-freeze-return
      assert.deepEqual(await state(), ['true', 1, false, 1])
      assert.equal(await button(options, '断开终端').count(), 1)
      assert.equal(await focused(panel), true)
      assert.equal(openFrames().length, 1)
      assert.deepEqual(binary, [])
    },
    { hasTouch: true, viewport: { width: 1280, height: 820 } },
  ))

test('手机标题栏粘贴在读取中保留系统输入焦点，追加回车后收起系统键盘并保留命令键盘', () =>
  terminal(async (ctx) => {
    const { p, panel } = ctx
    await openReady(ctx)
    await p.evaluate(() => {
      Object.defineProperty(navigator, 'clipboard', {
        value: {
          readText: () =>
            new Promise((resolve) => {
              window.completePaste = resolve
            }),
        },
      })
    })
    const complete = async (text) =>
      p.evaluate((value) => {
        window.completePaste(value)
        delete window.completePaste
      }, text)
    await tap(panel, '系统键盘', '粘贴')
    await p.waitForFunction(() => !!window.completePaste)
    // CHECK transition-term-paste-focus
    assert.deepEqual(
      [
        await focused(field(panel)),
        await panel.locator('.terminal-keyboard.system').count(),
        ctx.binary.length,
      ],
      [true, 1, 0],
    )
    await complete('第一份')
    await panel.locator('.terminal-keyboard.read').waitFor()
    // CHECK transition-term-paste-read
    assert.deepEqual(await frames(ctx, 2), ['第一份', '\r'])
    assert.equal(await focused(field(panel)), false)
    await tap(panel, '命令键盘', '粘贴')
    await p.waitForFunction(() => !!window.completePaste)
    await complete('第二份')
    // CHECK transition-term-paste-command
    assert.deepEqual(await frames(ctx, 4), ['第一份', '\r', '第二份', '\r'])
    assert.deepEqual(
      [await focused(field(panel)), await panel.locator('.terminal-keyboard.command').count()],
      [false, 1],
    )
    assert.equal(ctx.openFrames().length, 1)
  }, phone))

test('命令键盘 Ctrl 加大写 V 的粘贴预览从遮罩或取消按钮退出，仍保留命令页', () =>
  terminal(async (ctx) => {
    const { p, panel, binary } = ctx
    await openReady(ctx)
    await p.evaluate(() => {
      Object.defineProperty(navigator, 'clipboard', { value: { readText: async () => '第一行\n第二行' } })
    })
    await tap(panel, '命令键盘')
    const dialog = panel.getByRole('dialog', { name: '确认粘贴' })
    for (const via of ['遮罩', '取消']) {
      await tap(panel, '大写', 'Ctrl', 'V')
      await dialog.waitFor()
      assert.equal(await dialog.locator('pre').textContent(), '第一行\n第二行')
      if (via === '遮罩') await panel.locator('.paste-backdrop').tap({ position: { x: 3, y: 4 } })
      else await tap(dialog, '取消')
      await gone(dialog)
      await tick(p)
      // CHECK transition-term-paste-preview
      assert.deepEqual(
        [
          await panel.locator('.terminal-keyboard.command').count(),
          await button(panel, 'Ctrl').getAttribute('aria-pressed'),
          await button(panel, '大写').getAttribute('aria-pressed'),
          await focused(panel),
          await focused(field(panel)),
          binary.length,
        ],
        [1, 'false', 'false', true, false, 0],
        via,
      )
    }
  }, phone))

test('手机从命令键盘恢复当前会话后保留命令页和大写状态，未用的 Ctrl 被清除', () =>
  terminal(async (ctx) => {
    const { panel, openFrames } = ctx
    await openReady(ctx)
    await tap(panel, '命令键盘', '大写', 'Ctrl')
    const pressed = async (name) => button(panel, name).getAttribute('aria-pressed')
    assert.deepEqual([await pressed('大写'), await pressed('Ctrl')], ['true', 'true'])
    await tap(panel, '恢复会话')
    await panel.getByRole('button', { name: '恢复会话', disabled: false }).waitFor()
    // CHECK transition-term-resume-command
    assert.deepEqual(await frames(ctx, 1), [
      "codex resume --remote 'unix:///fixture/runtime/remote socket.sock' shared\r",
    ])
    assert.deepEqual(
      [
        await panel.locator('.terminal-keyboard.command').count(),
        await pressed('大写'),
        await pressed('Ctrl'),
        await focused(field(panel)),
        openFrames().length,
      ],
      [1, 'true', 'false', false, 1],
    )
  }, phone))
