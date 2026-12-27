import { test, assert, component, button, field, active } from './harness.mjs'
import { phone, workbench, tick } from './workbench.mjs'

test('mobile drawer and chat actions by actual taps, including reading mode and its saved state', () =>
  workbench(async (ctx) => {
    const { page: p, statusFilter, input, sessionRow, menu } = ctx
    await statusFilter.selectOption('loaded')
    const nav = button(p, '展开导航侧栏')
    await nav.tap()
    const drawer = p.locator('.rail-drawer')
    // CHECK proof-early-navigation-rail-open
    await active(drawer.locator('.rail-version'))
    await button(drawer, '会话列表').tap()
    await drawer.waitFor({ state: 'detached' })
    // CHECK proof-early-navigation-rail-sessions
    assert.equal(await field(p, '筛选类型').inputValue(), 'device')
    await sessionRow('项目 A').locator('.thread-row').tap()
    await input.fill('fixture-draft')
    await input.blur()
    const more = button(p, '当前会话更多操作')
    await more.tap()
    await menu.waitFor()
    // CHECK proof-early-navigation-more
    await menu.getByText('项目 A', { exact: true }).waitFor()
    await button(menu, '关闭会话管理').tap()
    await active(more)
    const transcript = p.locator('.chat .transcript')
    const tap = () => transcript.tap({ position: { x: 3, y: 30 } })
    await tap()
    await input.waitFor({ state: 'hidden' })
    // CHECK proof-early-navigation-tap-hide
    assert.equal(await p.locator('.chat-header').isVisible(), false)
    assert.equal(await p.evaluate(() => history.state.codexRcOpenSession.fullscreen), true)
    await tap()
    await input.waitFor()
    // CHECK proof-early-navigation-tap-show
    assert.equal(await input.inputValue(), 'fixture-draft')
    assert.equal(await p.evaluate(() => history.state.codexRcOpenSession.fullscreen), false)
  }, phone))

test('selected coordinates follow the current revision but unrelated saved rows are never rewritten', () =>
  workbench(async (ctx) => {
    const { page: p, open, targets } = ctx
    const state = () => p.evaluate(() => history.state.codexRcOpenSession)
    await open()
    await p.waitForFunction(() => history.state?.codexRcOpenSession?.account)
    const before = await state()
    const east = targets.find((t) => t.id === 'east')
    east.configRevision++
    await Promise.all([p.waitForResponse('**/api/v2/targets'), button(p, '扫描会话').click()])
    await p.waitForFunction((n) => history.state?.codexRcOpenSession?.revision === n, east.configRevision)
    // CHECK proof-early-navigation-revision
    assert.deepEqual(await state(), { ...before, revision: east.configRevision })
    await p.evaluate(() =>
      history.replaceState(
        {
          ...history.state,
          codexRcOpenSession: {
            ...history.state.codexRcOpenSession,
            threadId: 'unrelated',
          },
        },
        '',
      ),
    )
    const changed = await state()
    await button(p, '窗口内全屏').click()
    await p.locator('.workspace.chat-fullscreen').waitFor()
    // CHECK proof-early-navigation-layout-owner
    assert.deepEqual(await state(), changed)
  }))

test('a collapsed desktop composer reopens on the next full screen transition', () =>
  workbench(async ({ page: p, open, input }) => {
    await open()
    await input.fill('fixture-draft')
    await button(p, '窗口内全屏').click()
    await button(p, '收起输入区').click()
    await input.waitFor({ state: 'hidden' })
    await button(p, '退出全屏').click()
    await button(p, '窗口内全屏').click()
    // CHECK proof-early-navigation-reset
    await input.waitFor()
    assert.equal(await input.inputValue(), 'fixture-draft')
  }))

