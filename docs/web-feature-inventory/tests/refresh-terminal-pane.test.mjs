import { assert, button, test, focused } from './harness.mjs'
import { gone, phone, tick } from './workbench.mjs'
import { instance, managed, openReady, ready, send, slot, terminal } from './terminal-fixture.mjs'

const tap = async (panel, ...labels) => {
  for (const key of labels) await button(panel, key).tap()
}
const by = async (p, readyNow) => {
  const timeout = AbortSignal.timeout(3000)
  while (!readyNow() && !timeout.aborted) await tick(p)
  assert.ok(readyNow())
}
const manage = (n) => '终端 ' + n + ' 管理'
const reading = (panel) => panel.locator('.terminal-keyboard.read')
const field = (panel) => panel.getByLabel('终端输入', { exact: true })

test('四个槽位分别开关管理菜单，收起键盘并保持终端可见。屏幕轻点只收菜单', () =>
  terminal(
    async (ctx) => {
      const { panel, p, header, binary, openFrames } = ctx
      await header.tap()
      for (const n of [1, 2, 3, 4]) {
        const toggle = button(panel, manage(n)),
          options = panel.locator('.terminal-options')
        await toggle.waitFor()
        // CHECK refresh-term-pane-initial
        assert.deepEqual(
          [
            await toggle.getAttribute('aria-expanded'),
            await options.count(),
            await button(panel, '断开终端').count(),
            await focused(panel),
          ],
          ['false', 0, 0, true],
        )
        await tap(panel, '命令键盘', '123', '更多符号', 'Ctrl', manage(n))
        // CHECK refresh-term-pane-open
        assert.deepEqual(
          [
            await toggle.getAttribute('aria-expanded'),
            await reading(panel).count(),
            await options.locator('.manage-row span').innerText(),
            await button(options, '断开终端').count(),
            await options.locator('.tools span').innerText(),
          ],
          ['true', 1, 'tester@host.invalid:22', 1, '起始目录 /demo'],
        )
        await toggle.tap()
        // CHECK refresh-term-pane-close
        assert.deepEqual(
          [await toggle.getAttribute('aria-expanded'), await options.count(), await reading(panel).count()],
          ['false', 0, 1],
        )
        await tap(panel, '系统键盘', manage(n))
        // CHECK refresh-term-pane-native
        assert.deepEqual(
          [await focused(field(panel)), await reading(panel).count(), await options.count()],
          [false, 1, 1],
        )
        await panel.locator('.screen').tap()
        // CHECK refresh-term-pane-screen
        assert.deepEqual(
          [await toggle.getAttribute('aria-expanded'), await options.count(), await focused(field(panel))],
          ['false', 0, false],
        )
        await tap(panel, manage(n), '命令键盘')
        // CHECK refresh-term-pane-command
        assert.deepEqual(
          [
            await options.count(),
            await button(panel, 'q').count(),
            await button(panel, 'Ctrl').getAttribute('aria-pressed'),
          ],
          [0, 1, 'false'],
        )
        await tap(panel, manage(n), '系统键盘')
        // CHECK refresh-term-pane-system
        assert.deepEqual([await options.count(), await focused(field(panel))], [0, true])
        if (n < 4) await tap(panel, manage(n), '终端 ' + (n + 1))
      }
      await tick(p)
      assert.deepEqual(
        openFrames().map((m) => m.slot),
        [0, 2, 3, 4],
      )
      assert.deepEqual(binary, [])
    },
    phone,
    (ws, frame) => {
      if (frame.type === 'open')
        managed(
          ws,
          frame.slot || 1,
          [1, 2, 3, 4].map((n) => slot(n)),
        )
    },
  ))

