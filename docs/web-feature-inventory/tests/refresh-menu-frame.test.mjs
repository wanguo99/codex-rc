import { active, assert, button, component, focused, test } from './harness.mjs'
import { gone, phone, swipe, tick, workbench } from './workbench.mjs'

test('桌面紧凑区通过点击、回车及空格展开和收起，不影响常用按钮', () =>
  workbench(async ({ page: p, open, menu }) => {
    await open()
    await button(p, '当前会话更多操作').click()
    const upper = menu.locator('.all-actions')
    const common = menu.locator('.interactions')
    const items = (part) =>
      part.locator('[data-action]').evaluateAll((nodes) => nodes.map((n) => n.dataset.action))
    await button(upper, '展开全部操作').waitFor()
    const initial = await items(common)
    const snapshot = await items(upper)
    // CHECK refresh-menu-compact
    assert.deepEqual(snapshot, ['pin', 'rename', 'mute', 'copyId'])
    assert.deepEqual(initial, ['plan', 'goal', 'children', 'copyResume'])
    const activate = (el, method) => (method === 'click' ? el.click() : el.press(method))
    for (const method of ['click', 'Enter', 'Space']) {
      await activate(button(upper, '展开全部操作'), method)
      // CHECK refresh-menu-expand
      assert.equal(await button(upper, '收起全部操作').getAttribute('aria-expanded'), 'true')
      assert.equal((await items(upper)).length, 11)
      assert.deepEqual(await items(common), initial)
      await activate(button(upper, '收起全部操作'), method)
      // CHECK refresh-menu-collapse
      assert.equal(await button(upper, '展开全部操作').getAttribute('aria-expanded'), 'false')
      assert.deepEqual(await items(upper), snapshot)
      assert.deepEqual(await items(common), initial)
    }
    await button(upper, '展开全部操作').click()
    await button(upper, '复制会话 ID').click()
    await menu.getByText('已复制会话 ID', { exact: true }).waitFor()
    // CHECK refresh-menu-all-id-desktop
    assert.equal(await p.evaluate(() => navigator.clipboard.readText()), 'shared')
    await button(upper, '工作计划').focus()
    await button(upper, '收起全部操作').click()
    await active(button(upper, '展开全部操作'))
  }))

test('左滑预览使用屏宽，反向右滑被取消时菜单保持可操作', () =>
  workbench(async ({ page: p, menu, open, input, chat, commandWrites }) => {
    await open()
    await input.fill('保留草稿')
    await input.blur()
    await p.emulateMedia({ reducedMotion: 'reduce' })
    await swipe(chat, 285, -230, 0, 'hold')
    const pane = p.locator('.session-menu-dialog')
    const frame = p.locator('.workspace')
    await pane.waitFor()
    await tick(p)
    const progress = () => frame.evaluate((node) => Number(node.style.getPropertyValue('--swipe')))
    // CHECK refresh-menu-full-width-preview
    assert.ok(Math.abs((await progress()) - 115 / 390) < 0.001)
    assert.ok(Math.abs((await pane.boundingBox()).x - 275) < 1)
    assert.equal(await menu.count(), 0)
    await chat.dispatchEvent('touchcancel')
    await gone(pane)
    await swipe(chat, 285, -230)
    await menu.waitFor()
    await swipe(menu, 50, 190, 0, 'hold')
    // CHECK refresh-menu-full-width-closing
    assert.ok(Math.abs((await progress()) - (1 - 95 / 390)) < 0.001)
    assert.ok(Math.abs((await menu.boundingBox()).x - 95) < 1)
    await menu.dispatchEvent('touchcancel')
    await gone(p.locator('.workspace[data-swipe]'))
    await tick(p)
    // CHECK refresh-menu-closing-cancel
    assert.ok(Math.abs((await menu.boundingBox()).x) < 1)
    assert.ok(await button(menu, '关闭会话管理').isEnabled())
    await swipe(menu, 50, 190)
    await gone(menu)
    assert.equal(await input.inputValue(), '保留草稿')
    assert.deepEqual(commandWrites, [])
  }, phone))

