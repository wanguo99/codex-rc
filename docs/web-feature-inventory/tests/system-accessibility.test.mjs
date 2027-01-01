import { test, assert, component, button, field, active } from './harness.mjs'
import { workbench, phone, tick } from './workbench.mjs'

test('操作系统减少动效时切换送达标记、滚动与抽屉过渡', async (t) => {
  const p = await component(t, { ...phone, reducedMotion: 'reduce' })
  await p.evaluate(() => {
    document.querySelector('#app').innerHTML =
      '<div class="workspace"><div class="rail rail-drawer"></div><div class="message-delivery" data-state="submitting"></div></div>'
  })
  const measure = () =>
    p.evaluate(() => {
      const a = getComputedStyle(document.querySelector('.message-delivery'))
      const b = getComputedStyle(document.querySelector('.rail'))
      return [a.animationName, a.transitionDuration, a.scrollBehavior, a.borderStyle, b.animationName]
    })
  const reduced = await measure()
  // CHECK sys-motion
  assert.deepEqual(reduced, ['none', '0s', 'auto', 'dotted', 'none'])
  await p.locator('.message-delivery').evaluate((el) => (el.dataset.state = 'awaiting_confirmation'))
  assert.deepEqual(await measure(), reduced)
  await p.emulateMedia({ reducedMotion: 'no-preference' })
  const regular = await measure()
  // CHECK sys-motion-full
  assert.deepEqual([regular[0], regular[4]], ['scan-spin', 'rail-enter'])
})

test('键盘焦点轮廓、页签与面板引用、图标语义和侧栏当前状态', () =>
  workbench(async ({ page: p }) => {
    const rail = p.locator('.tool-rail')
    const settings = button(rail, '系统设置')
    const link = rail.getByRole('link', { name: 'GitHub 仓库（新标签页）' })
    // CHECK sys-icon
    assert.equal(await link.locator('svg').getAttribute('aria-hidden'), 'true')
    await settings.focus()
    await p.keyboard.press('Tab')
    await p.keyboard.press('Shift+Tab')
    await active(settings)
    // CHECK sys-key-focus
    assert.ok(
      await settings.evaluate(
        (el) => el.matches(':focus-visible') && parseFloat(getComputedStyle(el).outlineWidth) >= 2,
      ),
    )
    await settings.press('Enter')
    const panel = p.getByRole('dialog', { name: '系统设置' })
    const selected = panel.getByRole('tab', { selected: true })
    await selected.waitFor()
    // CHECK sys-nav-state
    assert.deepEqual(
      await settings.evaluate((el) => [
        el.getAttribute('aria-current'),
        el.getAttribute('aria-expanded'),
        el.getAttribute('aria-haspopup'),
      ]),
      ['page', 'true', 'dialog'],
    )
    for (const tab of await panel.getByRole('tab').all()) {
      await tab.press('Space')
      await tick(p)
      // CHECK sys-tab-a11y
      assert.deepEqual(
        await tab.evaluate((el) => {
          const region = document.getElementById(el.getAttribute('aria-controls'))
          return [
            el.tabIndex,
            el.getAttribute('aria-selected'),
            region.getAttribute('role'),
            region.getAttribute('aria-labelledby') === el.id,
            region.getClientRects().length > 0,
          ]
        }),
        [0, 'true', 'tabpanel', true, true],
      )
    }
    await selected.press('Escape')
    await active(settings)
  }))

