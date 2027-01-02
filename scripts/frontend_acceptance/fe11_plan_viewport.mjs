// These tests use the production bundle and two synthetic targets. Observe the
// browser geometry and user-owned draft without dispatching any plan request.
import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const desktop = { viewport: { width: 1180, height: 802 } }
const compact = { viewport: { width: 360, height: 640 }, hasTouch: true }
const button = (root, name) => root.getByRole('button', { name, exact: true })
const draft = 'draft kept during a viewport change'
async function open(ctx) {
  const { page, a, sessionRow, versions } = ctx
  page.setDefaultTimeout(6000)
  ctx.updateAttention(false, undefined, false)
  const turnId = 'in-view'
  Object.assign(a, { status: 'active', activeTurnId: turnId, planRevision: '1'.repeat(64) })
  const steps = Array.from({ length: 50 }, (_, i) => ({
    step: 'Step ' + (i + 1),
    status: i === 0 ? 'inProgress' : 'pending',
  }))
  await page.route('**/targets/east/threads/shared/details?*', (route) => {
    assert.equal(route.request().method(), 'GET')
    assert.equal(new URL(route.request().url()).searchParams.get('section'), 'plan')
    return route.fulfill({
      json: {
        targetId: 'east',
        threadId: a.id,
        epoch: versions.east.epoch,
        thread: a,
        plan: { turnId, steps },
      },
    })
  })
  await loginWorkspace(ctx)
  await sessionRow('项目 A').locator('.thread-row').click()
  const input = page.getByLabel('会话消息输入', { exact: true })
  await input.fill(draft)
  const toggle = button(page.locator('.chat-header'), '工作计划')
  const plan = page.getByRole('dialog', { name: '工作计划', exact: true })
  const stage = plan.getByText('当前阶段 1', { exact: true })
  await toggle.click()
  await stage.waitFor()
  const closeAndOpen = async () => {
    await button(plan, '关闭工作计划').click()
    await plan.waitFor({ state: 'detached' })
    await toggle.click()
    await stage.waitFor()
  }
  return {
    plan,
    closeAndOpen,
    verify: async () => {
      assert.equal(await input.inputValue(), draft)
      for (const writes of [
        ctx.commandWrites,
        ctx.lifecycleWrites,
        ctx.settingsWrites,
        ctx.interactionWrites,
      ])
        assert.deepEqual(writes, [])
    },
  }
}

async function inBounds(page, plan) {
  await page.waitForFunction(() => {
    const box = document.querySelector('.plan-window')?.getBoundingClientRect()
    return box && box.x >= 0 && box.y >= 0 && box.right <= innerWidth + 1 && box.bottom <= innerHeight + 1
  })
  const box = await plan.boundingBox()
  const parent = await plan.evaluate((node) => {
    const { left, top, right, bottom } = node.parentElement.getBoundingClientRect()
    return { left, top, right, bottom }
  })
  assert.ok(box.x >= parent.left - 1 && box.y >= parent.top - 1)
  assert.ok(box.x + box.width <= parent.right + 1 && box.y + box.height <= parent.bottom + 1)
  assert.equal(await page.evaluate(() => window.scrollY), 0)
  return box
}
async function drag(page, handle, dx, dy) {
  const rect = await handle.boundingBox()
  const x = rect.x + 8,
    y = rect.y + 12
  await page.mouse.move(x, y)
  await page.mouse.down()
  await page.mouse.move(x + dx, y + dy, { steps: 6 })
  await page.mouse.up()
}