test('手机横竖屏安全边距、目标尺寸、超长上下文与超窄恢复按钮', () =>
  workbench(
    async ({ page: p, open, menu }) => {
      await open()
      await button(p, '当前会话更多操作').tap()
      await menu.waitFor()
      const samples = [
        [320, 568],
        [345, 700],
        [346, 701],
        [568, 320],
        [390, 915],
      ]
      for (const [width, height] of samples) {
        await p.setViewportSize({ width, height })
        await tick(p)
        const metrics = await menu.evaluate((el) => {
          const css = (selector) => getComputedStyle(el.querySelector(selector))
          const grid = css('.all-actions .menu-grid')
          const button = css('.all-actions [data-action="copyResume"]')
          const context = el.querySelector('.menu-context')
          return {
            rect: [el.offsetWidth, el.offsetHeight],
            border: getComputedStyle(el).borderRadius,
            context: [context.clientHeight, context.scrollHeight],
            gap: parseFloat(grid.gap),
            pad: css('.dialog-header').paddingTop,
            body: css('.session-menu-body').paddingBottom,
            close: el.querySelector('.dialog-close').clientHeight,
            buttons: [parseFloat(button.minHeight), button.gap, button.fontSize],
          }
        })
        // CHECK refresh-menu-mobile-sizing
        assert.deepEqual(metrics.rect, [width, height])
        assert.equal(metrics.border, '0px')
        assert.ok(Math.abs(metrics.gap - Math.min(9, Math.max(4, height * 0.01))) < 0.01)
        assert.ok(Math.abs(metrics.buttons[0] - Math.min(60, Math.max(44, height * 0.066))) < 0.01)
        // CHECK refresh-menu-mobile-narrow
        assert.deepEqual(metrics.buttons.slice(1), width <= 345 ? ['3px', '12px'] : ['6px', '13px'])
        // CHECK refresh-menu-mobile-short
        assert.deepEqual([metrics.pad, metrics.body], height <= 700 ? ['7px', '6px'] : ['9px', '10px'])
        assert.ok(metrics.context[0] <= Math.min(height * 0.34, 142) + 1)
        assert.ok(metrics.context[1] > metrics.context[0])
        assert.ok(metrics.close >= 42)
      }
    },
    phone,
    (ctx) => (ctx.a.cwd = '/fixture/' + 'x/'.repeat(480)),
  ))

test('菜单被上层遮挡时不可触及，回退优先原按钮，禁用或已消失时改到关闭按钮', async (t) => {
  const p = await component(t)
  await p.evaluate(async () => {
    await window.mount(
      'workspace/SessionMenuFrame.vue',
      { title: '合成会话', environment: 'east' },
      {
        default: () => Vue.h('button', { id: 'sample-trigger' }, '测试入口'),
      },
    )
  })
  const layer = p.locator('.session-menu-scrim')
  const trigger = p.locator('#sample-trigger')
  const close = button(p, '关闭会话管理')
  for (const status of ['active', 'disabled', 'removed']) {
    await trigger.focus()
    await trigger.evaluate((el) => (window.props.coveredBy = el))
    await tick(p)
    // CHECK refresh-menu-covered
    assert.deepEqual(await layer.evaluate((el) => [el.inert, el.getAttribute('aria-hidden')]), [true, 'true'])
    if (status === 'disabled') await trigger.evaluate((el) => (el.disabled = true))
    if (status === 'removed') await trigger.evaluate((el) => el.remove())
    await p.evaluate(() => (window.props.coveredBy = undefined))
    await tick(p)
    if (status === 'active') {
      // CHECK refresh-menu-uncover-active
      assert.ok(await focused(trigger))
    } else {
      // CHECK refresh-menu-uncover-fallback
      assert.ok(await focused(close))
    }
    assert.equal(await layer.getAttribute('aria-hidden'), null)
    if (status === 'disabled') await trigger.evaluate((el) => (el.disabled = false))
  }
})