for (const kind of ['持久', '临时', '无标记'])
  test('手机管理菜单断开' + kind + '终端，按回执决定后续显示', () =>
    terminal(
      async (ctx) => {
        const { p, panel, messages, last, binary } = ctx
        await openReady(ctx)
        await tap(panel, manage(1))
        const prompts = []
        p.on('dialog', async (dialog) => {
          prompts.push(dialog.message())
          if (prompts.length === 1) await dialog.dismiss()
          else await dialog.accept()
        })
        if (kind !== '无标记') {
          await tap(panel, '断开终端')
          // CHECK refresh-term-pane-decline
          assert.deepEqual(
            [
              prompts.length,
              messages.some((m) => m.type === 'close' || m.type === 'end'),
              await button(panel, manage(1)).getAttribute('aria-expanded'),
            ],
            [1, false, 'true'],
          )
          assert.match(prompts[0], /结束终端 1/)
        }
        await tap(panel, '断开终端')
        if (kind === '持久') {
          await by(p, () => messages.some((m) => m.type === 'end'))
          // CHECK refresh-term-pane-ending
          assert.deepEqual(
            [
              await button(panel, '断开终端').isDisabled(),
              await button(panel, manage(1)).count(),
              await button(panel, '系统键盘').isDisabled(),
              messages.filter((m) => m.type === 'end'),
            ],
            [true, 0, true, [{ type: 'end', instance: instance(1) }]],
          )
          send(last(), { type: 'ended', confirmedAt: 1700000000005 })
        }
        await gone(panel)
        await by(p, () => messages.some((m) => m.type === 'close'))
        // CHECK refresh-term-pane-disconnect
        assert.deepEqual(
          [prompts.length, messages.filter((m) => m.type !== 'resize').map((m) => m.type), binary],
          [kind === '无标记' ? 0 : 2, kind === '持久' ? ['open', 'end', 'close'] : ['open', 'close'], []],
        )
      },
      phone,
      (ws, frame) => {
        if (frame.type !== 'open') return
        if (kind === '持久') managed(ws, 1)
        else ready(ws, kind === '临时' ? { persistent: false } : {})
      },
    ),
  )

test('手机连接中、错误与接回状态的工具栏和输入开关互斥', () =>
  terminal(
    async (ctx) => {
      const { panel, p, header, last, openFrames, binary } = ctx
      await header.tap()
      await by(p, () => openFrames().length === 1)
      const controls = panel.locator('.terminal-keyboard button')
      // CHECK refresh-term-pane-wait
      assert.deepEqual(
        [
          await panel.locator('header').getByText('连接中').count(),
          await panel.locator('.terminal-options').count(),
          await controls.count(),
          await controls.evaluateAll((nodes) => nodes.every((n) => n.disabled)),
          await button(panel, '断开终端').isEnabled(),
        ],
        [1, 0, 7, true, true],
      )
      managed(last(), 1)
      await tap(panel, '命令键盘', '更多按键', 'Alt')
      send(last(), { type: 'error', code: 'connection' })
      await button(panel, '接回终端').waitFor()
      // CHECK refresh-term-pane-error
      assert.deepEqual(
        [
          await panel.locator('header').getByText('已断开').count(),
          await panel.locator('button.manage').count(),
          await panel.locator('.terminal-options').count(),
          await button(panel, '刷新终端状态').count(),
          await reading(panel).count(),
          await field(panel).isDisabled(),
        ],
        [1, 0, 1, 1, 1, true],
      )
      await tap(panel, '接回终端')
      await by(p, () => openFrames().length === 2)
      managed(last(), 1, [slot(1)], { resumed: true })
      await button(panel, manage(1)).waitFor()
      // CHECK refresh-term-pane-recovered
      assert.deepEqual(
        [
          await panel.locator('.terminal-options').count(),
          await reading(panel).count(),
          await focused(panel),
          openFrames().at(-1).instance,
        ],
        [0, 1, true, instance(1)],
      )
      await tap(panel, manage(1))
      assert.equal(await panel.locator('.tools span').innerText(), '已接回持久终端')
      assert.deepEqual(binary, [])
    },
    phone,
    () => {},
  ))

test('手机标题断开可取消未就绪的打开，错误期间从相同标题关闭', () =>
  terminal(
    async (ctx) => {
      const { panel, p, header, last, openFrames, binary, messages } = ctx
      for (const stage of ['pending', 'error']) {
        await header.tap()
        const count = stage === 'pending' ? 1 : 2
        await by(p, () => openFrames().length === count)
        if (stage === 'error') {
          send(last(), { type: 'error', code: 'unsupported' })
          await button(panel, '新建临时终端').waitFor()
        }
        await tap(panel.locator('header'), '断开终端')
        await gone(panel)
        await by(p, () => messages.filter((m) => m.type === 'close').length === count)
        // CHECK refresh-term-pane-header-close
        assert.deepEqual([messages.filter((m) => m.type === 'end').length, binary], [0, []])
      }
    },
    phone,
    () => {},
  ))