test(
  'W19-027 W19-030 W19-035 W19-038 · ' +
    engine +
    ' · drag, resize, constrain, reopen and clear both coordinates and size',
  () =>
    withWorkspaceFixture(async (ctx) => {
      const { page } = ctx
      const { plan, closeAndOpen, verify } = await open(ctx)
      const memory = () => page.evaluate(() => localStorage.getItem('rc.planSize'))
      const initial = await inBounds(page, plan)
      assert.ok(initial.width <= 448 && initial.height <= 600)
      assert.equal(await memory(), null)
      const handle = plan.locator('.task-title')
      await drag(page, handle, -125, 45)
      const moved = await inBounds(page, plan)
      assert.equal(moved.x, initial.x - 125)
      assert.equal(moved.y, initial.y + 45)
      await page.mouse.move(1, 1)
      assert.deepEqual(await plan.boundingBox(), moved)
      await drag(page, plan.locator('.plan-grip'), -90, 52)
      const resized = await inBounds(page, plan)
      assert.equal(resized.width, moved.width + 90)
      assert.ok(Math.abs(resized.height - moved.height - 52) < 1)
      assert.equal(moved.width + moved.x, resized.width + resized.x)
      await plan.focus()
      await page.keyboard.press('Shift+ArrowLeft')
      await page.keyboard.press('Shift+ArrowDown')
      const custom = await inBounds(page, plan)
      assert.equal(custom.width, resized.width + 24)
      assert.equal(custom.height, resized.height + 24)
      assert.deepEqual(JSON.parse(await memory()), [custom.width, custom.height])
      await page.setViewportSize({ width: 850, height: 405 })
      const constrained = await inBounds(page, plan)
      assert.ok(constrained.height < custom.height)
      assert.deepEqual(JSON.parse(await memory()), [custom.width, custom.height])
      const body = plan.locator('.progress-body')
      await body.hover()
      await page.mouse.wheel(0, 320)
      await page.waitForFunction(() => document.querySelector('.progress-body')?.scrollTop > 0)
      assert.equal(await page.evaluate(() => window.scrollY), 0)
      await page.setViewportSize(desktop.viewport)
      await page.waitForFunction(
        (height) => document.querySelector('.plan-window')?.offsetHeight === height,
        custom.height,
      )
      await closeAndOpen()
      const restored = await inBounds(page, plan)
      assert.equal(restored.width, custom.width)
      assert.equal(restored.height, custom.height)
      await drag(page, handle, -82, 42)
      await button(plan, '刷新').focus()
      await page.keyboard.press('Home')
      assert.deepEqual(JSON.parse(await memory()), [custom.width, custom.height])
      await plan.focus()
      await page.keyboard.press('Home')
      assert.equal(await memory(), null)
      assert.deepEqual(await inBounds(page, plan), initial)
      await closeAndOpen()
      assert.deepEqual(await inBounds(page, plan), initial)
      await verify()
    }, desktop),
)

const nativeDrag = engine === 'chromium'
test(
  [
    'W19-028 W19-038',
    engine,
    nativeDrag ? 'emulated touch drag' : 'touch cancellation and mouse drag',
    'rotate and scroll boundaries',
  ].join(' · '),
  () =>
    withWorkspaceFixture(async (ctx) => {
      const { page } = ctx
      const { plan, verify } = await open(ctx)
      await button(plan, '缩小工作计划').tap()
      const handle = plan.locator('.task-title')
      const initial = await inBounds(page, plan)
      await handle.evaluate((node) => {
        const touch = (event) => (node.dataset.cancelled = String(event.defaultPrevented))
        document.addEventListener('touchstart', touch, { once: true })
      })
      if (nativeDrag) {
        const cdp = await page.context().newCDPSession(page)
        const { x, y } = await handle.boundingBox()
        try {
          for (const dy of [0, 40, 110, 190, 320]) {
            await cdp.send('Input.dispatchTouchEvent', {
              type: dy ? 'touchMove' : 'touchStart',
              touchPoints: [{ x: x + 8, y: y + 12 + dy }],
            })
          }
          await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
        } finally {
          await cdp.detach()
        }
      } else {
        await handle.evaluate((el) =>
          el.dispatchEvent(new Event('touchstart', { bubbles: true, cancelable: true })),
        )
        await drag(page, handle, 0, 320)
      }
      assert.equal(await handle.getAttribute('data-cancelled'), 'true')
      const bottom = await inBounds(page, plan)
      assert.ok(bottom.y > initial.y + 70)
      await page.setViewportSize({ width: 640, height: 360 })
      const sideways = await inBounds(page, plan)
      assert.ok(sideways.y < bottom.y && sideways.width <= 448 && sideways.height <= 600)
      await page.setViewportSize(compact.viewport)
      await inBounds(page, plan)
      assert.equal(await page.evaluate(() => localStorage.getItem('rc.planSize')), null)
      await verify()
    }, compact),
)

