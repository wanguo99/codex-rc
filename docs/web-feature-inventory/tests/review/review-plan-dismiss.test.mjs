import { assert, button, focused, test } from '../harness.mjs'
import { gone, phone, swipe, tick, workbench } from '../workbench.mjs'

const dialog = (p, name = '工作计划') => p.getByRole('dialog', { name, exact: true })
const toggle = (p) => button(p.locator('.chat-header'), '工作计划')
const tap = (touch, target, options) => (touch ? target.tap(options) : target.click(options))
const draft = '计划外的草稿'
const fixture = async (ctx) => {
  const { page, a, versions } = ctx
  a.proposalRevision = 'b'.repeat(64)
  ctx.details = []
  ctx.goals = []
  await page.route('**/threads/shared/details?*', (route) => {
    const section = new URL(route.request().url()).searchParams.get('section')
    ctx.details.push(section)
    return route.fulfill({
      json: {
        targetId: 'east',
        threadId: a.id,
        epoch: versions.east.epoch,
        thread: a,
        goal: { goal: null },
        proposal: { text: '## 本地方案\n\n核对执行步骤。', revision: a.proposalRevision, truncated: false },
      },
    })
  })
  await page.route('**/threads/shared/goal', (route) => {
    ctx.goals.push(route.request().method())
    return route.fulfill({ status: 409, json: { detail: '未预期的测试修改' } })
  })
}

const openChat = async ({ page: p, open, input }) => {
  await open()
  await p.getByText('项目 A 最近消息', { exact: true }).waitFor()
  await input.fill(draft)
}
const launch = async (p, touch) => {
  await tap(touch, toggle(p))
  await dialog(p).getByRole('heading', { name: '本地方案' }).waitFor()
}

const ready = (p) => dialog(p).getByRole('heading', { name: '本地方案' })
const title = (p) => p.locator('.chat-heading h2')
const more = (p) => button(p, '当前会话更多操作')
const recent = (p) => p.getByText('项目 A 最近消息', { exact: true })
const closed = (p) => p.locator('.plan-window').waitFor({ state: 'detached' })
const keep = async (ctx) => {
  assert.deepEqual(ctx.goals, [])
  assert.deepEqual(ctx.interactionWrites, [])
  assert.deepEqual(ctx.commandWrites, [])
  assert.deepEqual(ctx.lifecycleWrites, [])
  assert.deepEqual(ctx.settingsWrites, [])
  assert.equal(await ctx.input.inputValue(), draft)
}
const unchanged = async (p) => {
  await tick(p)
  assert.equal(await toggle(p).getAttribute('aria-expanded'), 'true')
  assert.ok(await ready(p).isVisible())
  assert.equal(await p.locator('.workspace.chat-fullscreen').count(), 0)
}

const spots = (p, touch) => [
  ['消息正文', p.getByText('项目 A 最近消息', { exact: true }), 4, 4],
  ['消息区留白', p.locator('.chat .transcript'), touch ? 2 : 15, 16],
  ['标题', p.locator('.chat-heading h2')],
  ['头像', p.locator('.chat-avatar')],
  ['运行状态', p.locator('.chat-sub > span').first()],
  ['设备', p.locator('.chat-device')],
  ['计划状态行', p.locator('.composer-status')],

  ['会话状态栏', p.locator('.session-status-bar'), touch ? 310 : 18, touch ? 15 : 2],
  ...(touch
    ? []
    : [
        ['输入区留白', p.locator('.chat .composer'), 18, 2],
        ['实时状态', p.locator('.live-label')],
        ['列表标题', p.locator('.list-heading h2')],
        ['列表空白', p.locator('.thread-list'), 100, 400],
        ['工具栏标志', p.locator('.rail-brand .brandmark')],
        ['工具栏空白', p.locator('.tool-rail'), 4, 390],
      ]),
]

