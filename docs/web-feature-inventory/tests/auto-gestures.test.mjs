import { test, assert, component, mount, emitted, button } from './harness.mjs'
import { workbench, phone, swipe, gone, tick } from './workbench.mjs'

async function frame(t) {
  const p = await component(t, phone)
  await p.emulateMedia({ reducedMotion: 'no-preference' })
  await p.evaluate(async () => {
    await window.mount(
      'workspace/WorkspaceFrame.vue',
      {
        listWidth: 348,
        chatWidth: 100,
        mobile: true,
        mobileChat: true,
        railOpen: false,
        chatScope: 'first',
      },
      { chat: () => Vue.h('div', { class: 'transcript' }, '用于滑动手势的正文') },
      ['chatBack', 'chatMenu', 'previewMenu'],
    )
    const schedule = window.setTimeout
    const cancel = window.clearTimeout
    const tasks = new Map()
    let next = -1
    window.setTimeout = (fn, ms, ...args) => {
      if (![160, 167, 210].includes(ms)) return schedule(fn, ms, ...args)
      const id = next--
      tasks.set(id, { fn, ms })
      return id
    }
    window.clearTimeout = (id) => {
      if (!tasks.delete(id)) cancel(id)
    }
    window.advance = () => {
      const active = [...tasks.values()]
      tasks.clear()
      active.forEach(({ fn }) => fn())
      return active.map(({ ms }) => ms)
    }
  })
  const area = p.locator('.transcript')
  const status = () =>
    p
      .locator('.workspace')
      .evaluate((node) => [node.dataset.swipe ?? null, node.style.getPropertyValue('--slide-time')])
  return { p, area, status, advance: () => p.evaluate(() => advance()) }
}

test('聊天菜单提交过渡尚未结束时，反向第二次起滑不抢走原先动作', async (t) => {
  const { p, area, status, advance } = await frame(t)
  await swipe(area, 260, -160)
  assert.deepEqual(await status(), ['menu', '167ms'])
  await swipe(area, 70, 160)
  // CHECK auto-swipe-commit
  assert.deepEqual(await status(), ['menu', '167ms'])
  assert.deepEqual(await emitted(p), [['previewMenu', true]])
  assert.deepEqual(await advance(), [167])
  assert.deepEqual(await emitted(p), [['previewMenu', true], ['previewMenu', false], ['chatMenu']])
  assert.deepEqual(await status(), [null, ''])
  await swipe(area, 70, 160)
  assert.deepEqual(await advance(), [210])
  assert.deepEqual((await emitted(p)).at(-1), ['chatBack'])
})

test('滑动回弹时忽略新起点，过渡结束后重新响应', async (t) => {
  const { p, area, status, advance } = await frame(t)
  await swipe(area, 260, -32)
  assert.deepEqual(await status(), ['menu', '160ms'])
  await swipe(area, 70, 160)
  // CHECK auto-swipe-rebound
  assert.deepEqual(await status(), ['menu', '160ms'])
  assert.deepEqual(await advance(), [160])
  assert.deepEqual(await emitted(p), [
    ['previewMenu', true],
    ['previewMenu', false],
  ])
  await swipe(area, 70, 160)
  assert.deepEqual(await advance(), [210])
  assert.deepEqual((await emitted(p)).at(-1), ['chatBack'])
})

for (const phase of ['start', 'move', 'end']) {
  test('聊天文字选区在 ' + phase + ' 阶段阻止导航', async (t) => {
    const { p, area, status, advance } = await frame(t)
    await area.evaluate((node, phase) => {
      const select = () => getSelection().selectAllChildren(node)
      if (phase === 'start') select()
      else node.addEventListener('touch' + phase, select, { once: true })
    }, phase)
    await swipe(area, 260, -160)
    if (phase === 'start') {
      // CHECK auto-swipe-selected
      assert.deepEqual(await advance(), [])
      assert.deepEqual(await emitted(p), [])
    } else if (phase === 'move') {
      // CHECK auto-swipe-select-moving
      assert.deepEqual(await status(), [null, ''])
      assert.deepEqual(await advance(), [])
      assert.deepEqual(await emitted(p), [])
    } else {
      // CHECK auto-swipe-select-end
      assert.deepEqual(await status(), ['menu', '160ms'])
      assert.deepEqual(await advance(), [160])
      assert.deepEqual(await emitted(p), [
        ['previewMenu', true],
        ['previewMenu', false],
      ])
    }
    assert.equal(await p.evaluate(() => getSelection().toString()), '用于滑动手势的正文')
  })
}

