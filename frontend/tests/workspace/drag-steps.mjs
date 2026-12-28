import test from 'node:test'
import assert from 'node:assert/strict'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { openSessionMenu } from '../session-inspection.mjs'

const viewport = { width: 390, height: 490 }
const button = (el, name) => el.getByRole('button', { name, exact: true })

async function down(page, handle) {
  await handle.scrollIntoViewIfNeeded()
  const box = await handle.boundingBox()
  await handle.evaluate((node) => {
    node.addEventListener(
      'pointerdown',
      (event) => {
        node.dataset.dragPointer = String(event.pointerId)
      },
      { once: true },
    )
  })
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  await page.mouse.down()
}

test('W15-178/179: prompt scrolling follows each pointer move at either edge, inside the list only', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, promptLibraries } = ctx
      page.setDefaultTimeout(6000)
      promptLibraries[0].items = Array.from({ length: 20 }, (_, i) => '提示词 ' + i)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').locator('.thread-row').click()
      await button(page, '常用提示词').click()
      const handle = page.locator('.template-choice').first()
      await down(page, handle)
      const steps = await handle.evaluate((el) => {
        const list = el.closest('.template-list')
        const box = list.getBoundingClientRect()
        const x = box.left + box.width / 2
        const pointerId = Number(el.dataset.dragPointer)
        list.scrollTop = (list.scrollHeight - list.clientHeight) / 2
        const move = (clientX, clientY) => {
          const before = list.scrollTop
          el.dispatchEvent(new PointerEvent('pointermove', { pointerId, isPrimary: true, clientX, clientY }))
          return list.scrollTop - before
        }
        // Adjacent integer coordinates around each live boundary. Some
        // browsers round fractional pointer coordinates.
        const top = Math.ceil(box.top + 24)
        const bottom = Math.floor(box.bottom - 24)
        const measured = [
          move(box.left - 2, box.top + 2),
          move(x, top),
          move(x, top - 1),
          move(x, top - 1),
          move(x, bottom),
          move(x, bottom + 1),
          move(x, bottom + 1),
          move(box.right + 2, box.bottom - 2),
        ]
        el.dispatchEvent(new PointerEvent('pointercancel', { pointerId }))
        return measured
      })
      await page.mouse.up()
      assert.deepEqual(steps, [0, 0, -14, -14, 0, 14, 14, 0])
      assert.equal(await page.locator('.drag-preview').count(), 0)
      assert.equal(promptLibraries[0].revision, 0)
      assert.equal(ctx.commandWrites.length, 0)
    },
    { viewport },
  ))

// A short viewport exercises the quarter-height threshold as well as
// the regular 36px cap. Compute the active edge from the actual layout.
for (const height of [viewport.height, 250])
  test(`W07-266/267: menu at height ${height} scrolls per frame and stops after cancellation`, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow } = ctx
        page.setDefaultTimeout(6000)
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        await sessionRow('项目 A').locator('.thread-row').click()
        const menu = await openSessionMenu(page)
        await button(menu, '排序全部操作').click()
        const order = () =>
          menu.locator('ol > li').evaluateAll((rows) => rows.map((row) => row.dataset.action))
        const handle = menu.locator('.grip').first()
        // The editor is mounted after the menu action. An empty snapshot
        // cannot establish that cancellation restored the original order.
        await handle.waitFor()
        const original = await order()
        assert.deepEqual(
          original,
          'pin rename mute copyId search details plan goal children copyResume unarchive delete'.split(' '),
        )
        await down(page, handle)
        const steps = await handle.evaluate(async (el) => {
          const body = el.closest('.session-menu-body')
          const footer = el.closest('.session-menu-editor').querySelector('footer')
          body.scrollTop = (body.scrollHeight - body.clientHeight) / 2
          const top = body.getBoundingClientRect().top
          const bottom = footer.getBoundingClientRect().top
          const edge = Math.min(36, (bottom - top) / 4)
          const pointerId = Number(el.dataset.dragPointer)
          let previous = body.scrollTop
          const measured = []
          const positions = []
          const upper = Math.ceil(top + edge)
          const lower = Math.floor(bottom - edge)
          const tick = async (clientY) => {
            if (clientY !== undefined)
              el.dispatchEvent(new PointerEvent('pointermove', { pointerId, isPrimary: true, clientY }))
            await new Promise(requestAnimationFrame)
            measured.push(body.scrollTop - previous)
            positions.push(Math.round(el.getBoundingClientRect().top))
            previous = body.scrollTop
          }
          await tick(upper)
          await tick(upper - 1)
          await tick()
          await tick(lower)
          await tick(lower + 1)
          await tick()
          el.dispatchEvent(new PointerEvent('pointercancel', { pointerId }))
          await tick()
          return { measured, positions }
        })
        await page.mouse.up()
        assert.deepEqual(steps.measured, [0, -8, -8, 0, 8, 8, 0])
        // The dragged handle follows the stationary pointer while its list scrolls.
        assert.equal(steps.positions[1], steps.positions[2])
        assert.equal(steps.positions[4], steps.positions[5])
        assert.deepEqual(await order(), original)
        assert.equal(await menu.locator('.dragging').count(), 0)
        assert.equal(ctx.settingsWrites.length, 0)
      },
      { viewport: { ...viewport, height } },
    ))