for (const touch of [false, true]) {
  const screen = touch ? '手机' : '桌面'
  const run = (label, fn, before = fixture) =>
    test('计划浮窗 · ' + screen + ' · ' + label, () =>
      workbench(
        async (ctx) => {
          await openChat(ctx)
          await fn(ctx)
        },
        touch ? phone : {},
        before,
      ),
    )

  run('实际命中各区的非控件位置后关闭并保留草稿', async (ctx) => {
    const { page: p, details } = ctx
    const locations = spots(p, touch)
    for (const [name, target, x, y] of locations) {
      await launch(p, touch)
      if (touch) await button(dialog(p), '缩小工作计划').tap()
      // 手机上浏览器会把部分轻点转交邻近按钮。确认真正收到 click 的是本项。
      await target.evaluate((el) => {
        window.hitTarget = false
        el.addEventListener(
          'click',
          (e) => {
            window.hitTarget = e.target === el
          },
          { capture: true, once: true },
        )
      })
      await tap(touch, target, x ? { position: { x, y } } : undefined)
      // CHECK plan-dismiss-target
      assert.equal(await p.evaluate(() => window.hitTarget), true, name)
      await closed(p)
      // CHECK plan-dismiss-spot
      assert.equal(await toggle(p).getAttribute('aria-expanded'), 'false', name)
      assert.equal(await p.locator('.session-layers').count(), 0, name)
      assert.equal(await p.locator('.workspace.chat-fullscreen').count(), 0, name)
      assert.equal(await focused(toggle(p)), false, name)
      assert.equal(await ctx.input.inputValue(), draft, name)
    }
    assert.deepEqual(
      details,
      locations.map(() => 'plan'),
    )
    await keep(ctx)
  })

  const openMenu = async (p, all, action) => {
    await tap(touch, button(p, '当前会话更多操作'))
    const menu = dialog(p, '会话管理')
    if (!touch && all) await button(menu, '展开全部操作').click()
    const region = menu.getByRole('region', { name: all ? '全部操作' : '常用操作' })
    await tap(touch, button(region, action))
  }

  run('从输入区、两个菜单分组或目标详情进入，关闭后不退回来源', async (ctx) => {
    const { page: p, details } = ctx
    for (const name of ['查看计划', '常用操作', '全部操作', '任务目标']) {
      details.splice(0)
      const direct = name === '查看计划'
      const anchor = direct ? button(p, '查看计划') : more(p)
      if (direct) await tap(touch, anchor)
      else {
        await openMenu(p, name === '全部操作', name === '任务目标' ? '任务目标' : '工作计划')
        if (name === '任务目标') await tap(touch, button(dialog(p, '任务目标'), '查看工作计划'))
      }
      await ready(p).waitFor()
      // CHECK plan-dismiss-origin
      assert.equal(await p.locator('.session-menu-scrim[inert]').count(), direct ? 0 : 1, name)
      await tap(touch, title(p))
      await closed(p)
      await tick(p)
      // CHECK plan-dismiss-history
      assert.equal(await p.locator('.session-layers,.session-menu-scrim').count(), 0, name)
      assert.equal(await dialog(p, '任务目标').count(), 0, name)
      assert.equal(await dialog(p, '会话管理').count(), 0, name)
      // CHECK plan-dismiss-menu-focus
      assert.equal(await focused(anchor), !direct, name)
      assert.equal(await p.locator('.workspace.chat-fullscreen').count(), 0, name)
      assert.deepEqual(details, name === '任务目标' ? ['goal', 'plan'] : ['plan'], name)
    }
    await keep(ctx)
  })

  run('点击计划内容、消息复制按钮、输入区查看计划或编辑框不收起', async (ctx) => {
    const { page: p, input, chat, details } = ctx
    await p.evaluate(() =>
      Object.defineProperty(navigator, 'clipboard', {
        value: {
          writeText: async (value) => {
            window.copied = value
          },
        },
        configurable: true,
      }),
    )
    await launch(p, touch)
    await tap(touch, ready(p))
    // CHECK plan-dismiss-inside
    assert.equal(await toggle(p).getAttribute('aria-expanded'), 'true')
    if (touch) await button(dialog(p), '缩小工作计划').tap()
    await tap(touch, chat.locator('.copy-message').last())
    await unchanged(p)
    // CHECK plan-dismiss-copy
    assert.equal(await p.evaluate(() => window.copied), '项目 A 最近消息')
    const view = button(p, '查看计划')
    await tap(touch, view)
    await unchanged(p)
    // CHECK plan-dismiss-view-button
    assert.equal(await focused(view), true)
    await tap(touch, input)
    await unchanged(p)
    // CHECK plan-dismiss-textarea
    assert.equal(await focused(input), true)
    if (!touch) {
      const handle = p.locator('.list-resize-handle')
      await handle.click()
      await unchanged(p)
      // CHECK plan-dismiss-separator
      assert.equal(await handle.getAttribute('tabindex'), '0')
    }
    assert.deepEqual(details, ['plan'])
    await keep(ctx)
  })

  run('文字仍有选区或浏览器暂时无法提供选区时不关窗', async (ctx) => {
    const { page: p } = ctx
    await launch(p, touch)
    // 在 click 派发时保留 Range，避免指针按下的默认动作先折叠选区。
    const selected = await recent(p).evaluate((el) => {
      const selection = getSelection()
      const r = document.createRange()
      r.selectNodeContents(el)
      selection.removeAllRanges()
      selection.addRange(r)
      el.click()
      return selection.toString()
    })
    await unchanged(p)
    // CHECK plan-dismiss-selection
    assert.equal(selected, '项目 A 最近消息')
    await title(p).dispatchEvent('click')
    await unchanged(p)
    assert.equal(await p.evaluate(() => getSelection().toString()), selected)
    await title(p).evaluate((el) => {
      getSelection().removeAllRanges()
      const original = window.getSelection
      try {
        window.getSelection = () => null
        el.click()
      } finally {
        window.getSelection = original
      }
    })
    await unchanged(p)
    // CHECK plan-dismiss-missing-selection
    assert.equal(await p.evaluate(() => getSelection().isCollapsed), true)
    await tap(touch, title(p))
    await closed(p)
    assert.equal(await p.locator('.session-layers').count(), 0)
    await keep(ctx)
  })

  run('模型设置在上层时计划隐藏且忽略背景冒泡，关闭上层后仍能收起', async (ctx) => {
    const { page: p, details } = ctx
    await launch(p, touch)
    if (touch) await button(dialog(p), '缩小工作计划').tap()
    await tap(touch, button(p, /模型与权限：/))
    await dialog(p, '模型与权限设置').waitFor()
    // CHECK plan-dismiss-modal
    assert.equal(await p.locator('.chat[inert]').count(), 1)
    assert.equal(await p.locator('.session-layers[inert] .plan-window').count(), 1)
    assert.ok(await p.locator('.plan-window').isHidden())
    // 测试脚本派发到 inert 背景以单独验证工作台的防护条件。
    await title(p).dispatchEvent('click')
    await tick(p)
    assert.equal(await p.locator('.session-layers[inert] .plan-window').count(), 1)
    await tap(touch, button(p, '关闭模型与权限设置'))
    await ready(p).waitFor()
    assert.deepEqual(details, ['plan'])
    await tap(touch, title(p))
    await closed(p)
    assert.equal(await p.locator('.session-layers').count(), 0)
    await keep(ctx)
  })

  run('从菜单打开后点击可聚焦的消息区，保留落点焦点', async (ctx) => {
    const { page: p, chat } = ctx
    await openMenu(p, false, '工作计划')
    await ready(p).waitFor()
    await tap(touch, chat, { position: { x: touch ? 2 : 15, y: 16 } })
    await closed(p)
    await tick(p)
    // CHECK plan-dismiss-kept-focus
    assert.equal(await focused(chat), true)
    assert.equal(await focused(more(p)), false)
    assert.equal(await p.locator('.session-menu-scrim').count(), 0)
    await keep(ctx)
  })

  run('阅读全屏只关闭计划，不展开输入区也不退出全屏', async (ctx) => {
    const { page: p, chat, details } = ctx
    if (touch) {
      await chat.tap({ position: { x: 2, y: 45 } })
      await p.locator('.workspace.chat-reading').waitFor()
      await swipe(chat, 300, -184)
      await button(dialog(p, '会话管理').locator('.interactions'), '工作计划').tap()
      await ready(p).waitFor()
    } else {
      await button(p, '窗口内全屏').click()
      await button(p, '收起输入区').click()
      await launch(p, false)
    }
    const full = p.locator('.workspace.chat-fullscreen.chat-reading')
    await full.waitFor()
    const box = await chat.boundingBox()
    await tap(touch, chat, { position: { x: touch ? 2 : 24, y: 30 } })
    await closed(p)
    await tick(p)
    // CHECK plan-dismiss-fullscreen
    assert.equal(await full.count(), 1)
    assert.deepEqual(await chat.boundingBox(), box)
    assert.equal(await ctx.input.isVisible(), false)
    assert.equal(await p.locator('.session-layers').count(), 0)
    assert.deepEqual(details, ['plan'])
    await keep(ctx)
  })

  run(
    '同屏待交互优先保留，本次操作不二次关闭也不改变布局',
    async (ctx) => {
      const { page: p, chat } = ctx
      const approval = button(p.locator('.interaction-window-stack'), '同意本次')
      await approval.waitFor()
      await launch(p, touch)
      assert.ok(await approval.isVisible())
      const options = { position: { x: touch ? 2 : 15, y: 16 } }
      await tap(touch, chat, options)
      await closed(p)
      // CHECK plan-dismiss-interaction
      assert.ok(await approval.isVisible())
      assert.equal(await p.locator('.workspace.chat-fullscreen').count(), 0)
      const nonTranscript = touch
        ? [title(p)]
        : [title(p), p.locator('.list-heading h2'), p.locator('.rail-brand .brandmark')]
      for (const target of nonTranscript) {
        await tap(touch, target)
        await tick(p)
        // CHECK plan-dismiss-absent
        assert.ok(await approval.isVisible())
        assert.equal(await p.locator('.workspace.chat-fullscreen').count(), 0)
      }
      await tap(touch, chat, options)
      await gone(approval)
      assert.equal(await p.locator('.workspace.chat-fullscreen').count(), 0)
      await keep(ctx)
    },
    async (ctx) => {
      ctx.updateAttention(true, undefined, false)
      await fixture(ctx)
    },
  )

  run('读取计划尚未返回时关闭，中止本次读取后仍可重新打开', async (ctx) => {
    const { page: p, details } = ctx
    let release
    const gate = new Promise((resolve) => {
      release = resolve
    })
    const path = '**/threads/shared/details?*'
    await p.route(
      path,
      async (route) => {
        await gate
        await route.abort('aborted')
      },
      { times: 1 },
    )
    const pending = p.waitForRequest(path)
    await tap(touch, toggle(p))
    const request = await pending
    const failed = p.waitForEvent('requestfailed', { predicate: (r) => r === request })
    try {
      await dialog(p).waitFor()
      assert.equal(new URL(request.url()).searchParams.get('section'), 'plan')
      await tap(touch, title(p))
      await closed(p)
      // CHECK plan-dismiss-cancel-read
      assert.equal((await failed).failure().errorText, 'net::ERR_ABORTED')
      assert.equal(await p.locator('.session-layers').count(), 0)
    } finally {
      release()
    }
    await launch(p, touch)
    assert.deepEqual(details, ['plan'])
    await keep(ctx)
  })

  run('阻止默认行为、非元素目标以及带交互语义的祖先不触发收起', async (ctx) => {
    const { page: p } = ctx
    await launch(p, touch)
    await title(p).evaluate((el) => {
      el.addEventListener('click', (e) => e.preventDefault(), { once: true })
      el.click()
    })
    await unchanged(p)
    // CHECK plan-dismiss-prevented
    assert.equal(await p.locator('.plan-window').count(), 1)
    const text = await title(p).evaluate((el) => {
      const node = el.firstChild
      node.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }))
      return node.nodeType
    })
    await unchanged(p)
    // CHECK plan-dismiss-text-node
    assert.equal(text, 3)
    // 合成后代仅用于核实事件筛选器，不向清单增添并不存在的控件。
    for (const [tag, attr, value] of [
      ['button'],
      ['a'],
      ['input'],
      ['textarea'],
      ['select'],
      ['label'],
      ['summary'],
      ['div', 'contenteditable', 'false'],
      ['span', 'role', 'button'],
      ['span', 'role', 'switch'],
      ['span', 'role', 'link'],
      ['span', 'tabindex', '-1'],
    ]) {
      await title(p).evaluate(
        (el, [tag, attr, value]) => {
          const host = document.createElement(tag)
          if (attr) host.setAttribute(attr, value)
          el.append(host)
          const nested = ['input', 'textarea', 'select'].includes(tag)
            ? host
            : host.appendChild(document.createElement('span'))
          try {
            nested.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }))
          } finally {
            host.remove()
          }
        },
        [tag, attr, value],
      )
      await tick(p)
      // CHECK plan-dismiss-selector
      assert.equal(await toggle(p).getAttribute('aria-expanded'), 'true', [tag, attr, value].join(' '))
    }
    await tap(touch, title(p))
    await closed(p)
    assert.equal(await p.locator('.session-layers').count(), 0)
    await keep(ctx)
  })

  if (!touch)
    run('系统设置打开时点外露的工具栏标志不会关闭挂起计划', async (ctx) => {
      const { page: p, details } = ctx
      await launch(p, false)
      await button(p, '系统设置').click()
      await dialog(p, '系统设置').waitFor()
      const hidden = p.locator('.session-layers[inert] .plan-window')
      assert.ok(await hidden.isHidden())
      await p.locator('.rail-brand .brandmark').click()
      await tick(p)
      // CHECK plan-dismiss-panel
      assert.equal(await hidden.count(), 1)
      assert.ok(await dialog(p, '系统设置').isVisible())
      await button(p, '系统设置').click()
      await ready(p).waitFor()
      assert.deepEqual(details, ['plan'])
      await p.locator('.rail-brand .brandmark').click()
      await closed(p)
      assert.equal(await p.locator('.session-layers').count(), 0)
      await keep(ctx)
    })
  if (touch)
    run('聊天态不能点列表或侧栏，返回列表时先撤销计划', async (ctx) => {
      const { page: p } = ctx
      await launch(p, true)
      // CHECK plan-dismiss-mobile-regions
      assert.equal(await p.locator('.sessions[inert]').count(), 1)
      assert.equal(await p.locator('.tool-rail').count(), 0)
      assert.equal(await button(p, '展开导航侧栏').count(), 0)
      await button(p, '返回会话列表').tap()
      await closed(p)
      await button(p, '展开导航侧栏').tap()
      await p.locator('.rail-drawer').waitFor()
      assert.equal(await p.locator('.session-layers').count(), 0)
      assert.equal(await p.locator('.chat[inert]').count(), 1)
      assert.deepEqual(ctx.goals, [])
    })

  const withUpdate = async (ctx) => {
    await fixture(ctx)
    Object.assign(ctx.a, {
      collaborationMode: 'default',
      modeRevision: '1'.repeat(32),
      proposalPending: false,
    })
    ctx.controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
  }
  for (const submitted of [false, true])
    run(
      submitted
        ? '已派发更新工作计划，外部关闭不撤销也不重发'
        : '更新工作计划预检尚未返回，外部关闭中止发消息',
      async (ctx) => {
        const { page: p, commandRecords, commandWrites } = ctx
        await launch(p, touch)
        const update = button(dialog(p), '更新工作计划')
        const path = '**/threads/shared/' + (submitted ? 'messages' : 'control')
        const { promise, resolve } = Promise.withResolvers()
        await p.route(
          path,
          async (route) => {
            await promise
            await route.fallback()
          },
          { times: 1 },
        )
        try {
          const first = p.waitForRequest(path)
          await tap(touch, update)
          const request = await first
          await button(dialog(p), '正在发送…').waitFor()
          const settled = submitted
            ? p.waitForResponse((r) => r.request() === request)
            : p.waitForEvent('requestfailed', { predicate: (r) => r === request })
          await tap(touch, title(p))
          await closed(p)
          if (submitted) {
            resolve()
            const response = await settled
            await response.finished()
            // CHECK plan-dismiss-submitted
            assert.equal(response.status(), 200)
            assert.equal(commandWrites.length, 1)
            assert.equal(commandWrites[0].action, 'message')
            assert.equal(
              commandRecords.find((r) => r.operationId === request.postDataJSON().operationId)?.state,
              'confirmed',
            )
          } else {
            // CHECK plan-dismiss-preflight
            assert.equal((await settled).failure().errorText, 'net::ERR_ABORTED')
            resolve()
            await keep(ctx)
          }
          await launch(p, touch)
          await button(dialog(p), '更新工作计划').waitFor()
          assert.equal(commandWrites.length, submitted ? 1 : 0)
          assert.equal(await ctx.input.inputValue(), draft)
          assert.deepEqual(ctx.goals, [])
          assert.deepEqual(ctx.settingsWrites, [])
          assert.deepEqual(ctx.interactionWrites, [])
          assert.deepEqual(ctx.lifecycleWrites, [])
        } finally {
          resolve()
        }
      },
      withUpdate,
    )

  test('计划浮窗 · ' + screen + ' · 历史会话的恢复栏空白只关窗，不恢复会话', () =>
    workbench(
      async (ctx) => {
        const { page: p } = ctx
        const reads = []
        await p.route('**/targets/west/threads/older-id/details*', (route) => {
          reads.push(new URL(route.request().url()).searchParams.get('section'))
          return route.fulfill({
            json: {
              targetId: 'west',
              epoch: ctx.versions.west.epoch,
              threadId: 'older-id',
              thread: { ...ctx.row('older-id', '历史项目'), attached: false, status: 'notLoaded' },
              lastPlan: { turnId: 'older', steps: [{ step: '合成阶段', status: 'completed' }] },
              lastPlanConfirmedAt: Date.UTC(2026, 4, 24, 12),
            },
          })
        })
        await tap(touch, button(p, '加载更多会话 · west'))
        await tap(touch, ctx.sessionRow('历史项目').locator('.thread-row'))
        const resume = button(p, '恢复会话')
        await resume.waitFor()
        await openMenu(p, false, '工作计划')
        const plan = dialog(p)
        await plan.getByText(/历史 · 上次确认/).waitFor()
        if (touch) await button(plan, '缩小工作计划').tap()
        const bar = p.locator('.reader-lifecycle')
        await bar.evaluate((el) => {
          el.addEventListener(
            'click',
            (e) => {
              window.blank = e.target === el
            },
            { capture: true, once: true },
          )
        })
        await tap(touch, bar, { position: { x: 24, y: 12 } })
        // CHECK plan-dismiss-history-only
        assert.equal(await p.evaluate(() => window.blank), true)
        await closed(p)
        assert.equal(await p.locator('.session-layers').count(), 0)
        assert.ok(await resume.isVisible())
        assert.deepEqual(reads, ['plan'])
        assert.deepEqual(ctx.lifecycleWrites, [])
        assert.deepEqual(ctx.commandWrites, [])
      },
      touch ? phone : {},
    ),
  )
}