// The default document cannot scroll. Supply an ordinary scrollable ancestor
// and prove that it responds to wheel input before testing each inner edge.
function checkInsets(embedded) {
  test(
    [
      'W19-038',
      engine,
      embedded
        ? 'scrollable document, maximum size and rotation'
        : 'default document, maximum size and rotation',
      engine === 'chromium' ? 'asymmetric display insets' : 'default display insets',
    ].join(' · '),
    () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page } = ctx
          const { plan, verify } = await open(ctx)
          const initial = await inBounds(page, plan)
          assert.deepEqual([initial.width, initial.height], [448, 600])
          const body = plan.locator('.progress-body')
          const wheel = async (target, dy) => {
            await target.hover()
            await target.evaluate((el) => {
              delete el.dataset.wheeled
              el.addEventListener(
                'wheel',
                (event) => {
                  el.dataset.wheeled = String(
                    event.isTrusted && !event.defaultPrevented && Math.sign(event.deltaY),
                  )
                },
                { once: true, passive: true },
              )
            })
            // Wait for the preceding wheel transaction to expire in Firefox.
            if (engine === 'firefox') await page.waitForTimeout(1700)
            await page.mouse.wheel(0, dy)
            await target.evaluate(
              (el) =>
                new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
            )
            assert.equal(await target.getAttribute('data-wheeled'), String(Math.sign(dy)))
          }
          const position = () => page.evaluate(() => document.scrollingElement.scrollTop)
          if (embedded) {
            await page.evaluate(() => {
              document.scrollingElement.id = 'scroll-shell'
              document.documentElement.style.overflow = 'auto'
              document.body.style.overflow = 'visible'
              const control = document.createElement('div')
              control.id = 'wheel-target'
              control.style.cssText = 'position:fixed;z-index:99;top:20px;left:20px;height:60px;width:60px'
              const pad = document.createElement('div')
              pad.style.height = '300vh'
              document.body.append(pad, control)
            })
            const control = page.locator('#wheel-target')
            await wheel(control, 320)
            await page.waitForFunction(() => document.querySelector('#scroll-shell').scrollTop > 0)
            await wheel(control, -320)
            await page.waitForFunction(() => document.querySelector('#scroll-shell').scrollTop === 0)
            await control.evaluate((el) => el.remove())
          }
          await wheel(body, 300)
          await page.waitForFunction(() => document.querySelector('.progress-body').scrollTop > 0)
          assert.equal(await position(), 0)
          const expected = embedded ? 240 : 0
          const positions = []
          assert.equal(await body.evaluate((el) => getComputedStyle(el).overscrollBehaviorY), 'contain')
          for (const dy of [640, -640]) {
            await page.evaluate((y) => {
              document.scrollingElement.scrollTop = y
            }, expected)
            assert.equal(await position(), expected)
            await body.evaluate((el, down) => (el.scrollTop = down ? el.scrollHeight : 0), dy > 0)
            await wheel(body, dy)
            await page.waitForTimeout(250)
            assert.ok(
              await body.evaluate(
                (el, down) =>
                  down ? el.scrollTop + el.clientHeight >= el.scrollHeight - 1 : el.scrollTop === 0,
                dy > 0,
              ),
            )
            positions.push(await position())
          }
          await page.evaluate(() => {
            document.scrollingElement.scrollTop = 0
          })
          const cdp = engine === 'chromium' ? await page.context().newCDPSession(page) : null
          const insets = cdp
            ? { top: 32, left: 35, right: 40, bottom: 42 }
            : { top: 8, left: 8, right: 8, bottom: 8 }
          try {
            if (cdp) await cdp.send('Emulation.setSafeAreaInsetsOverride', { insets })
            const area = async ({ width, height }) => {
              const { top, left, right, bottom } = insets
              const expected = { x: left, y: top, width: width - left - right, height: height - top - bottom }
              await page.waitForFunction((expected) => {
                const { x, y, width, height } = document.querySelector('.plan-layer').getBoundingClientRect()
                return (
                  x === expected.x &&
                  y === expected.y &&
                  width === expected.width &&
                  height === expected.height
                )
              }, expected)
              return expected
            }
            await area(page.viewportSize())
            await plan.focus()
            for (const [key, count] of [
              ['Shift+ArrowLeft', 48],
              ['Shift+ArrowDown', 27],
            ]) {
              for (let i = 0; i < count; i++) await page.keyboard.press(key)
            }
            assert.deepEqual(await inBounds(page, plan), await area(page.viewportSize()))
            for (const size of [
              { width: 820, height: 1080 },
              { width: 1080, height: 820 },
            ]) {
              await page.setViewportSize(size)
              const visible = await area(size)
              assert.deepEqual(await inBounds(page, plan), visible)
            }
            await page.keyboard.press('Home')
            const reset = await inBounds(page, plan)
            assert.ok(reset.width === 448 && reset.height < 600)
            await button(plan, '关闭工作计划').click()
            await plan.waitFor({ state: 'detached' })
            await verify()
            assert.deepEqual(positions, [expected, expected])
          } finally {
            if (cdp) await cdp.detach()
          }
        },
        { viewport: { width: 1536, height: 1200 } },
      ),
  )
}
checkInsets(false)
checkInsets(true)