test('视口尺寸改变但不跨紧凑阈值时保留命令页，切换桌面后重置，收起并重开也回到阅读', () =>
  terminal(async (ctx) => {
    const { panel, p, binary, header, openFrames } = ctx
    await openReady(ctx)
    await tap(panel, '命令键盘', '更多按键', 'Alt', '123', '更多符号')
    await p.setViewportSize({ width: 820, height: 540 })
    await tick(p)
    // CHECK refresh-term-pane-still
    assert.deepEqual(
      [
        await button(panel, 'Alt').getAttribute('aria-pressed'),
        await button(panel, '更多符号').getAttribute('aria-pressed'),
      ],
      ['true', 'true'],
    )
    await p.setViewportSize({ width: 820, height: 580 })
    await button(panel, '最大化终端').waitFor()
    // CHECK refresh-term-pane-desktop
    assert.deepEqual(
      [
        await panel.locator('.terminal-keyboard').count(),
        await panel.locator('.terminal-options').count(),
        await button(panel, '断开终端').count(),
        await panel.getAttribute('tabindex'),
      ],
      [0, 1, 1, null],
    )
    await p.setViewportSize({ width: 760, height: 680 })
    await reading(panel).waitFor()
    // CHECK refresh-term-pane-compact
    assert.deepEqual(
      [
        await field(panel).count(),
        await focused(field(panel)),
        await panel.locator('.terminal-options').count(),
        await panel.getAttribute('tabindex'),
      ],
      [1, false, 0, '-1'],
    )
    for (const action of ['命令键盘', '系统键盘', manage(1)]) {
      await tap(panel, action, '收起终端')
      await gone(panel)
      await header.tap()
      await tick(p)
      // CHECK refresh-term-pane-reopen
      assert.deepEqual(
        [
          await reading(panel).count(),
          await focused(panel),
          await button(panel, manage(1)).getAttribute('aria-expanded'),
          openFrames().length,
        ],
        [1, true, 'false', 1],
      )
    }
    assert.deepEqual(binary, [])
  }, phone))

test('管理菜单长目录换行和纵向滚动，断线提示限高可滚动', () =>
  terminal(
    async (ctx) => {
      const { panel, p, last, binary } = ctx
      await openReady(ctx)
      await p.setViewportSize({ width: 320, height: 310 })
      await tap(panel, manage(1))
      const options = panel.locator('.terminal-options')
      const dimensions = (loc) =>
        loc.evaluate((el) => ({
          bounded:
            el.clientHeight <=
            (el.closest('.ssh-terminal').clientHeight * parseFloat(getComputedStyle(el).maxHeight)) / 100 + 1,
          wraps: el.scrollWidth <= el.clientWidth + 1,
          tall: el.scrollHeight > el.clientHeight,
          limit: getComputedStyle(el).maxHeight,
          y: getComputedStyle(el).overflowY,
        }))
      // CHECK refresh-term-pane-bounds
      assert.deepEqual(await dimensions(options), {
        bounded: true,
        wraps: true,
        tall: true,
        limit: '45%',
        y: 'auto',
      })
      await options.hover()
      await p.mouse.wheel(0, 120)
      await p.waitForFunction(() => document.querySelector('.terminal-options').scrollTop > 0)
      // CHECK refresh-term-pane-scroll
      assert.ok(await options.evaluate((el) => el.scrollTop > 0))
      send(last(), { type: 'error', code: 'unsupported' })
      await p.setViewportSize({ width: 320, height: 180 })
      const note = panel.locator('.notice')
      await note.waitFor()
      const size = await dimensions(note)
      // CHECK refresh-term-pane-notice
      assert.deepEqual([size.limit, size.bounded, size.y, size.tall], ['25%', true, 'auto', true])
      await note.hover()
      await p.mouse.wheel(0, 120)
      await p.waitForFunction(() => document.querySelector('.ssh-terminal .notice').scrollTop > 0)
      // CHECK refresh-term-pane-alert-scroll
      assert.ok(await note.evaluate((el) => el.scrollTop > 0))
      assert.deepEqual(binary, [])
    },
    phone,
    (ws, frame) => {
      if (frame.type === 'open') managed(ws, 1, [slot(1)], { cwd: '/demo/' + 'abcdef/'.repeat(120) })
    },
  ))