test('layout resize, visual scroll, visual resize and keyboard boundary independently', () =>
  workbench(async ({ page: p, open, input }) => {
    await open()
    await input.focus()
    const height = await p.evaluate(() => innerHeight)
    const geometry = async (kind, loss, top) => {
      await p.evaluate(
        ([kind, loss, top]) => {
          Object.defineProperties(visualViewport, {
            height: { value: innerHeight - loss, configurable: true },
            offsetTop: { value: top, configurable: true },
          })
          if (kind === 'window') window.dispatchEvent(new Event('resize'))
          else visualViewport.dispatchEvent(new Event(kind))
        },
        [kind, loss, top],
      )
      await tick(p)
      return p.evaluate(() => {
        const { style, classList } = document.documentElement
        return [
          style.getPropertyValue('--app-height'),
          style.getPropertyValue('--app-top'),
          classList.contains('rc-keyboard-open'),
        ]
      })
    }
    // CHECK proof-early-navigation-window-resize
    assert.deepEqual(await geometry('window', 15, 8), [height - 15 + 'px', '8px', false])
    // CHECK proof-early-navigation-visual-scroll
    assert.deepEqual(await geometry('scroll', 17, -4), [height - 17 + 'px', '0px', false])
    // CHECK proof-early-navigation-visual-resize
    assert.deepEqual(await geometry('resize', 109, 5), [height - 109 + 'px', '5px', false])
    // CHECK proof-early-navigation-keyboard
    assert.deepEqual(await geometry('resize', 110, 5), [height - 110 + 'px', '5px', true])
  }, phone))

test('threshold equality, CSS transition durations and rejection after the chat identifier changes', async (t) => {
  const p = await component(t, phone)
  await p.evaluate(async () => {
    const { chatSwipe } = await import('/src/workspace/touchNavigation.ts')
    const scope = Vue.ref('first')
    const outer = document.getElementById('app')
    const holder = document.createElement('div')
    const content = document.createElement('div')
    content.className = 'transcript'
    holder.append(content)
    outer.append(holder)
    window.actions = []
    const handlers = Vue.effectScope().run(() =>
      chatSwipe(
        () => scope.value,
        (v) => actions.push(v),
        () => {},
      ),
    )
    for (const [type, handle] of Object.entries(handlers)) holder.addEventListener(type, handle)
    window.gesture = (dx, ms, change = false, cy = 0) => {
      const emit = (type, ratio) => {
        const e = new Event(type, { bubbles: true, cancelable: true })
        const point = { identifier: 18, clientX: 260 + dx * ratio, clientY: 120 + cy * ratio }
        Object.defineProperties(e, {
          touches: { value: type === 'touchend' ? [] : [point] },
          changedTouches: { value: [point] },
          timeStamp: { value: 1000 + ms * ratio },
        })
        content.dispatchEvent(e)
      }
      emit('touchstart', 0)
      emit('touchmove', 0.5)
      emit('touchend', 1)
      const value = outer.style.getPropertyValue('--slide-time')
      if (change) scope.value = 'second'
      return [value, outer.dataset.swipe ?? null]
    }
  })
  const gesture = async (...args) => {
    const result = await p.evaluate((v) => window.gesture(...v), args)
    await p.waitForFunction(() => !document.querySelector('[data-swipe]'))
    return [...result, await p.evaluate(() => window.actions)]
  }
  // CHECK proof-early-navigation-slow
  assert.deepEqual(await gesture(-101, 400), ['160ms', 'menu', []])
  assert.deepEqual(await gesture(-102, 400), ['210ms', 'menu', [false]])
  // CHECK proof-early-navigation-fast
  assert.deepEqual(await gesture(-47, 50), ['160ms', 'menu', [false]])
  assert.deepEqual(await gesture(-48, 50), ['210ms', 'menu', [false, false]])
  // CHECK proof-early-navigation-scope
  assert.deepEqual(await gesture(-130, 400, true), ['210ms', null, [false, false]])
  assert.deepEqual(await gesture(-120, 400, false, 80), ['160ms', 'menu', [false, false]])
  await p.emulateMedia({ reducedMotion: 'reduce' })
  // CHECK proof-early-navigation-reduced
  assert.deepEqual(await gesture(-120, 400), ['0ms', 'menu', [false, false, false]])
})