for (const [title, viewport] of [
  ['竖屏', phone.viewport],
  ['横屏', { width: 844, height: 390 }],
]) {
  test('触摸' + title + '保留可缩放视口、输入字号、页签和操作区', () =>
    workbench(
      async ({ page: p }) => {
        const viewport = await p.locator('meta[name=viewport]').getAttribute('content')
        // CHECK sys-touch-zoom
        assert.doesNotMatch(viewport, /user-scalable\s*=\s*(?:no|0)|maximum-scale\s*=/)
        await button(p, '展开导航侧栏').tap()
        await button(p, '系统设置').tap()
        const dialog = p.getByRole('dialog', { name: '系统设置' })
        const number = field(dialog, '正文宽度百分比')
        await number.waitFor()
        for (const f of [number, field(dialog, '主题')]) {
          // CHECK sys-touch-size
          assert.equal(await f.evaluate((el) => getComputedStyle(el).fontSize), '16px')
        }
        const save = button(dialog, '保存设置')
        const close = button(dialog, '关闭设置')
        const bounds = async (el) =>
          el.evaluate((e) => {
            const r = e.getBoundingClientRect()
            return r.left >= 0 && r.top >= 0 && r.bottom <= innerHeight + 1 && r.right <= innerWidth + 1
          })
        // CHECK sys-touch-actions
        assert.ok(
          (await bounds(save)) && (await bounds(close)),
          JSON.stringify([await save.boundingBox(), await close.boundingBox()]),
        )
        const box = await close.boundingBox()
        const side = title === '横屏' ? 34 : 36
        // CHECK sys-touch-close
        assert.deepEqual([box.height, box.width], [side, side])
        if (title === '竖屏') assert.ok((await save.boundingBox()).height >= 44)
        await close.tap()
      },
      { ...phone, viewport },
    ),
  )
}

test('模态焦点跳过不可用项，空列表拦截 Tab，卸载后尊重用户已转移焦点', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { useDialogFocus } = await import('/src/dialogFocus.ts')
    const { h, nextTick, createApp } = Vue
    const btn = (id, props = {}) => h('button', { id, ...props }, id)
    const opener = document.createElement('button')
    opener.id = 'opener'
    document.body.append(opener)
    const outside = document.createElement('button')
    outside.id = 'outside'
    document.body.append(outside)
    const invoke = async (empty) => {
      opener.focus()
      const wrapper = createApp({
        setup() {
          const { trap } = useDialogFocus()
          window.hit = (shiftKey) => {
            const event = new KeyboardEvent('keydown', { key: 'Tab', cancelable: true, shiftKey })
            trap(event)
            return [event.defaultPrevented, document.activeElement.id]
          }
          return () =>
            h('div', { ref: 'dialog' }, [
              btn('off', { disabled: true }),
              btn('hidden', { hidden: true }),
              btn('negative', { tabindex: -1 }),
              h('div', { inert: true }, [btn('inert')]),
              ...(empty ? [] : [btn('first'), btn('last')]),
            ])
        },
      })
      wrapper.mount('#app')
      await nextTick()
      return wrapper
    }
    const wrapper = await invoke(false)
    const start = document.activeElement.id
    const previous = hit(true)
    const next = hit(false)
    outside.focus()
    const fromOutside = hit(false)
    outside.focus()
    wrapper.unmount()
    await nextTick()
    const after = document.activeElement.id
    const empty = await invoke(true)
    const none = hit(false)
    empty.unmount()
    await nextTick()
    return [start, previous, next, fromOutside, after, none]
  })
  // CHECK sys-dialog-focus
  assert.deepEqual(result, [
    'first',
    [true, 'last'],
    [true, 'first'],
    [true, 'first'],
    'outside',
    [true, 'opener'],
  ])
})

test('遮罩仅接受同一主指针左键完整按放，取消、跨区拖拽和孤立点击保持', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { backdropDismiss } = await import('/src/backdropDismiss.ts')
    const root = {},
      content = {}
    let n = 0
    const events = backdropDismiss(() => n++)
    const ev = { target: root, currentTarget: root, isPrimary: true, button: 0, pointerId: 1 }
    const scenarios = [
      [{}, {}],
      [{ isPrimary: false }, {}],
      [{ button: 2 }, {}],
      [{ target: content }, {}],
      [{}, { target: content }],
      [{}, { pointerId: 2 }],
      [{}, null],
      [{}, {}, { target: content }],
      [null, null],
    ]
    return scenarios.map(([start, end, click]) => {
      if (start) events.pointerdownCapture({ ...ev, ...start })
      if (end) events.pointerupCapture({ ...ev, ...end })
      else if (start) events.pointercancelCapture()
      events.click({ ...ev, ...click })
      events.click(ev)
      return n
    })
  })
  // CHECK sys-backdrop
  assert.deepEqual(result, Array(9).fill(1))
})