test('已打开快捷区时区分原行和其他行起手的右滑，先处理捕获阶段的按下', () =>
  workbench(
    async ({ page: p, sessionRow }) => {
      const source = sessionRow('项目 A')
      const actions = source.locator('.row-quick-actions')
      const drawer = p.locator('.rail-drawer')
      const press = (row) =>
        row.locator('.thread-row').dispatchEvent('pointerdown', {
          pointerId: 104,
          isPrimary: true,
          pointerType: 'touch',
          button: 0,
          bubbles: true,
          cancelable: true,
        })
      await source.locator('.row-more').tap()
      await actions.waitFor()
      await press(source)
      await swipe(source.locator('.thread-row'), 80, 155)
      await gone(actions)
      // CHECK auto-slide-origin
      assert.equal(await drawer.count(), 0)
      await source.locator('.row-more').tap()
      await actions.waitFor()
      const other = sessionRow('辅助项目')
      await press(other)
      // CHECK auto-slide-outside
      await gone(actions)
      assert.equal(await drawer.count(), 0)
      await swipe(other.locator('.thread-row'), 80, 155)
      await drawer.waitFor()
      assert.equal(await actions.count(), 0)
    },
    { ...phone, holdVersions: () => true },
  ))

test('账户底部菜单监听子节点的非冒泡滚动，关闭后不再重算位置', async (t) => {
  const p = await component(t)
  await mount(p, 'AccountMenu.vue', { name: 'sample', roleLabel: '成员', footer: 'compact' })
  const trigger = button(p, '用户账户菜单')
  await trigger.evaluate((el) => {
    window.leftEdge = 90
    window.reads = 0
    el.getBoundingClientRect = () => {
      window.reads++
      return new DOMRect(leftEdge, 520, 30, 30)
    }
  })
  await trigger.press('Enter')
  const menu = p.getByRole('menu')
  await menu.waitFor()
  await tick(p)
  assert.equal(await menu.evaluate((el) => el.style.left), '90px')
  const scroll = async (x) => {
    await trigger.evaluate((el, x) => {
      window.leftEdge = x
      el.dispatchEvent(new Event('scroll', { bubbles: false }))
      el.dispatchEvent(new Event('scroll', { bubbles: false }))
    }, x)
    await tick(p)
  }
  const count = () => p.evaluate(() => reads)
  const before = await count()
  await scroll(134)
  // CHECK auto-avatar-scroll
  assert.equal(await menu.evaluate((el) => el.style.left), '134px')
  assert.equal(await count(), before + 1)
  await p.keyboard.press('Escape')
  await gone(menu)
  const closed = await count()
  await scroll(174)
  assert.equal(await count(), closed)
})

test('会话菜单捕获内部滚动并跟随锚点，触发按钮卸载时只取消定位样式', async (t) => {
  const p = await component(t)
  await p.evaluate(async () => {
    window.anchor = document.createElement('button')
    document.body.append(anchor)
    window.anchorX = 500
    anchor.getBoundingClientRect = () => new DOMRect(anchorX, 110, 30, 25)
    await window.mount(
      'workspace/SessionMenuFrame.vue',
      {
        title: '示例',
        environment: '模拟',
        anchor,
      },
      {},
      ['close'],
    )
  })
  const dialog = p.getByRole('dialog', { name: '会话管理' })
  const style = () =>
    dialog.evaluate((el) => [
      el.style.left,
      el.style.top,
      el.parentElement.classList.contains('session-menu-anchored'),
    ])
  const scroll = () => dialog.locator('.dialog-body').dispatchEvent('scroll', { bubbles: false })
  await tick(p)
  assert.deepEqual(await style(), ['170px', '143px', true])
  await p.evaluate(() => {
    window.anchorX = 580
  })
  await scroll()
  await tick(p)
  // CHECK auto-menu-scroll
  assert.deepEqual(await style(), ['250px', '143px', true])
  await p.evaluate(() => anchor.remove())
  await scroll()
  await tick(p)
  // CHECK auto-menu-no-anchor
  assert.deepEqual(await style(), ['', '', false])
  assert.ok(await dialog.isVisible())
  assert.deepEqual(await emitted(p), [])
})

test('过高候选第一次按回车先对齐顶部，第二次确认不要求整项同时可见', async (t) => {
  const p = await component(t)
  await mount(
    p,
    'InteractionOptions.vue',
    {
      label: '示例',
      disabled: false,
      active: 'selected',
      options: [{ value: 'selected', label: '示例候选' }],
    },
    ['confirm'],
  )
  await p.evaluate(() => {
    const box = document.getElementById('app')
    box.className = 'dialog-body'
    box.style.cssText =
      'display:block;position:fixed;top:40px;left:30px;width:220px;height:80px;overflow:auto;padding:0;margin:0'
    const group = box.querySelector('[role=group]')
    group.style.cssText = 'display:block;padding-top:120px;margin:0'
    const choice = group.querySelector('button')
    choice.style.cssText = 'display:block;height:190px;margin:0'
  })
  const group = p.getByRole('group')
  await group.evaluate((el) => el.focus({ preventScroll: true }))
  const submit = () => p.keyboard.press('Enter')
  await submit()
  const [scroll, top, extra] = await p.evaluate(() => {
    const box = document.getElementById('app')
    const a = box.getBoundingClientRect()
    const b = box.querySelector('button').getBoundingClientRect()
    return [box.scrollTop, b.top - a.top, b.bottom - a.bottom]
  })
  // CHECK auto-choice-tall
  assert.ok(scroll > 0 && Math.abs(top) <= 1 && extra > 0)
  assert.deepEqual(await emitted(p), [])
  await submit()
  assert.deepEqual(await emitted(p), [['confirm', 'selected']])
})