test('W15-191: a prompt list reflows without losing a nonzero scroll position or retaining resize observers', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, promptLibraries } = ctx
      page.setDefaultTimeout(6000)
      promptLibraries[0].items = Array.from({ length: 18 }, (_, i) => '示例 ' + i)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await page.evaluate(() => {
        const active = new Map()
        window.promptResize = 0
        window.ResizeObserver = class extends ResizeObserver {
          constructor(callback) {
            super((entries, observer) => {
              callback(entries, observer)
              if (active.has(observer)) window.promptResize++
            })
          }
          observe(target, ...options) {
            const role = target.matches('.template-list')
              ? 'list'
              : target.matches('.template-footer')
                ? 'footer'
                : target.querySelector(':scope > .template-dialog')
                  ? 'parent'
                  : null
            if (role) {
              if (!active.has(this)) active.set(this, new Map())
              active.get(this).set(target, role)
            }
            return super.observe(target, ...options)
          }
          unobserve(target) {
            active.get(this)?.delete(target)
            return super.unobserve(target)
          }
          disconnect() {
            active.delete(this)
            return super.disconnect()
          }
        }
        window.promptObservers = () =>
          Array.from(active.values())
            .flatMap((s) => [...s.values()])
            .sort()
      })
      await ctx.sessionRow('项目 A').locator('.thread-row').click()
      await button(page, '常用提示词').click()
      const list = page.locator('.template-list')
      const choices = list.locator('.template-choice')
      await choices.last().waitFor()
      const before = await list.evaluate((el) => {
        el.scrollTop = (el.scrollHeight - el.clientHeight) / 2
        return el.scrollTop
      })
      assert.ok(before > 0)
      const subscriptions = () => page.evaluate(() => window.promptObservers())
      assert.deepEqual(await subscriptions(), ['footer', 'list', 'parent'])
      const batches = await page.evaluate(() => window.promptResize)
      await page.setViewportSize({ ...viewport, width: viewport.width + 16 })
      await page.waitForFunction((previous) => window.promptResize > previous, batches)
      assert.equal(await list.evaluate((el) => el.scrollTop), before)
      await list.getByRole('button', { name: '移除常用提示词' }).nth(9).click()
      await choices.filter({ hasText: '示例 9' }).waitFor({ state: 'detached' })
      assert.equal(await choices.count(), 17)
      assert.equal(await list.evaluate((el) => el.scrollTop), before)
      assert.deepEqual(await subscriptions(), ['footer', 'list', 'parent'])
      await button(page, '关闭常用提示词').click()
      await list.waitFor({ state: 'detached' })
      assert.deepEqual(await subscriptions(), [])
      assert.equal(ctx.commandWrites.length, 0)
    },
    { viewport },
  ))
