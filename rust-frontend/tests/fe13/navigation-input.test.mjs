import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const frames = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))

// Advance only the timer requested synchronously by this specific mouse event.
// Other workspace timers, media-query listeners and Vue updates run normally.
async function instrumentRail(page) {
  await page.evaluate(() => {
    const pending = new Map()
    const clear = window.clearTimeout.bind(window)
    let serial = 0
    window.clearTimeout = (id) => {
      if (!pending.delete(id)) clear(id)
    }
    window.railClock = {
      dispatch(type) {
        const original = window.setTimeout
        try {
          window.setTimeout = (callback, delay) => {
            const id = --serial
            pending.set(id, { callback, delay })
            return id
          }
          const el = document.querySelector('.tool-rail')
          el.dispatchEvent(new PointerEvent(type, { pointerType: 'mouse' }))
        } finally {
          window.setTimeout = original
        }
        return [...pending.values()].map((timer) => timer.delay)
      },
      advance(ms) {
        for (const [id, timer] of pending) {
          timer.delay -= ms
          if (timer.delay > 0) continue
          pending.delete(id)
          timer.callback()
        }
        return pending.size
      },
    }
  })
  return {
    event: (type) => page.evaluate((type) => window.railClock.dispatch(type), type),
    tick: (ms) => page.evaluate((ms) => window.railClock.advance(ms), ms),
  }
}

for (const pinned of [false, true]) {
  test('W07-010 responsive switch cancels hover and menu state, pinned=' + pinned, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page } = ctx
      page.setDefaultTimeout(6000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const toggle = page.locator('.rail-toggle')
      const menu = page.getByRole('menu', { name: '用户账户菜单', exact: true })
      const setting = () =>
        page.evaluate(() => {
          const key =
            'codex-rc.workspace.appearance.v1:' +
            JSON.stringify(['central', 'fixture-user', 'fixture-workspace'])
          return JSON.parse(localStorage.getItem(key)).railPinned
        })
      const expanded = () => toggle.getAttribute('aria-expanded')
      if (pinned) await toggle.press('Enter')
      assert.equal(await setting(), pinned)
      const { event, tick } = await instrumentRail(page)
      const reset = async () => {
        await page.setViewportSize({ width: 390, height: 844 })
        await page.locator('.workspace.mobile-layout').waitFor()
        assert.equal(await tick(0), 0)
        assert.equal(await page.locator('.tool-rail,.account-popup').count(), 0)
        assert.equal(await setting(), pinned)
        await page.setViewportSize({ width: 1280, height: 800 })
        await page.locator('.workspace:not(.mobile-layout)').waitFor()
        await frames(page)
        assert.equal(await tick(0), 0)
        assert.equal(await expanded(), String(pinned))
        assert.equal(await setting(), pinned)
        assert.equal(await menu.count(), 0)
      }
      assert.deepEqual(await event('pointerenter'), pinned ? [] : [150])
      assert.equal(await tick(149), pinned ? 0 : 1)
      assert.equal(await expanded(), String(pinned))
      await reset()
      const enter = async () => {
        assert.deepEqual(await event('pointerenter'), pinned ? [] : [150])
        assert.equal(await tick(150), 0)
        assert.equal(await expanded(), 'true')
      }
      await enter()
      assert.deepEqual(await event('pointerleave'), pinned ? [] : [220])
      assert.equal(await tick(219), pinned ? 0 : 1)
      assert.equal(await expanded(), 'true')
      await reset()
      await enter()
      await page.locator('.rail-footer .account-trigger').press('Enter')
      await menu.waitFor()
      assert.deepEqual(await event('pointerleave'), [])
      assert.equal(await tick(220), 0)
      assert.ok(await menu.isVisible())
      await reset()
      await enter()
      assert.deepEqual(await event('pointerleave'), pinned ? [] : [220])
      assert.equal(await tick(220), 0)
      assert.equal(await expanded(), String(pinned))
      assert.equal(await setting(), pinned)
      assert.deepEqual(ctx.settingsWrites, [])
    }),
  )
}

test('W09-113 reduced motion preserves drag offset and slot order, cancellation removes every preview', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    page.setDefaultTimeout(6000)
    ctx.updateAttention(false, undefined, false)
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await loginWorkspace(ctx)
    assert.equal(await page.evaluate(() => matchMedia('(prefers-reduced-motion: reduce)').matches), true)
    await ctx.deviceFilter.selectOption('east')
    const rows = page.locator('.thread-list .thread-entry[data-session-key]')
    const source = rows.first()
    await source.locator('.thread-row.row-reorderable').waitFor()
    const labels = () => rows.locator('.session-title-text').allTextContents()
    assert.deepEqual(await labels(), ['项目 A', '辅助项目'])
    const initial = await source.boundingBox()
    const target = await rows.nth(1).boundingBox()
    await source.evaluate((row) => {
      row.addEventListener(
        'pointerdown',
        (e) => {
          const rect = row.getBoundingClientRect()
          window.startOffset = [e.clientX - rect.left, e.clientY - rect.top]
        },
        { once: true },
      )
      row.addEventListener('pointermove', (e) => {
        if (e.buttons === 1) window.lastPointer = [e.clientX, e.clientY]
      })
    })
    await page.mouse.move(initial.x + 75, initial.y + 16)
    await page.mouse.down()
    try {
      await page.mouse.move(target.x + 106, target.y + target.height / 2, { steps: 3 })
      const ghost = page.locator('.drag-preview')
      await ghost.waitFor()
      await frames(page)
      const preview = await ghost.evaluate((el) => {
        const rect = el.getBoundingClientRect()
        const [x, y] = window.lastPointer
        return { anchor: window.startOffset, offset: [x - rect.left, y - rect.top], inert: el.inert }
      })
      assert.equal(preview.inert, true)
      for (let i = 0; i < 2; i++)
        assert.ok(Math.abs(preview.anchor[i] - preview.offset[i]) < 1, JSON.stringify(preview))
      assert.deepEqual(
        await rows.evaluateAll((nodes) =>
          nodes.map((node) => ({
            order: node.style.order,
            slot: node.hasAttribute('data-drag-slot'),
            moving: node.getAnimations().filter((a) => a.playState !== 'finished' && a.playState !== 'idle')
              .length,
          })),
        ),
        [
          { order: '1', slot: true, moving: 0 },
          { order: '0', slot: false, moving: 0 },
        ],
      )
      assert.ok((await rows.nth(1).boundingBox()).y < (await source.boundingBox()).y)
      await page.keyboard.press('Escape')
      await ghost.waitFor({ state: 'detached' })
    } finally {
      await page.mouse.up()
    }
    await frames(page)
    assert.equal(
      await page.locator('.drag-preview,.sorting-rows,[data-drag-slot],.session-dragging').count(),
      0,
    )
    assert.deepEqual(
      await rows.evaluateAll((nodes) => nodes.map((node) => [node.style.order, node.style.transform])),
      [
        ['', ''],
        ['', ''],
      ],
    )
    assert.deepEqual(await labels(), ['项目 A', '辅助项目'])
    assert.deepEqual(ctx.preferenceWrites, [])
    assert.deepEqual(ctx.sessionOrderWrites, [])
    assert.deepEqual(ctx.commandWrites, [])
  }))