test('计划浮窗 · 手机 · 用合成点击单独核对抽屉状态的收起保护', () =>
  workbench(
    async (ctx) => {
      const { page: p, sessionRow, details } = ctx
      const row = sessionRow('项目 A').locator('.thread-row')
      await row.waitFor()
      await button(p, '展开导航侧栏').tap()
      await p.locator('.rail-scrim').waitFor()
      // 普通操作会被 inert 和移动布局拦住，只向隔离夹具派发冒泡事件。
      await row.dispatchEvent('click')
      await p.locator('.chat-header .plan-toggle').dispatchEvent('click')
      const hidden = p.locator('.session-layers[inert] .plan-window')
      await hidden.waitFor({ state: 'attached' })
      await title(p).dispatchEvent('click')
      await p.locator('.rail-brand .brandmark').dispatchEvent('click')
      await tick(p)
      // CHECK plan-dismiss-drawer
      assert.equal(await hidden.count(), 1)
      assert.ok(await hidden.isHidden())
      assert.equal(await p.locator('.chat[inert]').count(), 1)
      assert.ok(await p.locator('.rail-scrim').isVisible())
      await p.locator('.rail-scrim').tap({ position: { x: 374, y: 460 } })
      await ready(p).waitFor()
      assert.deepEqual(details, ['plan'])
      await title(p).tap()
      await closed(p)
      assert.equal(await p.locator('.session-layers').count(), 0)
      assert.deepEqual(ctx.goals, [])
    },
    phone,
    fixture,
  ))
